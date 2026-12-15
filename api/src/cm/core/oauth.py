from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Awaitable, Callable, Optional

from fastapi import HTTPException, status
import jwt
from sqlalchemy import select

from src.core.config import settings
from src.core.security import _encode
from src.core.time import utcnow
from src.cm.core import tenant as cm_tenant

logger = logging.getLogger(__name__)

STATE_TTL_SECONDS = 600


# --------------------------------------------------------------------------
# Disponibilité, erreurs
# --------------------------------------------------------------------------

def require_enabled(adapter) -> None:
    """503 (texte de la plateforme) si son module n'est pas configuré."""
    if not adapter.is_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, adapter.oauth_unavailable_message)


def bad_state(adapter) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, adapter.oauth_bad_state_message)


def meta_http(e) -> HTTPException:
    """Erreur Meta (Instagram, Threads, Facebook) -> HTTPException lisible. Jamais de 401 (le front
    l'interpréterait comme une session Chapote expirée)."""
    code = 429 if e.code == "rate_limited" else 502 if e.code == "network" else (
        400 if 400 <= e.http_status < 500 or e.http_status == 0 else 502)
    return HTTPException(code, e.describe())


# --------------------------------------------------------------------------
# State signé
# --------------------------------------------------------------------------

async def start(adapter, db, user, body, *, limiter, limiter_key: str, ttl: int = STATE_TTL_SECONDS,
                home_org: bool = True, teams: bool = False, explicit_only: bool = False,
                extra_claims: Optional[dict] = None, check: Optional[Callable[[], None]] = None,
                debug: bool = False) -> str:
    from src.services import cm_platform_access
    from src.cm.core import access as cm_access
    if not teams:
        await cm_platform_access.require(db, user, adapter.name)
    if home_org:                       # dans mon tiroir, ou dans celui du propriétaire du groupe visé
        body.org_id = await cm_access.home_org(db, user, body.group_id)
    tenant = await cm_tenant.tenant(db, user, body.org_id, teams=teams)
    if explicit_only:
        grp = await cm_access.connect_group(db, tenant, body.group_id, explicit_only=True)
    else:
        grp = await cm_access.connect_group(db, tenant, body.group_id)
    if not await limiter.check(limiter_key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, adapter.oauth_too_many_message)
    if check is not None:
        check()
    jti = uuid.uuid4().hex
    state = _encode({"sub": str(user.id), "scope": adapter.oauth_state_scope, "org": tenant.space_id, "jti": jti,
                     **(extra_claims or {}), "grp": grp},
                    timedelta(seconds=ttl))
    if debug:
        from src.services import cm_debug
        await cm_debug.record(f"{adapter.name}.start", user_id=user.id, org=tenant.org_id, grp=grp, jti=jti[:8])
    return state


USED_WHY = "lien déjà utilisé (retour traité deux fois : page du site et app ?)"


async def verify_state(adapter, body, db, user, claims: dict, *, store, explicit_only: bool = False,
                       split_hash: bool = True, why_detail: bool = False, grouped_check: bool = False,
                       used_why: str = USED_WHY, teams: Optional[Callable[[dict], bool]] = None,
                       on_fail: Optional[Callable[[dict, bool], Awaitable[None]]] = None):
    from src.cm.core import access as cm_access

    async def refuse(why: str, decoded: bool = True) -> HTTPException:
        claims["_why"] = why
        if on_fail is not None:
            await on_fail(claims, decoded)
        return bad_state(adapter)

    if split_hash:
        body.code, body.state = body.code.split("#")[0], body.state.split("#")[0]
    try:
        claims.update(jwt.decode(body.state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]))
    except jwt.PyJWTError as e:
        if why_detail:
            why = f"state illisible ou expiré ({type(e).__name__}: {e})"
            claims["_why"] = why
            try:
                claims.update({k: v for k, v in jwt.decode(body.state, options={"verify_signature": False}).items()
                               if k in ("sub", "org", "grp", "jti", "exp")})
            except Exception:  # noqa: BLE001
                pass
        else:
            why = f"state illisible ou expiré ({type(e).__name__})"
        raise await refuse(why, decoded=False)
    if grouped_check:
        if claims.get("scope") != adapter.oauth_state_scope or claims.get("sub") != str(user.id) or not claims.get("jti"):
            raise await refuse(f"lancée par {claims.get('sub')}, terminée par {user.id}, usage {claims.get('scope')}")
    else:
        if claims.get("scope") != adapter.oauth_state_scope or not claims.get("jti"):
            raise await refuse("state d'un autre usage")
        if claims.get("sub") != str(user.id):
            raise await refuse(f"connexion lancée par l'utilisateur {claims.get('sub')}, terminée par {user.id}")
    tenant = await cm_tenant.tenant(db, user, claims.get("org"), teams=bool(teams and teams(claims)))
    if explicit_only:
        grp = await cm_access.connect_group(db, tenant, claims.get("grp"), explicit_only=True)
    else:
        grp = await cm_access.connect_group(db, tenant, claims.get("grp"))
    if not await store.claim(claims["jti"]):
        raise await refuse(used_why)
    return tenant, grp


