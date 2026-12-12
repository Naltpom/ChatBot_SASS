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
Instagram et Threads en phase de test : POST /{instagram|threads}/oauth/failure {error?, username?} (écran d'erreur
de la connexion) prévient les admins de cm (services/cm_meta_testers.py).
Webhook Messenger : GET/POST /facebook/webhook (X-Hub-Signature-256 avec META_APP_SECRET).

Aucun jeton n'est jamais loggé ni renvoyé au navigateur.
"""
import contextlib
import hmac
import json
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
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
from src.models.cm import FacebookPage, IgDeletionRequest
from src.models.user import User
from src.routers.cm import _capture_account_scope
from src.routers.tiktok import Tenant, _tenant
from src.services import cm_access
from src.services import cm_account_data
from src.services import cm_debug
from src.services import cm_journeys
from src.services import cm_meta_testers
from src.services import cm_oauth
from src.services import cm_service as cm
from src.services import facebook_service as fb
from src.services import platforms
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
# Plateformes de l'app Meta « Chapote Publisher » servies ici (rappels Meta par personne Meta : `meta_user_attr`) :
# Threads puis Facebook. Instagram (autre app Meta) est servi par routers/cm.py.
_META = tuple(a for a in platforms.ALL if a.meta_user_attr)
# Façades (anciens dictionnaires) : {"threads": "threads_oauth", …} et {"threads": "Threads", …}.
STATE_SCOPE = {a.name: a.oauth_state_scope for a in _META}
SELECTION_SCOPE = "facebook_pages_selection"
state_store = SingleUseTokens("rl:metastate:", STATE_TTL_SECONDS)
selection_store = SingleUseTokens("rl:fbselect:", int(SELECTION_TTL.total_seconds()))
oauth_limiter = RateLimiter("rl:metaoauth:", 20, 3600)
NAME = {a.name: a.label for a in _META}
# Paramètre de la page publique de suivi : Literal["threads", "facebook"] (mêmes valeurs, même schéma OpenAPI).
MetaPlatform = Literal[tuple(a.name for a in _META)]  # type: ignore[valid-type]


def _require(platform: str) -> None:
    cm_oauth.require_enabled(platforms.get(platform))


_meta_http = cm_oauth.meta_http     # façade (même fonction que routers/cm._ig_http)


class StartIn(BaseModel):
    org_id: Optional[int] = None
    group_id: Optional[int] = None


class ExchangeIn(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=2048)


async def _start(platform: str, body: StartIn, db: AsyncSession, user: User) -> dict:
    adapter = platforms.get(platform)
    cm_oauth.require_enabled(adapter)
    state = await cm_oauth.start(adapter, db, user, body, limiter=oauth_limiter, limiter_key=f"{platform}:{user.id}",
                                 ttl=STATE_TTL_SECONDS, debug=True)
    return {"authorize_url": adapter.service.authorize_url(state)}


def _bad_state(platform: str) -> HTTPException:
    return cm_oauth.bad_state(platforms.get(platform))


async def _claims(platform: str, body: ExchangeIn, db: AsyncSession, user: User, claims: dict) -> tuple[Tenant, Optional[int]]:
    """State vérifié (signé, bon usage, même personne, usage unique) : (tenant, groupe visé)."""
    return await cm_oauth.verify_state(platforms.get(platform), body, db, user, claims, store=state_store,
                                       used_why="lien déjà utilisé")


async def _attach(db: AsyncSession, platform: str, tenant: Tenant, user: User, grp: Optional[int], ext_id: str,
                  name_for_log: str, *, app_id: Optional[str] = None) -> tuple:
    """Ligne du compte pour cette connexion (services/cm_oauth.attach_account) : (compte, tenant, groupe, nouveau,
    restauré). Lève 409 si le compte est connecté dans un autre espace."""
    return await cm_oauth.attach_account(db, platforms.get(platform), tenant, user, grp, ext_id, app_id=app_id)


async def _finish(db: AsyncSession, platform: str, acc, user: User, grp: Optional[int], restored: bool) -> None:
    await cm_oauth.finish_connect(db, platforms.get(platform), acc, grp, restored)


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
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, platforms.get("threads").oauth_incomplete_message)
        long = await th.long_lived_token(short["access_token"])
        prof = await th.profile(long["access_token"])
    except th.ThreadsError as e:
        logger.info("Threads : connexion refusée (%s)", e.log_ref())
        claims["_why"] = f"Threads a refusé : {e.log_ref()}"
        raise await cm_meta_testers.connect_refused(db, "threads", user, e)
    ext_id = str(prof.get("id") or short.get("user_id") or "")
    if not ext_id or not long.get("access_token"):
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, platforms.get("threads").oauth_incomplete_message)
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


async def _disconnect(db: AsyncSession, platform: str, account_id: int, org_id: Optional[int], user: User):
    return await cm_oauth.disconnect(db, platforms.get(platform), account_id, org_id, user)


@router.delete("/threads/accounts/{account_id}")
async def remove_threads(account_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    acc = await _disconnect(db, "threads", account_id, org_id, user)
    return {"ok": True, "warning": platforms.get("threads").disconnect_warning(acc)}


class FailureIn(BaseModel):
    error: Optional[str] = Field(None, max_length=cm_meta_testers.ERROR_MAX)
    username: Optional[str] = Field(None, max_length=60)


@router.post("/{platform}/oauth/failure")
async def oauth_failure(platform: Literal[cm_meta_testers.PLATFORMS], body: FailureIn,  # type: ignore[valid-type]
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Échec d'une connexion Instagram ou Threads signalé par l'écran d'erreur (erreur rendue par Meta au retour de
    l'autorisation, pseudo donné par la personne) : avis aux admins de cm (services/cm_meta_testers.py)."""
    sent = await cm_meta_testers.report(db, platform, user, error=body.error, username=body.username)
    return {"ok": True, "sent": sent}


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
                raise HTTPException(status.HTTP_502_BAD_GATEWAY, platforms.get("facebook").oauth_incomplete_message)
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
    acc = await _disconnect(db, "facebook", account_id, org_id, user)
    return {"ok": True, "warning": platforms.get("facebook").disconnect_warning(acc)}


