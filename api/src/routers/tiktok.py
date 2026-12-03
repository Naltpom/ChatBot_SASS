"""Module TikTok « Chapote Publisher » de l'Espace client (/app/tiktok).

Chaque tenant (organisation, ou espace perso) connecte SES comptes TikTok
(Login Kit) et y publie SES vidéos (Content Posting API). Tous les appels
TikTok sont faits côté serveur (services/tiktok_service.py) : le navigateur n'a
ni client_secret ni jeton.

Scoping tenant : `org_id` absent = espace perso de l'utilisateur ; sinon il
faut être MEMBRE de l'organisation (pas de passe-droit superadmin : le staff
n'utilise pas les comptes TikTok des clients). Un compte / une publication d'un
autre tenant répond 404 (anti-énumération). Ce chemin par équipe est celui de
l'Espace client chapote.fr (`teams=True`) ; cm.chapote.fr range tout dans le
tiroir d'une personne (voir `_tenant`).

Jeton de service : les routes de publication (config, comptes, creator-info,
posts) acceptent aussi `Authorization: Bearer <TIKTOK_SERVICE_TOKEN>`, qui agit
au nom de TIKTOK_SERVICE_USER_EMAIL (chaîne de production claude-cloud). La
connexion et la déconnexion d'un compte restent réservées à la session.

Flux OAuth : POST /oauth/start (state JWT signé, 10 min, usage unique) ->
TikTok -> https://chapote.fr/tiktok/callback (page SPA) -> POST /oauth/exchange.

Flux de publication (rien n'est envoyé à TikTok avant le clic « Publier ») :
  1. GET  /accounts/{id}/creator-info  -> options du créateur (à chaque ouverture)
  2. POST /posts                       -> clic « Publier » : métadonnées validées
  3. PUT  /posts/{id}/parts/{n}        -> vidéo envoyée à Chapote (parts de 8 Mio)
  4. POST /posts/{id}/submit           -> validation serveur, envoi TikTok en tâche de fond
  5. GET  /posts/{id}                  -> statut (suivi par la tâche de fond)
"""
import hmac
import logging
import os
import shutil
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate_cm_app as cm_launch_gate
from src.core.config import settings
from src.core.database import get_db
from src.core.security import get_current_user, get_membership
from src.models.tiktok import (
    POST_ACTIVE,
    POST_QUEUED,
    POST_RECEIVING,
    TikTokAccount,
    TikTokPost,
)
from src.models.user import User
from src.services import tiktok_jobs
from src.services import tiktok_service as tt
from src.services import cm_access
from src.services import cm_oauth
from src.services import platforms
from src.services.rate_limit import RateLimiter, SingleUseTokens
from src.services.video_probe import ProbeError, probe

logger = logging.getLogger(__name__)

_TT = platforms.get("tiktok")   # adaptateur de la plateforme de ce routeur (textes OAuth, révocation)

router = APIRouter(prefix="/api/tiktok", tags=["tiktok"], dependencies=[Depends(cm_launch_gate)])

STATE_SCOPE = _TT.oauth_state_scope      # "tiktok_oauth"
STATE_TTL_SECONDS = 600
# Morceaux de la vidéo envoyés à Chapote : sous la limite de corps du reverse
# proxy (50 Mo) et indépendants du découpage TikTok (fait côté serveur).
PART_SIZE = 8 * 1024 * 1024
# Publications en cours simultanément par tenant (borne aussi le disque).
MAX_ACTIVE_POSTS = 3
# Marge d'espace disque laissée libre après réception d'une vidéo.
DISK_MARGIN = 2 * 1024 * 1024 * 1024

state_store = SingleUseTokens("rl:tiktokstate:", STATE_TTL_SECONDS)
oauth_limiter = RateLimiter("rl:tiktokoauth:", 20, 3600)
post_limiter = RateLimiter("rl:tiktokpost:", 30, 86400)


# --------------------------------------------------------------------------
# Authentification : session dashboard, ou jeton de service
# --------------------------------------------------------------------------

async def _service_user(db: AsyncSession, given: str) -> User:
    token, email = settings.TIKTOK_SERVICE_TOKEN, settings.TIKTOK_SERVICE_USER_EMAIL
    if not token or not email:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Jeton de service TikTok non configuré")
    if not given or not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton invalide")
    user = (await db.execute(
        select(User).where(func.lower(User.email) == email.strip().lower())
    )).scalar_one_or_none()
    if user is None or not user.is_active:
        logger.error("TikTok : utilisateur du jeton de service introuvable ou inactif")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Jeton de service TikTok mal configuré")
    return user


