"""Instagram dans cm : connexion officielle, comptes gérés par la routine, webhook, désautorisation, suppression
des données."""
import hmac
import json
import logging
import re
import secrets
from typing import Optional

from fastapi import BackgroundTasks, Depends, Form, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import get_current_user
from src.core.time import utcnow
from src.models.cm import (
    IG_MODE_API,
    IG_MODE_ROUTINE,
    IgDeletionRequest,
    InstagramAccount,
)
from src.models.user import User
from src.services import cm_debug, cm_journeys, cm_meta_testers, ig_live
from src.cm import platforms
from src.cm.core import access as cm_access
from src.cm.core import account_data as cm_account_data
from src.cm.core import oauth as cm_oauth
from src.cm.core import push as cm_push
from src.services import cm_service as cm
from src.services import instagram_service as ig
from src.cm.core.deps import cm_router, get_cm_user
from src.cm.core.tenant import tenant as _tenant
from src.services.instagram_service import _clean_username
from src.services.rate_limit import RateLimiter, SingleUseTokens

logger = logging.getLogger(__name__)
_IG = platforms.get("instagram")
router = cm_router()


STATE_TTL_SECONDS = 600

state_store = SingleUseTokens("rl:igstate:", STATE_TTL_SECONDS)
oauth_limiter = RateLimiter("rl:igoauth:", 20, 3600)


def _require_ig() -> None:
    cm_oauth.require_enabled(_IG)     # 503 « La connexion Instagram n'est pas encore disponible (validation Meta en cours). »


class StartIn(BaseModel):
    org_id: Optional[int] = None
    # Groupe partagé où ranger le compte : permet à l'admin du groupe d'y connecter ses propres comptes.
    group_id: Optional[int] = None


