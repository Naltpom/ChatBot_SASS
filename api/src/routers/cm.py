"""cm.chapote.fr — gestion des réseaux sociaux (TikTok, YouTube, Instagram).

Même compte que chapote.fr (cookie de session partagé). Mêmes règles de tenant
que les modules TikTok et YouTube (routers/tiktok.py) : `org_id` absent = espace
perso ; sinon il faut être MEMBRE de l'organisation ; une ressource d'un autre
tenant répond 404.

Jeton de service : toutes les routes de lecture et de publication acceptent
`Authorization: Bearer <CM_SERVICE_TOKEN>` (routine Claude), au nom de
CM_SERVICE_USER_EMAIL. Les routes /routine/* l'exigent (dont GET /routine/user-stories :
carnet des user stories de l'administration ; les tickets — création, modification, commentaires, fichiers,
historique — sous /routine/user-stories/… demandent en plus que ce compte soit superadmin). La connexion et la
déconnexion d'un compte restent réservées à la session.

Publication d'une vidéo sur plusieurs comptes :
  1. POST /posts                -> métadonnées + cibles (compte, heure, options) validées
  2. PUT  /posts/{id}/parts/{n} -> vidéo envoyée à Chapote (morceaux de 8 Mio)
  3. POST /posts/{id}/submit    -> lecture du format et de la durée, cibles programmées
  4. à l'heure de chaque cible, la tâche de fond publie (services/cm_jobs.py)

Instagram : connexion officielle (POST /instagram/oauth/start -> Instagram ->
https://cm.chapote.fr/instagram/callback -> POST /instagram/oauth/exchange) ou
compte « géré par la routine » (publication et chiffres par la routine Claude).
"""
import hmac
from contextvars import ContextVar
import logging
import os
import secrets
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal, NamedTuple, Optional, Union, get_args

import httpx
from fastapi import (APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile,
                     status)
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.config import settings
from src.core.database import get_db
from src.core.security import get_current_user
from src.core.time import utcnow
from src.models.cm import (
    STATS_EXPORT,
    IG_MODE_API,
    IG_MODE_ROUTINE,
    POST_CANCELLED,
    POST_KIND_AUDIO,
    POST_KIND_CAROUSEL,
    POST_KIND_DOCUMENT,
    POST_KIND_IMAGE,
    POST_KIND_STORY,
    POST_KIND_TEXT,
    POST_KIND_VIDEO,
    POST_READY,
    POST_RECEIVING,
    T_AWAITING_ROUTINE,
    T_CANCELLED,
    T_DRAFT,
    T_EDITABLE,
    T_FAILED,
    T_INBOX,
    T_FINAL,
    T_MANUAL,
    T_PAUSED,
    T_PUBLISHED,
    T_PUBLISHING,
    T_ROUTINE_CLAIMED,
    T_SCHEDULED,
    TEXT_POST_KINDS,
    CmAccountStat,
    CmAsset,
    CmExportDay,
    CmGroup,
    CmGroupAccount,
    CmGroupShare,
    CmPost,
    CmTarget,
    CmVideo,
    IgDeletionRequest,
    InstagramAccount,
)
from src.models.cm_post_download import ORIGIN_DIRECT, CmPostDownload
from src.models.user import User
from src.routers.cm_auth import _bearer, _service_user
from src.routers.tiktok import Tenant, _tenant, _tenant_of
from src.services.media_cmd import media_cmd
from src.services import apple_oauth
from src.services import cm_access
from src.services import cm_account_data
from src.services import memberships
from src.services import cm_debug
from src.services import cm_diffusion
from src.services import cm_events
from src.services import cm_archive
from src.services import cm_group_avatars
from src.services import cm_storage
from src.services import cm_paging as paging
from src.services import cm_jobs
from src.services import cm_trials
from src.services import cm_journeys
from src.services import cm_library
from src.services import cm_user_stories
from src.services import cm_remove
from src.services import cm_clients
from src.services import cm_meta_testers
from src.services import cm_oauth
from src.services import cm_podcast as pod
from src.services import cm_post_create
from src.services import cm_post_upload
from src.services import cm_post_preview
from src.services import cm_user_mcp_bridge
from src.services import cm_post_ready
from src.services import cm_post_receive
from src.services.cm_post_receive import MAX_RECEIVING, RECEIVING_BUSY, receiving_count
from src.services.safe_fetch import check_download_url
from src.services import cm_posts
from src.services import cm_features
from src.services import cm_platform_access
from src.services import cm_quotas
from src.services import twitch_service as tw
from src.services.cm_post_files import _check_carousel, _check_file, _final_path, _reject
from src.services.cm_posts import (
    CAROUSEL_MIN,
    MAX_TARGETS,
    _account_by_slug,  # noqa: F401  importé d'ici par routers/cm_references et routers/cm_predictions
    _plan_targets,  # noqa: F401  lu d'ici par routers/cm_journeys
    _rights_refused,
)
from src.services import gdrive_service as gd
from src.services import cm_post_store
from src.services import cm_service as cm
from src.services import platforms
from src.services.platforms import PlatformName
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import linkedin_service as li
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services import youtube_captions
from src.services import youtube_service as yt
from src.services.rate_limit import RateLimiter, SingleUseTokens
from src.services.video_probe import ProbeError, probe

logger = logging.getLogger(__name__)

# Périmètre « un seul compte » (?account=tiktok:12) : lu une fois pour toutes les routes et appliqué
# au même endroit que le filtre de groupe (_tenant_index / _scoped).
_ACCOUNT_SCOPE: ContextVar[Optional[tuple]] = ContextVar("cm_account_scope", default=None)


async def capture_clients(request: Request) -> None:
    """Plateformes que le client sait afficher (services/cm_clients.py), pour les routeurs qui ne lisent ni `account`
    ni `scope`. Asynchrone : la valeur posée doit rester visible de la route."""
    cm_clients.capture(request.headers, service=_bearer(request) is not None)


async def _capture_account_scope(request: Request, account: Optional[str] = Query(None, max_length=40),
                                 scope_: Optional[str] = Query(None, alias="scope", max_length=2000)):
    """`account` : un seul compte (dans l'espace demandé). `scope` : périmètre combiné multi-espaces en lecture
    (services/cm_access.resolve_scope), utilisé quand org_id est absent. Plateformes que le client sait afficher :
    services/cm_clients.py."""
    await capture_clients(request)
    cm_access.SCOPE.set(scope_.strip() if scope_ and scope_.strip() else None)
    scope = None
    if account:
        platform, _, raw = account.partition(":")
        if platform not in platforms.NAMES or not raw.isdigit():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Compte invalide.")
        scope = (platform, int(raw))
    _ACCOUNT_SCOPE.set(scope)


def _only_account(accounts):
    scope = _ACCOUNT_SCOPE.get()
    if scope is None:
        return accounts
    kept = [(p, a) for p, a in accounts if (p, a.id) == scope]
    if not kept:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    return kept


router = APIRouter(prefix="/api/cm", tags=["cm"], dependencies=[Depends(cm_launch_gate), Depends(_capture_account_scope)])

# Instagram : connexion officielle, routine, rappels Meta et vidéo par lien signé sont servis par ce routeur.
_IG = platforms.get("instagram")
STATE_SCOPE = _IG.oauth_state_scope      # "instagram_oauth"
STATE_TTL_SECONDS = 600


def carousel_max() -> int:
    """Éléments d'un carrousel au plus, toutes plateformes (Threads : 20) ; chaque plateforme vérifie sa limite
    (`carousel_max` de son adaptateur, Instagram : 10) dans _plan_targets."""
    return max((a.carousel_max or 0 for a in platforms.ALL), default=0) or CAROUSEL_MIN

state_store = SingleUseTokens("rl:igstate:", STATE_TTL_SECONDS)
oauth_limiter = RateLimiter("rl:igoauth:", 20, 3600)
sync_limiter = RateLimiter("rl:cmsync:", 6, 3600)
# Relecture complète (tous les Reels d'un coup) : une fois par heure et par compte, sinon par tournées.
full_sync_limiter = RateLimiter("rl:cmsyncfull:", 1, 3600)


# --------------------------------------------------------------------------
# Authentification : session, ou jeton de service (routine)
# --------------------------------------------------------------------------

async def get_cm_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Personne du pont du MCP utilisateur (services/cm_user_mcp_bridge.py) d'abord, traitée comme une session ;
    sinon Bearer présent = jeton de service (jamais de repli sur le cookie) ; sinon session. Personne sous l'âge
    minimum (services/cm_identity.py) : 403 `age_blocked` jusqu'à son anniversaire, sur le site comme dans l'app.
    Restent ouverts : /api/auth (déconnexion, sessions) et /api/cm/mobile/identity (get_current_user)."""
    bridged = cm_user_mcp_bridge.PRINCIPAL.get()
    if bridged is not None:
        user = await cm_user_mcp_bridge.principal_user(db, bridged)
    else:
        given = _bearer(request)
        if given is not None:
            return await _service_user(db, given)
        user = await get_current_user(request, db)
    from src.models.cm_mobile import CmUserIdentity
    from src.services import cm_identity
    if cm_identity.blocked_until(await db.get(CmUserIdentity, user.id)) is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "age_blocked")
    return user


async def get_cm_actor(request: Request, db: AsyncSession = Depends(get_db)) -> tuple[User, bool]:
    """(personne, jeton de service ?) : comme get_cm_user, et dit si l'appel vient d'une routine (Bearer). Sert aux
    routes qui notent l'origine d'une écriture (étiquettes des commentaires : source « ai » avec un Bearer). La personne
    du pont n'est jamais le jeton de service."""
    service = cm_user_mcp_bridge.PRINCIPAL.get() is None and _bearer(request) is not None
    return await get_cm_user(request, db), service


async def get_routine_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    given = _bearer(request)
    if given is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton de service requis")
    return await _service_user(db, given)


def _same(row, tenant: Tenant) -> bool:
    if tenant.org_id:
        return row.organization_id == tenant.org_id
    return row.owner_user_id == tenant.owner_user_id


async def _tenant_for_row(db: AsyncSession, user: User, row) -> Optional[Tenant]:
    from src.routers.tiktok import _tenant_of
    return await _tenant_of(db, user, row)



# --------------------------------------------------------------------------
# Pagination : `limit` + `cursor` (opaque). Le corps reste une liste (compatible avec les
# clients existants) ; la page suivante est annoncée par l'en-tête X-Next-Cursor.
# --------------------------------------------------------------------------

def _decode_cursor(cursor: Optional[str]) -> int:
    if not cursor:
        return 0
    import base64
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        kind, _, value = raw.partition(":")
        if kind != "o":
            raise ValueError
        offset = int(value)
        if offset < 0 or offset > 100_000:
            raise ValueError
        return offset
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Curseur de pagination invalide.")


def _encode_cursor(offset: int) -> str:
    import base64
    return base64.urlsafe_b64encode(f"o:{offset}".encode()).decode().rstrip("=")


def _page(response: Response, rows: list, offset: int, limit: int) -> list:
    """`rows` lus avec limit + 1 : coupe à `limit` et pose X-Next-Cursor s'il en reste."""
    if len(rows) > limit:
        response.headers["X-Next-Cursor"] = _encode_cursor(offset + limit)
        return rows[:limit]
    return rows

# --------------------------------------------------------------------------
# Santé, configuration, espaces
# --------------------------------------------------------------------------

@router.get("/health")
async def health():
    # Ordre du registre : tiktok, youtube, instagram_api, threads, facebook.
    return {"ok": True, **{(a.health_key or a.name): a.is_enabled() for a in platforms.ALL}}


@router.get("/public-config")
async def public_config():
    """Sans session : identifiants publics de Google et d'Apple pour les boutons de connexion, lien vers chapote.fr,
    clé publique Turnstile de l'inscription par e-mail (null tant que les deux clés Turnstile ne sont pas posées)."""
    turnstile = settings.TURNSTILE_SITE_KEY if settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY else None
    return {"google_client_id": settings.GOOGLE_CLIENT_ID or None, "app_url": settings.APP_URL,
            "turnstile_site_key": turnstile, **apple_oauth.public_config()}


@router.get("/config")
async def config(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    # Dictionnaire explicite gardé (contrat du registre, routers/cm:256) : clés par plateforme entrelacées avec
    # leurs limites (ordre JSON lu par le site et l'app), pas une boucle sur le registre.
    from src.services import cm_features, cm_flags
    app_states = (await cm_features.states_for(db, [user]))[user.id]
    is_cm_admin = await memberships.is_admin_db(db, user, "cm")
    return {
        "tiktok": tt.is_enabled(),
        "youtube": yt.is_enabled(),
        "instagram_api": ig.is_enabled(),
        "max_upload_bytes": cm.max_upload_bytes(),
        "part_size": cm.PART_SIZE,
        "tiktok_title_max": tt.TITLE_MAX,
        "youtube_title_max": yt.TITLE_MAX,
        "youtube_max_duration_sec": yt.MAX_DURATION_SEC,
        "youtube_long_max_duration_sec": yt.LONG_MAX_DURATION_SEC,
        "youtube_daily_posts": settings.YOUTUBE_DAILY_POSTS,
        "youtube_keyword_daily_replies": settings.YOUTUBE_KEYWORD_DAILY_REPLIES,
        "instagram_caption_max": ig.CAPTION_MAX,
        "instagram_max_duration_sec": ig.MAX_DURATION_SEC,
        # Photos, carrousels et stories Instagram (user story 48).
        "instagram_image_max_bytes": ig.MAX_IMAGE_SIZE,
        "instagram_carousel_max": ig.CAROUSEL_MAX,
        "instagram_story_max_sec": ig.STORY_MAX_SEC,
        "threads": th.is_enabled(),
        "facebook": fb.is_enabled(),
        "threads_text_max": th.TEXT_MAX,
        "threads_max_duration_sec": th.MAX_DURATION_SEC,
        "threads_image_max_bytes": th.MAX_IMAGE_SIZE,
        "threads_carousel_max": th.CAROUSEL_MAX,
        "threads_poll_choices_max": th.POLL_CHOICES_MAX,
        "threads_long_text_max": th.LONG_TEXT_MAX,
        "threads_thread_max": th.THREAD_MAX,
        "facebook_description_max": fb.DESCRIPTION_MAX,
        "facebook_reel_max_sec": fb.REEL_MAX_SEC,
        "facebook_image_max_bytes": fb.MAX_IMAGE_SIZE,
        # Émissions de podcast (plateforme « podcast » : cm sert lui-même les flux, docs/CM_ROUTINES.md §13).
        **({"podcast": pod.is_enabled()} if cm_clients.shows("podcast") else {}),
        # Profil LinkedIn : seulement pour un client qui sait l'afficher (cm_clients).
        **({"linkedin": li.is_enabled(), "linkedin_text_max": li.TEXT_MAX,
            "linkedin_max_duration_sec": li.MAX_VIDEO_SEC, "linkedin_image_max_bytes": li.MAX_IMAGE_SIZE,
            "linkedin_carousel_max": li.CAROUSEL_MAX, "linkedin_document_max_bytes": li.MAX_DOCUMENT_SIZE}
           if cm_clients.shows("linkedin") else {}),
        # Nature de publication -> plateformes qui l'acceptent, parmi les natures que POST /posts accepte : une
        # nature annoncée doit pouvoir être créée. Une app qui ne connaît pas une nature l'ignore : elle ne la propose
        # pas. Une nature fermée pour cette personne vaut [].
        "post_kinds": _post_kinds(cm_features.closed_kinds(app_states)),
        # Chiffres relevés par plateforme (les mêmes que GET /stats → metrics) : cartes du planning du site et de l'app.
        "stats_metrics": _metrics(),
        "tiktok_stats": bool({tt.SCOPE_STATS, tt.SCOPE_VIDEO_LIST} & set(tt.scopes().split(","))),
        "google_client_id": settings.GOOGLE_CLIENT_ID or None,
        "app_url": settings.APP_URL,
        # Fonctions ouvertes pour cette personne (étiquettes des commentaires : docs/CM_FLAGS.md §6).
        # references : références des publications (services/cm_references.py) ; agent_status : « Traité MCP »
        # (agent_*, filtre agent=, POST /inbox/comments/{id}/agent-done), séparé du statut « Traité interface ».
        # dm_routine : messages privés par id de la personne et commentaire d'appel (docs/CM_ROUTINES.md §5 quater) ; toujours
        # vrai une fois déployé (sonde de déploiement de claude-cloud).
        # stats_v2 : reach / avg_watch_ms / interactions et filtre external_id de GET /videos, GET
        # /accounts/instagram/{id}/audience ; copyright_check : GET /accounts/instagram/{id}/copyright
        # (docs/CM_ROUTINES.md §11).
        # ig_trials_unlimited : pas de plafond de versions d'essai (Administration → Utilisateurs, services/cm_features.py).
        # clip_relay : recherche et liens de Clip Maker, seulement avec l'app Clip.
        "features": {"flags": await cm_flags.features_for(db, user), "references": True, "agent_status": True,
                     "dm_routine": True, "stats_v2": True, "copyright_check": True,
                     # predictions : KPI prédictifs (GET/POST /predictions, calendar?predictions=1, relevés datés
                     # GET /videos/snapshots ; docs/CM_ROUTINES.md §12).
                     "predictions": True,
                     # youtube_long : au-delà de youtube_max_duration_sec, la vidéo part en vidéo longue (jusqu'à
                     # youtube_long_max_duration_sec ; 15 min pour une chaîne dont GET /accounts dit long_uploads
                     # eligible ou disallowed).
                     "youtube_long": True,
                     # youtube_edit : PATCH /targets/{id} d'une cible YouTube publiée (textes, visibilité ; la date
                     # ne change plus), couverture reposée en miniature, PUT /posts/{id}/video avec `replace` avant
                     # la sortie, relecture de YouTube Studio dans `options` (services/youtube_sync.py).
                     "youtube_edit": True,
                     # youtube_captions : PUT /targets/{id}/captions?language=&name= (corps .srt ou .vtt, 2 Mo) et
                     # DELETE /targets/{id}/captions/{langue} ; état dans options.youtube_upload.captions.
                     "youtube_captions": True,
                     # youtube_playlists : options `playlists` ([{id} | {title}], 5 au plus, créée si absente) et
                     # `first_comment` (posté à la sortie) ; état dans options.youtube_upload.
                     "youtube_playlists": True,
                     # youtube_format : option `format` d'une cible YouTube (« short », « long », absente : selon la
                     # durée), figée une fois la vidéo envoyée.
                     "youtube_format": True,
                     "ig_trials_unlimited": app_states["ig_trials_unlimited"]["on"],
                     "clip_relay": app_states["app_clip"]["on"] and app_states["clip_relay"]["on"],
                     # platform_<réseau> : réseau ouvert pour cette personne (services/cm_platform_access.py) ; fermé,
                     # pas de connexion ni de nouvelle publication, ses comptes restent visibles.
                     **{key: app_states[key]["on"] for key in cm_features.PLATFORM_FEATURES.values()}},
        "platform_access": cm_platform_access.access_from_states(app_states),
        # Apps du lanceur (services/cm_features.py, clés app_*). chain exige aussi d'être admin de CM : c'est une app
        # d'admins de CM, la fonctionnalité donnée à quelqu'un d'autre n'ouvre rien.
        "apps": {"content": app_states["app_content"]["on"],
                 "community": app_states["app_community"]["on"],
                 "clip": app_states["app_clip"]["on"],
                 "chain": is_cm_admin and app_states["app_chain"]["on"]},
        # Plateformes sans publication programmée (Administration → Diffusion) : à l'heure prévue, la cible passe
        # « à publier à la main » (MANUAL). Lu par le site, l'app et les routines (pas de miniature collée pour TikTok).
        "manual_platforms": sorted(await cm_diffusion.manual_platforms(db)),
    }


def _post_kinds(closed: frozenset[str] | set[str] = frozenset()) -> dict[str, list[str]]:
    """Natures que PostIn.kind accepte et plateformes qui les acceptent, parmi celles que le client sait afficher
    (une nature sans plateforme n'est pas annoncée) ; une nature de `closed` vaut []."""
    accepted = get_args(PostIn.model_fields["kind"].annotation)
    out = {k: [p for p in v if cm_clients.shows(p)] for k, v in platforms.kind_platforms().items() if k in accepted}
    return {k: [] if k in closed else v for k, v in out.items() if v}


def _metrics() -> dict[str, list[str]]:
    return {p: m for p, m in METRICS.items() if cm_clients.shows(p)}


@router.get("/spaces")
async def spaces(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Tiroirs que je vois : le mien (`org_id: null`), puis un élément par personne qui m'a partagé des groupes
    (`org_id: -N`, « Comptes de <nom> », comptes partagés seulement, son stockage en lecture). `accounts` : nombre de
    comptes connectés."""
    from src.models.cm import CmProfile

    async def count(owner_id) -> int:
        n = 0
        for model in (a.model for a in platforms.ALL if cm_clients.shows(a.name)):
            n += (await db.execute(select(func.count()).select_from(model).where(
                model.owner_user_id == owner_id, model.revoked_at.is_(None)))).scalar() or 0
        return n

    prof = await db.get(CmProfile, user.id)
    # Nom de mon tiroir : celui choisi par la personne, sinon null (les clients affichent « Mes comptes »).
    out = [{"org_id": None, "name": (prof.perso_name if prof else None) or None, "role": None, "cm_role": "admin", "group_ids": None,
            "owner": True, "owner_name": None, "accounts": await count(user.id)}]
    for t in await cm_access._all_tenants(db, user):
        if t.owner_user_id == user.id:
            continue
        owner = await db.get(User, t.owner_user_id)
        name = cm_share_display_name(owner)
        out.append({"org_id": t.space_id, "name": f"Comptes de {name}", "role": None, "cm_role": t.cm_role,
                    "group_ids": t.group_ids, "owner": False, "owner_name": name,
                    "accounts": len(cm_clients.accounts(await cm.tenant_accounts(db, t)))})
    # Stockage de chaque tiroir (valeurs connues, sans appel à Google ici) : celui de son propriétaire.
    for sp in out:
        st = await cm_storage.status_of(db, None, -sp["org_id"] if sp["org_id"] else user.id)
        sp["storage"] = {**{k: st[k] for k in ("provider", "state", "used_bytes", "quota_bytes", "unlimited", "drive_available",
                                               "rotation_next", "rotation_after", "drive_state", "connected", "email",
                                               "folder_url", "quota_gb", "drive_free_bytes", "retention",
                                               "delete_after_days", "retention_days")},
                         "count": len(st["storages"])}
        if sp["org_id"] is not None:
            # Tiroir partagé avec moi : sa place est l'affaire de son propriétaire, rien à me réclamer ni à me
            # montrer de ses publications hors de mes groupes.
            sp["storage"]["not_needed"] = True
            sp["storage"]["rotation_next"] = []
    return out


def cm_share_display_name(u: Optional[User]) -> Optional[str]:
    """Nom que les autres voient d'une personne (même règle que services/cm_share.display_name)."""
    if u is None:
        return None
    return (u.name or "").strip() or u.email


# --------------------------------------------------------------------------
# Comptes et statistiques
# --------------------------------------------------------------------------

async def _latest_stats(db: AsyncSession, platform: str, account_id: int, days: int):
    rows = (await db.execute(
        select(CmAccountStat).where(CmAccountStat.platform == platform, CmAccountStat.account_id == account_id)
        .order_by(CmAccountStat.day.desc()).limit(days + 1)
    )).scalars().all()
    if not rows:
        return None, None
    since = utcnow().date() - timedelta(days=days)
    previous = next((r for r in rows if r.day <= since), rows[-1] if len(rows) > 1 else None)
    return rows[0], previous


async def _latest_stats_bulk(db: AsyncSession, accounts, days: int) -> dict:
    """Comme `_latest_stats`, pour tous les comptes en 3 requêtes (au lieu d'une par compte) :
    {(plateforme, id): (dernier relevé, relevé de référence il y a `days` jours ou None)}."""
    if not accounts:
        return {}
    since = utcnow().date() - timedelta(days=days)
    scope = _account_filter(CmAccountStat, accounts)

    async def distinct(*conds, newest: bool):
        order = CmAccountStat.day.desc() if newest else CmAccountStat.day.asc()
        rows = (await db.execute(
            select(CmAccountStat).where(scope, *conds)
            .distinct(CmAccountStat.platform, CmAccountStat.account_id)
            .order_by(CmAccountStat.platform, CmAccountStat.account_id, order))).scalars().all()
        return {(r.platform, r.account_id): r for r in rows}

    latest = await distinct(newest=True)
    before = await distinct(CmAccountStat.day <= since, newest=True)
    after = await distinct(CmAccountStat.day > since, newest=False)
    out = {}
    for k, stat in latest.items():
        prev = before.get(k) or after.get(k)
        out[k] = (stat, prev if prev is not None and prev.id != stat.id else None)
    return out


async def _fill_tiktok_usernames(db: AsyncSession, accounts, limit: int = 5) -> None:
    """Pseudo TikTok (pour « tiktok:@pseudo ») : lu une fois auprès de TikTok, sans permission en plus."""
    # Propre à TikTok (pseudo absent de l'autorisation, lu par creator_info) : seul cas, gardé tel quel.
    todo = [a for p, a in accounts if p == "tiktok" and not a.username and not a.needs_reconnect][:limit]
    for a in todo:
        try:
            info = await tt.creator_info(await tt.valid_access_token(db, a))
            if info.get("creator_username"):
                a.username = info["creator_username"]
        except Exception:                       # jeton, réseau : on réessaiera plus tard
            continue
    if todo:
        await db.commit()


ACCOUNT_SORTS = ("name", "followers", "views", "connected", "platform")


async def _annotate_accounts(db: AsyncSession, user: User, accounts, out: list) -> None:
    """Chaque compte porte son tiroir (org_id : null = le mien, -N = celui de la personne N), son propriétaire, ses
    groupes et le rôle de la personne qui demande."""
    from src.models.cm import CmGroupAccount
    owners: dict = {}
    keys = {(p, a.id) for p, a in accounts}
    groups: dict = {}
    if keys:
        for gid, p, aid in (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.platform,
                                                    CmGroupAccount.account_id))).all():
            if (p, aid) in keys:
                groups.setdefault((p, aid), []).append(gid)
    tenants: dict = {}
    for (p, a), v in zip(accounts, out):
        k = a.owner_user_id
        if k not in owners:
            u = await db.get(User, k) if k else None
            owners[k] = {"name": (u.name or u.email) if u else None, "you": k == user.id}
            tenants[k] = await _tenant_of(db, user, a)
        t = tenants[k]
        # can_manage : droits réservés au propriétaire du compte (déconnecter, changer de propriétaire, réglages).
        # can_reconnect : même règle que la route de reconnexion. OAuth (POST …/oauth/start, connect_group sans
        # groupe) : l'administrateur du tiroir du compte ; sans OAuth (podcast, …/reconnect) : son propriétaire.
        v.update({"org_id": cm_access.space_of(a, user.id), "owner": owners[k]["name"], "mine": owners[k]["you"],
                  "groups": sorted(g for g in groups.get((p, a.id), []) if t is not None and cm_access.group_allowed(t, g)),
                  "role": cm_access.role_for(t, p, a.id) if t is not None else "viewer",
                  "can_manage": t is not None and cm_access.owns_account(t, p, a, user),
                  "can_reconnect": t is not None and _can_reconnect(t, p, a, user)})


