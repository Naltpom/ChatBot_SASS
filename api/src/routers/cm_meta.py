"""cm.chapote.fr — Threads et Pages Facebook (app Meta « Chapote Publisher ») : connexion, déconnexion, rappels Meta.

Mêmes règles que la connexion Instagram (routers/cm.py) : state signé à usage unique, un compte n'est connecté que
dans UN espace (cm_access.taken_elsewhere), ligne déconnectée réactivée à la reconnexion (historique, groupes et
publications à venir repris), propriétaire = la personne qui a connecté (cm_access.set_connector).

Threads :
  POST /threads/oauth/start -> threads.com/oauth/authorize -> https://cm.chapote.fr/threads/callback
  -> POST /threads/oauth/exchange (code -> jeton court -> jeton long de 60 jours, chiffré, rafraîchi par cm_jobs).
Pages Facebook (Facebook Login for Business, config_id) :
  POST /facebook/oauth/start -> www.facebook.com/v27.0/dialog/oauth -> https://cm.chapote.fr/facebook/callback
  -> POST /facebook/oauth/exchange (code -> jeton utilisateur -> jeton long -> GET /me/accounts) : liste des Pages
  et jeton de sélection (15 min, usage unique) -> POST /facebook/pages/connect {selection, page_ids} : la personne
  choisit ses Pages ; chaque Page est stockée avec son jeton de Page (chiffré).
Conformité Meta (signed_request vérifié : HMAC-SHA256, clé de l'app concernée, non expiré ; sinon 403) :
  POST /threads/deauthorize, POST /threads/data-deletion   (clé : THREADS_APP_SECRET)
  POST /facebook/deauthorize, POST /facebook/data-deletion (clé : META_APP_SECRET)
  Suppression : {"url": page de suivi publique, "confirmation_code": code} ; GET /{plateforme}/data-deletion/{code}.
Webhook Messenger : GET/POST /facebook/webhook (X-Hub-Signature-256 avec META_APP_SECRET).

Aucun jeton n'est jamais loggé ni renvoyé au navigateur.
"""
import hmac
import json
import logging
import re
import secrets
import uuid
from datetime import timedelta
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import _encode, get_current_user
from src.core.time import utcnow
from src.models.cm import FacebookPage, IgDeletionRequest, ThreadsAccount
from src.models.user import User
from src.routers.cm import _capture_account_scope
from src.routers.tiktok import Tenant, _tenant
from src.services import cm_access
from src.services import cm_account_data
from src.services import cm_debug
from src.services import cm_journeys
from src.services import cm_service as cm
from src.services import facebook_service as fb
from src.services import meta_graph
from src.services import threads_service as th
from src.services.cm_launch import gate as cm_launch_gate
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.rate_limit import RateLimiter, SingleUseTokens

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/cm", tags=["cm-meta"], dependencies=[Depends(cm_launch_gate), Depends(_capture_account_scope)])
# Rappels Meta (désautorisation, suppression des données, webhook) : appelés par Meta, sans session ni porte de lancement.
public_router = APIRouter(prefix="/api/cm", tags=["cm-meta-callbacks"])

STATE_TTL_SECONDS = 600
SELECTION_TTL = timedelta(minutes=15)
STATE_SCOPE = {"threads": "threads_oauth", "facebook": "facebook_oauth"}
SELECTION_SCOPE = "facebook_pages_selection"
state_store = SingleUseTokens("rl:metastate:", STATE_TTL_SECONDS)
selection_store = SingleUseTokens("rl:fbselect:", int(SELECTION_TTL.total_seconds()))
oauth_limiter = RateLimiter("rl:metaoauth:", 20, 3600)
NAME = {"threads": "Threads", "facebook": "Facebook"}


def _require(platform: str) -> None:
    if not cm.service(platform).is_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"La connexion {NAME[platform]} n'est pas encore disponible (configuration Meta en cours).")


