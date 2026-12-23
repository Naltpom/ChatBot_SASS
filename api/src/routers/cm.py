"""Routes de base de cm : santé, configuration et espaces."""
from typing import get_args

from fastapi import Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.cm.apps import registry as cm_registry
from src.core.config import settings
from src.core.database import get_db
from src.models.user import User
from src.services import apple_oauth, cm_clients, cm_platform_access, cm_share, memberships
from src.cm import platforms
from src.cm.core import access as cm_access
from src.cm.core import storage as cm_storage
from src.cm.apps.admin.changelog import diffusion as cm_diffusion
from src.services import cm_podcast as pod
from src.services import cm_service as cm
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import linkedin_service as li
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.services.cm_account_stats import _metrics
from src.cm.core.deps import cm_router, get_cm_user
from src.cm.apps.content.posts.schemas import PostIn

router = cm_router()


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
    from src.cm.core import features as cm_features
    from src.cm.apps.community.flags import service as cm_flags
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
        # Photos, carrousels et stories Instagram.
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
        # references : références des publications (cm/apps/community/references/service.py) ; agent_status : « Traité MCP »
        # (agent_*, filtre agent=, POST /inbox/comments/{id}/agent-done), séparé du statut « Traité interface ».
        # dm_routine : messages privés par id de la personne et commentaire d'appel (docs/CM_ROUTINES.md §5 quater) ; toujours
        # vrai une fois déployé (sonde de déploiement de claude-cloud).
        # stats_v2 : reach / avg_watch_ms / interactions et filtre external_id de GET /videos, GET
        # /accounts/instagram/{id}/audience ; copyright_check : GET /accounts/instagram/{id}/copyright
        # (docs/CM_ROUTINES.md §11).
        # ig_trials_unlimited : pas de plafond de versions d'essai (Administration → Utilisateurs, cm/core/features.py).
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
        # Apps du lanceur (src/cm/apps/registry.py). Une app « cm_admins » exige aussi d'être admin de CM : la
        # fonctionnalité donnée à quelqu'un d'autre n'ouvre rien.
        "apps": {a.id: (a.access != "cm_admins" or is_cm_admin) and app_states[a.access_feature]["on"]
                 for a in cm_registry.launcher_apps()},
        # Plateformes sans publication programmée (Administration → Diffusion) : à l'heure prévue, la cible passe
        # « à publier à la main » (MANUAL). Lu par le site, l'app et les routines (pas de miniature collée pour TikTok).
        "manual_platforms": sorted(await cm_diffusion.manual_platforms(db)),
    }


def _post_kinds(closed: frozenset[str] | set[str] = frozenset()) -> dict[str, list[str]]:
    """Natures que PostIn.kind accepte et plateformes qui les acceptent, parmi celles que le client sait afficher
    (une nature sans plateforme n'est pas annoncée) ; une nature de `closed` vaut []."""
    accepted = get_args(PostIn.model_fields["kind"].annotation)
    out = {k: [p for p in v if cm_clients.shows(p) and platforms.get(p).kind_available(k)]
           for k, v in platforms.kind_platforms().items() if k in accepted}
    return {k: [] if k in closed else v for k, v in out.items() if v}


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
        name = cm_share.display_name(owner)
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