async def _annotate_can_post(db: AsyncSession, user: User, accounts, out: list) -> None:
    cache: dict = {}
    for (p, a), v in zip(accounts, out):
        ok = await cm_platform_access.allowed(db, user, p, cache) \
            and await cm_platform_access.owner_allowed(db, a.owner_user_id, p, cache)
        v.update({"can_post": ok, "blocked_reason": None if ok else cm_platform_access.PLATFORM_OFF})


async def _twitch_rows(db: AsyncSession, user: User) -> list[dict]:
    """Mes chaînes Twitch, aux clés des autres comptes : jamais de publication."""
    can_connect = await cm_platform_access.allowed(db, user, cm_features.TWITCH)
    owner = user.name or user.email
    out = []
    for acc in await tw.list_accounts(db, user.id):
        a = tw.account_out(acc)
        out.append({"platform": cm_features.TWITCH, "id": a["id"], "name": a["display_name"],
                    "slug": f"twitch:{a['login']}", "avatar_url": a["profile_image_url"],
                    "needs_reconnect": bool(acc.needs_reconnect),
                    "status": "expired" if acc.needs_reconnect else "connected", "disconnected_at": None,
                    "can_publish": False, "stats_available": False, "connected_at": cm.iso(acc.created_at),
                    "mode": "api", "username": a["login"], "broadcaster_type": a["broadcaster_type"], "stats": None,
                    "org_id": None, "owner": owner, "mine": True, "groups": [], "role": "admin", "can_manage": True,
                    "can_reconnect": can_connect, "can_post": False,
                    "blocked_reason": cm_platform_access.NO_PUBLISHING})
    return out


def _can_reconnect(tenant, platform: str, acc, user) -> bool:
    adapter = platforms.find(platform)
    if adapter is not None and not adapter.oauth_state_scope:
        return cm_access.owns_account(tenant, platform, acc, user)
    return getattr(tenant, "cm_role", "admin") == "admin"


def _sort_rows(rows: list, sort: str, order: str, value) -> list:
    """Tri stable, valeurs absentes toujours en fin de liste."""
    present = [r for r in rows if value(r) is not None]
    missing = [r for r in rows if value(r) is None]
    present.sort(key=value, reverse=order == "desc")
    return present + missing