async def get_tiktok_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Bearer présent = jeton de service (jamais de repli sur le cookie) ; sinon
    cookie de session dashboard."""
    auth = request.headers.get("authorization") or ""
    if auth[:7].lower() == "bearer ":
        return await _service_user(db, auth[7:].strip())
    return await get_current_user(request, db)


# --------------------------------------------------------------------------
# Tenant & accès
# --------------------------------------------------------------------------

class Tenant:
    def __init__(self, org_id: Optional[int], owner_user_id: Optional[int], role: Optional[str]):
        self.org_id = org_id
        self.owner_user_id = owner_user_id
        self.role = role   # rôle dans l'org (None = tiroir d'une personne)
        # Droits cm (services/cm_access.enrich) : admin | editor | viewer, périmètre de comptes.
        self.user_id: Optional[int] = owner_user_id
        self.cm_role = "admin"
        self.group_ids: Optional[list[int]] = None
        self.allowed: Optional[set] = None

    @property
    def key(self) -> str:
        return f"org:{self.org_id}" if self.org_id else f"user:{self.owner_user_id}"

    @property
    def space_id(self) -> Optional[int]:
        """Identifiant de tiroir tel que l'API l'émet pour la personne qui lit (`org_id` des réponses) : null pour
        son propre tiroir, -N pour le tiroir de la personne N (partagé avec elle). Une équipe de l'Espace client
        chapote.fr (`teams=True`) garde son identifiant."""
        if self.org_id:
            return self.org_id
        if self.owner_user_id is None or self.owner_user_id == self.user_id:
            return None
        return -self.owner_user_id

    def where(self, model):
        if self.org_id:
            return model.organization_id == self.org_id
        return model.owner_user_id == self.owner_user_id


NOT_FOUND_SPACE = "Comptes introuvables"


async def _drawer(db: AsyncSession, user: User, owner_id: int) -> Tenant:
    """Tiroir de la personne `owner_id` vu par `user` : le sien (administrateur de tout), ou celui d'une autre
    personne, restreint aux groupes qu'elle lui a partagés (services/cm_access.enrich). Aucun partage : 404."""
    from src.services import cm_access
    if owner_id == user.id:
        return await cm_access.enrich(db, Tenant(None, user.id, None), user, None)
    t = await cm_access.enrich(db, Tenant(None, owner_id, None), user, None)
    if getattr(t, "no_access", False):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND_SPACE)
    return t


async def _team_drawer(db: AsyncSession, user: User, org_id: int, owner_id: int) -> Tenant:
    """Espace client chapote.fr (`teams=True`), équipe migrée : le tiroir de son propriétaire. Un membre de l'équipe
    y voit les comptes des groupes qu'on lui a partagés ; sans aucun groupe, une liste vide (il reste membre de
    l'équipe pour ses chatbots), sans droit d'y connecter ni d'y publier. Qui n'est pas membre : 404."""
    from src.services import cm_access
    if owner_id == user.id:
        return await cm_access.enrich(db, Tenant(None, user.id, None), user, None)
    t = await cm_access.enrich(db, Tenant(None, owner_id, None), user, None)
    if getattr(t, "no_access", False) and await get_membership(org_id, user, db) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation introuvable")
    return t


async def _team_tenant(db: AsyncSession, user: User, org_id: int) -> Tenant:
    """Équipe de l'Espace client chapote.fr (`teams=True`) : il faut en être membre (Membership), sinon 404."""
    from src.services import cm_access
    membership = await get_membership(org_id, user, db)
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation introuvable")
    return await cm_access.enrich(db, Tenant(org_id, None, membership.role), user, membership.role)


async def _tenant(db: AsyncSession, user: User, org_id: Optional[int], *, teams: bool = False) -> Tenant:
    """Tiroir demandé par `org_id` (null = le mien ; -N = celui de la personne N, partagé avec moi).

    Un `org_id` > 0 (anciens clients, cm.json des routines) désigne une équipe : il est toujours traduit en le tiroir
    de son propriétaire (cm_access.org_drawer_owner : pour une équipe migrée, la personne qui a reçu ses données) ;
    moi : mon tiroir ; une autre personne : son tiroir, si elle m'a partagé des groupes ; sinon 404. `teams=True` :
    modules TikTok et YouTube de l'Espace client chapote.fr, qui gardent leurs équipes (Membership), sauf une équipe
    migrée : ses comptes sont dans le tiroir de son propriétaire, lu à sa place (_team_drawer)."""
    from src.services import cm_access
    if org_id is None:
        scope = cm_access.SCOPE.get()
        if scope is not None:                 # lecture sur un périmètre combiné (?scope=, routes cm)
            cm_access.SCOPE.set(None)         # résolu une fois ; les appels internes gardent leur espace
            try:
                return await cm_access.resolve_scope(db, user, scope)
            finally:
                cm_access.SCOPE.set(scope)
        return await cm_access.enrich(db, Tenant(None, user.id, None), user, None)
    if org_id < 0:                            # jamais envoyé par chapote.fr : même sens partout
        return await _drawer(db, user, -org_id)
    if teams:
        migrated = await cm_access.migrated_owner(db, org_id)
        if migrated is not None:
            return await _team_drawer(db, user, org_id, migrated)
        return await _team_tenant(db, user, org_id)
    owner_id = await cm_access.org_drawer_owner(db, org_id)
    if owner_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation introuvable")
    return await _drawer(db, user, owner_id)