@router.post("/instagram/oauth/start")
async def instagram_start(body: StartIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    _require_ig()
    state = await cm_oauth.start(_IG, db, user, body, limiter=oauth_limiter, limiter_key=f"{user.id}",
                                 ttl=STATE_TTL_SECONDS, debug=True)
    return {"authorize_url": ig.authorize_url(state)}


class ExchangeIn(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=2048)
_ig_http = cm_oauth.meta_http     # façade (même fonction que routers/cm_meta._meta_http)


def _ig_out(acc: InstagramAccount) -> dict:
    return cm.account_view("instagram", acc)


@router.post("/instagram/oauth/exchange")
async def instagram_exchange(body: ExchangeIn, db: AsyncSession = Depends(get_db),
                             user: User = Depends(get_current_user)):
    _require_ig()
    claims: dict = {}
    try:
        return await _instagram_exchange(body, db, user, claims)
    except HTTPException as e:
        await cm_debug.record("instagram.exchange.failed", user_id=user.id, http=e.status_code, detail=e.detail,
                              why=claims.get("_why"), state=cm_debug.state_info(claims))
        raise
    except Exception as e:  # noqa: BLE001
        await cm_debug.record("instagram.exchange.crash", user_id=user.id, error=f"{type(e).__name__}: {e}",
                              state=cm_debug.state_info(claims))
        raise


async def _instagram_exchange(body: ExchangeIn, db: AsyncSession, user: User, claims: dict):
    # Instagram ajoute « #_ » à la fin du lien de retour : l'app Android le gardait dans le dernier paramètre
    # (coupé par verify_state). Raison détaillée d'un state illisible pour le journal de diagnostic.
    tenant, grp = await cm_oauth.verify_state(_IG, body, db, user, claims, store=state_store, why_detail=True)
    try:
        short = await ig.exchange_code(body.code)
        if not short.get("access_token"):
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, _IG.oauth_incomplete_message)
        long = await ig.long_lived_token(short["access_token"])
        prof = await ig.profile(long["access_token"])
    except ig.InstagramError as e:
        logger.info("Instagram : connexion refusée (%s)", e.log_ref())
        claims["_why"] = f"Instagram a refusé : {e.log_ref()}"
        raise await cm_meta_testers.connect_refused(db, "instagram", user, e)
    claims["_why"] = f"profil @{prof.get('username')} ({prof.get('account_type')}, user_id {prof.get('user_id')}, id {prof.get('id')})"
    # Seuls les comptes professionnels publient : un type absent est refusé aussi (par prudence).
    if prof.get("account_type") not in ("BUSINESS", "MEDIA_CREATOR"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, ig.ERROR_MESSAGES["not_professional"])
    # Deux identifiants : user_id = compte professionnel (publication, statistiques) ; id / user_id du
    # jeton = ID « app-scoped », celui des rappels Meta (désautorisation, suppression des données).
    ig_id = str(prof.get("user_id") or short.get("user_id") or prof.get("id") or "")
    app_id = str(short.get("user_id") or prof.get("id") or "") or None
    if not ig_id:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, _IG.oauth_incomplete_message)
    username = prof.get("username") or ""
    model = InstagramAccount
    taken = (await cm_access.taken_elsewhere(db, "instagram", ig_id, tenant)
             or (await cm_access.taken_elsewhere(db, "instagram", None, tenant, username=username) if username else None))
    if taken is not None:
        claims["_why"] = (f"@{username} déjà connecté ailleurs : compte {taken.id}, org {taken.organization_id}, "
                          f"perso {taken.owner_user_id}")
        await cm_access.refuse_taken(db, "instagram", taken, user, claim_tokens={
            **long, "_profile": {k: prof.get(k) for k in ("user_id", "username", "name", "account_type", "profile_picture_url")},
            "_ig_id": ig_id, "_ig_app_id": app_id, "_scopes": short.get("permissions") or ig.SCOPES})
    acc = (await db.execute(select(model).where(
        tenant.where(model), model.revoked_at.is_(None),
        (model.ig_user_id == ig_id) | (func.lower(model.username) == username.lower()))
        .order_by(model.mode)    # « api » avant « routine »
    )).scalars().first()
    restored = False
    if acc is None:
        # Compte déconnecté de cet espace (par erreur, ou retiré depuis Instagram) : la même ligne est réactivée,
        # avec son historique et ses publications à venir annulées par la déconnexion.
        acc = (await db.execute(select(model).where(
            tenant.where(model), model.revoked_at.is_not(None),
            (model.ig_user_id == ig_id) | ((model.ig_app_user_id == app_id) if app_id else False)
            | (func.lower(model.username) == username.lower()))
            .order_by(model.revoked_at.desc()))).scalars().first()
        restored = acc is not None
    claims["_why"] = (f"@{username} : groupe {grp}, ligne existante {getattr(acc, 'id', None)} (restaurée : {restored}), "
                      f"espace org {tenant.org_id} / perso {tenant.owner_user_id}")
    if acc is None:
        # Gardé déconnecté chez son propriétaire (autre espace) : il y retourne, avec ses groupes et son planning.
        home = await cm_account_data.disconnected_elsewhere(db, "instagram", ig_id, tenant, user, app_id=app_id,
                                                            username=username)
        if home is not None:
            acc, tenant = home
            grp, restored = None, True
    cm_access.check_group_connect(tenant, grp, "instagram", acc)
    is_new = acc is None
    if acc is None:
        acc = InstagramAccount(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id)
        db.add(acc)
    cm_access.set_connector(tenant, "instagram", acc, user, is_new=is_new)
    # Un compte « géré par la routine » passe en connexion officielle (même ligne : historique gardé).
    acc.mode = IG_MODE_API
    acc.ig_user_id = ig_id
    acc.ig_app_user_id = app_id or acc.ig_app_user_id
    acc.username = username or acc.username or ig_id
    acc.name = prof.get("name") or acc.name
    acc.account_type = prof.get("account_type") or acc.account_type
    acc.profile_picture_url = prof.get("profile_picture_url") or acc.profile_picture_url
    acc.scopes = short.get("permissions") or ig.SCOPES
    acc.revoked_at = None
    ig.apply_long_token(acc, long)
    if restored:
        await cm_account_data.on_reconnect(db, "instagram", acc)
    await cm_access.attach_to_group(db, grp, "instagram", acc)
    await db.commit()
    await cm_debug.record("instagram.exchange.ok", user_id=user.id, account_id=acc.id, username=acc.username,
                          org=acc.organization_id, owner=acc.owner_user_id, restored=restored, new=is_new,
                          scopes=acc.scopes, state=cm_debug.state_info(claims))
    # Messages privés en direct : le compte est abonné tout de suite aux webhooks de l'app (s'il a donné la permission).
    if ig.SCOPE_MESSAGES in (acc.scopes or ""):
        try:
            await ig.subscribe_messages(long["access_token"])
        except Exception as e:  # noqa: BLE001 - réessayé à l'ouverture des messages
            logger.info("Instagram : abonnement webhook à la connexion impossible (%s)", getattr(e, "code", type(e).__name__))
    await cm_journeys.milestone(db, user, cm_journeys.ACCOUNT_CONNECTED)
    return {"account": _ig_out(acc), "org_id": tenant.space_id}


