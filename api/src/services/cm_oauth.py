"""Connexion des comptes de Chapote CM : ce que les flux OAuth des plateformes ont en commun.

Utilisé par les routeurs (routes inchangées, mêmes chemins et réponses) : routers/tiktok.py, routers/youtube.py,
routers/cm.py (Instagram) et routers/cm_meta.py (Threads, Pages Facebook). Chaque routeur garde le corps propre à
sa plateforme (échange du code, profil, choix des Pages…) et ses objets : `state_store` (jetons à usage unique),
`oauth_limiter` et leurs préfixes Redis, passés en paramètre.

- `start` : state signé (JWT, 10 min, scope = `adapter.oauth_state_scope`, jti) après les contrôles d'accès
  (réseau ouvert pour la personne, espace, groupe visé) et la limite de tentatives.
- `verify_state` : state signé, bon usage, même personne, jti consommé une seule fois (`SingleUseTokens.claim`) ;
  sinon 400 `adapter.oauth_bad_state_message`. Les variantes des flux d'origine sont gardées par paramètres
  (coupe au « # », raison détaillée pour le journal de diagnostic, contrôle groupé de TikTok / YouTube).
- `attach_account` / `finish_connect` : choix de la ligne du compte (active, déconnectée dans l'espace, gardée
  chez son propriétaire, nouvelle) et reconnexion (Threads, Facebook).
- `disconnect` / `revoke_local` : déconnexion (ce que la plateforme doit faire avant, jetons effacés, compte gardé
  « déconnecté », publications à venir annulées, conversations de l'assistant effacées).
- `meta_http`, `signed_user` : erreurs Meta et signed_request des rappels Meta (vérifié avec la clé de l'app
  concernée, via l'adaptateur).

Aucun jeton, code ni state complet n'est loggé ni renvoyé (journal de diagnostic : `cm_debug.state_info`).
Imports des services cm et des routeurs dans les fonctions (cycles d'import : les routeurs importent ce module).
"""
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
    """State signé d'un départ de connexion (`body` : org_id, group_id). Ordre des contrôles : réseau ouvert pour la
    personne (403 `platform_off`, sauf Espace client chapote.fr), tiroir d'accueil
    (`home_org` : le mien, ou celui du propriétaire du groupe visé), tiroir, groupe visé, limite de tentatives (429),
    `check` (contrôle propre à la plateforme), puis state. `teams` : Espace client chapote.fr (TikTok / YouTube hors
    cm), qui garde ses équipes (services/cm_tenant.tenant). Le state porte le tiroir tel que l'API l'émet pour la
    personne (`space_id` : null, -N ou une équipe). `extra_claims` (ex. « app » de TikTok / YouTube) se placent entre
    jti et grp, comme avant."""
    from src.routers import tiktok as tenants
    from src.services import cm_access, cm_platform_access
    if not teams:
        await cm_platform_access.require(db, user, adapter.name)
    if home_org:                       # dans mon tiroir, ou dans celui du propriétaire du groupe visé
        body.org_id = await cm_access.home_org(db, user, body.group_id)
    tenant = await tenants._tenant(db, user, body.org_id, teams=teams)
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
    """State vérifié (signé, bon usage, même personne, usage unique) : (tenant, groupe visé).

    `claims` reçoit le contenu du state et, en cas de refus, `claims["_why"]` (journal de diagnostic). Variantes :
    `split_hash` (fragment « #_ » collé au code et au state par certaines apps), `why_detail` (Instagram : texte de
    l'erreur JWT et champs non vérifiés du state), `grouped_check` (TikTok / YouTube : usage, personne et jti en un
    seul contrôle), `teams(claims)` (TikTok / YouTube : vrai pour une connexion lancée depuis l'Espace client
    chapote.fr, qui garde ses équipes), `on_fail(claims, decoded)` appelé avant chaque refus (TikTok : journal
    immédiat)."""
    from src.routers import tiktok as tenants
    from src.services import cm_access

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
    tenant = await tenants._tenant(db, user, claims.get("org"), teams=bool(teams and teams(claims)))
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
    from src.services import cm_access
    from src.services import cm_account_data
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
    from src.services import cm_access
    from src.services import cm_account_data
    acc.revoked_at = None
    acc.needs_reconnect = False
    if restored:
        await cm_account_data.on_reconnect(db, adapter.name, acc)
    await cm_access.attach_to_group(db, grp, adapter.name, acc)


# --------------------------------------------------------------------------
# Déconnexion
# --------------------------------------------------------------------------

async def revoke_local(db, adapter, acc) -> Optional[str]:
    """Jetons effacés de Chapote, compte gardé « déconnecté » (dans sa liste et ses groupes jusqu'à « Supprimer les
    données ») ; publications à venir annulées (reprises s'il est reconnecté) ; conversations « mes données » de
    l'assistant supprimées tout de suite. Avant d'effacer les jetons, la plateforme fait ce qu'elle doit encore
    faire avec eux (`adapter.before_disconnect` : YouTube supprime les vidéos envoyées à l'avance). Commite ; rend
    l'avertissement de la plateforme, sinon None."""
    from src.services import cm_account_data
    from src.services import cm_assistant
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
    from src.routers import tiktok as tenants
    from src.services import cm_access
    from src.services import cm_debug
    from src.services import cm_service as cm
    tenant = await tenants._tenant(db, user, org_id)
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