async def _tenant_of(db: AsyncSession, user: User, row) -> Optional[Tenant]:
    """Tenant d'une ligne (compte, publication, groupe…) si l'utilisateur y a accès, sinon None : mon tiroir pour mes
    lignes ; le tiroir d'une autre personne (restreint aux groupes qu'elle m'a partagés) pour les siennes ; l'équipe
    (Membership) pour une ligne d'une équipe de l'Espace client chapote.fr (comptes et publications TikTok / YouTube :
    aucune donnée cm n'est plus rangée dans une équipe)."""
    from src.services import cm_access
    if row.owner_user_id is not None:
        if row.owner_user_id == user.id:
            return await cm_access.enrich(db, Tenant(None, user.id, None), user, None)
        t = await cm_access.enrich(db, Tenant(None, row.owner_user_id, None), user, None)
        return None if getattr(t, "no_access", False) else t
    membership = await get_membership(row.organization_id, user, db)
    if not membership:
        return None
    return await cm_access.enrich(db, Tenant(row.organization_id, None, membership.role), user, membership.role)


async def _get_account(db: AsyncSession, user: User, account_id: int) -> tuple[TikTokAccount, Tenant]:
    acc = await db.get(TikTokAccount, account_id)
    tenant = await _tenant_of(db, user, acc) if acc is not None and acc.revoked_at is None else None
    if tenant is None or not cm_access.account_allowed(tenant, "tiktok", acc.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte TikTok introuvable")
    return acc, tenant


async def _get_post(db: AsyncSession, user: User, post_id: int, *, lock: bool = False, edit: bool = False) -> TikTokPost:
    """Publication visible : celle d'un compte que l'utilisateur voit (dans un tiroir partagé, seulement les comptes
    des groupes partagés avec lui ; sinon 404). `edit` : envoi, morceaux, annulation, il faut pouvoir publier sur ce
    compte (cm_access.require_publish)."""
    stmt = select(TikTokPost).where(TikTokPost.id == post_id)
    if lock:
        stmt = stmt.with_for_update()
    post = (await db.execute(stmt)).scalar_one_or_none()
    tenant = await _tenant_of(db, user, post) if post is not None else None
    if tenant is None or not cm_access.account_allowed(tenant, "tiktok", post.tiktok_account_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    if edit:
        cm_access.require_publish(tenant, "tiktok", post.tiktok_account_id)
    return post


def _require_enabled() -> None:
    cm_oauth.require_enabled(_TT)      # 503 « Le module TikTok n'est pas disponible pour le moment. »


def _http_error(e: tt.TikTokError) -> HTTPException:
    """Erreur TikTok -> HTTPException lisible. Jamais de 401 (le front
    l'interpréterait comme une session Chapote expirée)."""
    code = 429 if e.http_status == 429 else (400 if 400 <= e.http_status < 500 else 502)
    return HTTPException(code, e.describe())


async def _token(db: AsyncSession, acc: TikTokAccount) -> str:
    try:
        return await tt.valid_access_token(db, acc)
    except tt.ReconnectRequired:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "L'autorisation TikTok de ce compte a expiré ou a été révoquée : reconnectez-le.")
    except tt.TikTokError as e:
        raise _http_error(e)


def _scopes(acc: TikTokAccount) -> set[str]:
    return set((acc.scopes or "").split(","))


def _can_disconnect(acc: TikTokAccount, tenant: Tenant, user: User) -> bool:
    return cm_access.owns_account(tenant, "tiktok", acc, user)


def _account_out(acc: TikTokAccount, tenant: Tenant, user: User) -> dict:
    scopes = _scopes(acc)
    return {
        "id": acc.id,
        "display_name": acc.display_name,
        "avatar_url": acc.avatar_url,
        "username": acc.username,
        "can_publish": "video.publish" in scopes,
        "can_upload": "video.upload" in scopes,
        "sandbox": bool(acc.sandbox),
        # Autorisations Display API (profil, statistiques, liste des vidéos) accordées par ce compte.
        "insights": sorted(scopes & {tt.SCOPE_PROFILE, tt.SCOPE_STATS, tt.SCOPE_VIDEO_LIST}),
        "needs_reconnect": bool(acc.needs_reconnect),
        "connected_at": acc.created_at.isoformat() if acc.created_at else None,
        "can_disconnect": _can_disconnect(acc, tenant, user),
    }


def _post_out(post: TikTokPost, acc: Optional[TikTokAccount]) -> dict:
    return {
        "id": post.id,
        "account_id": post.tiktok_account_id,
        "account_name": acc.display_name if acc else None,
        "account_username": acc.username if acc else None,
        "mode": post.mode,
        "title": post.title,
        "privacy_level": post.privacy_level,
        "brand_organic": post.brand_organic,
        "brand_content": post.brand_content,
        "file_name": post.file_name,
        "video_size": post.video_size,
        "status": post.status,
        "fail_reason": post.fail_reason,
        "error_message": post.error_message,
        "post_ids": post.post_ids or [],
        "created_at": post.created_at.isoformat() if post.created_at else None,
        "updated_at": post.updated_at.isoformat() if post.updated_at else None,
    }


# --------------------------------------------------------------------------
# OAuth
# --------------------------------------------------------------------------

@router.get("/config")
async def tiktok_config(user: User = Depends(get_tiktok_user)):
    return {
        "enabled": tt.is_enabled(),
        "max_upload_bytes": tt.max_upload_bytes(),
        "max_duration_sec": tt.MAX_DURATION_SEC,
        "part_size": PART_SIZE,
        "title_max": tt.TITLE_MAX,
        "formats": sorted(tt.ALLOWED_MIME),
        # Bouton « Connecter un compte Sandbox » : app Sandbox configurée, administrateurs Chapote seulement.
        "sandbox": tt.sandbox_enabled() and bool(getattr(user, "is_superadmin", False)),
    }


class StartIn(BaseModel):
    org_id: Optional[int] = None
    # Site d'où part la connexion (retour sur chapote.fr ou cm.chapote.fr).
    app: Literal["chapote", "cm"] = "chapote"
    # Groupe partagé où ranger le compte : permet à l'admin du groupe d'y connecter ses propres comptes.
    group_id: Optional[int] = None
    # Connexion par l'app Sandbox TikTok (démonstration des autorisations pas encore validées).
    sandbox: bool = False


@router.post("/oauth/start")
async def oauth_start(body: StartIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """URL d'autorisation TikTok. Le state est un JWT signé (tenant + utilisateur
    + jti), valable 10 min et consommé une seule fois au retour."""
    _require_enabled()
    cm_app = getattr(body, "app", "cm") == "cm"
    sandbox = bool(getattr(body, "sandbox", False))
    if sandbox and not (tt.sandbox_enabled() and getattr(user, "is_superadmin", False)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Connexion Sandbox TikTok indisponible.")
    claims = {"app": body.app, **({"sandbox": True} if sandbox else {})}
    state = await cm_oauth.start(
        _TT, db, user, body, limiter=oauth_limiter, limiter_key=f"{user.id}", ttl=STATE_TTL_SECONDS,
        home_org=cm_app,       # cm.chapote.fr : dans mon tiroir, ou dans celui du propriétaire du groupe visé
        teams=not cm_app, explicit_only=True, extra_claims=claims)
    return {"authorize_url": tt.authorize_url(state, body.app, sandbox) if sandbox else tt.authorize_url(state, body.app)}


class ExchangeIn(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=2048)


_BAD_STATE = _TT.oauth_bad_state_message


@router.post("/oauth/exchange")
async def oauth_exchange(body: ExchangeIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """Vérifie le state, échange le code contre les jetons, enregistre le compte
    dans le tenant d'origine (upsert tenant + open_id)."""
    _require_enabled()
    from src.services import cm_debug

    async def failed(c: dict, decoded: bool) -> None:     # journal de diagnostic, à chaque refus du state
        if decoded:
            await cm_debug.record("tiktok.exchange.failed", user_id=user.id, state=cm_debug.state_info(c), why=c["_why"])
        else:
            await cm_debug.record("tiktok.exchange.failed", user_id=user.id, why=c["_why"])

    claims: dict = {}
    # Fragment « # » collé par l'app coupé ; usage, personne et jti vérifiés ensemble.
    tenant, grp = await cm_oauth.verify_state(_TT, body, db, user, claims, store=state_store, explicit_only=True,
                                              grouped_check=True, teams=lambda c: c.get("app") != "cm",
                                              on_fail=failed)

    sandbox = bool(claims.get("sandbox"))
    if sandbox and not tt.sandbox_enabled():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Connexion Sandbox TikTok indisponible.")
    try:
        app_name = "cm" if claims.get("app") == "cm" else "chapote"
        tok = await (tt.exchange_code(body.code, app_name, True) if sandbox else tt.exchange_code(body.code, app_name))
    except tt.TikTokError as e:
        logger.info("TikTok : échange du code refusé (%s, log_id %s)", e.code, e.log_id)
        await cm_debug.record("tiktok.exchange.failed", user_id=user.id, state=cm_debug.state_info(claims),
                              why=f"TikTok a refusé : {e.code} (log_id {e.log_id})")
        raise _http_error(e)
    open_id = tok.get("open_id")
    if not open_id or not tok.get("access_token") or not tok.get("refresh_token"):
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, _TT.oauth_incomplete_message)

    taken = await cm_access.taken_elsewhere(db, "tiktok", open_id, tenant)
    if taken is not None:
        await cm_access.refuse_taken(db, "tiktok", taken, user, claim_tokens=tok)
    acc = (await db.execute(
        select(TikTokAccount).where(tenant.where(TikTokAccount), TikTokAccount.open_id == open_id)
    )).scalar_one_or_none()
    if acc is None:
        # Gardé déconnecté chez son propriétaire (autre espace) : il y retourne, avec ses groupes et son planning.
        from src.services import cm_account_data
        home = await cm_account_data.disconnected_elsewhere(db, "tiktok", open_id, tenant, user)
        if home is not None:
            acc, tenant = home
            grp = None
    restored = acc is not None and acc.revoked_at is not None
    cm_access.check_group_connect(tenant, grp, "tiktok", acc)
    is_new = acc is None
    if acc is None:
        acc = TikTokAccount(open_id=open_id, organization_id=tenant.org_id,
                            owner_user_id=tenant.owner_user_id)
        db.add(acc)
    cm_access.set_connector(tenant, "tiktok", acc, user, is_new=is_new)
    acc.revoked_at = None
    acc.sandbox = sandbox
    tt.apply_tokens(acc, tok)
    try:
        info = await tt.user_info(tok["access_token"])
        acc.display_name = info.get("display_name") or acc.display_name
        acc.avatar_url = info.get("avatar_url") or acc.avatar_url
    except tt.TikTokError as e:
        logger.warning("TikTok : user/info en échec après connexion (%s)", e.code)
    if restored:     # déconnecté puis reconnecté ici : ses publications à venir reprennent
        from src.services import cm_account_data
        await cm_account_data.on_reconnect(db, "tiktok", acc)
    await cm_access.attach_to_group(db, grp, "tiktok", acc)
    await db.commit()
    from src.services import cm_journeys
    await cm_journeys.milestone(db, user, cm_journeys.ACCOUNT_CONNECTED)
    return {"account": _account_out(acc, tenant, user), "org_id": tenant.space_id}


# --------------------------------------------------------------------------
# Comptes
# --------------------------------------------------------------------------

@router.get("/accounts")
async def list_accounts(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_tiktok_user)):
    tenant = await _tenant(db, user, org_id, teams=True)
    accounts = (await db.execute(
        select(TikTokAccount).where(tenant.where(TikTokAccount), TikTokAccount.revoked_at.is_(None))
        .order_by(TikTokAccount.created_at)
    )).scalars().all()
    return [_account_out(a, tenant, user) for a in accounts if cm_access.account_allowed(tenant, "tiktok", a.id)]


@router.delete("/accounts/{account_id}")
async def disconnect_account(account_id: int, db: AsyncSession = Depends(get_db),
                             user: User = Depends(get_current_user)):
    """Révoque l'autorisation chez TikTok puis efface les jetons stockés."""
    acc, tenant = await _get_account(db, user, account_id)
    if not _can_disconnect(acc, tenant, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Seul le membre qui a connecté ce compte ou un administrateur de l'équipe peut le déconnecter.")
    warning = None
    try:
        if acc.sandbox:      # compte connecté par l'app Sandbox (chapote.fr) : révoqué avec les clés du Sandbox
            if tt.sandbox_enabled() and acc.refresh_token_enc:
                await tt.revoke(await tt.valid_access_token(db, acc), True)
        else:
            await _TT.revoke_remote(db, acc)     # module actif et jeton de rafraîchissement présent seulement
    except tt.ReconnectRequired:
        warning = "L'autorisation avait déjà expiré côté TikTok : jetons supprimés de Chapote."
    except tt.TikTokError as e:
        logger.warning("TikTok : révocation du compte %s en échec (%s)", acc.id, e.code)
        warning = "La révocation chez TikTok a échoué : jetons supprimés de Chapote. Vous pouvez aussi retirer l'accès depuis l'app TikTok (Paramètres > Sécurité > Applications)."
    # Jetons effacés ; le compte reste dans la liste (« Déconnecté ») et dans ses groupes jusqu'à « Supprimer les
    # données » ; publications à venir annulées (reprises s'il est reconnecté) ; assistant : conversations effacées.
    await cm_oauth.revoke_local(db, _TT, acc)
    return {"ok": True, "warning": warning}


async def _creator_info(db: AsyncSession, acc: TikTokAccount) -> dict:
    """creator_info normalisé ; can_post=False si TikTok refuse la publication."""
    token = await _token(db, acc)
    try:
        info = await tt.creator_info(token)
    except tt.TikTokError as e:
        if e.code in tt.CANNOT_POST:
            return {"can_post": False, "reason_code": e.code, "message": e.describe(), "creator": None}
        raise _http_error(e)
    if info.get("creator_username") and acc.username != info["creator_username"]:
        acc.username = info["creator_username"]      # lien « Voir sur mon profil TikTok » après publication
        await db.commit()
    return {
        "can_post": True,
        "creator": {
            "nickname": info.get("creator_nickname"),
            "username": info.get("creator_username"),
            "avatar_url": info.get("creator_avatar_url"),
            "privacy_level_options": info.get("privacy_level_options") or [],
            "comment_disabled": bool(info.get("comment_disabled")),
            "duet_disabled": bool(info.get("duet_disabled")),
            "stitch_disabled": bool(info.get("stitch_disabled")),
            "max_video_post_duration_sec": info.get("max_video_post_duration_sec"),
        },
    }


@router.get("/accounts/{account_id}/creator-info")
async def get_creator_info(account_id: int, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_tiktok_user)):
    _require_enabled()
    acc, _ = await _get_account(db, user, account_id)
    return await _creator_info(db, acc)


@router.get("/accounts/{account_id}/insights")
async def get_insights(account_id: int, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_tiktok_user)):
    """Profil (user.info.profile), statistiques (user.info.stats) et vidéos récentes avec leurs chiffres
    (video.list), selon les autorisations accordées par le compte. Rien n'est stocké : relu à chaque appel."""
    _require_enabled()
    acc, _ = await _get_account(db, user, account_id)
    scopes = _scopes(acc)
    wanted = [tt.SCOPE_PROFILE, tt.SCOPE_STATS, tt.SCOPE_VIDEO_LIST]
    out: dict = {"granted": [s for s in wanted if s in scopes], "missing": [s for s in wanted if s not in scopes],
                 "profile": None, "stats": None, "videos": None}
    if not out["granted"]:
        return out
    token = await _token(db, acc)
    try:
        if tt.SCOPE_PROFILE in scopes or tt.SCOPE_STATS in scopes:
            u = await tt.user_details(token, scopes)
            if tt.SCOPE_PROFILE in scopes:
                out["profile"] = {"display_name": u.get("display_name"), "avatar_url": u.get("avatar_url"),
                                  "username": u.get("username"), "bio": u.get("bio_description"),
                                  "is_verified": bool(u.get("is_verified")), "profile_url": u.get("profile_deep_link")}
                if u.get("username") and acc.username != u["username"]:
                    acc.username = u["username"]
                    await db.commit()
            if tt.SCOPE_STATS in scopes:
                out["stats"] = {k: u.get(k) for k in ("follower_count", "following_count", "likes_count", "video_count")}
        if tt.SCOPE_VIDEO_LIST in scopes:
            out["videos"] = [{
                "id": str(v.get("id")), "title": v.get("title") or v.get("video_description") or "",
                "create_time": v.get("create_time"), "cover_image_url": v.get("cover_image_url"),
                "share_url": v.get("share_url"), "duration": v.get("duration"),
                "view_count": v.get("view_count"), "like_count": v.get("like_count"),
                "comment_count": v.get("comment_count"), "share_count": v.get("share_count"),
            } for v in await tt.list_videos(token)]
    except tt.TikTokError as e:
        raise _http_error(e)
    return out


# --------------------------------------------------------------------------
# Publications
# --------------------------------------------------------------------------

def _utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


class PostIn(BaseModel):
    account_id: int
    mode: Literal["direct", "draft"]
    title: str = Field(default="", max_length=4400)
    privacy_level: Optional[str] = None
    allow_comment: bool = False
    allow_duet: bool = False
    allow_stitch: bool = False
    brand_organic: bool = False      # « Votre marque »
    brand_content: bool = False      # « Contenu de marque »
    file_name: str = Field(default="", max_length=255)
    video_size: int = Field(gt=0)


@router.post("/posts")
async def create_post(body: PostIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_tiktok_user)):
    """Clic « Publier » : valide la demande et prépare la réception de la vidéo."""
    _require_enabled()
    acc, tenant = await _get_account(db, user, body.account_id)
    cm_access.require_publish(tenant, "tiktok", acc.id)      # rôle sur CE compte (groupes partagés)
    if acc.needs_reconnect:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce compte TikTok doit être reconnecté.")
    needed = "video.publish" if body.mode == "direct" else "video.upload"
    if needed not in _scopes(acc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, tt.ERROR_MESSAGES["scope_not_authorized"])
    if body.video_size > tt.max_upload_bytes():
        raise HTTPException(413,
                            f"Vidéo trop volumineuse ({tt.max_upload_bytes() // (1024 * 1024)} Mo maximum).")
    if body.mode == "direct":
        if not body.privacy_level:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez qui peut voir cette vidéo.")
        if body.brand_content and body.privacy_level == "SELF_ONLY":
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "La visibilité d'un contenu de marque ne peut pas être privée.")
        if _utf16_len(body.title) > tt.TITLE_MAX:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Titre trop long ({tt.TITLE_MAX} caractères maximum).")

    active = (await db.execute(
        select(func.count()).select_from(TikTokPost)
        .where(tenant.where(TikTokPost), TikTokPost.status.in_(POST_ACTIVE))
    )).scalar() or 0
    if active >= MAX_ACTIVE_POSTS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Des publications sont déjà en cours d'envoi : attendez qu'elles se terminent.")
    if not await post_limiter.check(tenant.key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Limite quotidienne de publications atteinte pour vos comptes. Réessayez demain.")
    folder = tiktok_jobs.tmp_dir()
    if shutil.disk_usage(folder).free < body.video_size + DISK_MARGIN:
        logger.error("TikTok : espace disque insuffisant pour une vidéo de %s octets", body.video_size)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Envoi impossible pour le moment (capacité temporairement atteinte). Réessayez plus tard.")

    direct = body.mode == "direct"
    path = folder / f"{uuid.uuid4().hex}.part"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    post = TikTokPost(
        organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id,
        tiktok_account_id=acc.id, user_id=user.id, mode=body.mode,
        title=body.title if direct else None,
        privacy_level=body.privacy_level if direct else None,
        disable_comment=not body.allow_comment, disable_duet=not body.allow_duet,
        disable_stitch=not body.allow_stitch,
        brand_organic=direct and body.brand_organic, brand_content=direct and body.brand_content,
        file_name=os.path.basename(body.file_name)[:255] or None,
        video_size=body.video_size, received_bytes=0, tmp_path=str(path), status=POST_RECEIVING,
    )
    db.add(post)
    await db.commit()
    parts = -(-body.video_size // PART_SIZE)
    return {"post_id": post.id, "part_size": PART_SIZE, "part_count": parts}


@router.put("/posts/{post_id}/parts/{index}")
async def upload_part(post_id: int, index: int, request: Request,
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_tiktok_user)):
    """Reçoit le morceau `index` de la vidéo (corps brut, envoi séquentiel)."""
    post = await _get_post(db, user, post_id, lock=True, edit=True)
    if post.status != POST_RECEIVING or not post.tmp_path:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'attend plus de vidéo.")
    start = index * PART_SIZE
    if index < 0 or start >= post.video_size:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Morceau hors limites.")
    expected = min(PART_SIZE, post.video_size - start)
    content = await request.body()
    if len(content) != expected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Taille du morceau {index} incorrecte ({len(content)} octets, {expected} attendus).")
    if start + expected <= post.received_bytes:
        return {"ok": True, "received_bytes": post.received_bytes}   # renvoi d'un morceau déjà reçu
    if start != post.received_bytes:
        raise HTTPException(status.HTTP_409_CONFLICT, "Morceaux reçus dans le désordre : relancez la publication.")
    with open(post.tmp_path, "r+b") as f:
        f.seek(start)
        f.write(content)
    post.received_bytes = start + expected
    await db.commit()
    return {"ok": True, "received_bytes": post.received_bytes}


async def _reject(db: AsyncSession, post: TikTokPost, code: str, message: str, http: int = 400):
    tiktok_jobs._fail(post, code, message)
    await db.commit()
    raise HTTPException(http, message)


@router.post("/posts/{post_id}/submit")
async def submit_post(post_id: int, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_tiktok_user)):
    """Vidéo reçue : validation serveur (format, taille, durée, options du
    créateur), puis envoi à TikTok en tâche de fond."""
    _require_enabled()
    post = await _get_post(db, user, post_id, lock=True, edit=True)
    if post.status != POST_RECEIVING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication a déjà été envoyée.")
    if post.received_bytes != post.video_size or not post.tmp_path:
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'a pas été entièrement reçue.")
    if os.path.getsize(post.tmp_path) != post.video_size:
        await _reject(db, post, "size_mismatch", "Taille de la vidéo reçue incorrecte : relancez la publication.")
    try:
        video = probe(post.tmp_path)
    except ProbeError as e:
        await _reject(db, post, "invalid_video", f"Vidéo refusée : {e}.")
    if video.mime_type not in tt.ALLOWED_MIME:
        await _reject(db, post, "invalid_video", "Format non pris en charge (MP4, MOV ou WebM).")
    post.mime_type = video.mime_type
    post.duration_sec = round(video.duration_sec, 2)

    acc = await db.get(TikTokAccount, post.tiktok_account_id)
    if acc is None or acc.revoked_at is not None:
        await _reject(db, post, "account_removed", "Ce compte TikTok a été déconnecté.", 409)
    try:
        info = await _creator_info(db, acc)
    except HTTPException as e:
        await _reject(db, post, "creator_info_failed", str(e.detail), e.status_code)
    if not info["can_post"]:
        await _reject(db, post, info["reason_code"], info["message"], 409)
    creator = info["creator"]
    max_dur = min(creator["max_video_post_duration_sec"] or tt.MAX_DURATION_SEC, tt.MAX_DURATION_SEC)
    if video.duration_sec > max_dur:
        await _reject(db, post, "duration_check_failed",
                      f"Vidéo trop longue : {int(video.duration_sec)} s pour {max_dur} s maximum sur ce compte.")
    if post.mode == "direct":
        if post.privacy_level not in creator["privacy_level_options"]:
            await _reject(db, post, "privacy_level_option_mismatch",
                          tt.ERROR_MESSAGES["privacy_level_option_mismatch"])
        # Une interaction désactivée par le créateur reste désactivée.
        post.disable_comment = post.disable_comment or creator["comment_disabled"]
        post.disable_duet = post.disable_duet or creator["duet_disabled"]
        post.disable_stitch = post.disable_stitch or creator["stitch_disabled"]

    post.status = POST_QUEUED
    await db.commit()
    tiktok_jobs.launch(post.id)
    return _post_out(post, acc)