class RoutineAccountIn(BaseModel):
    org_id: Optional[int] = None
    username: str = Field(min_length=1, max_length=60)


@router.post("/instagram/routine-accounts")
async def add_routine_account(body: RoutineAccountIn, db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_cm_user)):
    """Compte Instagram géré par la routine Claude (sans connexion officielle)."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    username = _clean_username(body.username)
    acc = (await db.execute(select(InstagramAccount).where(
        tenant.where(InstagramAccount), InstagramAccount.revoked_at.is_(None),
        func.lower(InstagramAccount.username) == username.lower()))).scalars().first()
    if acc is None:
        taken = await cm_access.taken_elsewhere(db, "instagram", None, tenant, username=username)
        if taken is not None:
            await cm_access.refuse_taken(db, "instagram", taken, user)
        acc = InstagramAccount(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id,
                               mode=IG_MODE_ROUTINE, username=username, connected_by_user_id=user.id)
        db.add(acc)
        await db.commit()
    return _ig_out(acc)


@router.delete("/instagram/accounts/{account_id}")
async def remove_instagram(account_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_user)):
    # Jetons effacés ; publications à venir annulées (remises en programmation si le compte est reconnecté) ; le
    # compte reste dans la liste (« Déconnecté ») et dans ses groupes jusqu'à « Supprimer les données » ; assistant :
    # conversations « mes données » supprimées. Avertissement : connexion officielle (mode API) seulement.
    acc = await cm_oauth.disconnect(db, _IG, account_id, org_id, user, debug_username=True)
    return {"ok": True, "warning": _IG.disconnect_warning(acc)}


async def _revoke_ig_user(db: AsyncSession, ig_user_id: str, erase_profile: bool = False) -> int:
    """Comptes déconnectés pour un ID reçu de Meta : ID « app-scoped » (cas normal) ou, par sécurité,
    ID du compte professionnel."""
    accounts = (await db.execute(select(InstagramAccount).where(
        (InstagramAccount.ig_app_user_id == ig_user_id) | (InstagramAccount.ig_user_id == ig_user_id),
        InstagramAccount.revoked_at.is_(None)))).scalars().all()
    for acc in accounts:
        await cm_debug.record("instagram.meta_revoke", ig_id=ig_user_id, account_id=acc.id, username=acc.username,
                              org=acc.organization_id, erase=erase_profile)
        # Publications à venir annulées (reprises à la reconnexion), comme Threads / Facebook et la déconnexion.
        await cm_account_data.on_disconnect(db, _IG.name, acc)
        ig.clear_tokens(acc)
        acc.revoked_at = utcnow()
        acc.needs_reconnect = False
        if erase_profile:
            _IG.erase_profile(acc)
    await db.commit()
    return len(accounts)


def _meta_user_id(signed_request: str, kind: str) -> str:
    # Vérifié avec la clé de l'app Instagram ; chemin commun des rappels Meta (services/cm_oauth.signed_user) :
    # 403 sur signature invalide (avertissement journalisé), 400 sans user_id. Seul l'identifiant est loggé.
    return cm_oauth.signed_user(_IG, signed_request, kind, log=logger)


@router.get("/instagram/webhook")
async def instagram_webhook_verify(request: Request):
    """Vérification de l'URL de rappel par Meta (hub.challenge renvoyé si le jeton correspond)."""
    q = request.query_params
    token = _IG.webhook_verify_token()
    if (q.get("hub.mode") == "subscribe" and token and q.get("hub.verify_token")
            and hmac.compare_digest(q["hub.verify_token"].encode(), token.encode())):
        return Response(q.get("hub.challenge") or "", media_type="text/plain")
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Jeton de vérification invalide")