# --------------------------------------------------------------------------
# Ligne du compte, reconnexion
# --------------------------------------------------------------------------

async def attach_account(db, adapter, tenant, user, grp: Optional[int], ext_id: str, *,
                         app_id: Optional[str] = None) -> tuple:
    """Ligne du compte pour cette connexion : active dans l'espace, sinon déconnectée dans l'espace (réactivée),
    sinon gardée déconnectée chez son propriétaire (il y retourne), sinon nouvelle.
    Rend (compte, tenant, groupe, nouveau, restauré). Lève 409 si le compte est connecté dans un autre espace."""
    from src.cm.core import access as cm_access
    from src.cm.core import account_data as cm_account_data
    platform = adapter.name
    model = adapter.model
    key = getattr(model, adapter.ext_key)
    taken = await cm_access.taken_elsewhere(db, platform, ext_id, tenant)
    if taken is not None:
        await cm_access.refuse_taken(db, platform, taken, user)
    acc = (await db.execute(select(model).where(tenant.where(model), model.revoked_at.is_(None), key == ext_id))).scalars().first()
    restored = False
    if acc is None:
        acc = (await db.execute(select(model).where(tenant.where(model), model.revoked_at.is_not(None), key == ext_id)
                                .order_by(model.revoked_at.desc()))).scalars().first()
        restored = acc is not None
    if acc is None:
        home = await cm_account_data.disconnected_elsewhere(db, platform, ext_id, tenant, user, app_id=app_id)
        if home is not None:
            acc, tenant = home
            grp, restored = None, True
    cm_access.check_group_connect(tenant, grp, platform, acc)
    is_new = acc is None
    if acc is None:
        acc = model(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id)
        db.add(acc)
    cm_access.set_connector(tenant, platform, acc, user, is_new=is_new)
    return acc, tenant, grp, is_new, restored


async def finish_connect(db, adapter, acc, grp: Optional[int], restored: bool) -> None:
    """Compte (re)connecté : actif, plus à reconnecter, publications à venir reprises s'il était déconnecté,
    rangé dans le groupe visé. Ne commite pas."""
    from src.cm.core import access as cm_access
    from src.cm.core import account_data as cm_account_data
    acc.revoked_at = None
    acc.needs_reconnect = False
    if restored:
        await cm_account_data.on_reconnect(db, adapter.name, acc)
    await cm_access.attach_to_group(db, grp, adapter.name, acc)


# --------------------------------------------------------------------------
# Déconnexion
# --------------------------------------------------------------------------

async def revoke_local(db, adapter, acc) -> Optional[str]:
    from src.cm.core import account_data as cm_account_data
    from src.cm.apps.espace.assistant import service as cm_assistant
    warning = await adapter.before_disconnect(db, acc)
    adapter.clear_tokens(acc)
    acc.revoked_at = utcnow()
    acc.needs_reconnect = False
    await cm_account_data.on_disconnect(db, adapter.name, acc)
    await cm_assistant.erase_for_account(db, acc)
    await db.commit()
    return warning


async def disconnect(db, adapter, account_id: int, org_id: Optional[int], user, *, debug_username: bool = False):
    """Déconnexion demandée depuis cm (propriétaire du compte seulement) ; rend le compte. L'avertissement
    éventuel (`adapter.disconnect_warning`) est ajouté par le routeur."""
    from src.cm.core import access as cm_access
    from src.services import cm_debug
    from src.services import cm_service as cm
    tenant = await cm_tenant.tenant(db, user, org_id)
    acc = await cm.get_account(db, tenant, adapter.name, account_id)
    cm_access.require_owner(tenant, adapter.name, acc, user)
    extra = {"username": acc.username} if debug_username else {}
    await cm_debug.record(f"{adapter.name}.disconnect", user_id=user.id, account_id=acc.id, **extra,
                          org=acc.organization_id, owner=acc.owner_user_id)
    await revoke_local(db, adapter, acc)
    return acc


# --------------------------------------------------------------------------
# Rappels Meta
# --------------------------------------------------------------------------

def signed_user(adapter, signed_request: str, kind: str, *, log: logging.Logger = logger) -> str:
    """user_id d'un signed_request valable (signature avec la clé de l'app de `adapter`, algorithme, expiration),
    sinon `adapter.signed_request_bad_status` (403 pour les 3 plateformes Meta) ; sans user_id : 400. Seul l'identifiant est loggé (jamais le
    signed_request)."""
    data = adapter.parse_signed_request(signed_request)
    if data is None:
        log.warning("%s : rappel Meta %s refusé (signature invalide ou expirée)", adapter.label, kind)
        raise HTTPException(adapter.signed_request_bad_status, "signed_request invalide")
    if not data.get("user_id"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "signed_request sans user_id")
    log.info("%s : rappel Meta %s reçu pour l'utilisateur %s", adapter.label, kind, data["user_id"])
    return str(data["user_id"])