# --------------------------------------------------------------------------
# Rappels Meta : désautorisation, suppression des données
# --------------------------------------------------------------------------

def _signed_user(platform: str, signed_request: str, kind: str) -> str:
    """user_id d'un signed_request valable (signature avec la clé de l'app de cette plateforme, algorithme,
    expiration), sinon 403 ; sans user_id : 400. Seul l'identifiant est loggé (jamais le signed_request)."""
    return cm_oauth.signed_user(platforms.get(platform), signed_request, kind, log=logger)


async def _revoke_meta_user(db: AsyncSession, platform: str, meta_user_id: str, erase: bool) -> int:
    """Comptes de cette personne Meta : jetons supprimés, comptes déconnectés. Suppression des données : profil,
    vidéos, commentaires et chiffres effacés tout de suite ; simple désautorisation : chiffres gardés, masqués."""
    adapter = platforms.get(platform)
    model = adapter.model
    rows = (await db.execute(select(model).where(getattr(model, adapter.meta_user_attr) == meta_user_id))).scalars().all()
    n = 0
    for acc in rows:
        if acc.revoked_at is None:
            await cm_account_data.on_disconnect(db, platform, acc)
            n += 1
        await cm_debug.record(f"{platform}.meta_revoke", account_id=acc.id, org=acc.organization_id, erase=erase)
        adapter.clear_tokens(acc)
        acc.revoked_at = acc.revoked_at or utcnow()
        acc.needs_reconnect = False
        if erase:
            adapter.erase_profile(acc)
    if erase:
        await cm_account_data.erase_collected(db, platform, [acc.id for acc in rows])
    await db.commit()
    return n if not erase else len(rows)