def _meta_http(e: meta_graph.MetaError) -> HTTPException:
    code = 429 if e.code == "rate_limited" else 502 if e.code == "network" else (
        400 if 400 <= e.http_status < 500 or e.http_status == 0 else 502)
    return HTTPException(code, e.describe())


class StartIn(BaseModel):
    org_id: Optional[int] = None
    group_id: Optional[int] = None


class ExchangeIn(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=2048)


async def _start(platform: str, body: StartIn, db: AsyncSession, user: User) -> dict:
    _require(platform)
    body.org_id = await cm_access.home_org(db, user, body.org_id, body.group_id)   # avec les autres comptes
    tenant = await _tenant(db, user, body.org_id)
    grp = await cm_access.connect_group(db, tenant, body.group_id)
    if not await oauth_limiter.check(f"{platform}:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Trop de tentatives de connexion {NAME[platform]}. Réessayez dans une heure.")
    jti = uuid.uuid4().hex
    state = _encode({"sub": str(user.id), "scope": STATE_SCOPE[platform], "org": tenant.space_id, "jti": jti, "grp": grp},
                    timedelta(seconds=STATE_TTL_SECONDS))
    await cm_debug.record(f"{platform}.start", user_id=user.id, org=tenant.org_id, grp=grp, jti=jti[:8])
    return {"authorize_url": cm.service(platform).authorize_url(state)}


def _bad_state(platform: str) -> HTTPException:
    label = "Connecter Threads" if platform == "threads" else "Connecter une Page Facebook"
    return HTTPException(status.HTTP_400_BAD_REQUEST,
                         f"Lien de connexion {NAME[platform]} invalide ou expiré : relancez « {label} ».")


async def _claims(platform: str, body: ExchangeIn, db: AsyncSession, user: User, claims: dict) -> tuple[Tenant, Optional[int]]:
    """State vérifié (signé, bon usage, même personne, usage unique) : (tenant, groupe visé)."""
    body.code, body.state = body.code.split("#")[0], body.state.split("#")[0]
    try:
        claims.update(jwt.decode(body.state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]))
    except JWTError as e:
        claims["_why"] = f"state illisible ou expiré ({type(e).__name__})"
        raise _bad_state(platform)
    if claims.get("scope") != STATE_SCOPE[platform] or not claims.get("jti"):
        claims["_why"] = "state d'un autre usage"
        raise _bad_state(platform)
    if claims.get("sub") != str(user.id):
        claims["_why"] = f"connexion lancée par l'utilisateur {claims.get('sub')}, terminée par {user.id}"
        raise _bad_state(platform)
    tenant = await _tenant(db, user, claims.get("org"))
    grp = await cm_access.connect_group(db, tenant, claims.get("grp"))
    if not await state_store.claim(claims["jti"]):
        claims["_why"] = "lien déjà utilisé"
        raise _bad_state(platform)
    return tenant, grp


async def _attach(db: AsyncSession, platform: str, tenant: Tenant, user: User, grp: Optional[int], ext_id: str,
                  name_for_log: str, *, app_id: Optional[str] = None) -> tuple:
    """Ligne du compte pour cette connexion, comme Instagram : active dans l'espace, sinon déconnectée dans l'espace
    (réactivée), sinon gardée déconnectée chez son propriétaire (il y retourne), sinon nouvelle.
    Rend (compte, tenant, groupe, nouveau, restauré). Lève 409 si le compte est connecté dans un autre espace."""
    model = cm.MODELS[platform]
    key = getattr(model, cm_access.EXT_KEY[platform])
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


async def _finish(db: AsyncSession, platform: str, acc, user: User, grp: Optional[int], restored: bool) -> None:
    acc.revoked_at = None
    acc.needs_reconnect = False
    if restored:
        await cm_account_data.on_reconnect(db, platform, acc)
    await cm_access.attach_to_group(db, grp, platform, acc)


# --------------------------------------------------------------------------
# Threads
# --------------------------------------------------------------------------