@router.get("/accounts")
async def list_accounts(org_id: Optional[int] = Query(None), days: int = Query(7, ge=1, le=90),
                        group_id: Optional[int] = Query(None), q: Optional[str] = Query(None, max_length=100),
                        sort: Optional[Literal["name", "followers", "views", "connected", "platform"]] = None,
                        order: Literal["asc", "desc"] = "asc", disconnected: bool = Query(False),
                        twitch: bool = Query(False),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Comptes du périmètre. `q` : nom ou pseudo ; `sort` : nom, abonnés, vues, date de connexion.
    `disconnected=1` (clients à jour) : aussi les comptes déconnectés gardés (`status: "disconnected"`), à la fin.
    `can_post` : réseau ouvert pour la personne qui demande et pour le propriétaire du compte, sinon `blocked_reason:
    "platform_off"` (le compte reste listé, ses statistiques lisibles ; `can_publish` dit l'état de la connexion).
    `twitch=1` (mon tiroir, sans groupe ni `?account=`) : aussi mes chaînes Twitch (`platform: "twitch"`, `can_post`
    faux, `blocked_reason: "no_publishing"`), qui n'entrent ni dans le planning, ni dans les groupes, ni dans les
    cibles."""
    tenant = await _tenant(db, user, org_id)
    accounts = await _scoped(db, tenant, group_id)
    await _fill_tiktok_usernames(db, accounts)
    stats = await _latest_stats_bulk(db, accounts, days)
    out = [cm.account_view(p, a, *stats.get((p, a.id), (None, None))) for p, a in accounts]
    if disconnected:
        gone = cm_clients.accounts(await cm_account_data.disconnected_accounts(db, tenant))
        if group_id is not None:
            gone = await _in_group(db, tenant, group_id, gone)
        gone = _only_account(gone)
        accounts = accounts + gone
        out += [cm.account_view(p, a) for p, a in gone]
    await _annotate_accounts(db, user, accounts, out)
    await _annotate_can_post(db, user, accounts, out)
    if twitch and group_id is None and _ACCOUNT_SCOPE.get() is None and tenant.org_id is None \
            and tenant.owner_user_id == user.id:
        out += await _twitch_rows(db, user)
    needle = (q or "").strip().lower().lstrip("@")
    if needle:
        out = [v for v in out if needle in " ".join(str(v.get(f) or "") for f in ("name", "handle", "username")).lower()]
    if sort:
        value = {"name": lambda v: (v.get("name") or "").lower().lstrip("@"),
                 "followers": lambda v: (v.get("stats") or {}).get("followers"),
                 "views": lambda v: (v.get("stats") or {}).get("views"),
                 "connected": lambda v: v.get("connected_at"),
                 "platform": lambda v: v["platform"]}[sort]
        out = _sort_rows(out, sort, order, value)
    if disconnected:
        out = [v for v in out if v["status"] != "disconnected"] + [v for v in out if v["status"] == "disconnected"]
    return out


class AccountSettingsIn(BaseModel):
    public_domain_only: Optional[bool] = None


@router.patch("/accounts/youtube/{account_id}")
async def update_youtube_account(account_id: int, body: AccountSettingsIn, org_id: Optional[int] = Query(None),
                                 db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Réglages d'une chaîne YouTube dans cm : « domaine public seulement » (refuse les œuvres protégées)."""
    tenant = await _tenant(db, user, org_id)
    acc = await cm.get_account(db, tenant, "youtube", account_id)
    cm_access.require_owner(tenant, "youtube", acc, user)
    if body.public_domain_only is not None:
        acc.public_domain_only = body.public_domain_only
    await db.commit()
    return cm.account_view("youtube", acc)


@router.post("/accounts/{platform}/{account_id}/sync")
async def sync_account(platform: PlatformName, account_id: int,
                       org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    acc = await cm.get_account(db, tenant, platform, account_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, platform, acc.id, "edit")
    if not await sync_limiter.check(f"{platform}:{acc.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Chiffres déjà actualisés récemment : réessayez plus tard.")
    full = platforms.get(platform).supports_full_sync and await full_sync_limiter.check(f"{platform}:{acc.id}")
    stat = await cm.sync_account(db, platform, acc, full=full)
    return cm.account_view(platform, acc, stat)


# Bilans des routines (docs/CM_ROUTINES.md §11) : audience et droits musicaux d'un compte Instagram, lus par cm avec
# son propre jeton (claude-cloud n'a plus de jeton Instagram direct). Lecture seule, rôle « Lecture seule » suffisant
# (comme GET /videos) ; compte hors du périmètre : 404. Réponses gardées en mémoire (une par processus) pour ne pas
# rappeler Instagram à chaque passage d'une routine.
_IG_AUDIENCE_CACHE: dict[int, tuple[datetime, dict]] = {}
_IG_AUDIENCE_TTL = timedelta(hours=24)
_IG_AUDIENCE_REFRESH_MIN = timedelta(minutes=15)
_IG_COPYRIGHT_CACHE: dict[tuple, tuple[datetime, dict]] = {}
_IG_COPYRIGHT_TTL = timedelta(minutes=10)
# Lectures chez Instagram (réponses pas gardées) par compte : au plus _IG_COPYRIGHT_READS par _IG_COPYRIGHT_WINDOW,
# quels que soient days et media_id (le quota Graph du compte sert aussi aux publications, réponses et messages).
_IG_COPYRIGHT_READS = 6
_IG_COPYRIGHT_WINDOW = timedelta(minutes=10)
_IG_COPYRIGHT_HITS: dict[int, list[datetime]] = {}
# Champ copyright_check_information refusé pour la liste ET pour chaque vidéo d'un compte : plus redemandé pour ce
# compte pendant 24 h (liste lue sans le champ seulement, aucune lecture une à une).
_IG_COPYRIGHT_FIELD_OFF: dict[int, datetime] = {}
_IG_COPYRIGHT_FIELD_OFF_FOR = timedelta(hours=24)


async def _visible_ig_account(db: AsyncSession, user: User, org_id: Optional[int], account_id: int) -> InstagramAccount:
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await _tenant_index(db, tenant)
    acc = next((a for p, a in accounts if p == "instagram" and a.id == account_id), None)
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte Instagram introuvable.")
    return acc


async def _ig_read_error(db: AsyncSession, acc: InstagramAccount, e: "ig.InstagramError") -> Optional[HTTPException]:
    """Jeton refusé -> 409 reconnect_required ; trop de requêtes / panne -> 502 platform_error ; le reste (chiffre
    refusé pour ce compte) -> None : réponse `available: false`."""
    adapter = platforms.get("instagram")
    if e.code == "invalid_token":
        return await adapter.routine_error(db, acc, e, "comments_ig")
    if e.code == "rate_limited" or e.transient:
        return HTTPException(status.HTTP_502_BAD_GATEWAY, {"code": "platform_error", "message": e.describe()})
    return None


def _cache_put(cache: dict, key, value, cap: int = 500) -> None:
    cache[key] = (utcnow(), value)
    if len(cache) > cap:
        cache.pop(next(iter(cache)))


@router.get("/accounts/instagram/{account_id}/audience")
async def instagram_audience(account_id: int, org_id: Optional[int] = Query(None), refresh: bool = False,
                             db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Abonnés en ligne par heure (Instagram `online_followers`, période « lifetime ») : `hours` = {"0".."23": n}
    du dernier jour rendu, heures dans le fuseau `timezone` (America/Los_Angeles, celui d'Instagram) ; `days` = tous
    les jours rendus. Gardé 24 h (`refresh=1` : relu, pas plus d'une fois par 15 min). `available: false` + `reason` :
    `routine` (compte sans jeton), `scope` (permission des statistiques pas donnée : reconnecter), `no_data` (rien
    rendu : moins de 100 abonnés, ou compte trop récent), `unavailable` (+ `message` : refusé par Instagram)."""
    acc = await _visible_ig_account(db, user, org_id, account_id)
    if acc.mode != IG_MODE_API:
        return {"available": False, "reason": "routine", "account_id": acc.id}
    if not ig.has_scope(acc, ig.SCOPE_INSIGHTS):
        return {"available": False, "reason": "scope", "account_id": acc.id}
    now = utcnow()
    hit = _IG_AUDIENCE_CACHE.get(acc.id)
    if hit and now - hit[0] < (_IG_AUDIENCE_REFRESH_MIN if refresh else _IG_AUDIENCE_TTL):
        return hit[1]
    token = await platforms.get("instagram").routine_token(db, acc)
    try:
        data = await ig.online_followers(token, str(acc.ig_user_id))
    except ig.InstagramError as e:
        err = await _ig_read_error(db, acc, e)
        if err is not None:
            raise err
        out = {"available": False, "reason": "unavailable", "message": e.describe(), "account_id": acc.id,
               "updated_at": cm.iso(now)}
        _cache_put(_IG_AUDIENCE_CACHE, acc.id, out)
        return out
    if not data["hours"]:
        out = {"available": False, "reason": "no_data", "account_id": acc.id, "updated_at": cm.iso(now)}
    else:
        out = {"available": True, "account_id": acc.id, "metric": "online_followers",
               "timezone": ig.ONLINE_FOLLOWERS_TZ, "hours": data["hours"], "end_time": data["end_time"],
               "days": data["days"], "updated_at": cm.iso(now)}
    _cache_put(_IG_AUDIENCE_CACHE, acc.id, out)
    return out


@router.get("/accounts/instagram/{account_id}/copyright")
async def instagram_copyright(account_id: int, org_id: Optional[int] = Query(None),
                              days: int = Query(7, ge=1, le=30),
                              media_id: Optional[str] = Query(None, pattern=r"^[0-9]{1,40}$"),
                              db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Contrôle des droits musicaux fait par Instagram (champ `copyright_check_information` de chaque vidéo) : vidéos
    publiées ces `days` derniers jours (100 au plus), ou la seule vidéo `media_id` du compte. Par vidéo : `check_status`
    (statut du contrôle chez Instagram, null si le champ n'est pas rendu : `field_present: false`, pas une alerte),
    `matches_found`, `matches` [{title, author, actions}], `titles`, `actions` (MUTE, BLOCK…), `muted` (son coupé par
    un ayant droit), `blocked` (vidéo bloquée), `field_refused` (champ refusé par Instagram pour cette vidéo : inconnu,
    pas « propre »). `field_refused: true` au niveau de la réponse : Instagram a refusé le champ (liste relue sans lui,
    vidéos relues une à une ; refusé partout : plus redemandé pendant 24 h pour ce compte, `field_off_until`).
    `truncated: true` : plus de 100 vidéos dans la fenêtre, les plus récentes seulement. Archiver une vidéo reste
    impossible par l'API. Gardé 10 min ; au plus 6 lectures chez Instagram par compte et par 10 min (sinon 429
    too_many_requests + Retry-After). `available: false` + `reason: "routine"` pour un compte sans jeton ;
    409 reconnect_required ; 403 permission_pending (permission absente) ; 404 media_not_found (vidéo introuvable) ;
    502 platform_error (trop de requêtes, panne : rien n'est présenté comme « sans le champ »)."""
    acc = await _visible_ig_account(db, user, org_id, account_id)
    if acc.mode != IG_MODE_API:
        return {"available": False, "reason": "routine", "account_id": acc.id, "items": []}
    key = (acc.id, days, media_id)
    now = utcnow()
    hit = _IG_COPYRIGHT_CACHE.get(key)
    if hit and now - hit[0] < _IG_COPYRIGHT_TTL:
        return hit[1]
    recent = [t for t in _IG_COPYRIGHT_HITS.get(acc.id, []) if now - t < _IG_COPYRIGHT_WINDOW]
    if len(recent) >= _IG_COPYRIGHT_READS:
        wait = max(1, int((_IG_COPYRIGHT_WINDOW - (now - recent[0])).total_seconds()) + 1)
        _IG_COPYRIGHT_HITS[acc.id] = recent
        msg = "Trop de contrôles des droits pour ce compte : réessayez dans quelques minutes."
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            {"code": "too_many_requests", "retry_after": wait, "message": msg},
                            headers={"Retry-After": str(wait)})
    _IG_COPYRIGHT_HITS[acc.id] = recent + [now]
    if len(_IG_COPYRIGHT_HITS) > 500:
        _IG_COPYRIGHT_HITS.pop(next(iter(_IG_COPYRIGHT_HITS)))
    off_until = _IG_COPYRIGHT_FIELD_OFF.get(acc.id)
    field_off = off_until is not None and off_until > now
    token = await platforms.get("instagram").routine_token(db, acc)
    refused, truncated = False, False
    try:
        if media_id:
            raw = [await ig.copyright_media(token, media_id)]
            refused = bool(raw[0].get("_field_refused"))
        else:
            got = await ig.copyright_recent(token, str(acc.ig_user_id), now - timedelta(days=days), field_off=field_off)
            raw, refused, truncated = got["media"], got["field_refused"], got["truncated"]
            if got["field_refused_everywhere"] and not field_off:
                _IG_COPYRIGHT_FIELD_OFF[acc.id] = now + _IG_COPYRIGHT_FIELD_OFF_FOR
    except ig.InstagramError as e:
        err = await _ig_read_error(db, acc, e)
        if err is not None:
            raise err
        if e.code == "scope_missing":
            raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "permission_pending", "message": e.describe()})
        if media_id and e.code in ("no_access", "ig_100"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "media_not_found", "message": e.describe()})
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, {"code": "platform_error", "message": e.describe()})
    out = {"available": True, "account_id": acc.id, "days": None if media_id else days, "field_refused": refused,
           "truncated": truncated,
           "items": [ig.copyright_view(m) for m in raw if isinstance(m, dict) and m.get("id")],
           "checked_at": cm.iso(now)}
    if field_off:
        out["field_off_until"] = cm.iso(off_until)
    _cache_put(_IG_COPYRIGHT_CACHE, key, out)
    return out


# Supprimer les données d'un compte déconnecté (services/cm_account_data.py) : aperçu, code, suppression.

class EraseIn(BaseModel):
    posts: Literal["future", "all"] = "future"
    drive: bool = False                     # fichiers rangés par Chapote dans le Drive : à la corbeille
    ticket: Optional[str] = Field(default=None, max_length=2000)
    code: Optional[str] = Field(default=None, max_length=12)


async def _erasable(db: AsyncSession, user: User, platform: str, account_id: int, org_id: Optional[int]):
    tenant = await _tenant(db, user, org_id)
    acc = await cm_account_data.get_disconnected(db, tenant, platform, account_id)
    cm_access.require_owner(tenant, platform, acc, user)
    if acc.revoked_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Déconnectez d'abord ce compte.")
    return acc


@router.get("/accounts/{platform}/{account_id}/erase")
async def erase_preview(platform: PlatformName, account_id: int,
                        posts: Literal["future", "all"] = "future", org_id: Optional[int] = Query(None),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ce que « Supprimer les données » ferait (rien n'est supprimé ici) : publications, groupes, fichiers du Drive."""
    acc = await _erasable(db, user, platform, account_id, org_id)
    return await cm_account_data.preview(db, platform, acc, posts)


@router.post("/accounts/{platform}/{account_id}/erase/code")
async def erase_code(platform: PlatformName, account_id: int,
                     org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    """Code à 6 chiffres par e-mail, exigé pour toute suppression des données (action irréversible)."""
    acc = await _erasable(db, user, platform, account_id, org_id)
    return await cm_account_data.send_code(db, user, platform, acc)


@router.post("/accounts/{platform}/{account_id}/erase")
async def erase_account(platform: PlatformName, account_id: int, body: EraseIn,
                        org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    acc = await _erasable(db, user, platform, account_id, org_id)
    # Action irréversible : toujours confirmée par un code reçu par e-mail (propriétaire du compte seulement).
    await cm_account_data.check_code(user, platform, acc, body.ticket, body.code)
    await cm_debug.record("account.erase", user_id=user.id, platform=platform, account_id=acc.id,
                          org=acc.organization_id, posts=body.posts, drive=body.drive)
    return await cm_account_data.erase(db, platform, acc, body.posts, body.drive, by_user_id=user.id)


def _video_out(v: CmVideo, names: dict) -> dict:
    return {
        "id": v.id, "platform": v.platform, "account_id": v.account_id,
        "account_name": names.get((v.platform, v.account_id)), "external_id": v.external_id,
        "title": v.title, "url": v.url, "thumbnail_url": v.thumbnail_url,
        "published_at": cm.iso(v.published_at), "duration_sec": v.duration_sec,
        "views": v.views, "likes": v.likes, "comments": v.comments, "shares": v.shares, "saves": v.saves,
        # Instagram (Reels) : portée, temps moyen regardé en ms, total des interactions ; null ailleurs ou pas relevé.
        "reach": v.reach, "avg_watch_ms": v.avg_watch_ms, "interactions": v.interactions,
        "via_chapote": v.target_id is not None, "stats_updated_at": cm.iso(v.stats_updated_at),
    }


async def _video_refs(db: AsyncSession, tenant: Tenant, videos) -> dict:
    """{id de la cible: ref du post} des vidéos publiées par cm, seulement pour les posts du périmètre (`ref` d'un post
    d'un autre tiroir jamais montré)."""
    tids = {v.target_id for v in videos if v.target_id}
    if not tids:
        return {}
    rows = (await db.execute(select(CmTarget.id, CmPost.ref).join(CmPost, CmPost.id == CmTarget.post_id)
                             .where(CmTarget.id.in_(tids), tenant.where(CmPost), CmPost.ref.is_not(None)))).all()
    return {tid: ref for tid, ref in rows}


async def _tenant_index(db: AsyncSession, tenant: Tenant, group_id: Optional[int] = None):
    """(comptes du périmètre, noms de TOUS les comptes du tenant), plateformes que le client sait afficher."""
    accounts = cm_clients.accounts(await cm.tenant_accounts(db, tenant))
    names = {(p, a.id): cm.account_name(p, a) for p, a in accounts}
    if group_id is not None:
        accounts = await _in_group(db, tenant, group_id, accounts)
    return _only_account(accounts), names


async def _get_group(db: AsyncSession, tenant: Tenant, group_id: int, *, lock: bool = False) -> CmGroup:
    stmt = select(CmGroup).where(CmGroup.id == group_id, tenant.where(CmGroup))
    if lock:
        stmt = stmt.with_for_update()
    group = (await db.execute(stmt)).scalar_one_or_none()
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    return group


async def _in_group(db: AsyncSession, tenant: Tenant, group_id: int, accounts):
    """Comptes de ce groupe parmi `accounts` ; un groupe du tiroir qui ne m'est pas partagé est introuvable (comme
    GET /groups, qui ne le montre pas)."""
    group = await _get_group(db, tenant, group_id)
    subs = tenant.tenants if getattr(tenant, "multi", False) else [tenant]
    if not any(cm_access._same_tenant(group, t) and cm_access.group_allowed(t, group.id) for t in subs):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    members = set((await db.execute(
        select(CmGroupAccount.platform, CmGroupAccount.account_id).where(CmGroupAccount.group_id == group_id)
    )).all())
    return [(p, a) for p, a in accounts if (p, a.id) in members]


async def _scoped(db: AsyncSession, tenant: Tenant, group_id: Optional[int]):
    """Comptes actifs du tenant, restreints au groupe s'il est donné."""
    accounts = cm_clients.accounts(await cm.tenant_accounts(db, tenant))
    return _only_account(accounts if group_id is None else await _in_group(db, tenant, group_id, accounts))


def _account_filter(model, accounts, platform: Optional[str] = None, account_id: Optional[int] = None):
    from sqlalchemy import and_, false, or_
    conds = []
    for p in platforms.NAMES:
        if platform and p != platform:
            continue
        ids = [a.id for pl, a in accounts if pl == p and (account_id is None or a.id == account_id)]
        if ids:
            conds.append(and_(model.platform == p, model.account_id.in_(ids)))
    return or_(*conds) if conds else false()


VIDEO_SORTS = {"recent": "dt", "views": "int", "likes": "int", "comments": "int", "shares": "int",
               "engagement": "int", "title": "str"}


def _video_sort_key(sort: str, order: str):
    engagement = (func.coalesce(CmVideo.likes, 0) + func.coalesce(CmVideo.comments, 0)
                  + func.coalesce(CmVideo.shares, 0) + func.coalesce(CmVideo.saves, 0))
    col = {"recent": CmVideo.published_at, "views": CmVideo.views, "likes": CmVideo.likes,
           "comments": CmVideo.comments, "shares": CmVideo.shares, "engagement": engagement,
           "title": func.lower(CmVideo.title)}[sort]
    return paging.nulls_last(col, VIDEO_SORTS[sort], order)


@router.get("/videos")
async def list_videos(org_id: Optional[int] = Query(None), platform: Optional[PlatformName] = None,
                      account_id: Optional[int] = None,
                      sort: Literal["recent", "views", "likes", "comments", "shares", "engagement", "title"] = "recent",
                      order: Literal["asc", "desc"] = Query(None),
                      q: Optional[str] = Query(None, max_length=100),
                      group_id: Optional[int] = Query(None), days: Optional[int] = Query(None, ge=1, le=365),
                      external_id: Optional[list[str]] = Query(None),
                      limit: int = Query(50, ge=1, le=200), cursor: Optional[str] = Query(None, max_length=300),
                      response: Response = None, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    """Vidéos relevées : recherche (titre), tri dans les deux sens, pages par curseur (X-Next-Cursor).
    Tout est fait en SQL (index d'expression par tri) : tient sur des millions de vidéos.
    `external_id` : id(s) de la vidéo chez la plateforme (répété ou séparé par des virgules, 200 au plus), pour relire
    les chiffres de vidéos précises sans tout parcourir. Chaque vidéo porte `ref` (référence du post cm qui l'a
    publiée, null sinon)."""
    order = order or ("asc" if sort == "title" else "desc")
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant, group_id)
    key = _video_sort_key(sort, order).label("_k")
    conds = [_account_filter(CmVideo, accounts, platform, account_id)]
    if external_id:
        ids = list(dict.fromkeys(x.strip() for raw in external_id for x in raw.split(",") if x.strip()))
        if len(ids) > 200 or any(len(x) > 200 for x in ids):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "external_id : 200 identifiants au plus.")
        if ids:
            conds.append(CmVideo.external_id.in_(ids))
    if days:
        conds.append(CmVideo.published_at >= utcnow() - timedelta(days=days))
    pattern = paging.like(q)
    if pattern:
        conds.append(CmVideo.title.ilike(pattern, escape="\\"))
    stmt = paging.apply(select(CmVideo, key).where(*conds), key, VIDEO_SORTS[sort], CmVideo.id, order, cursor, limit)
    rows = list((await db.execute(stmt)).all())
    rows = paging.page(response, rows, limit, lambda r: r[1], lambda r: r[0].id, cursor)
    refs = await _video_refs(db, tenant, [v for v, _ in rows])
    return [{**_video_out(v, names), "ref": refs.get(v.target_id)} for v, _ in rows]


def _embed(v: CmVideo) -> Optional[str]:
    """Lecteur officiel de la plateforme (aucune API, aucune donnée envoyée par cm). Plateforme inconnue : lien
    Instagram reconnu dans l'URL (défaut de l'interface, comme Threads et Facebook)."""
    return (platforms.find(v.platform) or _IG).embed_url(v)


@router.get("/videos/{video_id}/sheet")
async def video_sheet(video_id: int, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Fiche d'une vidéo : la même vidéo sur chaque plateforme (publiée ensemble depuis Chapote),
    chiffres par plateforme et au total, lecteurs intégrés, vidéo source et dossier Drive."""
    from src.models.cm import CmAsset, CmComment, CmSource
    from src.services import cm_library as lib
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant)
    allowed = {(p, a.id) for p, a in accounts}
    v = await db.get(CmVideo, video_id)
    if v is None or (v.platform, v.account_id) not in allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
    post, siblings = None, [v]
    if v.target_id:
        t = await db.get(CmTarget, v.target_id)
        post = await db.get(CmPost, t.post_id) if t else None
        if post:
            tids = select(CmTarget.id).where(CmTarget.post_id == post.id)
            siblings = [x for x in (await db.execute(select(CmVideo).where(CmVideo.target_id.in_(tids))
                                                     .order_by(CmVideo.platform))).scalars()
                        if (x.platform, x.account_id) in allowed] or [v]
    keys = [(x.platform, x.account_id, x.external_id) for x in siblings]
    counts = {(p, a, m): n for p, a, m, n in (await db.execute(
        select(CmComment.platform, CmComment.account_id, CmComment.media_id, func.count())
        .where(tuple_(CmComment.platform, CmComment.account_id, CmComment.media_id).in_(keys))
        .group_by(CmComment.platform, CmComment.account_id, CmComment.media_id))).all()}
    refs = await _video_refs(db, tenant, siblings)
    rows = [{**_video_out(x, names), "ref": refs.get(x.target_id), "embed": _embed(x),
             "comments_stored": counts.get((x.platform, x.account_id, x.external_id), 0)} for x in siblings]
    total = {f: (sum(getattr(x, f) or 0 for x in siblings) if any(getattr(x, f) is not None for x in siblings) else None)
             for f in ("views", "likes", "comments", "shares", "saves", "reach", "interactions")}
    asset = None
    if post and post.asset_id:
        a = await db.get(CmAsset, post.asset_id)
        src = await db.get(CmSource, a.source_id) if a else None
        if a and src and src.revoked_at is None and cm_access.group_allowed(tenant, src.group_id):
            asset = lib.asset_out(a, src)
    return {"id": v.id, "title": (post.title if post else None) or v.title, "caption": post.caption if post else None,
            "post_id": post.id if post else None, "videos": rows, "totals": total, "asset": asset}


# Analytics YouTube d'une vidéo (yt-analytics.readonly) : gardés 30 min en mémoire (chiffres consolidés avec
# ~2 jours de retard, inutile de les relire à chaque ouverture de la fiche).
_YT_ANALYTICS_CACHE: dict[int, tuple[datetime, dict]] = {}
_YT_ANALYTICS_TTL = timedelta(minutes=30)


@router.get("/videos/{video_id}/analytics")
async def video_analytics(video_id: int, org_id: Optional[int] = Query(None), refresh: bool = False,
                          db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Chiffres privés d'une vidéo YouTube de nos chaînes : durée moyenne regardée, part regardée, minutes vues,
    abonnés gagnés, courbe de rétention (et comparée aux vidéos de même durée), sources de trafic.
    `available: false` + `reason` : `not_youtube`, `disabled` (permission pas encore demandée par cm), `scope`
    (chaîne à reconnecter pour donner la permission), `reconnect`, `error`."""
    from src.models.youtube import YouTubeAccount
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await _tenant_index(db, tenant)
    v = await db.get(CmVideo, video_id)
    if v is None or (v.platform, v.account_id) not in {(p, a.id) for p, a in accounts}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
    if v.platform != "youtube":
        return {"available": False, "reason": "not_youtube"}
    acc = await db.get(YouTubeAccount, v.account_id)
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chaîne introuvable")
    if not yt.has_scope(acc, yt.SCOPE_ANALYTICS):
        return {"available": False, "reason": "scope" if yt.analytics_requested() else "disabled"}
    now = utcnow()
    hit = _YT_ANALYTICS_CACHE.get(v.id)
    if hit and not refresh and now - hit[0] < _YT_ANALYTICS_TTL:
        return hit[1]
    start = (v.published_at or now - timedelta(days=365)).date().isoformat()
    try:
        token = await yt.valid_access_token(db, acc)
        data = await yt.video_analytics(token, v.external_id, start, now.date().isoformat())
    except yt.ReconnectRequired:
        return {"available": False, "reason": "reconnect"}
    except yt.YouTubeError as e:
        if e.code in ("insufficientPermissions", "forbidden", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"):
            return {"available": False, "reason": "scope"}
        logger.info("Analytics YouTube indisponibles pour la vidéo %s : %s %s", v.id, e.code, e)
        return {"available": False, "reason": "error", "message": e.describe()}
    out = {"available": True, "video_id": v.external_id, "period": {"start": start, "end": now.date().isoformat()},
           "duration_sec": v.duration_sec, "updated_at": cm.iso(now), **data}
    _YT_ANALYTICS_CACHE[v.id] = (now, out)
    if len(_YT_ANALYTICS_CACHE) > 500:
        _YT_ANALYTICS_CACHE.pop(next(iter(_YT_ANALYTICS_CACHE)))
    return out


async def _daily_series(db: AsyncSession, accounts, since, until) -> list[dict]:
    """Série jour par jour (du `since` au `until` inclus) : dernière valeur connue de
    chaque compte (report des jours sans relevé), totalisée et par plateforme.
    `views_gained` / `followers_gained` : gain du jour, calculé compte par compte.
    - Jour couvert par un export TikTok Studio importé (CmExportDay) : le chiffre DU JOUR de l'export (vues du jour,
      écart d'abonnés), le plus juste, même si le relevé de l'API de ce jour-là a échoué.
    - Sinon : valeur du jour moins celle de la veille ; un compte qui apparaît ce jour-là (pas de valeur la veille),
      ou qui passe des chiffres d'un export à ceux de l'API (base différente), n'y compte pas, sinon tout son
      historique passerait pour un pic.
    Un jour sans vrai relevé (aucune ligne, relevé en échec, ou chiffre d'un export simplement repris d'un jour
    précédent) n'a pas de gain : inconnu, pas zéro ; le relevé suivant porte tout l'écart. Vues jamais négatives
    (vidéo supprimée) ; abonnés oui (désabonnements)."""
    lo = since - timedelta(days=7)
    stats = (await db.execute(
        select(CmAccountStat).where(_account_filter(CmAccountStat, accounts), CmAccountStat.day <= until)
        .where(CmAccountStat.day >= lo)
        .order_by(CmAccountStat.day)
    )).scalars().all()
    exported = (await db.execute(
        select(CmExportDay).where(_account_filter(CmExportDay, accounts), CmExportDay.day <= until,
                                  CmExportDay.day >= lo)
    )).scalars().all()
    by_account: dict = {}
    for s in stats:
        by_account.setdefault((s.platform, s.account_id), {})[s.day] = s
    # Un export couvre un an : les jours d'avant la création du compte (tout à zéro) ne comptent pas
    # (même règle que cm_exports._fill_snapshots).
    started = dict(((p, a), d) for p, a, d in (await db.execute(
        select(CmExportDay.platform, CmExportDay.account_id, func.min(CmExportDay.day))
        .where(_account_filter(CmExportDay, accounts), CmExportDay.day <= until,
               or_(CmExportDay.views > 0, CmExportDay.likes > 0, CmExportDay.profile_views > 0,
                   CmExportDay.followers.is_not(None)))
        .group_by(CmExportDay.platform, CmExportDay.account_id)
    )).all())
    export_days: dict = {}
    for e in exported:
        first = started.get((e.platform, e.account_id))
        if first is not None and e.day >= first:
            export_days.setdefault((e.platform, e.account_id), {})[e.day] = e
    # Chiffre du jour de l'export, par champ de la série.
    export_gain = {"views": "views", "followers": "followers_gained"}
    series = []
    last_known: dict = {}
    # Report des valeurs relevées juste avant `since` (jusqu'à 7 jours).
    for key, per_day in by_account.items():
        before = [d for d in per_day if d < since and (per_day[d].views is not None or per_day[d].followers is not None)]
        if before:
            last_known[key] = per_day[max(before)]
    fields = ("views", "followers")
    keys = set(by_account) | set(export_days)
    day = since
    while day <= until:
        point = {"day": day.isoformat(), **{f: None for f in fields}, **{f"{f}_gained": None for f in fields},
                 "by_platform": {}}
        for key in keys:
            per_day = by_account.get(key, {})
            prev = last_known.get(key)
            row = per_day.get(day)
            exp = export_days.get(key, {}).get(day)
            has_values = row is not None and (row.views is not None or row.followers is not None)
            # Relevé en échec sans export de ce jour : chiffres repris, pas mesurés.
            fresh = has_values and (exp is not None or not (row.source == STATS_EXPORT and row.error))
            if fresh:
                last_known[key] = row
            s = last_known.get(key)
            if s is None and exp is None:
                continue
            bp = point["by_platform"].setdefault(
                key[0], {**{f: None for f in fields}, **{f"{f}_gained": None for f in fields}})
            for field in fields:
                v = getattr(s, field) if s is not None else None
                if v is not None:
                    point[field] = (point[field] or 0) + v
                    bp[field] = (bp[field] or 0) + v
                gain = getattr(exp, export_gain[field]) if exp is not None else None
                if gain is not None:
                    gain = gain if field == "followers" else max(0, gain)
                elif fresh and exp is None and v is not None:
                    before = getattr(prev, field) if prev is not None else None
                    if before is None:
                        continue                                  # le compte apparaît : pas un gain
                    if row.source != STATS_EXPORT and prev.source == STATS_EXPORT:
                        continue                                  # export → API : pas la même base
                    if row.source == STATS_EXPORT and v == before:
                        continue                                  # chiffre d'un export repris tel quel
                    gain = v - before if field == "followers" else max(0, v - before)
                if gain is not None:
                    point[f"{field}_gained"] = (point[f"{field}_gained"] or 0) + gain
                    bp[f"{field}_gained"] = (bp[f"{field}_gained"] or 0) + gain
        series.append(point)
        day += timedelta(days=1)
    await _add_posts(db, accounts, since, until, series)
    return series


async def _add_posts(db: AsyncSession, accounts, since, until, series: list[dict]) -> None:
    """Vidéos publiées : `posts_gained` = vidéos mises en ligne ce jour-là (jour UTC de `published_at`, toutes les
    vidéos relevées du compte, passées par Chapote ou non), `posts` = cumul depuis le début de la série. Une
    plateforme sans aucune vidéo sur la période n'apparaît pas (pas de ligne plate à zéro)."""
    day_col = func.date(CmVideo.published_at)
    rows = (await db.execute(
        select(CmVideo.platform, day_col, func.count(CmVideo.id))
        .where(_account_filter(CmVideo, accounts), CmVideo.published_at.is_not(None),
               CmVideo.published_at >= datetime.combine(since, datetime.min.time()),
               CmVideo.published_at < datetime.combine(until + timedelta(days=1), datetime.min.time()))
        .group_by(CmVideo.platform, day_col)
    )).all()
    counts: dict = {}
    for platform, d, n in rows:
        counts.setdefault(platform, {})[d if isinstance(d, date) else date.fromisoformat(str(d))] = int(n)
    running = {p: 0 for p in counts}
    for point in series:
        d = date.fromisoformat(point["day"])
        point["posts"] = point["posts_gained"] = None
        for platform, per_day in counts.items():
            n = per_day.get(d, 0)
            running[platform] += n
            bp = point["by_platform"].setdefault(platform, {
                **{f: None for f in ("views", "followers")}, **{f"{f}_gained": None for f in ("views", "followers")}})
            bp["posts_gained"], bp["posts"] = n, running[platform]
            point["posts_gained"] = (point["posts_gained"] or 0) + n
            point["posts"] = (point["posts"] or 0) + running[platform]


def _gained(series: list[dict], field: str) -> Optional[int]:
    """Gain sur la période : gains des jours après le premier (celui du 1er jour se rapporte à la veille)."""
    gains = [pt[f"{field}_gained"] for pt in series[1:] if pt[f"{field}_gained"] is not None]
    return sum(gains) if gains else None


@router.get("/overview")
async def overview(org_id: Optional[int] = Query(None), days: int = Query(30, ge=7, le=365),
                   group_id: Optional[int] = Query(None),
                   db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Tableau de bord : totaux, évolution jour par jour, comptes, vidéos phares, à venir."""
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant, group_id)
    since = utcnow().date() - timedelta(days=days)
    series = await _daily_series(db, accounts, since, utcnow().date())

    account_rows = []
    bulk = await _latest_stats_bulk(db, accounts, min(days, 90))
    for p, a in accounts:
        stat, previous = bulk.get((p, a.id), (None, None))
        account_rows.append(cm.account_view(p, a, stat, previous if previous is not stat else None))

    def total(field):
        vals = [r["stats"][field] for r in account_rows if r["stats"] and r["stats"][field] is not None]
        return sum(vals) if vals else None

    top = (await db.execute(
        select(CmVideo).where(_account_filter(CmVideo, accounts),
                              CmVideo.published_at >= datetime.combine(since, datetime.min.time()))
        .order_by(CmVideo.views.desc().nulls_last()).limit(6)
    )).scalars().all()
    upcoming = (await db.execute(
        select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(tenant.where(CmPost), _account_filter(CmTarget, accounts), CmTarget.status.in_((T_SCHEDULED, T_AWAITING_ROUTINE)))
    )).scalar() or 0
    published = (await db.execute(
        select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(tenant.where(CmPost), _account_filter(CmTarget, accounts), CmTarget.status == T_PUBLISHED,
               CmTarget.published_at >= datetime.combine(since, datetime.min.time()))
    )).scalar() or 0
    failed = (await db.execute(
        select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(tenant.where(CmPost), _account_filter(CmTarget, accounts), CmTarget.status == T_FAILED,
               CmTarget.updated_at >= utcnow() - timedelta(days=7))
    )).scalar() or 0
    total_views = total("views")
    return {
        "days": days,
        "totals": {
            "views": total_views, "followers": total("followers"), "likes": total("likes"),
            # Somme des gains du jour (compte par compte) sur la période : un compte ajouté en cours de route
            # n'y apporte pas tout son historique.
            "views_gained": _gained(series, "views"),
            "followers_gained": _gained(series, "followers"),
            "accounts": len(accounts), "upcoming": upcoming, "published": published, "failed_recent": failed,
        },
        "series": series,
        "accounts": account_rows,
        "top_videos": [_video_out(v, names) for v in top],
    }


# --------------------------------------------------------------------------
# Groupes de comptes : un groupe réunit plusieurs comptes (toutes plateformes),
# un compte peut appartenir à plusieurs groupes. Filtre partout (?group_id=).
# --------------------------------------------------------------------------

MAX_GROUPS = 50
MAX_GROUP_ACCOUNTS = 200
GROUP_COLORS = ("blue", "orange", "green", "purple", "pink", "teal", "amber", "slate", "red", "indigo", "cyan", "lime", "rose", "sky", "emerald", "brown")


class GroupAccountIn(BaseModel):
    platform: PlatformName
    account_id: int


GROUP_DESCRIPTION_MAX = 500
GROUP_AVATAR_MAX_BYTES = 2 * 1024 * 1024


class GroupIn(BaseModel):
    org_id: Optional[int] = None
    # Sans nom, un groupe créé depuis un seul compte prend le nom de ce compte.
    name: Optional[str] = Field(default=None, max_length=60)
    color: Optional[Literal["blue", "orange", "green", "purple", "pink", "teal", "amber", "slate", "red", "indigo", "cyan", "lime", "rose", "sky", "emerald", "brown"]] = None
    accounts: list[GroupAccountIn] = Field(default_factory=list, max_length=MAX_GROUP_ACCOUNTS)
    # Ancien champ : une photo se donne en envoyant une image (PUT /groups/{id}/avatar) ; une adresse est refusée.
    avatar_url: Optional[str] = Field(default=None, max_length=2000)
    description: Optional[str] = Field(default=None, max_length=GROUP_DESCRIPTION_MAX)


class GroupPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    color: Optional[Literal["blue", "orange", "green", "purple", "pink", "teal", "amber", "slate", "red", "indigo", "cyan", "lime", "rose", "sky", "emerald", "brown"]] = None
    accounts: Optional[list[GroupAccountIn]] = Field(default=None, max_length=MAX_GROUP_ACCOUNTS)
    # Photo : null efface l'image envoyée (les interfaces montrent alors celle du premier compte) ; une adresse est
    # refusée (envoyer une image : PUT /groups/{id}/avatar). Description : 500 caractères au plus (vide ou null : aucune).
    avatar_url: Optional[str] = Field(default=None, max_length=2000)
    description: Optional[str] = Field(default=None, max_length=GROUP_DESCRIPTION_MAX)


async def _groups_out(db: AsyncSession, tenant: Tenant, groups: list[CmGroup]) -> list[dict]:
    active = {(p, a.id) for p, a in cm_clients.accounts(await cm.tenant_accounts(db, tenant))}
    gone = {(p, a.id) for p, a in cm_clients.accounts(await cm_account_data.disconnected_accounts(db, tenant))}
    members: dict[int, list[dict]] = {}
    asleep: dict[int, list[dict]] = {}
    if groups:
        rows = (await db.execute(
            select(CmGroupAccount).where(CmGroupAccount.group_id.in_([g.id for g in groups]))
            .order_by(CmGroupAccount.id)
        )).scalars().all()
        for m in rows:
            if (m.platform, m.account_id) in active:
                members.setdefault(m.group_id, []).append({"platform": m.platform, "id": m.account_id})
            elif (m.platform, m.account_id) in gone:
                # Déconnecté mais gardé : toujours membre (il revient tel quel s'il est reconnecté), à part pour que
                # rien ne publie dessus ; « Supprimer les données » l'en retire.
                asleep.setdefault(m.group_id, []).append({"platform": m.platform, "id": m.account_id})
    owners: dict = {}
    for g in groups:
        if g.owner_user_id and g.owner_user_id not in owners:
            owners[g.owner_user_id] = cm_share_display_name(await db.get(User, g.owner_user_id))
    uid = getattr(tenant, "user_id", None)
    return [{"id": g.id, "org_id": cm_access.space_of(g, uid), "name": g.name, "color": g.color,
             "avatar_url": g.avatar_url, "description": g.description,
             "mine": g.owner_user_id is not None and g.owner_user_id == uid,
             "owner_name": owners.get(g.owner_user_id), "accounts": members.get(g.id, []),
             "disconnected_accounts": asleep.get(g.id, []),
             "created_at": cm.iso(g.created_at), **_group_rights(tenant, g)} for g in groups]


def _group_rights(tenant: Tenant, g: CmGroup) -> dict:
    """Mon rôle sur le groupe et ce que je peux y faire (renommer / supprimer : créateur = administrateur de l'espace)."""
    t = next((x for x in tenant.tenants if cm_access._same_tenant(g, x)), None) if getattr(tenant, "multi", False) else tenant
    role = cm_access.role_for_group(t, g.id) if t is not None else "viewer"
    return {"my_role": role, "can_share": role == "admin", "can_rename": t is not None and t.cm_role == "admin"}


async def _validate_members(db: AsyncSession, tenant: Tenant, accounts: list[GroupAccountIn]) -> list[tuple[str, int]]:
    """Comptes demandés, dédoublonnés ; 404 si l'un n'est pas un compte actif du tenant."""
    active = {(p, a.id) for p, a in await cm.tenant_accounts(db, tenant)}
    wanted: list[tuple[str, int]] = []
    for a in accounts:
        key = (a.platform, a.account_id)
        if key not in active:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{platforms.get(a.platform).account_label} introuvable.")
        if key not in wanted:
            wanted.append(key)
    return wanted


async def _set_members(db: AsyncSession, group: CmGroup, wanted: list[tuple[str, int]]) -> None:
    current = (await db.execute(select(CmGroupAccount).where(CmGroupAccount.group_id == group.id))).scalars().all()
    gone = set()
    for p, model in ((a.name, a.model) for a in platforms.ALL):
        ids = [m.account_id for m in current if m.platform == p]
        if ids:
            gone |= {(p, i) for i in (await db.execute(select(model.id).where(
                model.id.in_(ids), model.revoked_at.is_not(None)))).scalars()}
    for m in current:
        # Un compte déconnecté reste dans ses groupes (les écrans ne le proposent pas : il n'est jamais retiré
        # par une liste qui ne le contient pas) ; « Supprimer les données » l'en retire.
        if (m.platform, m.account_id) not in wanted and (m.platform, m.account_id) not in gone:
            await db.delete(m)
    have = {(m.platform, m.account_id) for m in current}
    for p, aid in wanted:
        if (p, aid) not in have:
            db.add(CmGroupAccount(group_id=group.id, platform=p, account_id=aid))


def _group_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Donnez un nom au groupe.")
    return name


def _group_description(text: Optional[str]) -> Optional[str]:
    text = (text or "").strip()
    return text or None


AVATAR_BY_URL = "Photo du groupe : envoyez une image. Sans image, le groupe montre la photo de son premier compte."


def _refuse_avatar_url(url: Optional[str]) -> None:
    """La photo d'un groupe n'est jamais une adresse : seulement une image envoyée (PUT …/avatar), sinon aucune (les
    interfaces montrent alors la photo ACTUELLE du premier compte). Une adresse recopiée d'une plateforme (photos
    signées Instagram, TikTok) expire, et une adresse quelconque serait chargée par l'app de chaque invité, et par
    quiconque ouvre un lien d'invitation : son serveur apprendrait leur adresse IP et l'heure d'ouverture."""
    if url:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, AVATAR_BY_URL)


def _image_type(data: bytes) -> Optional[str]:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return cm.image_kind(data)


@router.get("/groups")
async def list_groups(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    return await _groups_out(db, tenant, await _visible_groups(db, tenant))


async def _visible_groups(db: AsyncSession, tenant: Tenant) -> list[CmGroup]:
    """Groupes que cette personne voit (GET /groups, tableau « Par groupe » de /stats)."""
    groups = (await db.execute(
        select(CmGroup).where(tenant.where(CmGroup)).order_by(func.lower(CmGroup.name), CmGroup.id)
    )).scalars().all()
    if getattr(tenant, "multi", False):      # périmètre combiné : les groupes permis dans chaque espace
        return [g for g in groups if any(cm_access._same_tenant(g, t) and cm_access.group_allowed(t, g.id)
                                         for t in tenant.tenants)]
    return [g for g in groups if cm_access.group_allowed(tenant, g.id)]


@router.post("/groups")
async def create_group(body: GroupIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Nouveau groupe dans mon tiroir. Sans nom, créé depuis un seul compte : le nom de ce compte. Pas de photo ici
    (PUT …/avatar ensuite) : sans photo envoyée, les interfaces montrent celle du premier compte."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    count = (await db.execute(select(func.count()).select_from(CmGroup).where(tenant.where(CmGroup)))).scalar() or 0
    if count >= MAX_GROUPS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{MAX_GROUPS} groupes au plus.")
    wanted = await _validate_members(db, tenant, body.accounts)
    raw = body.name or ""
    if not raw.strip() and len(wanted) == 1:
        p, aid = wanted[0]
        raw = cm.account_name(p, await db.get(platforms.get(p).model, aid)) or ""
    name = _group_name(raw)[:60]
    _refuse_avatar_url(body.avatar_url)
    group = CmGroup(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id,
                    name=name, color=body.color or GROUP_COLORS[count % len(GROUP_COLORS)],
                    description=_group_description(body.description))
    db.add(group)
    await db.flush()
    await _set_members(db, group, wanted)
    await db.commit()
    return (await _groups_out(db, tenant, [group]))[0]


@router.patch("/groups/{group_id}")
async def update_group(group_id: int, body: GroupPatch, org_id: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Administrateur de l'espace : tout. Admin d'un groupe partagé : ses comptes seulement (y ajouter les siens,
    en retirer) ; le nom et la couleur restent au créateur du groupe."""
    tenant = await _tenant(db, user, org_id)
    creator = tenant.cm_role == "admin"
    if not creator and not (cm_access.group_allowed(tenant, group_id) and cm_access.role_for_group(tenant, group_id) == "admin"):
        cm_access.require(tenant, "admin")
    group = await _get_group(db, tenant, group_id, lock=True)
    sent = body.model_fields_set
    if not creator and (body.name is not None or body.color is not None):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul le créateur du groupe peut le renommer ou changer sa couleur.")
    if not creator and ({"avatar_url", "description"} & sent):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul le créateur du groupe peut changer sa photo ou sa description.")
    name = _group_name(body.name) if body.name is not None else None
    wanted = await _validate_members(db, tenant, body.accounts) if body.accounts is not None else None
    if wanted is not None and not creator:
        current = await cm_access._group_accounts(db, group.id)
        for p, aid in wanted:
            acc = await db.get(platforms.get(p).model, aid)
            if (p, aid) not in current and getattr(acc, "connected_by_user_id", None) != user.id:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous ne pouvez ajouter au groupe que vos propres comptes.")
    if name is not None:
        group.name = name
    if body.color is not None:
        group.color = body.color
    if wanted is not None:
        await _set_members(db, group, wanted)
    if "description" in sent:
        group.description = _group_description(body.description)
    if "avatar_url" in sent and body.avatar_url != group.avatar_url:
        # null : retour à la photo du premier compte (rien de gardé ici) ; l'image envoyée avant est effacée. Renvoyer
        # l'adresse actuelle ne change rien ; toute autre adresse est refusée.
        _refuse_avatar_url(body.avatar_url)
        cm_group_avatars.remove(group.id)
        group.avatar_url = None
    group.updated_at = utcnow()
    await db.commit()
    return (await _groups_out(db, tenant, [group]))[0]


async def _group_for_avatar(db: AsyncSession, user: User, group_id: int) -> tuple[CmGroup, Tenant]:
    """Même contrôle d'accès que le groupe : mon groupe, ou un groupe qu'on m'a partagé ; sinon 404."""
    g = await db.get(CmGroup, group_id)
    tenant = await cm_access._tenant_for_group(db, user, g) if g is not None else None
    if tenant is None or not cm_access.group_allowed(tenant, g.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    return g, tenant


@router.put("/groups/{group_id}/avatar")
async def upload_group_avatar(group_id: int, request: Request, db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_cm_user)):
    """Photo du groupe envoyée par son créateur (corps = l'image : PNG, JPEG ou WebP, 2 Mo au plus)."""
    g, tenant = await _group_for_avatar(db, user, group_id)
    if not _group_rights(tenant, g)["can_rename"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul le créateur du groupe peut changer sa photo ou sa description.")
    data = await request.body()
    if not data or len(data) > GROUP_AVATAR_MAX_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Photo du groupe : image PNG, JPEG ou WebP de 2 Mo au plus.")
    kind = _image_type(data)
    if kind is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Photo du groupe : seules les images PNG, JPEG ou WebP sont acceptées.")
    cm_group_avatars.remove(g.id)
    path = cm_group_avatars.directory() / f"{g.id}.{kind}"
    with open(path, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)
    g.avatar_url = f"/api/cm/groups/{g.id}/avatar?v={uuid.uuid4().hex[:12]}"
    g.updated_at = utcnow()
    await db.commit()
    return (await _groups_out(db, tenant, [g]))[0]


async def _invited_to(db: AsyncSession, user: User, group_id: int, token: Optional[str]) -> Optional[CmGroup]:
    """Groupe que je ne vois pas encore mais auquel on m'invite : invitation en attente à mon adresse, ou lien
    d'invitation valide de ce groupe (`token`). Sinon None."""
    from src.routers.cm_invite_links import link_allows
    g = await db.get(CmGroup, group_id)
    if g is None:
        return None
    if await link_allows(db, token, g.id):
        return g
    pending = (await db.execute(select(CmGroupShare.id).where(
        CmGroupShare.group_id == g.id, CmGroupShare.status == "pending",
        CmGroupShare.email == (user.email or "").lower()).limit(1))).scalar_one_or_none()
    return g if pending is not None else None


@router.get("/groups/{group_id}/avatar")
async def group_avatar(group_id: int, t: Optional[str] = Query(None, max_length=100), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    """Image envoyée pour la photo du groupe (404 si le groupe n'en a pas). Même contrôle d'accès que le groupe ; une
    personne invitée la voit aussi (invitation en attente à son adresse, ou `t` : jeton d'un lien d'invitation)."""
    try:
        g, _ = await _group_for_avatar(db, user, group_id)
    except HTTPException:
        g = await _invited_to(db, user, group_id, t)
        if g is None:
            raise
    for ext, mime in cm_group_avatars.TYPES.items():
        path = cm_group_avatars.directory() / f"{g.id}.{ext}"
        if (g.avatar_url or "").startswith(f"/api/cm/groups/{g.id}/avatar") and path.exists():
            return FileResponse(str(path), media_type=mime, headers={"Cache-Control": "private, max-age=86400"})
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de photo envoyée pour ce groupe.")


class GroupAddIn(BaseModel):
    """Un groupe existant (`group_id`) OU un nouveau groupe (`group_name`), et les comptes à y ajouter."""
    group_id: Optional[int] = None
    group_name: Optional[str] = Field(default=None, max_length=60)
    accounts: list[GroupAccountIn] = Field(min_length=1, max_length=MAX_GROUP_ACCOUNTS)


@router.post("/groups/add-accounts")
async def add_accounts_to_group(body: GroupAddIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                                user: User = Depends(get_cm_user)):
    """« Ajouter à un groupe » en lot (page Comptes, à partir de 50 comptes) : un seul appel, une seule transaction,
    un résultat par compte au lieu d'un refus global (PATCH /groups/{id} remplace toute la liste et refuse tout si un
    seul compte ne va pas). Mêmes droits que PATCH : l'administrateur de l'espace ajoute n'importe lequel de ses
    comptes ; l'admin d'un groupe partagé, seulement ceux qu'il a connectés ; créer un groupe reste à
    l'administrateur de l'espace. Résultats : added ; already (déjà dans le groupe : rien ne change, l'appel peut être
    rejoué) ; not_yours (compte d'un autre, pour un admin de groupe) ; not_found (pas un compte actif visible de cet
    espace : autre propriétaire, déconnecté) ; full (le groupe a déjà MAX_GROUP_ACCOUNTS comptes)."""
    if (body.group_id is None) == (body.group_name is None):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez un groupe, ou donnez un nom au nouveau groupe.")
    tenant = await _tenant(db, user, org_id)
    creator = tenant.cm_role == "admin"
    created = False
    if body.group_id is not None:
        if not creator and not (cm_access.group_allowed(tenant, body.group_id)
                                and cm_access.role_for_group(tenant, body.group_id) == "admin"):
            cm_access.require(tenant, "admin")
        group = await _get_group(db, tenant, body.group_id, lock=True)
    else:
        cm_access.require(tenant, "admin")
        name = _group_name(body.group_name or "")
        count = (await db.execute(select(func.count()).select_from(CmGroup).where(tenant.where(CmGroup)))).scalar() or 0
        if count >= MAX_GROUPS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{MAX_GROUPS} groupes au plus.")
        group = CmGroup(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id,
                        name=name, color=GROUP_COLORS[count % len(GROUP_COLORS)])
        db.add(group)
        await db.flush()
        created = True
    active = {(p, a.id): a for p, a in await cm.tenant_accounts(db, tenant)}
    current = await cm_access._group_accounts(db, group.id)
    size = len(current & set(active))             # comptes déconnectés : ne comptent pas (comme GET /groups)
    results: list[dict] = []
    seen: set = set()
    for item in body.accounts:
        key = (item.platform, item.account_id)
        if key in seen:
            continue
        seen.add(key)
        acc = active.get(key)
        if acc is None:
            state = "not_found"
        elif key in current:
            state = "already"
        elif not creator and getattr(acc, "connected_by_user_id", None) != user.id:
            state = "not_yours"
        elif size >= MAX_GROUP_ACCOUNTS:
            state = "full"
        else:
            db.add(CmGroupAccount(group_id=group.id, platform=item.platform, account_id=item.account_id))
            current.add(key)
            size += 1
            state = "added"
        results.append({"platform": item.platform, "account_id": item.account_id, "status": state})
    counts = {s: sum(1 for r in results if r["status"] == s) for s in ("added", "already", "not_yours", "not_found", "full")}
    if counts["added"] or created:
        group.updated_at = utcnow()
    await db.commit()
    return {"group": (await _groups_out(db, tenant, [group]))[0], "created": created, "results": results, "counts": counts}


@router.delete("/groups/{group_id}")
async def delete_group(group_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    """Supprime le groupe seulement : les comptes et leurs publications restent."""
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    group = await _get_group(db, tenant, group_id, lock=True)
    from src.services import cm_flags
    await cm_flags.drop_group(db, group)        # étiquettes qui visaient ce groupe
    await db.delete(group)
    await db.commit()
    cm_group_avatars.remove(group_id)
    return {"ok": True}


# --------------------------------------------------------------------------
# Calendrier (rétrospective + planning) et statistiques détaillées
# --------------------------------------------------------------------------

CALENDAR_MAX_DAYS = 120
CALENDAR_SEARCH_DAYS = 550             # recherche : environ un an en arrière et quelques mois devant
# Chiffres que chaque plateforme fournit réellement par vidéo (API officielles) : {"tiktok": [...], ...}, ordre du
# registre. Chaque plateforme déclare stats_metrics (vide : aucun chiffre lisible) : GET /stats lit METRICS[p] pour
# chaque compte du périmètre.
METRICS = {a.name: list(a.stats_metrics) for a in platforms.ALL if a.stats_metrics is not None}


@router.get("/calendar")
async def calendar(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                   start: Optional[datetime] = None, end: Optional[datetime] = None,
                   q: Optional[str] = Query(None, max_length=100), predictions: bool = False,
                   db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Calendrier : vidéos réellement publiées sur les comptes (relevées chez TikTok,
    YouTube et Instagram, publiées ou non depuis Chapote, avec leurs chiffres),
    publications Chapote programmées, et évolution des abonnés jour par jour.
    `q` : recherche dans les titres et légendes (en SQL), sur une période jusqu'à CALENDAR_SEARCH_DAYS.
    `predictions=1` : chaque élément qui a une prévision porte `forecast` (KPI prédictifs et réel,
    services/cm_predictions.py ; lecture seule, écrite par les routines ou le MCP)."""
    tenant = await _tenant(db, user, org_id)
    now = utcnow()
    start = cm.to_utc_naive(start) or now - timedelta(days=30)
    end = cm.to_utc_naive(end) or now + timedelta(days=30)
    pattern = paging.like(q)
    if end <= start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Période invalide.")
    if end - start > timedelta(days=CALENDAR_SEARCH_DAYS if pattern else CALENDAR_MAX_DAYS):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Période de {CALENDAR_MAX_DAYS} jours au plus.")
    accounts, names = await _tenant_index(db, tenant, group_id)

    videos = (await db.execute(
        select(CmVideo).where(_account_filter(CmVideo, accounts), CmVideo.published_at >= start,
                              CmVideo.published_at < end,
                              *([CmVideo.title.ilike(pattern, escape="\\")] if pattern else []))
        .order_by(CmVideo.published_at).limit(1000)
    )).scalars().all()
    seen = {(v.platform, v.account_id, v.external_id) for v in videos}
    # Regroupement : la même vidéo sur plusieurs plateformes = une ligne (même publication cm, sinon
    # même titre le même jour pour les vidéos publiées ailleurs).
    tids = [v.target_id for v in videos if v.target_id]
    post_of = dict((await db.execute(select(CmTarget.id, CmTarget.post_id).where(CmTarget.id.in_(tids)))).all()) if tids else {}
    # Versions d'essai Instagram : sur la ligne de leur publication principale.
    main_of = dict((await db.execute(select(CmPost.id, CmPost.variant_of).where(
        CmPost.id.in_(set(post_of.values())), CmPost.variant_of.is_not(None)))).all()) if post_of else {}
    # Nature de la publication Chapote d'une vidéo relevée (image, texte, carrousel : jamais d'icône vidéo).
    kind_of = {pid: (kind or POST_KIND_VIDEO, len(items or []) or None) for pid, kind, items in (await db.execute(
        select(CmPost.id, CmPost.kind, CmPost.items).where(CmPost.id.in_(set(post_of.values()))))).all()} if post_of else {}
    kind_by_target = {tid: kind_of[pid] for tid, pid in post_of.items() if pid in kind_of}
    post_of = {tid: main_of.get(pid, pid) for tid, pid in post_of.items()}

    def video_group(v: CmVideo) -> str:
        if v.target_id and post_of.get(v.target_id):
            return f"p{post_of[v.target_id]}"
        title = re.sub(r"\s+", " ", re.split(r"[#\n]", (v.title or ""))[0]).strip().lower()[:80]
        return f"t{title}|{v.published_at.date() if v.published_at else ''}" if title else f"v{v.id}"
    def video_kind(v: CmVideo) -> dict:
        k = kind_by_target.get(v.target_id) if v.target_id else None
        return {"post_kind": k[0], "item_count": k[1]} if k else {}
    items: list[dict] = [{"kind": "video", "at": cm.iso(v.published_at), "group": video_group(v), **_video_out(v, names),
                          **video_kind(v)}
                         for v in videos]

    rows = (await db.execute(
        select(CmTarget, CmPost).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(tenant.where(CmPost), _account_filter(CmTarget, accounts), CmPost.status != POST_RECEIVING,
               CmTarget.status != T_CANCELLED, CmTarget.status != T_DRAFT,     # brouillons : page Brouillons
               func.coalesce(CmTarget.published_at, CmTarget.scheduled_at) >= start,
               func.coalesce(CmTarget.published_at, CmTarget.scheduled_at) < end,
               *([or_(CmPost.title.ilike(pattern, escape="\\"), CmPost.caption.ilike(pattern, escape="\\"))]
                 if pattern else []))
        .limit(1000)
    )).all()
    for t, post in rows:
        if t.external_id and (t.platform, t.account_id, t.external_id) in seen:
            continue      # déjà là avec ses chiffres (vidéo relevée)
        items.append({"kind": "target", "at": cm.iso(t.published_at or t.scheduled_at), "title": post.title,
                      "rights": post.rights,
                      "group": f"p{post.variant_of or post.id}", "variant_of": post.variant_of,
                      "post_kind": post.kind or POST_KIND_VIDEO, "item_count": len(post.items or []) or None,
                      "media_removed": cm_posts.media_state(post)["media_removed"],
                      **_target_out(t, names)})
    items.sort(key=lambda i: i["at"] or "")
    if predictions and items:
        await _attach_forecasts(db, items, videos, [t for t, _p in rows])

    first, last = start.date(), min(end, now).date()
    days = []
    if first <= last and not pattern:      # recherche : pas de série d'abonnés
        series = await _daily_series(db, accounts, first - timedelta(days=1), last)
        for prev, pt in zip(series, series[1:]):
            days.append({
                "day": pt["day"], "followers": pt["followers"], "views": pt["views"],
                "followers_delta": cm._delta(pt["followers"], prev["followers"]),
                "views_delta": cm._delta(pt["views"], prev["views"]),
            })
    return {"start": cm.iso(start), "end": cm.iso(end), "items": items, "days": days}


async def _attach_forecasts(db: AsyncSession, items: list[dict], videos, targets) -> None:
    """`forecast` sur les éléments du calendrier qui ont une prévision (vidéo relevée : par sa publication cm ou par
    elle-même ; publication programmée : par sa cible)."""
    from src.services import cm_predictions as pred
    subjects = await pred.subjects_for_targets(db, [t for t in targets])
    subjects += [pred.subject_for_video(v) for v in videos]
    fc = await pred.forecasts(db, subjects)
    if not fc:
        return
    by_video = {v.id: v for v in videos}
    for it in items:
        if it["kind"] == "video":
            v = by_video.get(it["id"])
            f = fc.get(f"v{it['id']}") or (fc.get(f"t{v.target_id}") if v is not None and v.target_id else None)
        else:
            f = fc.get(f"t{it['id']}")
        if f:
            it["forecast"] = f


def _blank() -> dict:
    return {"posts": 0, "views": None, "likes": None, "comments": None, "shares": None, "saves": None}


def _add(acc: dict, v: CmVideo) -> None:
    acc["posts"] += 1
    for f in ("views", "likes", "comments", "shares", "saves"):
        val = getattr(v, f)
        if val is not None:
            acc[f] = (acc[f] or 0) + val


def _rates(row: dict) -> dict:
    inter = sum(row[f] or 0 for f in ("likes", "comments", "shares", "saves"))
    row["interactions"] = inter if any(row[f] is not None for f in ("likes", "comments", "shares", "saves")) else None
    row["engagement_rate"] = round(inter / row["views"], 4) if row["views"] else None
    row["avg_views"] = round(row["views"] / row["posts"]) if row["views"] is not None and row["posts"] else None
    return row


async def _group_stats(db: AsyncSession, tenant: Tenant, account_rows: list[dict]) -> list[dict]:
    """Une ligne par groupe visible qui a au moins un compte dans `account_rows`."""
    groups = await _visible_groups(db, tenant)
    if not groups:
        return []
    by_key = {(r["platform"], r["id"]): r for r in account_rows}
    members = (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.platform, CmGroupAccount.account_id)
                                .where(CmGroupAccount.group_id.in_([g.id for g in groups])))).all()
    rows: dict[int, dict] = {}
    for gid, p, aid in members:
        r = by_key.get((p, aid))
        if r is None:
            continue
        g = rows.setdefault(gid, {**_blank(), "accounts": 0, "followers": None, "followers_delta": None,
                                  "platforms": []})
        g["accounts"] += 1
        g["posts"] += r["posts"]
        if p not in g["platforms"]:
            g["platforms"].append(p)
        for f in ("views", "likes", "comments", "shares", "saves", "followers", "followers_delta"):
            if r[f] is not None:
                g[f] = (g[f] or 0) + r[f]
    out = []
    for g in groups:
        if g.id in rows:
            row = rows[g.id]
            row["platforms"] = [p for p in platforms.NAMES if p in row["platforms"]]
            out.append(_rates({**row, "id": g.id, "name": g.name, "color": g.color, "avatar_url": g.avatar_url}))
    return out


STAT_SORTS = ("views", "posts", "engagement_rate", "followers", "followers_delta", "likes", "name")


@router.get("/stats")
async def detailed_stats(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                         days: int = Query(30, ge=7, le=365),
                         q: Optional[str] = Query(None, max_length=100),
                         sort: Literal["views", "posts", "engagement_rate", "followers", "followers_delta", "likes", "name"] = "views",
                         order: Literal["asc", "desc"] = "desc",
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Statistiques sur la période : par plateforme, par compte et au total.
    Vues et interactions = chiffres actuels des vidéos PUBLIÉES dans la période (sommés en SQL) ;
    abonnés = dernier relevé et évolution sur la période. `q`/`sort`/`order` : tableau par compte
    (les totaux portent toujours sur tout le périmètre)."""
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant, group_id)
    since = utcnow() - timedelta(days=days)
    in_period = (_account_filter(CmVideo, accounts), CmVideo.published_at >= since)
    agg = (await db.execute(
        select(CmVideo.platform, CmVideo.account_id, func.count(CmVideo.id),
               *(func.sum(getattr(CmVideo, f)) for f in ("views", "likes", "comments", "shares", "saves")))
        .where(*in_period).group_by(CmVideo.platform, CmVideo.account_id)
    )).all()
    per_account = {(r[0], r[1]): {"posts": r[2], "views": r[3], "likes": r[4], "comments": r[5],
                                  "shares": r[6], "saves": r[7]} for r in agg}
    recent = (await db.execute(
        select(CmVideo.platform, CmVideo.published_at, CmVideo.views, CmVideo.likes, CmVideo.comments,
               CmVideo.shares, CmVideo.saves)
        .where(*in_period).order_by(CmVideo.published_at.desc()).limit(1000)
    )).all()

    stats = await _latest_stats_bulk(db, accounts, days)
    account_rows, by_platform = [], {}
    total = {**_blank(), "accounts": 0, "followers": None, "followers_delta": None}
    for p, a in accounts:
        stat, previous = stats.get((p, a.id), (None, None))
        view = cm.account_view(p, a, stat, previous)
        row = {**_blank(), **{k: (int(v) if v is not None else None) for k, v in per_account.get((p, a.id), {}).items()},
               "platform": p, "id": a.id, "name": view["name"],
               "avatar_url": view["avatar_url"], "stats_available": view["stats_available"],
               "followers": (view["stats"] or {}).get("followers"),
               "followers_delta": (view["stats"] or {}).get("delta_followers")}
        account_rows.append(_rates(row))
        plat = by_platform.setdefault(p, {**_blank(), "platform": p, "accounts": 0, "followers": None,
                                        "followers_delta": None, "metrics": METRICS[p]})
        for agg_row in (plat, total):
            agg_row["accounts"] += 1
            agg_row["posts"] += row["posts"]
            for f in ("views", "likes", "comments", "shares", "saves", "followers", "followers_delta"):
                if row[f] is not None:
                    agg_row[f] = (agg_row[f] or 0) + row[f]
    needle = (q or "").strip().lower().lstrip("@")
    shown = [r for r in account_rows if not needle or needle in (r["name"] or "").lower()]
    value = (lambda r: (r["name"] or "").lower().lstrip("@")) if sort == "name" else (lambda r: r[sort])
    group_rows = await _group_stats(db, tenant, account_rows)
    groups_shown = [r for r in group_rows if not needle or needle in (r["name"] or "").lower()]
    return {
        "days": days,
        "totals": _rates(total),
        "platforms": [_rates(by_platform[p]) for p in platforms.NAMES if p in by_platform],
        "accounts": _sort_rows(shown, sort, order, value),
        # Tableau « Par groupe » : mêmes chiffres additionnés par groupe (comptes du périmètre seulement), mêmes
        # recherche et tri que les comptes. Un compte dans deux groupes compte dans les deux.
        "groups": _sort_rows(groups_shown, sort, order, value),
        # Une ligne par vidéo pour la carte « meilleurs moments » (heure locale côté navigateur).
        "posts": [{"platform": r[0], "published_at": cm.iso(r[1]), "views": r[2],
                   "interactions": sum(x or 0 for x in r[3:7])} for r in reversed(recent)],
        "metrics": _metrics(),
    }


# --------------------------------------------------------------------------
# Instagram : connexion officielle, comptes gérés par la routine, rappels Meta
# --------------------------------------------------------------------------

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


_BAD_STATE = _IG.oauth_bad_state_message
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


def _clean_username(u: str) -> str:
    u = u.strip().lstrip("@").strip()
    if not u or any(c.isspace() for c in u) or len(u) > 30:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nom d'utilisateur Instagram invalide.")
    return u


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
    from src.services import ig_live
    raw = await request.body()
    if not ig_live.signature_ok(raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Signature invalide")
    try:
        import json as _json
        payload = _json.loads(raw or b"{}")
    except ValueError:
        return {"ok": True}
    background.add_task(ig_live.record_dm_received, ig_live.dm_events(payload))
    background.add_task(ig_live.sync_comments, ig_live.comment_ids(payload))
    from src.services import cm_push
    background.add_task(cm_push.direct_messages, ig_live.dm_events(payload))
    await ig_live.mark_seen(ig_live.seen_events(payload))
    await ig_live.mark(ig_live.touched_ids(payload))
    return {"ok": True}


# --------------------------------------------------------------------------
# Diagnostic (lecture seule, jeton de service) : services/cm_debug.py
# --------------------------------------------------------------------------

@router.get("/debug/events")
async def debug_events(limit: int = Query(100, ge=1, le=300), kind: Optional[str] = Query(None, max_length=60),
                       _: User = Depends(get_routine_user)):
    """Derniers événements de connexion / déconnexion (Instagram, TikTok), le plus récent d'abord."""
    return await cm_debug.read(limit, kind)


@router.get("/debug/instagram-accounts")
async def debug_instagram_accounts(username: str = Query(..., min_length=2, max_length=60), db: AsyncSession = Depends(get_db),
                                   _: User = Depends(get_routine_user)):
    """Toutes les lignes Instagram de ce pseudo, dans tous les espaces (actives et déconnectées), sans jeton."""
    from src.models.cm import CmGroupAccount
    rows = (await db.execute(select(InstagramAccount).where(func.lower(InstagramAccount.username) == username.lstrip("@").lower())
                             .order_by(InstagramAccount.id))).scalars().all()
    out = []
    for a in rows:
        groups = (await db.execute(select(CmGroupAccount.group_id).where(     # diagnostic Instagram seul
            CmGroupAccount.platform == "instagram", CmGroupAccount.account_id == a.id))).scalars().all()
        out.append({"id": a.id, "username": a.username, "mode": a.mode, "org": a.organization_id, "owner": a.owner_user_id,
                    "connected_by": a.connected_by_user_id, "ig_user_id": a.ig_user_id, "ig_app_user_id": a.ig_app_user_id,
                    "account_type": getattr(a, "account_type", None), "scopes": a.scopes, "needs_reconnect": a.needs_reconnect,
                    "revoked_at": cm.iso(a.revoked_at), "token_expires_at": cm.iso(a.access_token_expires_at),
                    "has_token": bool(a.access_token_enc), "groups": list(groups)})
    return out


class ReattachIn(BaseModel):
    from_id: int
    into_id: int


@router.post("/debug/instagram-reattach")
async def debug_instagram_reattach(body: ReattachIn, db: AsyncSession = Depends(get_db), _: User = Depends(get_routine_user)):
    """Maintenance (jeton de service) : un compte reconnecté par erreur en double chez son propriétaire (nouvelle
    ligne `from_id`) reprend sa ligne d'origine déconnectée (`into_id`) : jetons et permissions copiés, ligne
    d'origine réactivée (groupes, mots-clés, historique), publications à venir annulées par la déconnexion remises
    en programmation ; la nouvelle ligne est déconnectée.
    Refusé sauf : même compte Instagram, ligne d'origine déconnectée, et même propriétaire des deux lignes."""
    src_acc = await db.get(InstagramAccount, body.from_id)
    dst = await db.get(InstagramAccount, body.into_id)
    if src_acc is None or dst is None or src_acc.id == dst.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    if not src_acc.ig_user_id or src_acc.ig_user_id != dst.ig_user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ce n'est pas le même compte Instagram.")
    if src_acc.revoked_at is not None or not src_acc.access_token_enc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le compte à reprendre n'est pas connecté.")
    if dst.revoked_at is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La ligne d'origine est encore connectée.")
    if src_acc.owner_user_id is None or src_acc.owner_user_id != dst.owner_user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Les deux lignes n'ont pas le même propriétaire.")
    for f in ("access_token_enc", "access_token_expires_at", "scopes", "ig_app_user_id", "name", "profile_picture_url",
              "account_type", "connected_by_user_id", "mode"):
        setattr(dst, f, getattr(src_acc, f))
    dst.username = src_acc.username or dst.username
    dst.needs_reconnect = False
    dst.revoked_at = None
    ig.clear_tokens(src_acc)
    src_acc.revoked_at = utcnow()
    restored = await cm_account_data.on_reconnect(db, "instagram", dst)
    await db.commit()
    await cm_debug.record("instagram.reattach", from_id=src_acc.id, into_id=dst.id, username=dst.username,
                          owner=dst.owner_user_id, restored_targets=restored)
    return {"ok": True, "account_id": dst.id, "owner": dst.owner_user_id, "restored_targets": restored}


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


# --------------------------------------------------------------------------
# Publications
# --------------------------------------------------------------------------

class TargetIn(BaseModel):
    platform: PlatformName
    account_id: Optional[int] = None
    account: Optional[str] = Field(None, max_length=120)   # nom lisible : « tiktok:@pseudo » (au lieu de l'id)
    scheduled_at: Optional[datetime] = None      # vide = dès que la vidéo est reçue
    options: dict[str, Any] = Field(default_factory=dict)


CANCELLABLE = (*T_EDITABLE, T_INBOX, T_FAILED, T_MANUAL)   # pas encore partie, brouillon TikTok, échec, à la main

Rights = Literal["public_domain", "protected", "unknown"]
# Accord de rotation d'un dépôt : false, ou identifiants des publications acceptées (`candidate_ids` d'un 409).
RotationConsent = Union[bool, Annotated[list[int], Field(max_length=10_000)]]
RIGHTS_WARNING = ("⚠️ Œuvre protégée : risque de réclamation de droits d'auteur (Content ID, son coupé, "
                  "vidéo bloquée).")


class ArchiveIn(BaseModel):
    """Conte (compte « contes ») : dossier contes/<dossier>/ et partie (« 1 », « 2 »…, « longue »)."""
    dossier: Optional[str] = Field(None, max_length=150)      # ex. « KHM-040 — Le Voleur »
    partie: Optional[str] = Field(None, max_length=20)
    id: Optional[str] = Field(None, max_length=100)           # id du conte (infos.json → id)
    titre: Optional[str] = Field(None, max_length=200)        # titre du conte


class ItemIn(BaseModel):
    """Élément d'un carrousel (image ou vidéo), envoyé ensuite par PUT /posts/{id}/items/{i}/parts/{n}."""
    file_name: str = Field(default="", max_length=255)
    size: int = Field(gt=0)


class PostIn(BaseModel):
    org_id: Optional[int] = None
    title: str = Field(min_length=1, max_length=200)
    caption: str = Field(default="", max_length=5000)
    file_name: str = Field(default="", max_length=255)
    # video (défaut) | image (Instagram, Threads, Facebook) | text (Threads, Facebook : sans fichier) | carousel
    # (Instagram : 2 à 10, Threads : 2 à 20 éléments) | story (Instagram : une photo, ou une vidéo de 3 à 60 s) |
    # audio (podcast : un MP3 ou un M4A) | poll, long_text, thread (Threads, sans fichier : sondage en
    # options.poll_choices, texte long en options.long_text, suites du fil en options.thread) | document (LinkedIn :
    # un PDF, publié avec `title` comme titre du document).
    kind: Literal["video", "image", "text", "carousel", "story", "audio", "poll", "long_text", "thread",
                  "document"] = "video"
    items: list[ItemIn] = Field(default_factory=list, max_length=20)
    # Vidéo envoyée depuis l'appareil (video_size) OU vidéo de la bibliothèque Drive (asset_id) OU fichier téléchargé
    # par cm depuis une adresse https publique (media_url : vidéo, image ou story).
    video_size: int = Field(default=0, ge=0)
    asset_id: Optional[int] = None
    media_url: Optional[str] = Field(None, max_length=cm_post_receive.URL_MAX)
    # Référence de l'outil qui publie (« compte/id », ex. claude-cloud) : relie la publication à sa vidéo
    # du Drive (infos.json) et refuse un doublon tant qu'une publication active porte la même référence.
    ref: Optional[str] = Field(None, max_length=200)
    archive: Optional[ArchiveIn] = None
    # Droits d'auteur de l'œuvre : public_domain | protected | unknown, et note libre (ex. « reprise — Wicked »).
    rights: Optional[Rights] = None
    rights_note: Optional[str] = Field(None, max_length=300)
    # Version d'essai Instagram d'une publication de l'espace (Reels d'essai comparés) : une seule cible Instagram,
    # en Reel d'essai, sur un compte où la publication principale part aussi en essai.
    variant_of: Optional[int] = None
    # Références de la publication ({clé: valeur} : clés du tiroir, GET /references), citées par les mots-clés.
    references: Optional[dict[str, Optional[str]]] = Field(None, max_length=30)
    # Brouillon (page Brouillons) : rien ne part ; les cibles restent DRAFT jusqu'à POST /posts/{id}/schedule.
    draft: bool = False
    # Fichier qui ne tient qu'en retirant le média de publications déjà publiées : `false` d'abord, puis les
    # `candidate_ids` du 409 rotation_required une fois l'accord donné. Absent : rotation automatique.
    confirm_rotation: RotationConsent = False
    targets: list[TargetIn] = Field(min_length=1, max_length=MAX_TARGETS)


def _target_out(t: CmTarget, names: dict) -> dict:
    return {
        "id": t.id, "post_id": t.post_id, "platform": t.platform, "account_id": t.account_id,
        "account_name": names.get((t.platform, t.account_id)),
        "scheduled_at": cm.iso(t.scheduled_at), "options": {k: v for k, v in (t.options or {}).items()},
        "status": cm_clients.status_out(t.status), "external_id": t.external_id, "url": t.url,
        "fail_reason": t.fail_reason, "error_message": t.error_message, "notice": t.notice,
        "published_at": cm.iso(t.published_at), "updated_at": cm.iso(t.updated_at),
        "can_edit": t.status in T_EDITABLE, "can_retry": t.status == T_FAILED, "can_cancel": t.status in CANCELLABLE,
        "can_modify": _editable_status(t)[0],   # PATCH /targets/{id} accepté (texte, heure : selon la plateforme)
        "is_draft": t.status == T_INBOX,      # brouillon TikTok : à publier dans l'app (légende à copier)
        "is_manual": t.status == T_MANUAL,    # à publier à la main : publication programmée coupée (cm_diffusion)
    }


def _post_out(post: CmPost, targets: list[CmTarget], names: dict, uid: Optional[int] = None) -> dict:
    """`uid` : la personne qui lit (org_id = tiroir de la publication relatif à elle : null = le sien, -N sinon)."""
    return {
        "id": post.id, "ref": post.ref, "org_id": cm_access.space_of(post, uid), "title": post.title,
        "rights": post.rights, "rights_note": post.rights_note,
        "rights_warning": RIGHTS_WARNING if post.rights in ("protected", "unknown") else None, "caption": post.caption, "file_name": post.file_name,
        "video_size": post.video_size, "duration_sec": post.duration_sec, "status": post.status,
        "has_media": bool(post.media_path), "has_cover": cm.has_file(post.cover_path),
        "asset_id": post.asset_id, "created_at": cm.iso(post.created_at), "variant_of": post.variant_of,
        "kind": post.kind or POST_KIND_VIDEO, "item_count": len(post.items or []) or None,
        "mime_type": post.mime_type, "media_available": cm_library.media_available(post),
        "items": cm_library.items_out(post),
        "preview": None,           # rempli par _with_files (une requête par page)
        "draft_at": cm.iso(post.draft_at) if post.draft_at else None,
        "archive": cm_archive.archive_out(post),
        **cm_posts.media_state(post),
        "references": {},          # rempli par _with_refs (une requête par page)
        "targets": [_target_out(t, names)
                    for t in sorted(cm_clients.targets(targets), key=lambda x: (x.scheduled_at, x.id))],
    }


async def _with_refs(db: AsyncSession, outs: list[dict]) -> list[dict]:
    """Références posées sur chaque publication rendue (les siennes ; une version d'essai les hérite à la lecture
    des commentaires, pas ici)."""
    from src.services import cm_references
    vals = await cm_references.post_values(db, [o["id"] for o in outs if o.get("id")])
    for o in outs:
        o["references"] = vals.get(o.get("id"), {})
    return outs


async def _with_files(db: AsyncSession, outs: list[dict], posts: list[CmPost]) -> list[dict]:
    """Fichier principal lisible d'après la base (dossier de la bibliothèque retiré, son de l'épisode) et miniature
    en base de chaque publication rendue."""
    avail = await cm_library.availability(db, posts)
    previews = await cm_post_preview.previews_out(db, [p.id for p in posts])
    for o in outs:
        if o.get("id") in avail:
            o["media_available"] = avail[o["id"]]
        o["preview"] = previews.get(o.get("id"))
    return outs


def _preview_later(background: Optional[BackgroundTasks], db: AsyncSession, post_id: int) -> None:
    """Miniature en base refaite après la réponse, dans sa propre session : la requête n'attend ni ffmpeg ni le
    Drive. Appel direct d'une route depuis un autre routeur (pas de tâches de réponse) ou appel ponté du MCP
    utilisateur (ses tâches de réponse tourneraient dans l'appel, attendues par l'outil, au nom de la personne et au
    canal mcp) : en tâche de fond. Session sans moteur (simulée) : rien."""
    bind = getattr(db, "bind", None)
    if bind is None:
        return
    if background is not None and cm_user_mcp_bridge.PRINCIPAL.get() is None:
        background.add_task(cm_post_preview.refresh_detached, bind, post_id)
    else:
        cm_post_preview.refresh_later(bind, post_id)


def _ref_setter(request: Optional[Request]) -> str:
    """Qui pose une valeur de référence : human (session) ou ai:<client> (jeton de service)."""
    if request is not None and _bearer(request) is not None:
        return f"ai:{settings.CM_SERVICE_CLIENT or 'routine'}"[:48]
    return "human"


def _rotation_consent(request: Optional[Request], body: BaseModel) -> Optional[list[int]]:
    """Accord de rotation d'un dépôt (cm_media_quota.check_deposit) : None, rotation automatique, pour un jeton de
    service, un appel interne ou un client qui n'envoie pas `confirm_rotation` ; sinon les publications acceptées,
    aucune pour `false` ou `true`."""
    if request is None or _bearer(request) is not None or "confirm_rotation" not in body.model_fields_set:
        return None
    return list(body.confirm_rotation) if isinstance(body.confirm_rotation, list) else []


def _owner_only(request: Optional[Request], tenant: Tenant) -> bool:
    """Dépôt d'une personne dans le tiroir d'une autre, partagé avec elle : faire de la place revient au
    propriétaire, rien ne lui est montré ni retiré."""
    return (request is not None and _bearer(request) is None and not tenant.org_id
            and tenant.owner_user_id != tenant.user_id)


def _ref_error(e) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, {"code": e.code, "key": e.key, "message": e.message})


async def _get_post(db: AsyncSession, user: User, post_id: int, *, lock: bool = False) -> tuple[CmPost, Tenant]:
    stmt = select(CmPost).where(CmPost.id == post_id)
    if lock:
        stmt = stmt.with_for_update()
    post = (await db.execute(stmt)).scalar_one_or_none()
    tenant = await _tenant_for_row(db, user, post) if post is not None else None
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    return post, tenant


async def _get_target(db: AsyncSession, user: User, target_id: int) -> tuple[CmTarget, CmPost, Tenant]:
    t = (await db.execute(select(CmTarget).where(CmTarget.id == target_id).with_for_update())).scalar_one_or_none()
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    post, tenant = await _get_post(db, user, t.post_id)
    if not cm_access.account_allowed(tenant, t.platform, t.account_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    return t, post, tenant


async def _targets_of(db: AsyncSession, post_ids: list[int]) -> dict[int, list[CmTarget]]:
    out: dict[int, list[CmTarget]] = {}
    if not post_ids:
        return out
    for t in (await db.execute(select(CmTarget).where(CmTarget.post_id.in_(post_ids)))).scalars().all():
        out.setdefault(t.post_id, []).append(t)
    return out


async def _ready_out(db: AsyncSession, tenant: Tenant, user: User, post: CmPost, targets: list[CmTarget]) -> dict:
    _, names = await _tenant_index(db, tenant)
    return {"post_id": post.id, "ready": True, "post": _post_out(post, targets, names, user.id)}


async def _create_from_asset(db: AsyncSession, tenant: Tenant, user: User, asset: CmAsset, title: str,
                             caption: str, planned: list, ref: Optional[str] = None, rights: Optional[dict] = None,
                             variant_of: Optional[int] = None, draft: bool = False) -> dict:
    post, targets = await cm_post_ready.create_from_library(db, tenant, user, asset, title, caption, planned, ref=ref,
                                                            rights=rights, variant_of=variant_of, draft=draft)
    return await _ready_out(db, tenant, user, post, targets)


async def _create_text(db: AsyncSession, tenant: Tenant, user: User, title: str, caption: str, planned: list,
                       ref: Optional[str], rights: dict, draft: bool = False, kind: str = POST_KIND_TEXT) -> dict:
    post, targets = await cm_post_ready.create_text(db, tenant, user, title, caption, planned, ref=ref, rights=rights,
                                                    draft=draft, kind=kind)
    return await _ready_out(db, tenant, user, post, targets)


def _refusal(e: cm_post_create.PostCreateError) -> HTTPException:
    return HTTPException(e.status, e.detail, headers=e.headers)


MEDIA_URL_ALONE = "media_url ne se combine pas avec asset_id, video_size, items, variant_of ni archive."
MEDIA_URL_KINDS = "media_url : une vidéo, une image ou une story seulement."
MEDIA_URL_REFUSED = "Adresse du fichier refusée ({})."


def _check_media_url(body: "PostIn") -> None:
    """Refus d'un import depuis une adresse sans aucune connexion : autre source du fichier, nature sans fichier
    unique, adresse qui n'est pas en https:// vers un hôte public (`url_refused:<raison>`, jugée sans DNS ; l'adresse
    résolue est contrôlée au téléchargement)."""
    if body.asset_id is not None or body.video_size or body.items or body.variant_of is not None \
            or body.archive is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, MEDIA_URL_ALONE)
    if body.kind not in cm_post_receive.URL_KINDS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, MEDIA_URL_KINDS)
    reason = check_download_url(body.media_url)
    if reason:
        code = f"url_refused:{reason}"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": code, "message": MEDIA_URL_REFUSED.format(code)})


async def _create_from_url(db: AsyncSession, tenant: Tenant, user: User, ready, body: "PostIn",
                           rights: dict) -> dict:
    """Publication en réception, fichier téléchargé en tâche de fond puis programmée, ou annulée avec la raison de
    l'échec (services/cm_post_receive.start_direct) ; l'adresse n'est ni gardée ni journalisée."""
    try:
        post = await cm_post_receive.create_receiving(
            db, tenant, user, ready, body.kind, body.caption, run_id=None, draft=body.draft, ref=ready.ref,
            rights=rights, file_name=body.file_name, origin=ORIGIN_DIRECT)
    except cm_post_create.PostCreateError as e:
        raise _refusal(e)
    cm_post_receive.start_direct(post.id, body.media_url, body.kind)
    return {"post_id": post.id, "download": {"state": "running", "reason_code": None}}


@router.post("/posts")
async def create_post(body: PostIn, request: Request = None, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user), background: BackgroundTasks = None):
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "edit")
    asset = None
    if body.media_url is not None:
        _check_media_url(body)
    elif body.asset_id is not None:
        asset = await cm_post_ready.library_asset(db, tenant, body.asset_id)
    elif body.kind == POST_KIND_CAROUSEL:
        # Bornes larges ici (la plus grande des plateformes) ; celles de chaque plateforme dans _plan_targets.
        if not (CAROUSEL_MIN <= len(body.items) <= carousel_max()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"Un carrousel compte de {CAROUSEL_MIN} à {carousel_max()} images ou vidéos.")
        body.video_size = sum(i.size for i in body.items)
    elif body.kind not in TEXT_POST_KINDS and body.video_size <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            {POST_KIND_IMAGE: "Choisissez une image.", POST_KIND_STORY: "Choisissez une photo ou une vidéo.",
                             POST_KIND_AUDIO: "Choisissez un son (MP3 ou M4A).",
                             POST_KIND_DOCUMENT: "Choisissez un document PDF."}.get(body.kind, "Choisissez une vidéo."))
    if body.kind == POST_KIND_DOCUMENT:
        # Taille annoncée contrôlée avant l'envoi, après la nature (403 feature_off d'abord) et avant le contrôle de
        # place ; le type et les pages le sont à la réception (cm_post_files). Une plateforme sans document est
        # refusée ensuite par check_kind.
        await cm_quotas.require_kind(db, user, body.kind)
        err = next((e for t in body.targets if (a := platforms.find(t.platform)) and POST_KIND_DOCUMENT in a.kinds
                    and (e := a.check_document("application/pdf", body.video_size))), None)
        if err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
    ready = await cm_post_ready.plan(db, tenant, user, title=body.title, caption=body.caption, targets=body.targets,
                                     kind=body.kind, asset=asset, size=body.video_size, ref=body.ref,
                                     rights=body.rights, variant_of=body.variant_of,
                                     item_count=len(body.items) if body.kind == POST_KIND_CAROUSEL else None,
                                     consent=_rotation_consent(request, body),
                                     owner_only=_owner_only(request, tenant))
    title, ref, planned = ready.title, ready.ref, ready.planned
    rights = {"rights": body.rights, "rights_note": (body.rights_note or "").strip() or None}
    from src.services import cm_references
    drawer = cm_references.drawer_of(tenant)
    try:
        await cm_references.check_post_refs(db, drawer, body.references)
    except cm_references.RefError as e:
        raise _ref_error(e)

    async def _refs_on(out: dict) -> dict:
        if body.references:
            await cm_references.set_post_refs(db, drawer, out["post_id"], body.references,
                                              set_by=_ref_setter(request), user_id=user.id)
            await db.commit()
            if out.get("post"):
                await _with_refs(db, [out["post"]])
        return out
    if body.media_url is not None:
        return await _refs_on(await _create_from_url(db, tenant, user, ready, body, rights))
    if asset is not None:
        out = await _create_from_asset(db, tenant, user, asset, title, body.caption, planned, ref, rights,
                                       body.variant_of, draft=body.draft)
        _preview_later(background, db, out["post_id"])         # couverture du dossier Drive, si la vidéo en a une
        return await _refs_on(out)
    if body.kind in TEXT_POST_KINDS:
        return await _refs_on(await _create_text(db, tenant, user, title, body.caption, planned, ref, rights,
                                                 draft=body.draft, kind=body.kind))
    if await receiving_count(db, tenant) >= MAX_RECEIVING:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, RECEIVING_BUSY)
    try:
        await cm_post_create.check_capacity(db, tenant, body.video_size)
    except cm_post_create.PostCreateError as e:
        raise _refusal(e)

    def _new_part() -> str:
        p = cm.media_dir() / f"{uuid.uuid4().hex}.part"
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        return str(p)

    items = None
    if body.kind == POST_KIND_CAROUSEL:
        items = [{"name": os.path.basename(i.file_name)[:255] or None, "size": i.size, "received": 0,
                  "path": _new_part(), "mime": None, "duration": None} for i in body.items]
        path = None
    else:
        path = _new_part()
    post = CmPost(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id, user_id=user.id,
                  title=title, caption=body.caption or None, kind=body.kind, items=items,
                  file_name=os.path.basename(body.file_name)[:255] or None, video_size=body.video_size,
                  received_bytes=0, media_path=path, status=POST_RECEIVING, ref=ref, **rights,
                  variant_of=body.variant_of, draft_at=utcnow() if body.draft else None,
                  asset_id=await cm_post_create.asset_by_ref(db, tenant, ref),
                  # Publication de l'outil : archivée dans le Drive de l'espace (cm_archive).
                  archive_state="pending" if ref and body.kind == POST_KIND_VIDEO else None,
                  archive={"conte": body.archive.model_dump(exclude_none=True)}
                  if ref and body.archive and body.kind == POST_KIND_VIDEO else None)
    db.add(post)
    await db.flush()
    for t, options, when in planned:
        db.add(CmTarget(post_id=post.id, platform=t.platform, account_id=t.account_id, scheduled_at=when,
                        options=options, status=T_DRAFT))
    await db.commit()
    if items is not None:
        return await _refs_on({"post_id": post.id, "part_size": cm.PART_SIZE, "part_count": 0,
                               "items": [{"index": i, "part_count": -(-it["size"] // cm.PART_SIZE)} for i, it in enumerate(items)]})
    return await _refs_on({"post_id": post.id, "part_size": cm.PART_SIZE, "part_count": -(-body.video_size // cm.PART_SIZE)})


@router.put("/posts/{post_id}/items/{item}/parts/{index}")
async def upload_item_part(post_id: int, item: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_cm_user)):
    """Carrousel : un morceau (8 Mio) de l'élément `item`, dans l'ordre, comme PUT /posts/{id}/parts/{n}."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    received = await cm_post_upload.write_item_part(db, post, item, index, await request.body())
    return {"ok": True, "received_bytes": received}


@router.put("/posts/{post_id}/parts/{index}")
async def upload_part(post_id: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    received = await cm_post_upload.write_part(db, post, index, await request.body())
    return {"ok": True, "received_bytes": received}


async def _check_ref_free(db: AsyncSession, tenant: Tenant, ref: str, post_id: Optional[int] = None) -> None:
    """409 duplicate_ref (règle : cm_post_create.check_ref_free)."""
    await cm_post_ready.check_ref_free(db, tenant, ref, post_id)


class PostPatch(BaseModel):
    ref: Optional[str] = Field(None, min_length=1, max_length=200)
    archive: Optional[ArchiveIn] = None
    rights: Optional[Rights] = None
    rights_note: Optional[str] = Field(None, max_length=300)
    # Références {clé: valeur} fusionnées (null efface une clé) ; à tout statut, comme rights.
    references: Optional[dict[str, Optional[str]]] = Field(None, max_length=30)


@router.patch("/posts/{post_id}")
async def update_post(post_id: int, body: PostPatch, request: Request = None, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    """Pose une référence (« compte/id ») et, pour un conte, le bloc archive sur une publication déjà créée,
    quel que soit son statut (même publiée). Elle est alors rangée dans le Drive comme les autres.
    `references` : valeurs des références de la publication (fusion ; null efface)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    targets = await _editable_post(db, tenant, post)
    if not cm_clients.targets(targets):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    if body.ref is None and body.archive is None and body.rights is None and body.rights_note is None \
            and body.references is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Rien à modifier : donnez « ref », « archive », « rights » ou « references ».")
    if body.references:
        from src.services import cm_references
        try:
            await cm_references.set_post_refs(db, cm_references.row_drawer(post), post.id, body.references,
                                              set_by=_ref_setter(request), user_id=user.id)
        except cm_references.RefError as e:
            await db.rollback()
            raise _ref_error(e)
    if body.rights is not None:
        if body.rights != "public_domain":   # chaîne « domaine public seulement » déjà visée : refus
            for t in targets:
                adapter = platforms.find(t.platform)
                if adapter is not None and adapter.has_rights_policy and t.status not in T_FINAL:
                    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
                    if adapter.rights_refused(acc, body.rights):
                        raise _rights_refused(acc)
        post.rights = body.rights
    if body.rights_note is not None:
        post.rights_note = body.rights_note.strip() or None
    if body.ref is not None:
        ref = body.ref.strip()
        if "/" not in ref:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Référence attendue sous la forme « compte/id ».")
        await _check_ref_free(db, tenant, ref, post.id)
        post.ref = ref
    only_refs = body.ref is None and body.archive is None and body.rights is None and body.rights_note is None
    if post.ref and not only_refs:          # références seules : rien à ranger de nouveau dans le Drive
        a = dict(post.archive or {})
        if body.archive is not None:
            a["conte"] = body.archive.model_dump(exclude_none=True)
        post.archive = a
        if post.status != POST_RECEIVING and post.archive_state in (None, "error"):
            post.archive_state, post.archive_synced_at = "pending", None    # rangé au prochain passage
    await db.commit()
    _, names = await _tenant_index(db, tenant)
    return (await _with_files(db, await _with_refs(db, [_post_out(post, targets, names, user.id)]), [post]))[0]


@router.post("/posts/{post_id}/archive/retry")
async def archive_retry(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Relance l'archivage Drive d'une publication (en erreur ou en attente) : repris dans la minute."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    targets = await _editable_post(db, tenant, post)
    if not post.ref:
        raise HTTPException(status.HTTP_409_CONFLICT, "Publication sans référence : posez-la d'abord (PATCH /posts/{id}).")
    cm_archive.retry_now(post)
    await db.commit()
    _, names = await _tenant_index(db, tenant)
    return _post_out(post, targets, names, user.id)


class ArchiveRetryIn(BaseModel):
    org_id: Optional[int] = None


@router.post("/archive/retry")
async def archive_retry_all(body: ArchiveRetryIn = ArchiveRetryIn(), db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_cm_user)):
    """Relance l'archivage de toutes les publications en erreur de l'espace (reprises par lots, dans les minutes)."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "edit")
    posts = (await db.execute(select(CmPost).where(tenant.where(CmPost), CmPost.archive_state == "error"))).scalars().all()
    relaunched = 0
    for post in posts:
        # Tiroir partagé : seulement les publications dont je peux modifier chaque compte (comme POST /posts/{id}/archive/retry).
        if getattr(tenant, "allowed", None) is not None:
            try:
                await _editable_post(db, tenant, post)
            except HTTPException:
                continue
        cm_archive.retry_now(post)
        relaunched += 1
    await db.commit()
    return {"relaunched": relaunched}


class VideoIn(BaseModel):
    video_size: int = Field(gt=0)
    confirm_rotation: RotationConsent = False
    replace: bool = False


@router.put("/posts/{post_id}/video")
async def reupload_start(post_id: int, body: VideoIn, request: Request, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Renvoyer la vidéo d'une publication qui n'est plus sur le serveur (pour l'archiver, relancer un brouillon
    TikTok…), ou la remplacer (`replace`) tant qu'aucune cible n'est partie (409 `already_released` sinon). Même
    découpage que la création : PUT …/video/parts/{n}, puis POST …/video/complete. Rotation à confirmer comme
    POST /posts (`confirm_rotation` dans le corps)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    if post.status != POST_READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas prête : envoyez la vidéo par la création.")
    if not cm_posts.reuploadable(post):
        raise HTTPException(status.HTTP_409_CONFLICT, cm_posts.MEDIA_REMOVED_OTHER if post.media_removed_at
                            else "Seule la vidéo d'une publication vidéo peut être redéposée.")
    if body.replace:
        await cm_posts.check_replacement(db, post)
    elif cm.has_file(post.media_path):
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo est encore sur le serveur : rien à renvoyer.")
    if body.video_size > cm.max_upload_bytes():
        raise HTTPException(413, f"Vidéo trop volumineuse ({settings.CM_MAX_UPLOAD_MB} Mo maximum).")
    cm.check_space(body.video_size)
    await cm_storage.check_create(db, tenant.org_id, tenant.owner_user_id, body.video_size,
                                  consent=_rotation_consent(request, body), owner_only=_owner_only(request, tenant))
    a = dict(post.archive or {})
    old = (a.get("upload") or {}).get("path")
    if old:
        cm.unlink_quiet(old)
    path = cm.media_dir() / f"{uuid.uuid4().hex}.part"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    a["upload"] = {"path": str(path), "size": body.video_size, "received": 0, "replace": body.replace}
    post.archive = a
    await db.commit()
    return {"post_id": post.id, "part_size": cm.PART_SIZE, "part_count": -(-body.video_size // cm.PART_SIZE)}


def _upload_of(post: CmPost) -> dict:
    up = (post.archive or {}).get("upload")
    if not up or not os.path.exists(up.get("path") or ""):
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun renvoi de vidéo en cours : commencez par PUT /posts/{id}/video.")
    return up


@router.put("/posts/{post_id}/video/parts/{index}")
async def reupload_part(post_id: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    up = _upload_of(post)
    start, size = index * cm.PART_SIZE, up["size"]
    if index < 0 or start >= size:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Morceau hors limites.")
    expected = min(cm.PART_SIZE, size - start)
    content = await request.body()
    if len(content) != expected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Taille du morceau {index} incorrecte ({len(content)} octets, {expected} attendus).")
    if start + expected <= up["received"]:
        return {"ok": True, "received_bytes": up["received"]}
    if start != up["received"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Morceaux reçus dans le désordre : recommencez le renvoi.")
    with open(up["path"], "r+b") as f:
        f.seek(start)
        f.write(content)
    post.archive = {**post.archive, "upload": {**up, "received": start + expected}}
    await db.commit()
    return {"ok": True, "received_bytes": start + expected}


@router.post("/posts/{post_id}/video/complete")
async def reupload_complete(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user),
                            background: BackgroundTasks = None):
    """Vidéo renvoyée complète : vérifiée, remise à la publication ; archivée au prochain passage si elle a une ref.
    Remplacement : vérifiée pour chaque compte, l'ancienne retirée (vidéo YouTube envoyée à l'avance supprimée puis
    renvoyée par le planificateur ; 409 en gardant l'envoi si YouTube ne la laisse pas retirer)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    up = _upload_of(post)
    a = {k: v for k, v in post.archive.items() if k != "upload"}
    if up["received"] != up["size"] or os.path.getsize(up["path"]) != up["size"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'a pas été entièrement reçue.")
    replace = bool(up.get("replace"))
    try:
        video = probe(up["path"])
        if replace:
            await cm_posts.check_replacement(db, post, video, up["size"])
    except (ProbeError, HTTPException) as e:
        cm.unlink_quiet(up["path"])
        post.archive = a
        await db.commit()
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Vidéo refusée : {e}.")
    if replace:
        await cm_posts.withdraw_sent_videos(db, post)
    old = post.media_path if replace else None
    final = up["path"][:-5] + ".mp4"
    os.replace(up["path"], final)
    post.media_path = final
    post.video_size = post.received_bytes = up["size"]
    post.mime_type, post.duration_sec = video.mime_type, round(video.duration_sec, 2)
    post.media_removed_at = post.media_removed_reason = None
    if replace and a.get("video_id"):
        a["video_stale"] = True                    # déjà rangée dans le Drive : renvoyée au passage suivant
    if (post.ref and not a.get("video_id")) or a.get("video_stale"):
        post.archive_state, post.archive_synced_at = "pending", None
        a["kept_since"] = cm.iso(utcnow())         # gardée 7 j au plus en attendant l'archivage
    post.archive = a
    stored = await cm_post_store.store_post_files(db, post, source=cm_post_store.SOURCE_COMPOSER, user_id=user.id)
    if old:
        await cm_post_store.release_paths(db, [old], "replaced")
    await _commit_stored(db, stored)
    cm.unlink_quiet(old)
    _preview_later(background, db, post.id)
    targets = await _visible_targets(db, tenant, post)
    _, names = await _tenant_index(db, tenant)
    return _post_out(post, targets, names, user.id)


async def _cover_changed(db: AsyncSession, post: CmPost) -> None:
    """Couverture changée : les cibles publiées sur une plateforme qui se modifie en ligne la reçoivent (YouTube :
    miniature reposée)."""
    for t in (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id,
                                                      CmTarget.status == T_PUBLISHED))).scalars():
        adapter = platforms.find(t.platform)
        if adapter is not None and adapter.editable_online:
            await adapter.target_changed(db, t)


@router.put("/posts/{post_id}/cover")
async def upload_cover(post_id: int, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user), background: BackgroundTasks = None):
    """Couverture personnalisée (JPEG ou PNG, 8 Mo max), utilisée par Instagram (`cover_url`)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    cm_post_upload.refuse_cancelled(post)
    data = await request.body()
    stored = await cm_post_upload.write_cover(db, post, data, user.id)
    await _cover_changed(db, post)
    await _commit_stored(db, stored)
    _preview_later(background, db, post.id)
    return {"ok": True, "size": len(data)}


@router.post("/posts/{post_id}/upload-links")
async def post_upload_links(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Liens d'envoi signés (2 h) du fichier et de la couverture, pour un agent qui envoie sans session
    (services/cm_post_upload.py) : réservés à une personne qui peut utiliser le MCP de cm et modifier la
    publication."""
    post, tenant = await _get_post(db, user, post_id)
    await _editable_post(db, tenant, post)
    await cm_post_upload.require_mcp_access(db, user)
    return cm_post_upload.links(post, user.id)


async def _post_by_link(db: AsyncSession, post_id: int, target: str, uid: int, exp: int,
                        sig: str) -> tuple[User, CmPost]:
    user = await cm_post_upload.link_user(db, uid, post_id, target, exp, sig)
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    return user, post


@router.put("/uploads/{post_id}/{target}/parts/{index}")
async def upload_part_by_link(post_id: int, target: str, index: int, request: Request,
                              uid: int = Query(...), exp: int = Query(...), sig: str = Query(..., max_length=128),
                              db: AsyncSession = Depends(get_db)):
    """Morceau `index` par lien d'envoi signé (`parts_url` de POST /posts/{id}/upload-links), sans session : mêmes
    règles que PUT /posts/{id}/parts/{n} (`target` = main) ou PUT /posts/{id}/items/{i}/parts/{n} (`item-<i>`)."""
    item = cm_post_upload.part_target(target)
    _, post = await _post_by_link(db, post_id, target, uid, exp, sig)
    content = await request.body()
    if item is None:
        received = await cm_post_upload.write_part(db, post, index, content)
    else:
        received = await cm_post_upload.write_item_part(db, post, item, index, content)
    return {"ok": True, "received_bytes": received}


@router.put("/uploads/{post_id}/cover")
async def upload_cover_by_link(post_id: int, request: Request, uid: int = Query(...), exp: int = Query(...),
                               sig: str = Query(..., max_length=128), db: AsyncSession = Depends(get_db),
                               background: BackgroundTasks = None):
    """Couverture par lien d'envoi signé (`cover_url`), sans session : mêmes règles que PUT /posts/{id}/cover."""
    user, post = await _post_by_link(db, post_id, cm_post_upload.COVER, uid, exp, sig)
    cm_post_upload.refuse_cancelled(post)
    data = await request.body()
    stored = await cm_post_upload.write_cover(db, post, data, user.id)
    await _cover_changed(db, post)
    await _commit_stored(db, stored)
    _preview_later(background, db, post.id)
    return {"ok": True, "size": len(data)}


@router.post("/posts/{post_id}/submit")
async def submit_post(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user),
                      background: BackgroundTasks = None):
    """Vidéo reçue : format et durée vérifiés pour chaque compte, puis programmation."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    targets = await _editable_post(db, tenant, post)
    if post.status != POST_RECEIVING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication a déjà été validée.")
    if await db.get(CmPostDownload, post.id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication reçoit son fichier depuis une adresse.")
    if post.kind == POST_KIND_CAROUSEL:
        await _check_carousel(db, tenant, post, targets)
    else:
        if post.received_bytes != post.video_size or not post.media_path:
            raise HTTPException(status.HTTP_409_CONFLICT, "Le fichier n'a pas été entièrement reçu.")
        if os.path.getsize(post.media_path) != post.video_size:
            await _reject(db, post, "Taille du fichier reçu incorrecte : relancez la publication.")
        mime, duration = await _check_file(db, post, post.media_path, post.video_size, post.kind, targets, tenant)
        final = _final_path(post.media_path, mime)
        os.replace(post.media_path, final)
        post.media_path = final
        post.mime_type = mime
        post.duration_sec = round(duration, 2) if duration is not None else None
    due = cm_post_create.mark_scheduled(post, targets)
    await _commit_stored(db, await cm_post_store.store_post_files(db, post, source=cm_post_store.SOURCE_COMPOSER,
                                                                  user_id=user.id))
    _preview_later(background, db, post.id)
    await cm_post_create.after_scheduled(db, user, post, due)
    _, names = await _tenant_index(db, tenant)
    return _post_out(post, targets, names, user.id)


class TargetsAddIn(BaseModel):
    targets: list[TargetIn] = Field(min_length=1, max_length=MAX_TARGETS)


@router.post("/posts/{post_id}/targets")
async def add_targets(post_id: int, body: TargetsAddIn, request: Request, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    """Complète un post déjà créé (ex. TikTok / YouTube ajoutés à un Reel programmé). Mêmes règles que les cibles
    de POST /posts ; une plateforme déjà présente (cible non annulée) est ignorée et listée dans `skipped`.
    Jeton de service (routine) : une plateforme qu'une personne a retirée du planning (`removed_at`) est aussi
    ignorée (`status: "REMOVED"`) : ce qu'une personne supprime ne revient pas."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    added, skipped, visible = await cm_posts.add_targets(db, tenant, post, body.targets, user=user,
                                                         skip_removed=_bearer(request) is not None)
    _, names = await _tenant_index(db, tenant)
    return {"added": [_target_out(r, names) for r in added], "skipped": skipped,
            "post": _post_out(post, visible + added, names, user.id)}


@router.get("/posts")
async def list_posts(org_id: Optional[int] = Query(None), start: Optional[datetime] = None,
                     end: Optional[datetime] = None, group_id: Optional[int] = Query(None),
                     q: Optional[str] = Query(None, max_length=100),
                     ref: Optional[str] = Query(None, max_length=200),
                     ref_prefix: Optional[str] = Query(None, min_length=1, max_length=200),
                     status_: Optional[Literal["upcoming", "published", "failed", "inbox", "action"]] = Query(None, alias="status"),
                     order: Literal["asc", "desc"] = "asc",
                     limit: int = Query(200, ge=1, le=500), cursor: Optional[str] = Query(None, max_length=300),
                     response: Response = None, request: Request = None,
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Planning : publications dont une cible tombe entre `start` et `end` (défaut : -30 j / +90 j),
    triées par première heure prévue (asc ou desc), recherche dans titre et légende, pages par curseur.
    Avec un groupe / un compte, seules leurs cibles sont renvoyées. Tout le filtrage est en SQL.
    `ref` (exacte) / `ref_prefix` (ex. « kiwi/ ») : publications de l'outil, sans fenêtre de dates par défaut.
    `status` : upcoming (pas encore finie), published, failed, inbox (brouillon TikTok à publier dans l'app),
    action (échec ou brouillon TikTok : ce qui attend l'utilisateur ; centre d'activité de l'app)."""
    now = utcnow()
    by_ref = bool(ref or ref_prefix)
    if org_id is None and request is not None and _bearer(request) is not None:
        # Jeton de service sans org_id : tous les tiroirs qu'il voit (le sien, ceux partagés avec lui), pour retrouver
        # une publication par sa référence où qu'elle soit (comme GET /posts/{id}).
        tenants = await cm_access._all_tenants(db, user)
    else:
        tenants = [await _tenant(db, user, org_id)]
    tenant = tenants[0]
    conds = [or_(*[t.where(CmPost) for t in tenants]), CmPost.status != POST_RECEIVING]
    if not by_ref:
        conds.append(CmPost.draft_at.is_(None))     # brouillons : GET /drafts (une référence les retrouve toujours)
    # Par référence de l'outil (« compte/ » : toutes les publications d'un compte) : sans fenêtre de dates par défaut.
    if ref:
        conds.append(CmPost.ref == ref.strip())
    if ref_prefix:
        conds.append(CmPost.ref.like(paging.escape_like(ref_prefix.strip()) + "%", escape="\\"))
    if start or not by_ref:
        conds.append(CmTarget.scheduled_at >= (cm.to_utc_naive(start) or now - timedelta(days=30)))
    if end or not by_ref:
        conds.append(CmTarget.scheduled_at <= (cm.to_utc_naive(end) or now + timedelta(days=90)))
    accounts, names = await _tenant_index(db, tenant, group_id)
    per = [(tenant, accounts)]
    for other in tenants[1:]:
        more, more_names = await _tenant_index(db, other, None)
        per.append((other, more))
        accounts, names = accounts + more, {**names, **more_names}
    narrowed = len(tenants) == 1 and (group_id is not None or tenant.allowed is not None or _ACCOUNT_SCOPE.get() is not None)
    if narrowed:
        conds.append(_account_filter(CmTarget, accounts))
    elif len(tenants) > 1:
        # Plusieurs tiroirs : dans un tiroir partagé avec moi, seulement les cibles de ses comptes que je vois.
        from sqlalchemy import and_
        conds[0] = or_(*[t.where(CmPost) if t.allowed is None else and_(t.where(CmPost), _account_filter(CmTarget, accs))
                         for t, accs in per])
    if cm_clients.hidden():
        conds.append(CmTarget.platform.not_in(cm_clients.hidden()))
    if status_ == "upcoming":
        conds.append(CmTarget.status.not_in(T_FINAL))
    elif status_ == "published":
        conds.append(CmTarget.status == T_PUBLISHED)
    elif status_ == "failed":
        conds.append(CmTarget.status == T_FAILED)
    elif status_ == "inbox":
        conds.append(CmTarget.status == T_INBOX)
    elif status_ == "action":
        conds.append(CmTarget.status.in_((T_FAILED, T_INBOX, T_MANUAL)))
    pattern = paging.like(q)
    if pattern:
        conds.append(or_(CmPost.title.ilike(pattern, escape="\\"), CmPost.caption.ilike(pattern, escape="\\")))
    first = func.min(CmTarget.scheduled_at)
    sub = (select(CmTarget.post_id.label("pid"), first.label("first_at"))
           .join(CmPost, CmPost.id == CmTarget.post_id).where(*conds).group_by(CmTarget.post_id).subquery())
    stmt = paging.apply(select(sub.c.pid, sub.c.first_at), sub.c.first_at, "dt", sub.c.pid, order, cursor, limit)
    page = paging.page(response, list((await db.execute(stmt)).all()), limit, lambda r: r[1], lambda r: r[0], cursor)
    ids = [r[0] for r in page]
    posts = {p.id: p for p in (await db.execute(select(CmPost).where(CmPost.id.in_(ids)))).scalars()} if ids else {}
    targets = {pid: cm_clients.targets(ts) for pid, ts in (await _targets_of(db, ids)).items()}
    if narrowed:
        keep = {(p, a.id) for p, a in accounts}
        targets = {pid: [t for t in ts if (t.platform, t.account_id) in keep] for pid, ts in targets.items()}
    elif len(tenants) > 1:
        for pid, ts in list(targets.items()):
            post = posts.get(pid)
            t_accs = next(((t, accs) for t, accs in per if post is not None and _same(post, t)), None)
            if t_accs is not None and t_accs[0].allowed is not None:
                keep = {(p, a.id) for p, a in t_accs[1]}
                targets[pid] = [t for t in ts if (t.platform, t.account_id) in keep]
    outs = [_post_out(posts[i], targets.get(i, []), names, user.id) for i in ids if i in posts]
    return await _with_files(db, await _with_refs(db, outs), list(posts.values()))


async def _visible_targets(db: AsyncSession, tenant: Tenant, post: CmPost) -> list[CmTarget]:
    """Cibles de la publication visibles par ce membre (comptes permis) ; aucune = publication introuvable."""
    targets = [t for t in (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
               if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    if not targets:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    return targets


async def _editable_post(db: AsyncSession, tenant: Tenant, post: CmPost) -> list[CmTarget]:
    """Écriture qui touche toute la publication (vidéo, couverture, référence, archive) : il faut pouvoir publier sur
    CHACUN de ses comptes. Dans un tiroir partagé, « Peut publier » sur un groupe ne donne rien sur la publication
    d'un compte d'un autre groupe (Lecture seule, ou pas partagé). Rend les cibles visibles."""
    cm_access.require(tenant, "edit")
    targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
    if getattr(tenant, "allowed", None) is None:
        return list(targets)          # tout l'espace : le rôle d'espace (vérifié ci-dessus) vaut sur chaque compte
    visible = [t for t in targets if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    if not visible:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    if len(visible) < len(targets):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Cette publication vise aussi des comptes que vous ne gérez pas : demandez à son propriétaire.")
    for t in visible:
        cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    return visible


async def _commit_stored(db: AsyncSession, stored: list[tuple[str, str]]) -> None:
    """Commit d'une écriture qui a versé des fichiers dans le magasin : copies locales effacées après, objets retirés
    si le commit échoue."""
    try:
        await db.commit()
    except BaseException:
        await db.rollback()
        await cm_post_store.undo_store(stored)
        raise
    cm_post_store.drop_sources(stored)


async def _main_file(db: AsyncSession, post: CmPost, request: Request, redirect: bool = False) -> Response:
    """Fichier principal, quelle que soit la nature (vidéo, image, story, son), relu depuis la bibliothèque ou
    l'archive du Drive s'il n'est plus sur le serveur ; son d'une publication effacé : celui de son épisode de
    podcast. 404 pour un texte, un carrousel ou une publication pas prête. `redirect` : lien de téléchargement signé
    (/dl), redirigé vers le lien présigné d'un objet du magasin ; sinon l'objet est relayé."""
    post_id, kind = post.id, post.kind
    if post.status != POST_READY or kind in TEXT_POST_KINDS or kind == POST_KIND_CAROUSEL:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo indisponible")
    try:
        if not cm.has_file(post.media_path):
            post = await cm_library.ensure_file(db, post_id)
        path, mime = post.media_path, post.mime_type or "video/mp4"
    except cm_library.MediaError as e:
        sound = await cm_library.episode_audio(db, post_id) if kind == POST_KIND_AUDIO else None
        if sound is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, e.message)
        path, mime = sound
    return await cm_post_store.file_response(path, mime, f"cm-{post_id}.{cm_library.file_ext(mime)}",
                                             redirect=redirect, byte_range=request.headers.get("range"))


async def _item_file(db: AsyncSession, post: CmPost, index: int, request: Request,
                     headers: Optional[dict] = None, redirect: bool = False) -> Response:
    """Diapo `index` (0 = la première) d'un carrousel, relue depuis l'archive du Drive si elle n'est plus sur le
    serveur ; 404 hors bornes, perdue partout ou publication pas prête."""
    post_id = post.id
    if post.status != POST_READY:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Élément indisponible")
    items = post.items or []
    it = items[index] if 0 <= index < len(items) and isinstance(items[index], dict) else {}
    path, mime = it.get("path"), it.get("mime")
    try:
        if post.kind != POST_KIND_CAROUSEL or not cm.has_file(path):
            path, mime = await cm_library.ensure_item(db, post_id, index)
    except cm_library.MediaError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.message)
    mime = mime or "application/octet-stream"
    return await cm_post_store.file_response(path, mime, f"cm-{post_id}-{index + 1:02d}.{cm_library.file_ext(mime)}",
                                             headers, redirect=redirect, byte_range=request.headers.get("range"))


@router.get("/posts/{post_id}/video")
async def post_video(post_id: int, request: Request, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    """Fichier principal de la publication (vidéo, image, son), avec sa vraie extension."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    return await _main_file(db, post, request)


@router.get("/posts/{post_id}/items/{index}")
async def post_item(post_id: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_cm_user)):
    """Fichier de la diapo `index` (0 = la première) d'un carrousel."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    return await _item_file(db, post, index, request, {"Cache-Control": "private, max-age=300"})


@router.get("/posts/{post_id}/preview")
async def post_preview(post_id: int, request: Request, v: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Miniature en base (WebP), faite tout de suite si elle manque et qu'une source existe. Adresse versionnée
    (`v` = `preview.url` des publications) : gardée en cache tant que `v` est le bon, sinon revalidée par ETag."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    row = await cm_post_preview.ensure(db, post)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de miniature")
    tag = cm_post_preview.etag(row)
    current = v is not None and v == cm_post_preview.version(row.updated_at)
    headers = {"ETag": tag, "Cache-Control": "private, max-age=31536000, immutable" if current else "private, no-cache"}
    asked = request.headers.get("if-none-match") or ""
    if any(t.strip().removeprefix("W/") in (tag, "*") for t in asked.split(",") if t.strip()):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(content=row.data, media_type=row.mime, headers=headers)


def _chosen_ms(targets: list[CmTarget]) -> Optional[int]:
    """Instant de la miniature choisi dans la vidéo : la même règle que la miniature en base."""
    return cm_post_preview.chosen_ms(targets)


async def _thumbnail_file(db: AsyncSession, post: CmPost, targets: list[CmTarget]) -> Optional[str]:
    """Miniature de la publication : la couverture envoyée, sinon l'image de la vidéo à l'instant choisi
    (extraite par ffmpeg, gardée une heure sur le serveur). None : miniature choisie par la plateforme."""
    if cm.has_file(post.cover_path):
        return post.cover_path
    # Image (Instagram, Threads, Facebook) ou story en photo : l'image elle-même ; carrousel : sa première image.
    if (post.kind == POST_KIND_IMAGE or post.kind == POST_KIND_STORY and (post.mime_type or "").startswith("image/")) \
            and cm.has_file(post.media_path):
        return post.media_path
    if post.kind == POST_KIND_CAROUSEL:
        first = next((it for it in post.items or [] if (it.get("mime") or "").startswith("image/")
                      and cm.has_file(it.get("path"))), None)
        return first["path"] if first else None
    if post.kind in TEXT_POST_KINDS or post.kind == POST_KIND_DOCUMENT:
        return None
    # Publiée et archivée : la couverture n'est plus sur le serveur, on la reprend dans le Drive
    # (copie de passage, effacée par le nettoyage au bout d'une heure).
    cover_id = (post.archive or {}).get("cover_id")
    if cover_id and gd.is_enabled():
        cached = str(cm.media_dir() / f"thumb-{post.id}-cover.jpg")
        if os.path.exists(cached):
            return cached
        try:
            await gd.download(cover_id, cached, cm.COVER_MAX_BYTES)
            if os.path.getsize(cached) > 0:
                return cached
        except gd.DriveError:
            pass
        try:
            os.unlink(cached)
        except OSError:
            pass
    ms = _chosen_ms(targets)
    if ms is None or post.status != POST_READY:
        return None
    out = str(cm.media_dir() / f"thumb-{post.id}-{ms}.jpg")
    if os.path.exists(out):
        return out
    if not cm.has_file(post.media_path):
        try:
            post = await cm_library.ensure_media(db, post.id)
        except cm_library.MediaError:
            return None
    import asyncio
    try:
        async with cm_post_store.ffmpeg_input(post.media_path) as source:
            proc = await asyncio.create_subprocess_exec(
                *media_cmd("ffmpeg", "-v", "error", "-y", "-ss", f"{ms / 1000:.3f}", "-i", source, "-frames:v", "1",
                           "-q:v", "3", out), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await asyncio.wait_for(proc.wait(), 60)
    except (OSError, asyncio.TimeoutError):
        return None
    return out if os.path.exists(out) and os.path.getsize(out) > 0 else None


async def _platform_thumbnail(db: AsyncSession, targets: list[CmTarget]) -> Optional[str]:
    """Miniature de la vidéo publiée, telle que la plateforme l'affiche (choisie par elle)."""
    ids = [t.id for t in targets]
    if not ids:
        return None
    return (await db.execute(select(CmVideo.thumbnail_url).where(
        CmVideo.target_id.in_(ids), CmVideo.thumbnail_url.is_not(None)).limit(1))).scalar_one_or_none()


@router.get("/posts/{post_id}/thumbnail")
async def post_thumbnail(post_id: int, request: Request, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Miniature de la publication (image affichée à la place de la vidéo, téléchargeable)."""
    post, tenant = await _get_post(db, user, post_id)
    targets = await _visible_targets(db, tenant, post)
    path = await _thumbnail_file(db, post, targets)
    if not path:
        url = await _platform_thumbnail(db, targets)
        if url:
            return RedirectResponse(url, status_code=status.HTTP_302_FOUND)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Miniature choisie par la plateforme")
    return await cm_post_store.file_response(path, cm.image_mime(path),
                                             f"cm-{post.id}-miniature.{path.rsplit('.', 1)[-1]}",
                                             {"Cache-Control": "private, max-age=300"},
                                             byte_range=request.headers.get("range"))


def _sign_download(post_id: int, kind: str, exp: int) -> str:
    msg = f"cm-dl:{post_id}:{kind}:{exp}".encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, "sha256").hexdigest()[:40]


DL_ITEM_RE = re.compile(r"item-(\d{1,4})")


@router.post("/posts/{post_id}/download-link")
async def post_download_link(post_id: int, kind: Literal["video", "thumbnail", "item"] = Query(...),
                             index: Optional[int] = Query(None, ge=0, le=9999),
                             db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Lien de téléchargement signé (10 minutes) pour l'app : le navigateur du téléphone n'a pas la session.
    `kind=item&index=i` : diapo i (0 = la première) d'un carrousel, l'index faisant partie de la signature."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    if kind != "thumbnail":
        cm_posts.refuse_removed_media(post)
    if kind == "item":
        if index is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "index : numéro de l'élément du carrousel (0 = le premier).")
        if post.kind != POST_KIND_CAROUSEL or index >= len(post.items or []):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Cet élément du carrousel n'existe pas.")
        kind = f"item-{index}"
    exp = int((utcnow() + timedelta(minutes=10)).timestamp())
    return {"url": f"{settings.CM_URL.rstrip('/')}/api/cm/dl/{post.id}/{kind}/{exp}/{_sign_download(post.id, kind, exp)}"}


@router.get("/dl/{post_id}/{kind}/{exp}/{sig}")
async def download_by_link(post_id: int, kind: str, exp: int, sig: str, request: Request,
                           db: AsyncSession = Depends(get_db)):
    item = DL_ITEM_RE.fullmatch(kind)
    if (kind not in ("video", "thumbnail") and item is None) or exp < utcnow().timestamp() \
            or not hmac.compare_digest(sig, _sign_download(post_id, kind, exp)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lien expiré")
    post = await db.get(CmPost, post_id)
    if post is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    if kind == "thumbnail":
        targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
        path = await _thumbnail_file(db, post, list(targets))
        if not path:
            url = await _platform_thumbnail(db, list(targets))
            if url:
                return RedirectResponse(url, status_code=status.HTTP_302_FOUND)
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Miniature choisie par la plateforme")
        return await cm_post_store.file_response(path, cm.image_mime(path),
                                                 f"cm-{post.id}-miniature.{path.rsplit('.', 1)[-1]}", redirect=True,
                                                 byte_range=request.headers.get("range"))
    if item is not None:
        return await _item_file(db, post, int(item.group(1)), request, redirect=True)
    return await _main_file(db, post, request, redirect=True)


@router.get("/posts/{post_id}/cover")
async def post_cover(post_id: int, request: Request, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    if not cm.has_file(post.cover_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de couverture")
    return await cm_post_store.file_response(post.cover_path, cm.image_mime(post.cover_path),
                                             f"cm-{post.id}-couverture.{post.cover_path.rsplit('.', 1)[-1]}",
                                             byte_range=request.headers.get("range"))


@router.get("/posts/{post_id}")
async def get_post(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id)
    targets = cm_clients.targets(await _visible_targets(db, tenant, post))
    if not targets:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    _, names = await _tenant_index(db, tenant)
    total = (await db.execute(select(func.count()).select_from(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
    # `hidden_targets` : cibles sur des comptes que cette personne ne voit pas (tiroir partagé), ou sur une plateforme
    # que son client ne sait pas afficher ; le menu du planning ne propose alors jamais de supprimer la publication
    # (elle n'en connaît pas tout).
    out = (await _with_files(db, await _with_refs(db, [_post_out(post, targets, names, user.id)]), [post]))[0]
    return {**out, "hidden_targets": total - len(targets), "received_bytes": post.received_bytes,
            "download": await cm_post_receive.download_state(db, post.id)}


@router.get("/posts/{post_id}/variants/stats")
async def post_variants_stats(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Versions d'essai Instagram de la publication (principale ou version) et leurs derniers chiffres, côte à côte."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    return await cm_trials.comparison(db, tenant, post)


def _only_targets(raw: Optional[str]) -> Optional[set[int]]:
    """`only_targets=1,2` → {1, 2} ; vide → rien ; absent → None (toutes les cibles)."""
    if raw is None:
        return None
    try:
        return {int(x) for x in raw.split(",") if x.strip()}
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "only_targets : identifiants de cibles séparés par des virgules.")


@router.delete("/posts/{post_id}")
async def delete_post(post_id: int, request: Request, only_targets: Optional[str] = Query(None, max_length=2000),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Annule les publications pas encore parties de cette vidéo. `only_targets` (« 1,2 ») : seulement ces cibles
    (celles que la personne a confirmées) ; une cible ajoutée entre-temps, ou sur un compte qu'elle ne voit pas, reste.
    Le fichier n'est effacé que si plus rien n'est à venir (`deleted`). Fait par une personne (session) : définitif,
    la routine ne recrée ni ces cibles ni la publication (`removed_at`)."""
    only = _only_targets(only_targets)
    person = _bearer(request) is None
    post, tenant = await _get_post(db, user, post_id, lock=True)
    cm_access.require(tenant, "edit")
    targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id).with_for_update())).scalars().all()
    for t in targets:
        if t.status in T_EDITABLE and cm_access.can_edit_account(tenant, t.platform, t.account_id) \
                and (only is None or t.id in only):
            t.status = T_CANCELLED
            cm_events.emit_target(t, "cancelled")
            if person:
                t.removed_at = t.removed_at or utcnow()
    deleted = all(t.status in T_FINAL for t in targets)
    if deleted:
        await cm_post_store.release_media(db, post, "cancelled")
        if post.status == POST_RECEIVING:
            post.status = POST_CANCELLED
    await db.commit()
    return {"ok": True, "deleted": deleted}


# --------------------------------------------------------------------------
# Brouillons (page Brouillons) : publication prête dont les cibles restent DRAFT (le répartiteur ne prend que les
# SCHEDULED : rien ne part) ; CmPost.draft_at = mise de côté le …
# --------------------------------------------------------------------------

async def _draft_scope(db: AsyncSession, user: User, org_id: Optional[int], group_id: Optional[int]):
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant, group_id)
    return tenant, accounts, names


def _draft_conds(tenant: Tenant, accounts) -> list:
    return [tenant.where(CmPost), CmPost.draft_at.is_not(None), CmPost.status == POST_READY,
            CmTarget.status == T_DRAFT, _account_filter(CmTarget, accounts)]


@router.get("/drafts")
async def list_drafts(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                      limit: int = Query(100, ge=1, le=200),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Brouillons du périmètre (le plus récent d'abord) : publications mises de côté, avec leurs cibles DRAFT visibles."""
    tenant, accounts, names = await _draft_scope(db, user, org_id, group_id)
    if not accounts:
        return {"items": []}
    ids = [r[0] for r in (await db.execute(
        select(CmPost.id).join(CmTarget, CmTarget.post_id == CmPost.id).where(*_draft_conds(tenant, accounts))
        .group_by(CmPost.id, CmPost.draft_at).order_by(CmPost.draft_at.desc(), CmPost.id.desc()).limit(limit))).all()]
    if not ids:
        return {"items": []}
    posts = {p.id: p for p in (await db.execute(select(CmPost).where(CmPost.id.in_(ids)))).scalars()}
    targets = await _targets_of(db, ids)
    keep = {(p, a.id) for p, a in accounts}
    out = [_post_out(posts[i], [t for t in targets.get(i, []) if (t.platform, t.account_id) in keep and t.status == T_DRAFT],
                     names, user.id) for i in ids if i in posts]
    return {"items": await _with_files(db, await _with_refs(db, out), list(posts.values()))}


@router.get("/drafts/count")
async def count_drafts(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant, accounts, _ = await _draft_scope(db, user, org_id, group_id)
    if not accounts:
        return {"n": 0}
    n = (await db.execute(select(func.count(func.distinct(CmPost.id))).select_from(CmPost)
                          .join(CmTarget, CmTarget.post_id == CmPost.id).where(*_draft_conds(tenant, accounts)))).scalar() or 0
    return {"n": n}


@router.post("/posts/{post_id}/hold")
async def hold_post(post_id: int, only_targets: Optional[str] = Query(None, max_length=2000),
                    db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Met une publication programmée en brouillon : ses cibles SCHEDULED (que la personne peut modifier ;
    `only_targets` : seulement celles-ci) repassent DRAFT, rien ne part. 409 : plus rien à mettre de côté (déjà
    parti, en cours d'envoi) ou vidéo pas encore reçue."""
    only = _only_targets(only_targets)
    post, tenant = await _get_post(db, user, post_id, lock=True)
    cm_access.require(tenant, "edit")
    if post.status != POST_READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'est pas encore prête : réessayez dans un instant.")
    targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id).with_for_update())).scalars().all()
    held = 0
    for t in targets:
        if t.status == T_SCHEDULED and cm_access.can_edit_account(tenant, t.platform, t.account_id) \
                and (only is None or t.id in only):
            t.status = T_DRAFT
            held += 1
    if not held:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication est déjà partie ou en cours d'envoi : rien à mettre en brouillon.")
    post.draft_at = utcnow()
    await db.commit()
    _, names = await _tenant_index(db, tenant)
    visible = [t for t in targets if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    return (await _with_files(db, await _with_refs(db, [_post_out(post, visible, names, user.id)]), [post]))[0]


class ScheduleIn(BaseModel):
    scheduled_at: Optional[datetime] = None
    now: bool = False


@router.post("/posts/{post_id}/schedule")
async def schedule_draft(post_id: int, body: ScheduleIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Programme un brouillon : ses cibles DRAFT (que la personne peut modifier) passent SCHEDULED, à `scheduled_at`,
    tout de suite (`now`), ou sinon chacune à son heure si elle est encore à venir (400 sinon : choisir une heure)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    targets = await cm_posts.schedule_draft(db, tenant, post, immediate=body.now, scheduled_at=body.scheduled_at)
    await cm_journeys.milestone(db, user, cm_journeys.POST_SCHEDULED)
    _, names = await _tenant_index(db, tenant)
    visible = [t for t in targets if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    return (await _with_files(db, await _with_refs(db, [_post_out(post, visible, names, user.id)]), [post]))[0]


class TargetPatch(BaseModel):
    scheduled_at: Optional[datetime] = None
    options: Optional[dict[str, Any]] = None
    others: Optional[list[int]] = None


ALREADY_GONE = "Cette publication est déjà partie : elle ne peut plus être modifiée."
NOTHING_TO_APPLY = "Rien à reporter sur cette plateforme."
TIME_KEPT = "Déjà publiée : l'heure ne change pas."


class _TargetEdit(NamedTuple):
    t: CmTarget
    adapter: Any
    online: bool
    options: Optional[dict]
    when: Optional[datetime]
    changes: dict


def _editable_status(t: CmTarget) -> tuple[bool, bool]:
    """(modifiable, publiée et modifiable en ligne) : cible pas encore partie, ou publiée sur une plateforme qui la
    laisse modifier."""
    adapter = platforms.find(t.platform)
    online = t.status == T_PUBLISHED and adapter is not None and adapter.editable_online
    return t.status in (T_DRAFT, T_SCHEDULED, T_PAUSED) or online, online


async def _target_edit(db: AsyncSession, user: User, tenant: Tenant, t: CmTarget, post: CmPost,
                       patch: Optional[dict[str, Any]], scheduled_at: Optional[datetime],
                       access: dict) -> _TargetEdit:
    """Modification d'une cible vérifiée sans rien écrire (règles de PATCH /targets/{id}) ; `access` : cache des
    droits aux réseaux (cm_platform_access.require), partagé par les cibles d'une même requête."""
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    adapter = platforms.get(t.platform)
    editable, online = _editable_status(t)
    if not editable:
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_GONE)
    await cm_platform_access.require(db, user, t.platform, access)
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    options = None
    if patch is not None:
        merged = {**(t.options or {}), **patch}
        merged.pop("username", None)
        options = cm.normalize_options(t.platform, acc, merged, post.title, post.caption or "")
        err = adapter.kind_refused(acc, post.kind or POST_KIND_VIDEO, options) or \
            adapter.video_refused(acc, options, post.duration_sec)
        if not err and post.kind in TEXT_POST_KINDS:     # publication sans fichier : texte vide refusé
            err = adapter.check_text_post(options)
        if err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
    changes = cm_posts.target_changes(t, options, scheduled_at)
    refusal = adapter.online_edit_refused(acc, t, changes)
    if refusal:
        raise HTTPException(status.HTTP_409_CONFLICT, refusal)
    when = cm.check_schedule(scheduled_at) if scheduled_at is not None and not online else None
    return _TargetEdit(t, adapter, online, options, when, changes)


async def _save_edit(db: AsyncSession, e: _TargetEdit) -> None:
    if e.online and e.changes:
        await e.adapter.target_changed(db, e.t)
    if e.options is not None:
        held = {k: v for k, v in (e.t.options or {}).items() if k in e.adapter.server_options}
        e.t.options = {**e.options, **held}
    if e.when is not None:
        e.t.scheduled_at = e.when


async def _other_edits(db: AsyncSession, user: User, tenant: Tenant, post: CmPost, common: dict,
                       ids: list[int], access: dict) -> tuple[list[_TargetEdit], list[dict]]:
    """Changements communs d'une cible (texte, titre, miniature, heure : cm_posts.common_changes) reportés sur les
    cibles `ids` du même post, toutes vérifiées avant d'écrire : un contenu refusé (400) arrête tout et nomme la
    plateforme. Une cible partie, refusée pour une autre raison (droits, plateforme) ou que rien ne change est laissée
    et rendue avec sa raison ; une cible publiée garde son heure."""
    rows = (await db.execute(select(CmTarget).where(CmTarget.id.in_(ids), CmTarget.post_id == post.id)
                             .with_for_update())).scalars().all()
    found = {o.id: o for o in rows if cm_access.account_allowed(tenant, o.platform, o.account_id)}
    if len(found) != len(ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    edits, report = [], []
    for o in (found[i] for i in ids):
        adapter = platforms.get(o.platform)
        editable, online = _editable_status(o)
        patch = cm_posts.common_patch(adapter, common)
        when = None if online else common.get("scheduled_at")
        reason = ALREADY_GONE if not editable else NOTHING_TO_APPLY if not patch and when is None else None
        if reason:
            report.append({"id": o.id, "platform": o.platform, "applied": False, "note": reason})
            continue
        try:
            e = await _target_edit(db, user, tenant, o, post, patch or None, when, access)
        except HTTPException as err:
            if err.status_code == status.HTTP_400_BAD_REQUEST:
                raise HTTPException(err.status_code, f"{adapter.label} : {err.detail}")
            report.append({"id": o.id, "platform": o.platform, "applied": False, "note": str(err.detail)})
            continue
        if not e.changes:
            report.append({"id": o.id, "platform": o.platform, "applied": False, "note": NOTHING_TO_APPLY})
            continue
        edits.append(e)
        note = TIME_KEPT if online and "scheduled_at" in common else None
        report.append({"id": o.id, "platform": o.platform, "applied": True, "note": note})
    return edits, report


@router.patch("/targets/{target_id}")
async def update_target(target_id: int, body: TargetPatch, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user), background: BackgroundTasks = None):
    """Heure et/ou textes d'une cible pas encore partie (DRAFT, SCHEDULED, PAUSED : elle reste en pause), ou publiée
    sur une plateforme qui la laisse modifier (`editable_online` : l'heure ne change plus, la plateforme reçoit le
    reste au passage suivant du planificateur). `options` partielles, fusionnées avec les options de la cible puis
    revérifiées (mêmes règles que POST /posts) ; une clé à null revient au texte commun du post ; les hashtags ne
    sont ajoutés que s'ils manquent ; les clés tenues par cm (`server_options`) restent celles de la cible. La
    plateforme peut refuser un changement (`online_edit_refused`) ; une cible publiée modifiée lui est signalée
    (`target_changed`).
    `others` : autres cibles du même post qui reçoivent les mêmes changements de texte, titre, miniature et heure
    (`_other_edits`), dans la même écriture ; le texte et le titre deviennent aussi ceux du post. La réponse
    porte alors `others` : [{id, platform, applied, note}]."""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    access: dict = {}
    source = await _target_edit(db, user, tenant, t, post, body.options, body.scheduled_at, access)
    edits, report = [source], None
    ids = [i for i in dict.fromkeys(body.others or []) if i != t.id]
    if ids:
        common = cm_posts.common_changes(source.adapter, source.changes, body.options)
        if source.when is None:                          # heure gardée par la cible : rien à reporter
            common.pop("scheduled_at", None)
        more, report = await _other_edits(db, user, tenant, post, common, ids, access)
        edits += more
        if more and common.get("text") is not None:
            post.caption = str(common["text"])
        if more and common.get("title"):
            post.title = str(common["title"])[:200]
    for e in edits:
        await _save_edit(db, e)
    await db.commit()
    thumb_keys = {a.thumbnail_option for a in platforms.ALL if a.thumbnail_option}
    if any(thumb_keys & e.changes.keys() for e in edits) and not post.cover_path:
        _preview_later(background, db, post.id)          # instant de la miniature choisi : l'image de l'aperçu suit
    _, names = await _tenant_index(db, tenant)
    out = _target_out(t, names)
    if report is not None:
        out["others"] = report
    return out


@router.put("/targets/{target_id}/captions")
async def put_target_captions(target_id: int, request: Request, language: str = Query(..., max_length=20),
                              name: Optional[str] = Query(None, max_length=500), db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_cm_user)):
    """Sous-titres d'une cible YouTube (corps brut .srt ou .vtt, 2 Mo au plus), un fichier par langue : un nouveau
    fichier remplace celui de sa langue. Envoyés à la vidéo par le planificateur (services/youtube_captions.py),
    état dans `options.youtube_upload.captions`. 400 : fichier trop lourd ou sans horodatage ; 409 : chaîne sans
    youtube.force-ssl, ou publication fermée. → la cible."""
    t, _, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    await cm_platform_access.require(db, user, t.platform)
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    data = await youtube_captions.read_limited(request.stream())
    await youtube_captions.put(db, t, acc, language, name, data)
    await db.commit()
    _, names = await _tenant_index(db, tenant)
    return _target_out(t, names)


@router.delete("/targets/{target_id}/captions/{language}")
async def delete_target_captions(target_id: int, language: str, db: AsyncSession = Depends(get_db),
                                 user: User = Depends(get_cm_user)):
    """Sous-titres d'une langue retirés d'une cible YouTube : supprimés chez YouTube s'ils y sont (409 : chaîne sans
    youtube.force-ssl ; 502 : refus de YouTube), sinon seulement le fichier gardé par cm. → la cible."""
    t, _, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    await youtube_captions.remove(db, t, acc, language)
    await db.commit()
    _, names = await _tenant_index(db, tenant)
    return _target_out(t, names)


@router.post("/targets/{target_id}/publish-now")
async def publish_now(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_SCHEDULED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas en attente.")
    await cm_platform_access.require(db, user, t.platform)
    cm_posts.refuse_removed_media(post)
    t.scheduled_at = utcnow()
    await db.commit()
    cm_jobs.launch(t.id)
    _, names = await _tenant_index(db, tenant)
    return _target_out(t, names)


@router.post("/targets/{target_id}/cancel")
async def cancel_target(target_id: int, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    """Annule une cible pas encore partie, ou retire une cible en échec ou un brouillon TikTok (INBOX) : elle sort du
    planning. Brouillon : rien n'est supprimé dans l'app TikTok (l'API ne le permet pas).
    Par une personne (session) : définitif (`removed_at`), la routine (jeton de service) ne peut pas la rajouter par
    POST /posts/{id}/targets ; une personne le peut. Par le jeton : la plateforme peut être rajoutée."""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status not in CANCELLABLE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication est déjà partie : elle ne peut plus être annulée.")
    t.status = T_CANCELLED
    cm_events.emit_target(t, "cancelled")
    if _bearer(request) is None:
        t.removed_at = t.removed_at or utcnow()
    await db.commit()
    _, names = await _tenant_index(db, tenant)
    return _target_out(t, names)


@router.delete("/targets/{target_id}/published")
async def remove_published_target(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """« Supprimer » une publication déjà en ligne (cible PUBLISHED) : retirée du calendrier seulement, définitivement
    (services/cm_remove.py) ; elle reste en ligne chez la plateforme (rien n'y est supprimé). → {platform}"""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_PUBLISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas en ligne.")
    out = await cm_remove.remove_online(db, user.id, t.platform, t.account_id, t.external_id, target=t)
    await db.commit()
    return out


@router.delete("/videos/{video_id}")
async def remove_video(video_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """« Supprimer » une vidéo relevée sur un compte (publiée depuis Chapote ou ailleurs) : retirée du calendrier
    seulement, comme DELETE /targets/{id}/published. Le tiroir est celui, parmi ceux que je vois, qui contient le
    compte."""
    v = await db.get(CmVideo, video_id)
    tenant = None
    if v is not None:
        for tn in await cm_access._all_tenants(db, user):
            accounts, _ = await _tenant_index(db, tn)
            if (v.platform, v.account_id) in {(p, a.id) for p, a in accounts}:
                tenant = tn
                break
    if v is None or tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, v.platform, v.account_id, "edit")
    target = await db.get(CmTarget, v.target_id) if v.target_id else None
    out = await cm_remove.remove_online(db, user.id, v.platform, v.account_id, v.external_id, target=target)
    await db.commit()
    return out


class RetryIn(BaseModel):
    scheduled_at: Optional[datetime] = None


@router.post("/targets/{target_id}/retry")
async def retry_target(target_id: int, body: RetryIn = RetryIn(), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    t, post, tenant = await _get_target(db, user, target_id)
    await cm_platform_access.require(db, user, t.platform)
    await cm_posts.retry_target(db, tenant, t, post, body.scheduled_at)
    _, names = await _tenant_index(db, tenant)
    return _target_out(t, names)


class PublishedIn(BaseModel):
    url: Optional[str] = Field(default=None, max_length=500)
    published_at: Optional[datetime] = None


TIKTOK_VIDEO_RE = platforms.tiktok.MANUAL_LINK_RE   # même objet (^https://(www.|m.|vm.|vt.)?tiktok.com/…)


TIKTOK_FULL_RE = re.compile(r"^https://(?:www\.)?tiktok\.com/@[\w.]+/video/\d+")


async def resolve_tiktok_link(url: str) -> Optional[str]:
    """Lien court de partage TikTok (vm.tiktok.com/…) → https://www.tiktok.com/@compte/video/<id>, d'après sa
    redirection (une seule, sans la suivre). None si TikTok ne répond pas comme prévu."""
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
            resp = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
    except httpx.HTTPError:
        return None
    m = TIKTOK_FULL_RE.match(resp.headers.get("location") or "")
    return m.group(0) if m else None


@router.post("/targets/{target_id}/published")
async def mark_published(target_id: int, body: PublishedIn = PublishedIn(), db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Brouillon TikTok (INBOX) publié à la main dans l'app : TikTok ne le signale pas, on le note ici
    (lien facultatif, heure = maintenant par défaut)."""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_INBOX:
        raise HTTPException(status.HTTP_409_CONFLICT, "Seul un brouillon envoyé dans l'app TikTok peut être marqué publié.")
    url = (body.url or "").strip() or None
    if url and not TIKTOK_VIDEO_RE.match(url):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lien TikTok non reconnu (https://www.tiktok.com/@compte/video/…).")
    if url and "/video/" not in url:
        url = await resolve_tiktok_link(url) or url   # lien court de partage (vm.tiktok.com/…) : lien complet
    m = re.search(r"/video/(\d+)", url or "")
    t.url = url or t.url
    t.external_id = m.group(1) if m else t.external_id
    t.published_at = cm.to_utc_naive(body.published_at) or utcnow()
    t.notice = None
    await cm_jobs._record_published(db, t, post)
    await db.commit()
    _, names = await _tenant_index(db, tenant)
    return _target_out(t, names)


@router.post("/targets/{target_id}/resend-draft")
async def resend_draft(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Brouillon TikTok supprimé dans l'app : renvoyé tout de suite (même vidéo, même légende, en brouillon)."""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_INBOX:
        raise HTTPException(status.HTTP_409_CONFLICT, "Seul un brouillon envoyé dans l'app TikTok peut être renvoyé.")
    if post.status != POST_READY or not (post.media_path or post.asset_id or (post.archive or {}).get("video_id")):
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'est plus disponible : recréez la publication.")
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    if not cm.can_publish(t.platform, acc):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce compte doit d'abord être reconnecté.")
    t.options = {**(t.options or {}), "mode": "draft"}
    t.status, t.scheduled_at = T_SCHEDULED, utcnow()
    t.fail_reason = t.error_message = t.notice = None
    t.tiktok_post_id, t.attempts = None, 0
    cm_events.emit_target(t, "scheduled")
    await db.commit()
    cm_jobs.launch(t.id)
    _, names = await _tenant_index(db, tenant)
    return _target_out(t, names)


# --------------------------------------------------------------------------
# Vidéo pour Instagram (lien signé, temporaire)
# --------------------------------------------------------------------------

# Plateformes qui téléchargent elles-mêmes le fichier par un lien signé (Meta) : ("instagram", "threads", "facebook").
# Façade (tuple figé à l'import) ; les routes lisent le registre à l'appel (`_pulls_media`).
PULL_PLATFORMS = tuple(a.name for a in platforms.ALL if a.pulls_media)


def _pulls_media(platform: str) -> bool:
    a = platforms.find(platform)
    return a is not None and a.pulls_media


@router.get("/media/{target_id}/{exp}/{sig}")
async def media(target_id: int, exp: int, sig: str, request: Request, db: AsyncSession = Depends(get_db)):
    sig = sig.rsplit(".", 1)[0]
    if not cm.check_media_link(target_id, exp, sig):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    t = await db.get(CmTarget, target_id)
    post = await db.get(CmPost, t.post_id) if t is not None else None
    if t is None or not _pulls_media(t.platform) or t.status != T_PUBLISHING or post is None \
            or not cm.has_file(post.media_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    return await cm_post_store.file_response(post.media_path, post.mime_type or "video/mp4",
                                             headers={"Cache-Control": "private, no-store"},
                                             byte_range=request.headers.get("range"))


@router.get("/media/{target_id}/i{item}/{exp}/{sig}")
async def media_item(target_id: int, item: int, exp: int, sig: str, request: Request,
                     db: AsyncSession = Depends(get_db)):
    """Élément `item` d'un carrousel (lien signé, comme /media/{cible}/…)."""
    sig = sig.rsplit(".", 1)[0]
    if not cm.check_media_link(target_id, exp, sig, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    t = await db.get(CmTarget, target_id)
    post = await db.get(CmPost, t.post_id) if t is not None else None
    items = (post.items or []) if post is not None else []
    it = items[item] if 0 <= item < len(items) else None
    if t is None or not _pulls_media(t.platform) or t.status != T_PUBLISHING or not it \
            or not cm.has_file(it.get("path")):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    return await cm_post_store.file_response(it["path"], it.get("mime") or "video/mp4",
                                             headers={"Cache-Control": "private, no-store"},
                                             byte_range=request.headers.get("range"))


def _serves_cover(platform: str) -> bool:
    """Couverture téléchargée par la plateforme par lien signé (Instagram)."""
    a = platforms.find(platform)
    return a is not None and a.serves_cover


@router.get("/cover/{target_id}/{exp}/{sig}")
async def cover(target_id: int, exp: int, sig: str, request: Request, db: AsyncSession = Depends(get_db)):
    sig = sig.rsplit(".", 1)[0]
    if not cm.check_cover_link(target_id, exp, sig):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    t = await db.get(CmTarget, target_id)
    post = await db.get(CmPost, t.post_id) if t is not None else None
    if t is None or not _serves_cover(t.platform) or t.status != T_PUBLISHING or post is None \
            or not cm.has_file(post.cover_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    return await cm_post_store.file_response(post.cover_path, cm.image_mime(post.cover_path),
                                             headers={"Cache-Control": "private, no-store"},
                                             byte_range=request.headers.get("range"))


# --------------------------------------------------------------------------
# Routine Claude (jeton de service) : Instagram géré par la routine
# --------------------------------------------------------------------------

async def _routine_target(db: AsyncSession, user: User, target_id: int) -> tuple[CmTarget, CmPost, InstagramAccount]:
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    # Routine Claude : mode propre aux comptes Instagram (InstagramAccount.mode), littéral gardé.
    acc = await db.get(InstagramAccount, t.account_id) if t.platform == "instagram" else None
    if acc is None or acc.mode != IG_MODE_ROUTINE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    return t, post, acc


def _routine_out(t: CmTarget, post: CmPost, acc: InstagramAccount) -> dict:
    o = t.options or {}
    return {
        "id": t.id, "status": t.status, "username": acc.username, "account_id": acc.id,
        "scheduled_at": cm.iso(t.scheduled_at), "title": post.title, "caption": o.get("caption") or "",
        "share_to_feed": o.get("share_to_feed", True), "thumb_offset_ms": o.get("thumb_offset_ms"),
        "collaborators": o.get("collaborators") or [],
        "duration_sec": post.duration_sec, "video_size": post.video_size, "mime_type": post.mime_type,
        "video_url": f"/api/cm/routine/targets/{t.id}/video" if post.media_path else None,
    }


@router.get("/routine/due")
async def routine_due(org_id: Optional[int] = Query(None), ahead_minutes: int = Query(0, ge=0, le=1440),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    """Publications Instagram à faire par la routine : arrivées à leur heure (AWAITING_ROUTINE),
    prises en charge non confirmées, et celles prévues dans les `ahead_minutes` à venir."""
    tenant = await _tenant(db, user, org_id)
    accounts = {a.id: a for a in (await db.execute(select(InstagramAccount).where(
        tenant.where(InstagramAccount), InstagramAccount.mode == IG_MODE_ROUTINE,
        InstagramAccount.revoked_at.is_(None)))).scalars().all()
        if cm_access.account_allowed(tenant, "instagram", a.id)}
    if not accounts:
        return []
    # Les cibles arrivées à leur heure passent d'abord en AWAITING_ROUTINE (routine : Instagram seul).
    now = utcnow()
    due = (await db.execute(select(CmTarget.id).where(
        CmTarget.platform == "instagram", CmTarget.account_id.in_(list(accounts)),
        CmTarget.status == T_SCHEDULED, CmTarget.scheduled_at <= now))).scalars().all()
    for target_id in due:
        await cm_jobs.dispatch_target(db, target_id)
    rows = (await db.execute(select(CmTarget).where(
        CmTarget.platform == "instagram", CmTarget.account_id.in_(list(accounts)),
        (CmTarget.status.in_((T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED)))
        | ((CmTarget.status == T_SCHEDULED) & (CmTarget.scheduled_at <= now + timedelta(minutes=ahead_minutes))))
        .order_by(CmTarget.scheduled_at))).scalars().all()
    out = []
    for t in rows:
        post = await db.get(CmPost, t.post_id)
        if post is not None and post.status == POST_READY:
            out.append(_routine_out(t, post, accounts[t.account_id]))
    return out


@router.get("/routine/user-stories")
async def routine_user_stories(q: Optional[str] = None, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_routine_user)):
    """Carnet des user stories (/admin/user-stories) en lecture seule pour la routine Claude : mêmes données et même
    ordre que GET /admin/user-stories (priorité, puis modification la plus récente). Écrire reste réservé à
    l'administration (superadmin, second facteur)."""
    return [cm_user_stories.out(s) for s in await cm_user_stories.all_stories(db, q)]


# Tickets des user stories pour la routine Claude (docs/CM_ROUTINES.md « User stories (routine) ») : mêmes
# règles que l'administration (services/cm_user_stories.py), auteur « service » dans l'historique. Le compte du
# jeton doit être superadmin (sinon 403), comme une session de l'administration.
ROUTINE_STORIES_BASE = "/api/cm/routine/user-stories"


async def get_routine_superadmin(user: User = Depends(get_routine_user), db: AsyncSession = Depends(get_db)) -> User:
    # Admin de cm, ou le compte de service de la routine (superadmin de chapote.fr depuis toujours).
    from src.services import memberships
    if not (user.is_superadmin or await memberships.is_admin_db(db, user, "cm")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
    return user


class RoutineStoryIn(BaseModel):
    title: Optional[str] = Field(None, max_length=cm_user_stories.MAX_TITLE)
    story: Optional[str] = Field(None, max_length=cm_user_stories.MAX_STORY)
    details: Optional[str] = Field(None, max_length=cm_user_stories.MAX_DETAILS)
    area: Optional[str] = Field(None, max_length=cm_user_stories.MAX_AREA)
    status: Optional[Literal["idea", "planned", "in_progress", "done", "dropped"]] = None
    priority: Optional[Literal["high", "medium", "low"]] = None


class RoutineStoryCommentIn(BaseModel):
    body: str = Field(..., max_length=cm_user_stories.MAX_COMMENT)


def _story_error(err: "cm_user_stories.StoryError") -> HTTPException:
    return HTTPException(err.status, str(err))


async def _routine_story(db: AsyncSession, story_id: int):
    try:
        return await cm_user_stories.get_story(db, story_id)
    except cm_user_stories.StoryError as err:
        raise _story_error(err)


@router.get("/routine/user-stories/history")
async def routine_stories_history(since: Optional[str] = None, story_id: Optional[int] = None,
                                  after_id: Optional[int] = None, before_id: Optional[int] = None,
                                  limit: int = Query(100, ge=1, le=cm_user_stories.HISTORY_LIMIT),
                                  db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_superadmin)):
    try:
        return await cm_user_stories.history(db, since=cm_user_stories.parse_since(since), story_id=story_id,
                                             after_id=after_id, before_id=before_id, limit=limit)
    except cm_user_stories.StoryError as err:
        raise _story_error(err)


@router.post("/routine/user-stories", status_code=status.HTTP_201_CREATED)
async def routine_create_story(body: RoutineStoryIn, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_routine_superadmin)):
    try:
        s = await cm_user_stories.create_story(db, body.model_dump(exclude_unset=True), cm_user_stories.service(user))
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await db.commit()
    await db.refresh(s)
    return cm_user_stories.out(s)


@router.get("/routine/user-stories/{story_id}")
async def routine_story_detail(story_id: int, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_routine_superadmin)):
    return await cm_user_stories.detail(db, await _routine_story(db, story_id), ROUTINE_STORIES_BASE)


@router.patch("/routine/user-stories/{story_id}")
async def routine_update_story(story_id: int, body: RoutineStoryIn, db: AsyncSession = Depends(get_db),
                               user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        await cm_user_stories.update_story(db, s, body.model_dump(exclude_unset=True), cm_user_stories.service(user))
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await db.commit()
    await db.refresh(s)
    return cm_user_stories.out(s)


@router.post("/routine/user-stories/{story_id}/comments", status_code=status.HTTP_201_CREATED)
async def routine_story_comment(story_id: int, body: RoutineStoryCommentIn, db: AsyncSession = Depends(get_db),
                                user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        c = await cm_user_stories.add_comment(db, s, body.body, cm_user_stories.service(user))
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await db.commit()
    return await cm_user_stories.comment_out(db, c)


@router.post("/routine/user-stories/{story_id}/media", status_code=status.HTTP_201_CREATED)
async def routine_story_media(story_id: int, file: UploadFile = File(...), caption: Optional[str] = Form(None),
                              comment_id: Optional[int] = Form(None), db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        data = await cm_user_stories.read_upload(file)
        m = await cm_user_stories.add_media(db, s, file.filename, data, cm_user_stories.service(user),
                                            caption=caption, comment_id=comment_id)
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await cm_user_stories.commit_media(db, m)
    return await cm_user_stories.media_out(db, m, ROUTINE_STORIES_BASE)


@router.get("/routine/user-stories/{story_id}/media/{media_id}")
async def routine_story_media_file(story_id: int, media_id: int, db: AsyncSession = Depends(get_db),
                                   user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        m = await cm_user_stories.get_media(db, s, media_id)
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    return cm_user_stories.media_response(m)


@router.delete("/routine/user-stories/{story_id}/media/{media_id}")
async def routine_story_media_delete(story_id: int, media_id: int, db: AsyncSession = Depends(get_db),
                                     user: User = Depends(get_routine_superadmin)):
    s = await _routine_story(db, story_id)
    try:
        keys = await cm_user_stories.delete_media(db, s, await cm_user_stories.get_media(db, s, media_id),
                                                  cm_user_stories.service(user))
    except cm_user_stories.StoryError as err:
        raise _story_error(err)
    await db.commit()
    cm_user_stories.remove_files(keys)
    return {"ok": True}


@router.get("/routine/targets/{target_id}/video")
async def routine_video(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if t.status not in (T_SCHEDULED, T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED) or not cm.has_file(post.media_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo indisponible")
    await db.commit()
    return await cm_post_store.file_response(post.media_path, post.mime_type or "video/mp4",
                                             f"cm-{t.id}.{'mov' if post.mime_type == 'video/quicktime' else 'mp4'}")


@router.get("/routine/targets/{target_id}/cover")
async def routine_cover(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if not cm.has_file(post.cover_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de couverture")
    await db.commit()
    return await cm_post_store.file_response(post.cover_path, cm.image_mime(post.cover_path),
                                             f"cm-{t.id}-couverture.{post.cover_path.rsplit('.', 1)[-1]}")


@router.post("/routine/targets/{target_id}/claim")
async def routine_claim(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if t.status == T_ROUTINE_CLAIMED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Publication déjà prise en charge.")
    if t.status != T_AWAITING_ROUTINE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas à faire maintenant.")
    t.status, t.claimed_at = T_ROUTINE_CLAIMED, utcnow()
    await db.commit()
    return _routine_out(t, post, acc)


class RoutineDoneIn(BaseModel):
    url: Optional[str] = Field(default=None, max_length=500)
    external_id: Optional[str] = Field(default=None, max_length=100)
    published_at: Optional[datetime] = None


@router.post("/routine/targets/{target_id}/done")
async def routine_done(target_id: int, body: RoutineDoneIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if t.status not in (T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED):
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas en cours.")
    if body.url and not body.url.startswith("https://"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lien de la publication invalide.")
    t.url = body.url
    t.external_id = body.external_id or (body.url.rstrip("/").rsplit("/", 1)[-1] if body.url else None)
    t.published_at = cm.to_utc_naive(body.published_at) or utcnow()
    t.status = T_PUBLISHED
    cm_events.emit_target(t, "published", url=t.url, external_id=t.external_id)
    if t.external_id:
        await cm.upsert_video(db, "instagram", acc.id, t.external_id, target_id=t.id, url=t.url,
                              title=(t.options or {}).get("caption") or post.title, published_at=t.published_at,
                              duration_sec=post.duration_sec)
    await db.commit()
    return _routine_out(t, post, acc)


class RoutineFailedIn(BaseModel):
    message: str = Field(min_length=1, max_length=500)


@router.post("/routine/targets/{target_id}/failed")
async def routine_failed(target_id: int, body: RoutineFailedIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if t.status not in (T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED):
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas en cours.")
    cm_jobs.fail_target(t, "routine_failed", f"Routine : {body.message}")
    await db.commit()
    return _routine_out(t, post, acc)


class RoutineVideoIn(BaseModel):
    external_id: Optional[str] = Field(default=None, max_length=255)
    url: Optional[str] = Field(default=None, max_length=500)
    caption: Optional[str] = Field(default=None, max_length=5000)
    thumbnail_url: Optional[str] = Field(default=None, max_length=1000)
    published_at: Optional[datetime] = None
    duration_sec: Optional[float] = None
    views: Optional[int] = Field(default=None, ge=0)
    likes: Optional[int] = Field(default=None, ge=0)
    comments: Optional[int] = Field(default=None, ge=0)
    shares: Optional[int] = Field(default=None, ge=0)
    saves: Optional[int] = Field(default=None, ge=0)


class RoutineStatsIn(BaseModel):
    org_id: Optional[int] = None
    username: str = Field(min_length=1, max_length=60)
    followers: Optional[int] = Field(default=None, ge=0)
    media_count: Optional[int] = Field(default=None, ge=0)
    views: Optional[int] = Field(default=None, ge=0)
    likes: Optional[int] = Field(default=None, ge=0)
    videos: list[RoutineVideoIn] = Field(default_factory=list, max_length=500)


class RoutineDayIn(BaseModel):
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    views: Optional[int] = Field(default=None, ge=0)              # vues de ce jour-là
    followers_gained: Optional[int] = Field(default=None, ge=0)   # nouveaux abonnés ce jour-là


class RoutineHistoryIn(BaseModel):
    org_id: Optional[int] = None
    username: str = Field(min_length=1, max_length=60)
    days: list[RoutineDayIn] = Field(default_factory=list, max_length=800)


@router.post("/routine/stats/history")
async def routine_stats_history(body: RoutineHistoryIn, db: AsyncSession = Depends(get_db),
                                user: User = Depends(get_routine_user)):
    """Historique d'un compte Instagram « géré par la routine » d'avant le premier relevé de Chapote
    (chiffres jour par jour d'Instagram) : les courbes de la page Stats remontent jusque-là."""
    tenant = await _tenant(db, user, body.org_id)
    username = _clean_username(body.username)
    acc = (await db.execute(select(InstagramAccount).where(
        tenant.where(InstagramAccount), InstagramAccount.revoked_at.is_(None),
        func.lower(InstagramAccount.username) == username.lower(), InstagramAccount.mode == IG_MODE_ROUTINE)
    )).scalars().first()
    if acc is None or not cm_access.account_allowed(tenant, "instagram", acc.id):    # tiroir partagé : ses groupes
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte Instagram introuvable")
    cm_access.require_account(tenant, "instagram", acc.id, "edit")
    added = await cm.backfill_history(db, "instagram", acc.id, [d.model_dump() for d in body.days])
    return {"added": added}


@router.post("/routine/stats")
async def routine_stats(body: RoutineStatsIn, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_routine_user)):
    """Chiffres d'un compte Instagram (et de ses vidéos) relevés par la routine. Le compte
    « géré par la routine » est créé s'il n'existe pas. Un compte connecté officiellement
    garde ses propres relevés : refusé."""
    tenant = await _tenant(db, user, body.org_id)
    username = _clean_username(body.username)
    acc = (await db.execute(select(InstagramAccount).where(
        tenant.where(InstagramAccount), InstagramAccount.revoked_at.is_(None),
        func.lower(InstagramAccount.username) == username.lower()).order_by(InstagramAccount.mode)
    )).scalars().first()
    if acc is not None and not cm_access.account_allowed(tenant, "instagram", acc.id):
        # Tiroir partagé : un compte hors des groupes partagés n'existe pas pour cette personne (ni créé en double).
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte Instagram introuvable")
    if acc is not None:
        cm_access.require_account(tenant, "instagram", acc.id, "edit")
    else:
        cm_access.require(tenant, "admin")      # créer un compte « routine » : administrateur du tiroir seulement
    if acc is not None and acc.mode == IG_MODE_API:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Ce compte est connecté à l'API Instagram : ses chiffres sont relevés directement.")
    if acc is None:
        taken = await cm_access.taken_elsewhere(db, "instagram", None, tenant, username=username)
        if taken is not None:
            await cm_access.refuse_taken(db, "instagram", taken, user)
        acc = InstagramAccount(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id,
                               mode=IG_MODE_ROUTINE, username=username, connected_by_user_id=user.id)
        db.add(acc)
        await db.flush()
    payload = body.model_dump()
    payload["videos"] = [v.model_dump() for v in body.videos]
    stat = await cm.ingest_routine_stats(db, acc, payload)
    return cm.account_view("instagram", acc, stat)