async def _deauthorize(platform: str, signed_request: str, db: AsyncSession) -> dict:
    n = await _revoke_meta_user(db, platform, _signed_user(platform, signed_request, "désautorisation"), erase=False)
    logger.info("%s : désautorisation, %s compte(s) déconnecté(s)", platforms.get(platform).label, n)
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
async def data_deletion_status(platform: MetaPlatform, code: str, db: AsyncSession = Depends(get_db)):
    """Page publique de suivi d'une demande de suppression (URL renvoyée à Meta)."""
    if not re.fullmatch(r"[0-9a-f]{16}", code):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande introuvable")
    req = (await db.execute(select(IgDeletionRequest).where(IgDeletionRequest.code == code,
                                                            IgDeletionRequest.platform == platform))).scalar_one_or_none()
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande introuvable")
    adapter = platforms.get(platform)
    what = adapter.deletion_subject
    if req.status == "done":
        status_txt = "terminée"
        detail = (f"Les jetons d'accès, le profil, les publications relevées, les commentaires et les statistiques liés à "
                  f"{what} ont été supprimés le {req.completed_at:%d/%m/%Y à %H:%M} (UTC).")
    else:
        status_txt = "en cours"
        detail = ("Les jetons d'accès, le profil, les publications relevées, les commentaires et les statistiques ont "
                  "été supprimés et les comptes déconnectés. La demande est close automatiquement dans l'heure.")
    base = settings.CM_URL.rstrip("/")
    page = _DELETION_PAGE.format(name=adapter.label, code=code, status=status_txt, detail=detail,
                                 created=f"{req.created_at:%d/%m/%Y à %H:%M}", privacy=f"{base}/privacy",
                                 legal=f"{base}/mentions-legales")
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------------------
# Webhook Messenger / commentaires des Pages
# --------------------------------------------------------------------------

@public_router.get("/facebook/webhook")
async def facebook_webhook_verify(request: Request):
    q = request.query_params
    token = platforms.get("facebook").webhook_verify_token()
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


def page_messages(payload: dict) -> list[dict]:
    """Messages Messenger reçus par une Page (pas ses échos), avec texte : {page_id, sender_id, mid, text, at}, `at`
    en UTC naïf ou None."""
    out: list[dict] = []
    if not isinstance(payload, dict) or payload.get("object") != "page":
        return out
    for e in payload.get("entry") or []:
        if not isinstance(e, dict):
            continue
        for ev in e.get("messaging") or []:
            msg = ev.get("message") if isinstance(ev, dict) else None
            if not isinstance(msg, dict) or msg.get("is_echo") or not msg.get("mid") or not msg.get("text"):
                continue
            page = str((ev.get("recipient") or {}).get("id") or e.get("id") or "")
            sender = str((ev.get("sender") or {}).get("id") or "")
            if not page or not sender or sender == page:
                continue
            ts = ev.get("timestamp")
            at = None
            if isinstance(ts, (int, float)) and not isinstance(ts, bool) and ts > 0:
                with contextlib.suppress(OverflowError, OSError, ValueError):
                    at = datetime.fromtimestamp(ts / 1000, timezone.utc).replace(tzinfo=None)
            out.append({"page_id": page, "sender_id": sender, "mid": str(msg["mid"]), "text": msg["text"], "at": at})
    return out


async def _page_dm_keywords(events: list[dict]) -> None:
    from src.core.database import AsyncSessionLocal
    from src.services import cm_keywords
    received = utcnow()
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(FacebookPage.id, FacebookPage.page_id).where(
            FacebookPage.page_id.in_({ev["page_id"] for ev in events}), FacebookPage.revoked_at.is_(None))
            .order_by(FacebookPage.id))).all()
        for ev in events:
            for acc_id, page_id in rows:
                if page_id != ev["page_id"]:
                    continue
                try:
                    acc = await db.get(FacebookPage, acc_id)
                    await cm_keywords.on_dm(db, "facebook", acc, ev["sender_id"], ev["text"], ev["mid"],
                                            ev["at"] or received)
                except Exception as e:  # noqa: BLE001
                    with contextlib.suppress(Exception):
                        await db.rollback()
                    logger.info("Facebook : réponse par mot-clé à un message de la Page %s impossible (%s)", acc_id,
                                type(e).__name__)


@public_router.post("/facebook/webhook")
async def facebook_webhook(request: Request, background: BackgroundTasks):
    """Webhook Meta (Pages) : signature vérifiée ; messages -> signal « du nouveau » (pages ouvertes) et réponses par
    mot-clé, commentaires -> relecture des commentaires de la Page."""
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
    messages = page_messages(payload)
    if messages:
        background.add_task(_page_dm_keywords, messages)
    return {"ok": True}