@router.post("/threads/oauth/start")
async def threads_start(body: StartIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await _start("threads", body, db, user)


@router.post("/threads/oauth/exchange")
async def threads_exchange(body: ExchangeIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    _require("threads")
    claims: dict = {}
    try:
        return await _threads_exchange(body, db, user, claims)
    except HTTPException as e:
        await cm_debug.record("threads.exchange.failed", user_id=user.id, http=e.status_code, why=claims.get("_why"),
                              state=cm_debug.state_info(claims))
        raise


async def _threads_exchange(body: ExchangeIn, db: AsyncSession, user: User, claims: dict) -> dict:
    tenant, grp = await _claims("threads", body, db, user, claims)
    try:
        short = await th.exchange_code(body.code)
        if not short.get("access_token"):
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Réponse Threads incomplète : réessayez.")
        long = await th.long_lived_token(short["access_token"])
        prof = await th.profile(long["access_token"])
    except th.ThreadsError as e:
        logger.info("Threads : connexion refusée (%s)", e.log_ref())
        claims["_why"] = f"Threads a refusé : {e.log_ref()}"
        raise _meta_http(e)
    ext_id = str(prof.get("id") or short.get("user_id") or "")
    if not ext_id or not long.get("access_token"):
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Réponse Threads incomplète : réessayez.")
    username = prof.get("username") or ""
    acc, tenant, grp, is_new, restored = await _attach(db, "threads", tenant, user, grp, ext_id, username)
    acc.threads_user_id = ext_id
    acc.username = username or acc.username or ext_id
    acc.name = prof.get("name") or acc.name
    acc.profile_picture_url = prof.get("threads_profile_picture_url") or acc.profile_picture_url
    # L'échange du code ne renvoie pas la liste des permissions : ce sont celles demandées (tout ou rien chez Threads).
    acc.scopes = th.scopes()
    th.apply_long_token(acc, long)
    await _finish(db, "threads", acc, user, grp, restored)
    await db.commit()
    await cm_debug.record("threads.exchange.ok", user_id=user.id, account_id=acc.id, username=acc.username,
                          org=acc.organization_id, owner=acc.owner_user_id, restored=restored, new=is_new)
    await cm_journeys.milestone(db, user, cm_journeys.ACCOUNT_CONNECTED)
    return {"account": cm.account_view("threads", acc), "org_id": tenant.space_id}


async def _disconnect(db: AsyncSession, platform: str, account_id: int, org_id: Optional[int], user: User) -> None:
    tenant = await _tenant(db, user, org_id)
    acc = await cm.get_account(db, tenant, platform, account_id)
    cm_access.require_owner(tenant, platform, acc, user)
    await cm_debug.record(f"{platform}.disconnect", user_id=user.id, account_id=acc.id, org=acc.organization_id,
                          owner=acc.owner_user_id)
    cm.service(platform).clear_tokens(acc)
    acc.revoked_at = utcnow()
    acc.needs_reconnect = False
    await cm_account_data.on_disconnect(db, platform, acc)
    from src.services import cm_assistant
    await cm_assistant.erase_for_account(db, acc)
    await db.commit()


@router.delete("/threads/accounts/{account_id}")
async def remove_threads(account_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    await _disconnect(db, "threads", account_id, org_id, user)
    return {"ok": True, "warning": ("Jetons supprimés de Chapote. Pour retirer aussi l'accès côté Threads : Paramètres "
                                    "> Compte > Autorisations de sites web, dans l'app Threads.")}


# --------------------------------------------------------------------------
# Pages Facebook
# --------------------------------------------------------------------------

@router.post("/facebook/oauth/start")
async def facebook_start(body: StartIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await _start("facebook", body, db, user)


def _page_out(p: dict, existing: dict) -> dict:
    tasks = fb.page_tasks(p)
    row = existing.get(str(p.get("id")))
    return {"id": str(p.get("id")), "name": p.get("name"), "username": p.get("username"), "category": p.get("category"),
            "picture_url": fb.page_picture(p), "tasks": tasks, "can_publish": fb.can_create(tasks),
            "connected": row is not None, "account_id": row.id if row is not None else None}


@router.post("/facebook/oauth/exchange")
async def facebook_exchange(body: ExchangeIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Code -> jeton utilisateur -> jeton long -> Pages partagées avec l'app. Rien n'est encore connecté : la personne
    choisit ses Pages (POST /facebook/pages/connect avec `selection`)."""
    _require("facebook")
    claims: dict = {}
    try:
        tenant, grp = await _claims("facebook", body, db, user, claims)
        try:
            short = await fb.exchange_code(body.code)
            if not short.get("access_token"):
                raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Réponse Facebook incomplète : réessayez.")
            long = await fb.long_lived_token(short["access_token"])
            token = long.get("access_token") or short["access_token"]
            me = await fb.me(token)
            granted = await fb.granted_scopes(token)
            pages = await fb.pages(token)
        except fb.FacebookError as e:
            logger.info("Facebook : connexion refusée (%s)", e.log_ref())
            claims["_why"] = f"Facebook a refusé : {e.log_ref()}"
            raise _meta_http(e)
    except HTTPException as e:
        await cm_debug.record("facebook.exchange.failed", user_id=user.id, http=e.status_code, why=claims.get("_why"),
                              state=cm_debug.state_info(claims))
        raise
    if not pages:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, fb.ERROR_MESSAGES["no_pages"])
    existing = {r.page_id: r for r in (await db.execute(select(FacebookPage).where(
        tenant.where(FacebookPage), FacebookPage.revoked_at.is_(None),
        FacebookPage.page_id.in_([str(p["id"]) for p in pages])))).scalars().all()}
    jti = uuid.uuid4().hex
    selection = _encode({"sub": str(user.id), "scope": SELECTION_SCOPE, "org": tenant.space_id, "grp": grp, "jti": jti,
                         "fb": str(me.get("id") or ""), "perm": ",".join(granted),
                         "t": encrypt_secret(token)}, SELECTION_TTL)
    await cm_debug.record("facebook.exchange.ok", user_id=user.id, pages=len(pages), org=tenant.org_id)
    return {"selection": selection, "pages": [_page_out(p, existing) for p in pages],
            "missing_scopes": [s for s in fb.SCOPES.split(",") if s not in granted]}


class PagesConnectIn(BaseModel):
    selection: str = Field(min_length=1, max_length=8192)
    page_ids: list[str] = Field(min_length=1, max_length=100)


@router.post("/facebook/pages/connect")
async def facebook_connect_pages(body: PagesConnectIn, db: AsyncSession = Depends(get_db),
                                 user: User = Depends(get_current_user)):
    """Connecte les Pages choisies (jeton de Page chiffré). Une Page connectée dans un autre espace est refusée (409),
    les autres sont connectées quand même et listées dans `refused`."""
    _require("facebook")
    try:
        c = jwt.decode(body.selection, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        c = {}
    if c.get("scope") != SELECTION_SCOPE or c.get("sub") != str(user.id) or not c.get("jti"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choix des Pages expiré : relancez « Connecter une Page Facebook ».")
    if not await selection_store.claim(c["jti"]):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ces Pages ont déjà été connectées : relancez la connexion pour en ajouter.")
    tenant = await _tenant(db, user, c.get("org"))
    grp = await cm_access.connect_group(db, tenant, c.get("grp"))
    token = decrypt_secret(c.get("t") or "")
    if not token:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choix des Pages expiré : relancez la connexion.")
    try:
        pages = {str(p["id"]): p for p in await fb.pages(token)}
    except fb.FacebookError as e:
        raise _meta_http(e)
    wanted = [pid for pid in dict.fromkeys(str(x) for x in body.page_ids) if pid in pages]
    if not wanted:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez au moins une Page parmi celles partagées avec Chapote.")
    connected, refused = [], []
    org_id = tenant.space_id
    for pid in wanted:
        p = pages[pid]
        if not p.get("access_token"):
            refused.append({"id": pid, "name": p.get("name"), "message": fb.ERROR_MESSAGES["no_role"]})
            continue
        try:
            acc, home, g, is_new, restored = await _attach(db, "facebook", tenant, user, grp, pid, p.get("name") or pid,
                                                           app_id=None)
        except HTTPException as e:
            await db.rollback()
            detail = e.detail if isinstance(e.detail, dict) else {"message": e.detail}
            refused.append({"id": pid, "name": p.get("name"), "message": detail.get("message"), "code": detail.get("code")})
            continue
        acc.page_id = pid
        acc.fb_user_id = c.get("fb") or acc.fb_user_id
        acc.name = p.get("name") or acc.name or pid
        acc.username = p.get("username") or acc.username
        acc.category = p.get("category") or acc.category
        acc.picture_url = fb.page_picture(p) or acc.picture_url
        acc.tasks = ",".join(fb.page_tasks(p)) or None
        acc.scopes = c.get("perm") or acc.scopes
        fb.apply_page_token(acc, p["access_token"])
        await _finish(db, "facebook", acc, user, g, restored)
        await db.commit()
        org_id = home.space_id
        connected.append(cm.account_view("facebook", acc))
        await cm_debug.record("facebook.page.connected", user_id=user.id, account_id=acc.id, org=acc.organization_id,
                              restored=restored, new=is_new)
        # Messenger et commentaires en direct : l'app s'abonne aux webhooks de la Page (si la permission est là).
        if fb.has_scope(acc, fb.SCOPE_MESSAGING):
            try:
                await fb.subscribe_page(p["access_token"], pid)
            except fb.FacebookError as e:
                logger.info("Facebook : abonnement webhook de la Page %s impossible (%s)", acc.id, e.code)
    if connected:
        await cm_journeys.milestone(db, user, cm_journeys.ACCOUNT_CONNECTED)
    if not connected and refused:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "pages_refused", "message": refused[0]["message"],
                                                       "refused": refused})
    return {"accounts": connected, "refused": refused, "org_id": org_id}


@router.delete("/facebook/pages/{account_id}")
async def remove_facebook(account_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_current_user)):
    await _disconnect(db, "facebook", account_id, org_id, user)
    return {"ok": True, "warning": ("Jeton supprimé de Chapote. Pour retirer aussi l'accès côté Facebook : Paramètres et "
                                    "confidentialité > Paramètres > Intégrations professionnelles.")}


# --------------------------------------------------------------------------
# Rappels Meta : désautorisation, suppression des données
# --------------------------------------------------------------------------

def _signed_user(platform: str, signed_request: str, kind: str) -> str:
    """user_id d'un signed_request valable (signature, algorithme, expiration), sinon 403 ; sans user_id : 400.
    Seul l'identifiant est loggé (jamais le signed_request)."""
    data = cm.service(platform).parse_signed_request(signed_request)
    if data is None:
        logger.warning("%s : rappel Meta %s refusé (signature invalide ou expirée)", NAME[platform], kind)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "signed_request invalide")
    if not data.get("user_id"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "signed_request sans user_id")
    logger.info("%s : rappel Meta %s reçu pour l'utilisateur %s", NAME[platform], kind, data["user_id"])
    return str(data["user_id"])


async def _revoke_meta_user(db: AsyncSession, platform: str, meta_user_id: str, erase: bool) -> int:
    """Comptes de cette personne Meta : jetons supprimés, comptes déconnectés (et profil effacé pour une suppression).
    Vidéos, commentaires et chiffres : supprimés par le nettoyage planifié des comptes déconnectés (cm_jobs.cleanup)."""
    if platform == "threads":
        rows = (await db.execute(select(ThreadsAccount).where(ThreadsAccount.threads_user_id == meta_user_id))).scalars().all()
    else:
        rows = (await db.execute(select(FacebookPage).where(FacebookPage.fb_user_id == meta_user_id))).scalars().all()
    n = 0
    for acc in rows:
        if acc.revoked_at is None:
            await cm_account_data.on_disconnect(db, platform, acc)
            n += 1
        await cm_debug.record(f"{platform}.meta_revoke", account_id=acc.id, org=acc.organization_id, erase=erase)
        cm.service(platform).clear_tokens(acc)
        acc.revoked_at = acc.revoked_at or utcnow()
        acc.needs_reconnect = False
        if erase:
            if platform == "threads":
                acc.name = None
                acc.profile_picture_url = None
            else:
                acc.picture_url = None
                acc.fb_user_id = None
                acc.tasks = None
    await db.commit()
    return n if not erase else len(rows)


async def _deauthorize(platform: str, signed_request: str, db: AsyncSession) -> dict:
    n = await _revoke_meta_user(db, platform, _signed_user(platform, signed_request, "désautorisation"), erase=False)
    logger.info("%s : désautorisation, %s compte(s) déconnecté(s)", NAME[platform], n)
    return {"ok": True}


async def _data_deletion(platform: str, signed_request: str, db: AsyncSession) -> dict:
    n = await _revoke_meta_user(db, platform, _signed_user(platform, signed_request, "suppression des données"), erase=True)
    code = secrets.token_hex(8)
    db.add(IgDeletionRequest(code=code, accounts=n, platform=platform))
    await db.commit()
    return {"url": f"{settings.CM_URL.rstrip('/')}/api/cm/{platform}/data-deletion/{code}", "confirmation_code": code}


@public_router.post("/threads/deauthorize")
async def threads_deauthorize(signed_request: str = Form(...), db: AsyncSession = Depends(get_db)):
    """Rappel Meta : la personne a retiré l'accès de Chapote Publisher à son profil Threads."""
    return await _deauthorize("threads", signed_request, db)


@public_router.post("/threads/data-deletion")
async def threads_data_deletion(signed_request: str = Form(...), db: AsyncSession = Depends(get_db)):
    """Rappel Meta : demande de suppression des données d'un profil Threads."""
    return await _data_deletion("threads", signed_request, db)


@public_router.post("/facebook/deauthorize")
async def facebook_deauthorize(signed_request: str = Form(...), db: AsyncSession = Depends(get_db)):
    """Rappel Meta : la personne a retiré l'accès de Chapote Publisher (ses Pages sont déconnectées)."""
    return await _deauthorize("facebook", signed_request, db)


@public_router.post("/facebook/data-deletion")
async def facebook_data_deletion(signed_request: str = Form(...), db: AsyncSession = Depends(get_db)):
    """Rappel Meta : demande de suppression des données (Pages connectées par cette personne)."""
    return await _data_deletion("facebook", signed_request, db)


_DELETION_PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Suppression des données {name} – Chapote</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:40rem;margin:3rem auto;padding:0 1rem;color:#1c1c1c;background:#fff}}
code{{background:#f1f1f1;padding:.1rem .3rem;border-radius:4px}}</style></head><body>
<h1>Suppression des données {name}</h1>
<p>Code de confirmation : <code>{code}</code></p>
<p><strong>Statut : {status}</strong></p>
<p>{detail}</p>
<p>Demande reçue le {created} (UTC).</p>
<p>Questions : <a href="{privacy}">politique de confidentialité</a> · <a href="{legal}">mentions légales</a>.</p>
</body></html>"""


@public_router.get("/{platform}/data-deletion/{code}", response_class=HTMLResponse)
async def data_deletion_status(platform: Literal["threads", "facebook"], code: str, db: AsyncSession = Depends(get_db)):
    """Page publique de suivi d'une demande de suppression (URL renvoyée à Meta)."""
    if not re.fullmatch(r"[0-9a-f]{16}", code):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande introuvable")
    req = (await db.execute(select(IgDeletionRequest).where(IgDeletionRequest.code == code,
                                                            IgDeletionRequest.platform == platform))).scalar_one_or_none()
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande introuvable")
    what = "profil Threads" if platform == "threads" else "vos Pages Facebook"
    if req.status == "done":
        status_txt = "terminée"
        detail = (f"Les jetons d'accès, le profil, les publications relevées, les commentaires et les statistiques liés à "
                  f"{what} ont été supprimés le {req.completed_at:%d/%m/%Y à %H:%M} (UTC).")
    else:
        status_txt = "en cours"
        detail = ("Les jetons d'accès ont été supprimés et les comptes déconnectés. Les publications relevées, "
                  "commentaires et statistiques sont supprimés automatiquement dans les minutes qui suivent.")
    base = settings.CM_URL.rstrip("/")
    page = _DELETION_PAGE.format(name=NAME[platform], code=code, status=status_txt, detail=detail,
                                 created=f"{req.created_at:%d/%m/%Y à %H:%M}", privacy=f"{base}/privacy",
                                 legal=f"{base}/mentions-legales")
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------------------
# Webhook Messenger / commentaires des Pages
# --------------------------------------------------------------------------

@public_router.get("/facebook/webhook")
async def facebook_webhook_verify(request: Request):
    q = request.query_params
    token = settings.FACEBOOK_WEBHOOK_VERIFY_TOKEN
    if (q.get("hub.mode") == "subscribe" and token and q.get("hub.verify_token")
            and hmac.compare_digest(q["hub.verify_token"].encode(), token.encode())):
        return Response(q.get("hub.challenge") or "", media_type="text/plain")
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Jeton de vérification invalide")


def page_ids(payload: dict) -> set[str]:
    """Pages concernées par un envoi de Meta (objet « page » : messages Messenger, commentaires du fil)."""
    if not isinstance(payload, dict) or payload.get("object") != "page":
        return set()
    return {str(e["id"]) for e in payload.get("entry") or [] if isinstance(e, dict) and e.get("id")}


def comment_pages(payload: dict) -> set[str]:
    out = set()
    if not isinstance(payload, dict) or payload.get("object") != "page":
        return out
    for e in payload.get("entry") or []:
        for ch in (e or {}).get("changes") or []:
            v = (ch or {}).get("value") or {}
            if (ch or {}).get("field") == "feed" and v.get("item") == "comment" and e.get("id"):
                out.add(str(e["id"]))
    return out


async def _sync_page_comments(ids: set[str]) -> None:
    from src.core.database import AsyncSessionLocal
    from src.services import cm_inbox
    async with AsyncSessionLocal() as db:
        for acc in (await db.execute(select(FacebookPage).where(FacebookPage.page_id.in_(list(ids)),
                                                                FacebookPage.revoked_at.is_(None)))).scalars().all():
            try:
                await cm_inbox.sync_account(db, "facebook", acc)
            except Exception as e:  # noqa: BLE001 - relu au prochain passage
                logger.info("Facebook : commentaires de la Page %s non relus (%s)", acc.id, type(e).__name__)
                await db.rollback()


@public_router.post("/facebook/webhook")
async def facebook_webhook(request: Request, background: BackgroundTasks):
    """Webhook Meta (Pages) : signature vérifiée ; messages -> signal « du nouveau » (pages ouvertes), commentaires ->
    relecture des commentaires de la Page."""
    from src.services import ig_live
    raw = await request.body()
    if not fb.signature_ok(raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Signature invalide")
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        return {"ok": True}
    ids = page_ids(payload)
    await ig_live.mark(ids)
    comments = comment_pages(payload)
    if comments:
        background.add_task(_sync_page_comments, comments)
    return {"ok": True}