@router.delete("/posts/{post_id}")
async def cancel_post(post_id: int, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_tiktok_user)):
    """Annule une publication dont la vidéo est encore en cours d'envoi vers Chapote."""
    post = await _get_post(db, user, post_id, lock=True, edit=True)
    if post.status != POST_RECEIVING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication ne peut plus être annulée.")
    tiktok_jobs._fail(post, "cancelled", "Publication annulée.")
    await db.commit()
    return {"ok": True}


@router.get("/posts")
async def list_posts(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_tiktok_user)):
    tenant = await _tenant(db, user, org_id, teams=True)
    # Tiroir partagé : seulement les publications (et les noms) des comptes des groupes partagés avec moi.
    allowed = getattr(tenant, "allowed", None)
    stmt = select(TikTokPost).where(tenant.where(TikTokPost))
    if allowed is not None:
        stmt = stmt.where(TikTokPost.tiktok_account_id.in_([a for p, a in allowed if p == "tiktok"] or [-1]))
    posts = (await db.execute(
        stmt.order_by(TikTokPost.created_at.desc(), TikTokPost.id.desc()).limit(100)
    )).scalars().all()
    accounts = {a.id: a for a in (await db.execute(
        select(TikTokAccount).where(tenant.where(TikTokAccount))
    )).scalars().all() if cm_access.account_allowed(tenant, "tiktok", a.id)}
    return [_post_out(p, accounts.get(p.tiktok_account_id)) for p in posts]


@router.get("/posts/{post_id}")
async def get_post(post_id: int, db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_tiktok_user)):
    post = await _get_post(db, user, post_id)
    return _post_out(post, await db.get(TikTokAccount, post.tiktok_account_id))