@router.post("/instagram/webhook")
async def instagram_webhook(request: Request, background: BackgroundTasks):
    """Webhook Meta : signature vérifiée, signal « du nouveau » par compte ; en tâches de fond :
    `community.dm.received`, relecture des commentaires, notification des messages."""
    raw = await request.body()
    if not ig_live.signature_ok(raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Signature invalide")
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        return {"ok": True}
    background.add_task(ig_live.record_dm_received, ig_live.dm_events(payload))
    background.add_task(ig_live.sync_comments, ig_live.comment_ids(payload))
    background.add_task(cm_push.direct_messages, ig_live.dm_events(payload))
    await ig_live.mark_seen(ig_live.seen_events(payload))
    await ig_live.mark(ig_live.touched_ids(payload))
    return {"ok": True}


@router.post("/instagram/deauthorize")
async def instagram_deauthorize(signed_request: str = Form(...), db: AsyncSession = Depends(get_db)):
    """Rappel Meta : l'utilisateur a retiré l'accès de l'app."""
    n = await _revoke_ig_user(db, _meta_user_id(signed_request, "désautorisation"))
    logger.info("Instagram : désautorisation, %s compte(s) déconnecté(s)", n)
    return {"ok": True}


@router.post("/instagram/data-deletion")
async def instagram_data_deletion(signed_request: str = Form(...), db: AsyncSession = Depends(get_db)):
    """Rappel Meta : demande de suppression des données. Jetons, nom, photo, vidéos, commentaires et chiffres
    effacés tout de suite, y compris pour un compte déjà déconnecté ; le ménage horaire passe la demande à
    « terminée ». Meta affiche à l'utilisateur l'URL de suivi renvoyée."""
    meta_id = _meta_user_id(signed_request, "suppression des données")
    n = await _revoke_ig_user(db, meta_id, erase_profile=True)
    rows = (await db.execute(select(InstagramAccount).where(
        (InstagramAccount.ig_app_user_id == meta_id) | (InstagramAccount.ig_user_id == meta_id)))).scalars().all()
    for acc in rows:
        _IG.erase_profile(acc)
    await cm_account_data.erase_collected(db, _IG.name, [acc.id for acc in rows])
    code = secrets.token_hex(8)
    db.add(IgDeletionRequest(code=code, accounts=n))
    await db.commit()
    return {"url": f"{settings.CM_URL.rstrip('/')}/api/cm/instagram/data-deletion/{code}",
            "confirmation_code": code}


_DELETION_PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Suppression des données Instagram – Chapote</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:40rem;margin:3rem auto;padding:0 1rem;color:#1c1c1c;background:#fff}}
code{{background:#f1f1f1;padding:.1rem .3rem;border-radius:4px}}</style></head><body>
<h1>Suppression des données Instagram</h1>
<p>Code de confirmation : <code>{code}</code></p>
<p><strong>Statut : {status}</strong></p>
<p>{detail}</p>
<p>Demande reçue le {created} (UTC).</p>
<p>Questions : <a href="{privacy}">politique de confidentialité</a>.</p>
</body></html>"""


@router.get("/instagram/data-deletion/{code}", response_class=HTMLResponse)
async def instagram_data_deletion_status(code: str, db: AsyncSession = Depends(get_db)):
    """Page publique de suivi d'une demande de suppression (URL renvoyée à Meta)."""
    if not re.fullmatch(r"[0-9a-f]{16}", code):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande introuvable")
    req = (await db.execute(select(IgDeletionRequest).where(IgDeletionRequest.code == code))).scalar_one_or_none()
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande introuvable")
    if req.status == "done":
        status_txt = "terminée"
        detail = ("Les jetons d'accès, le profil, les vidéos, les commentaires et les statistiques liés à ce "
                  f"compte Instagram ont été supprimés le {req.completed_at:%d/%m/%Y à %H:%M} (UTC).")
    else:
        status_txt = "en cours"
        detail = ("Les jetons d'accès, le profil, les vidéos, les commentaires et les statistiques ont été supprimés "
                  "et le compte a été déconnecté. La demande est close automatiquement dans l'heure.")
    page = _DELETION_PAGE.format(code=code, status=status_txt, detail=detail, created=f"{req.created_at:%d/%m/%Y à %H:%M}",
                                 privacy=f"{settings.CM_URL.rstrip('/')}/privacy")
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})
