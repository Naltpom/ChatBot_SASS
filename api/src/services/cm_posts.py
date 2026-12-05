"""Publications de cm : règles des cibles, « compléter un post », relance d'une cible, programmation d'un brouillon,
créneaux libres.

- `_plan_targets` : règles communes des cibles de POST /posts et POST /posts/{id}/targets (compte, publication
  possible, options, droits, nature, fichier connu, heure), tout vérifié avant d'écrire.
- `add_targets` : ajoute des plateformes à un post existant, jamais un 2ᵉ post ; une plateforme déjà présente
  (ou retirée par une personne, quand `skip_removed`) est ignorée et listée dans `skipped`.
- `retry_target` : une cible en échec repart à l'heure donnée (tout de suite par défaut).
- `schedule_draft` : les cibles DRAFT d'un brouillon passent SCHEDULED.
- `_check_file` / `_check_carousel` / `_media_refused` : fichiers reçus vérifiés pour chaque compte.
- `_check_daily_posts` / `_check_variant` : garde-fous de création d'un post.
- `free_slots` / `next_free_slot` : créneaux à une heure au moins des autres publications du compte, 15 minutes
  d'avance, meilleures heures du compte d'abord.
Les erreurs sont des HTTPException (messages en français), rendues telles quelles par les routes.
"""
from __future__ import annotations

import os
from collections import Counter
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Iterator, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED,
    POST_KIND_AUDIO,
    POST_KIND_CAROUSEL,
    POST_KIND_IMAGE,
    POST_KIND_STORY,
    POST_KIND_TEXT,
    POST_KIND_VIDEO,
    POST_READY,
    T_CANCELLED,
    T_DRAFT,
    T_FAILED,
    T_SCHEDULED,
    CmAsset,
    CmPost,
    CmTarget,
    CmVideo,
)
from src.services import cm_access
from src.services import cm_clients
from src.services import cm_events
from src.services import cm_jobs
from src.services import cm_service as cm
from src.services import platforms
from src.services.platforms import podcast as podcast_adapter
from src.services.video_probe import ProbeError, probe

if TYPE_CHECKING:
    from src.services.cm_tenant import Tenant

MAX_TARGETS = 12
CAROUSEL_MIN = 2
PARIS = ZoneInfo("Europe/Paris")
UTC = ZoneInfo("UTC")
LEAD = timedelta(minutes=15)
GAP = timedelta(minutes=60)
DEFAULT_HOURS = (12 * 60 + 30, 18 * 60 + 30, 20 * 60 + 30)
SLOT_SEARCH_DAYS = 60


def _rights_refused(acc) -> HTTPException:
    # Seule plateforme concernée : YouTube (chaîne « domaine public seulement »), d'où le texte.
    return HTTPException(422, {"code": "rights_protected", "message":
                               f"La chaîne YouTube « {cm.account_name('youtube', acc)} » n'accepte que des œuvres du "
                               "domaine public : cette publication est protégée ou ses droits sont inconnus."})


async def _check_daily_posts(db: AsyncSession, tenant: Tenant) -> None:
    """Garde-fou contre un emballement : publications réellement créées par l'espace sur 24 h glissantes (en base ;
    une tentative refusée ou en échec ne compte pas). Les plateformes gardent leurs propres limites à l'envoi."""
    since = utcnow() - timedelta(hours=24)
    n = (await db.execute(select(func.count()).select_from(CmPost).where(
        tenant.where(CmPost), CmPost.created_at >= since))).scalar() or 0
    if n >= settings.CM_DAILY_POSTS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Limite de {settings.CM_DAILY_POSTS} publications créées par 24 h atteinte pour vos comptes. Réessayez plus tard.")


async def _check_variant(db: AsyncSession, tenant: Tenant, main_id: int, planned: list, illimite: bool = False) -> None:
    """Version d'essai : une seule cible, Instagram en Reel d'essai, sur un compte où la publication principale
    (même espace, pas annulée) part aussi en essai ; CM_IG_TRIAL_MAX versions au plus, la principale comprise.
    `illimite` (superadmin) : pas de plafond de versions ; reste la limite d'Instagram (50 publications par compte
    sur 24 h glissantes, content_publishing_limit), vérifiée à la publication."""
    main = await db.get(CmPost, main_id)
    if main is None or not cm_access._same_tenant(main, tenant) or main.variant_of is not None \
            or main.status == POST_CANCELLED:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication principale introuvable.")
    # Reel d'essai : fonction d'Instagram seule (option `trial` de ses cibles), littéral gardé.
    if len(planned) != 1 or planned[0][0].platform != "instagram" or not planned[0][1].get("trial"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Une version d'essai part sur un seul compte Instagram, en Reel d'essai.")
    acc_id = planned[0][0].account_id
    mains = (await db.execute(select(CmTarget).where(CmTarget.post_id == main.id, CmTarget.platform == "instagram",
                                                     CmTarget.account_id == acc_id))).scalars().all()
    if not any((t.options or {}).get("trial") for t in mains):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "La publication principale ne part pas en Reel d'essai sur ce compte Instagram.")
    n = (await db.execute(select(func.count()).select_from(CmPost).where(
        CmPost.variant_of == main.id, CmPost.status != POST_CANCELLED))).scalar() or 0
    if not illimite and n + 1 >= settings.CM_IG_TRIAL_MAX:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"{settings.CM_IG_TRIAL_MAX} versions d'essai au plus (la principale comprise).")


async def _account_by_slug(db: AsyncSession, tenant: Tenant, platform: str, slug: Optional[str]) -> int:
    if not slug:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cible sans compte : donnez « account » (ex. tiktok:@pseudo) ou « account_id ».")
    if not slug.lower().startswith(f"{platform}:"):
        slug = f"{platform}:{slug}"
    found = [a.id for p, a in await cm.tenant_accounts(db, tenant) if p == platform and cm.same_slug(slug, p, a)]
    if len(found) > 1:
        # Deux comptes de même pseudo visibles (le mien et celui d'une personne qui me l'a partagé) : jamais au hasard.
        raise HTTPException(status.HTTP_409_CONFLICT, f"Plusieurs comptes « {slug} » parmi vos comptes : donnez « account_id ».")
    if found:
        return found[0]
    raise HTTPException(status.HTTP_404_NOT_FOUND, f"Compte « {slug} » introuvable parmi vos comptes (voir GET /api/cm/accounts → slug).")


async def _plan_targets(db: AsyncSession, tenant: Tenant, targets: list, title: str, caption: str,
                        mime: Optional[str], duration: Optional[float], size: int, rights: Optional[str] = None,
                        kind: str = POST_KIND_VIDEO, item_count: Optional[int] = None) -> list:
    """Règles communes des cibles (POST /posts et POST /posts/{id}/targets) : compte (slug ou id), publication
    possible, options normalisées, vidéo compatible si connue, heure. Tout est vérifié avant d'écrire."""
    seen = set()
    planned = []
    for t in targets:
        if t.account_id is None:
            t.account_id = await _account_by_slug(db, tenant, t.platform, t.account)
        key = (t.platform, t.account_id)
        if key in seen:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Un même compte est choisi deux fois.")
        err = cm.check_kind(t.platform, kind)
        if err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
        seen.add(key)
        adapter = platforms.get(t.platform)
        acc = await cm.get_account(db, tenant, t.platform, t.account_id)
        cm_access.require_account(tenant, t.platform, acc.id, "edit")     # rôle par groupe partagé
        if not cm.can_publish(t.platform, acc):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"{adapter.account_label} « {cm.account_name(t.platform, acc)} » : publication "
                                "impossible pour le moment (compte à reconnecter ou module indisponible).")
        if adapter.rights_refused(acc, rights):          # chaîne YouTube « domaine public seulement »
            raise _rights_refused(acc)
        options = cm.normalize_options(t.platform, acc, t.options, title, caption or "")
        err = adapter.kind_refused(acc, kind, options)   # Instagram : routine, Reel d'essai, story
        if err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
        if kind == POST_KIND_CAROUSEL and item_count is not None and adapter.carousel_max \
                and not (CAROUSEL_MIN <= item_count <= adapter.carousel_max):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{adapter.label} : un carrousel compte de {CAROUSEL_MIN} "
                                                             f"à {adapter.carousel_max} images ou vidéos.")
        if kind == POST_KIND_TEXT:                       # texte vide (Threads, Facebook)
            err = adapter.check_text_post(options)
            if err:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
        if kind == POST_KIND_IMAGE and size:             # check_kind a déjà refusé les plateformes sans image
            limit = adapter.image_max_bytes()
            if limit is not None and size > limit:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, cm.check_image_for(t.platform, "image/jpeg", size))
        if kind == POST_KIND_VIDEO and duration and mime:
            err = cm.check_video_for(t.platform, acc, mime, duration, size)
            if err:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
        planned.append((t, options, cm.check_schedule(t.scheduled_at)))
    return planned


async def _reject(db: AsyncSession, post: CmPost, message: str, http: int = 400):
    post.status = POST_CANCELLED
    cm.remove_media(post)
    for t in (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all():
        cm_jobs.fail_target(t, "invalid_video", message)
    await db.commit()
    raise HTTPException(http, message)


def _final_path(path: str, mime: Optional[str]) -> str:
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "audio/mpeg": ".mp3",
           "audio/x-m4a": ".m4a"}.get(mime or "", ".mp4")
    return path[:-5] + ext if path.endswith(".part") else path


async def _check_file(db: AsyncSession, post: CmPost, path: str, size: int, kind: str, targets, tenant) -> tuple:
    """(type MIME, durée) d'un fichier reçu, vérifié pour chaque compte ; sinon la publication est refusée.
    Story : une photo ou une vidéo (reconnue à ses premiers octets), vérifiée par les règles de story. Son : MP3, ou AAC
    dans un M4A, sans image vidéo (gardé tel quel dans le flux du podcast)."""
    if kind == POST_KIND_AUDIO:
        mime, duration, err = await podcast_adapter.check_audio_file(path)
        if err:
            await _reject(db, post, err)
        return mime, duration
    if kind == POST_KIND_STORY:
        with open(path, "rb") as f:
            k = cm.media_image_kind(f.read(16))
        if k is not None:
            mime, duration = f"image/{k}", None
        else:
            try:
                video = probe(path)
            except ProbeError as e:
                await _reject(db, post, f"Fichier refusé : {e}.")
            mime, duration = video.mime_type, video.duration_sec
        for t in targets:
            acc = await cm.get_account(db, tenant, t.platform, t.account_id)
            err = cm.check_story_for(t.platform, acc, mime, duration, size)
            if err:
                await _reject(db, post, err)
        return mime, duration
    if kind == POST_KIND_IMAGE:
        with open(path, "rb") as f:
            k = cm.media_image_kind(f.read(16))
        if k is None:
            await _reject(db, post, "Image refusée : JPEG, PNG ou WebP seulement.")
        mime = f"image/{k}"
        for t in targets:
            err = cm.check_image_for(t.platform, mime, size)
            if err:
                await _reject(db, post, err)
        return mime, None
    try:
        video = probe(path)
    except ProbeError as e:
        await _reject(db, post, f"Vidéo refusée : {e}.")
    for t in targets:
        acc = await cm.get_account(db, tenant, t.platform, t.account_id)
        err = cm.check_video_for(t.platform, acc, video.mime_type, video.duration_sec, size)
        if err:
            await _reject(db, post, err)
    return video.mime_type, video.duration_sec


async def _check_carousel(db: AsyncSession, tenant, post: CmPost, targets) -> None:
    """Carrousel : chaque élément reçu en entier, image (JPEG, PNG) ou vidéo valable pour chaque compte."""
    items = [dict(it) for it in (post.items or [])]
    if any(int(it.get("received") or 0) != int(it.get("size") or 0) or not it.get("path") for it in items):
        raise HTTPException(status.HTTP_409_CONFLICT, "Les fichiers du carrousel n'ont pas tous été reçus.")
    for it in items:
        if os.path.getsize(it["path"]) != it["size"]:
            await _reject(db, post, "Taille d'un fichier reçu incorrecte : relancez la publication.")
        with open(it["path"], "rb") as f:
            is_image = cm.media_image_kind(f.read(16)) is not None
        if not is_image:
            # Plusieurs photos (Facebook) : pas de vidéo parmi les éléments.
            for t in targets:
                a = platforms.find(t.platform)
                if a is not None and not a.carousel_videos:
                    await _reject(db, post, f"{a.label} : photos seulement dans un carrousel (pas de vidéo).")
        mime, duration = await _check_file(db, post, it["path"], it["size"],
                                           POST_KIND_IMAGE if is_image else POST_KIND_VIDEO, targets, tenant)
        final = _final_path(it["path"], mime)
        os.replace(it["path"], final)
        it.update(path=final, mime=mime, duration=round(duration, 2) if duration is not None else None)
    post.items = items


async def _media_refused(db: AsyncSession, tenant, post: CmPost, targets) -> Optional[str]:
    """Fichiers déjà reçus (post READY) d'une photo, d'une story ou d'un carrousel, vérifiés pour des cibles ajoutées
    ensuite (POST /posts/{id}/targets) : message d'erreur, sinon None. La vidéo garde ses contrôles (_plan_targets)."""
    for t in targets:
        if post.kind == POST_KIND_IMAGE and post.mime_type:
            err = cm.check_image_for(t.platform, post.mime_type, post.video_size or 0)
        elif post.kind == POST_KIND_STORY and post.mime_type:
            acc = await cm.get_account(db, tenant, t.platform, t.account_id)
            err = cm.check_story_for(t.platform, acc, post.mime_type, post.duration_sec, post.video_size or 0)
        elif post.kind == POST_KIND_CAROUSEL:
            a = platforms.find(t.platform)
            err = None
            for it in post.items or []:
                mime = it.get("mime") or ""
                if not mime.startswith("image/") and a is not None and not a.carousel_videos:
                    err = f"{a.label} : photos seulement dans un carrousel (pas de vidéo)."
                elif mime.startswith("image/"):
                    err = cm.check_image_for(t.platform, mime, int(it.get("size") or 0))
                if err:
                    break
        else:
            err = None
        if err:
            return err
    return None


def _split_wanted(tenant: Tenant, existing: list[CmTarget], targets: list,
                  skip_removed: bool) -> tuple[dict, list, list[dict]]:
    """(cibles actives par plateforme, cibles à ajouter, cibles ignorées) d'une demande d'ajout."""
    active = {t.platform: t for t in existing if t.status != T_CANCELLED}
    removed = {t.platform: t for t in existing if t.removed_at is not None} if skip_removed else {}
    wanted, skipped = [], []
    for t in targets:
        if t.platform not in active and t.platform in removed:
            had = removed[t.platform]
            seen = cm_access.account_allowed(tenant, had.platform, had.account_id)
            skipped.append({"platform": t.platform, "target_id": had.id if seen else None, "status": "REMOVED"})
        elif t.platform in active:
            had = active[t.platform]
            # Une cible d'un compte que je ne vois pas : ni son id ni son état.
            seen = cm_access.account_allowed(tenant, had.platform, had.account_id)
            skipped.append({"platform": t.platform, "target_id": had.id if seen else None,
                            "status": had.status if seen else "PRESENT"})
        elif any(w.platform == t.platform for w in wanted):
            skipped.append({"platform": t.platform, "target_id": None, "status": "DUPLICATE"})
        else:
            wanted.append(t)
    return active, wanted, skipped


async def _plan_post_targets(db: AsyncSession, tenant: Tenant, post: CmPost, wanted: list) -> list:
    asset = await db.get(CmAsset, post.asset_id) if post.asset_id and not post.mime_type else None
    mime, duration = post.mime_type or (asset and asset.mime_type), post.duration_sec or (asset and asset.duration_sec)
    planned = await _plan_targets(db, tenant, wanted, post.title, post.caption or "", mime, duration,
                                  post.video_size or 0, post.rights, post.kind or POST_KIND_VIDEO,
                                  len(post.items or []) if post.kind == POST_KIND_CAROUSEL else None)
    err = post.status == POST_READY and await _media_refused(db, tenant, post, [t for t, _, _ in planned])
    if err:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
    return planned


async def target_refusal(db: AsyncSession, tenant: Tenant, post: CmPost, platform: str, acc, options) -> Optional[str]:
    """Message du refus qu'`add_targets` opposerait à cette seule cible, sinon None ; n'écrit rien."""
    wanted = [SimpleNamespace(platform=platform, account_id=acc.id, account=None, options=options, scheduled_at=None)]
    try:
        await _plan_post_targets(db, tenant, post, wanted)
    except HTTPException as e:
        return e.detail["message"] if isinstance(e.detail, dict) else str(e.detail)
    return None


async def add_targets(db: AsyncSession, tenant: Tenant, post: CmPost, targets: list, *,
                      skip_removed: bool) -> tuple[list[CmTarget], list[dict], list[CmTarget]]:
    """Complète un post déjà créé, ligne verrouillée par l'appelant. Rend (cibles ajoutées, ignorées, cibles visibles
    d'avant l'ajout). `skip_removed` : une plateforme qu'une personne a retirée du planning (`removed_at`) est
    ignorée (`status: "REMOVED"`) au lieu d'être rajoutée. Commit fait ; les cibles dues sont lancées."""
    cm_access.require(tenant, "edit")
    if post.status == POST_CANCELLED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication est annulée : recréez-la.")
    if post.status == POST_READY and post.kind != POST_KIND_TEXT and not (
            post.media_path or post.asset_id or (post.archive or {}).get("video_id") or cm.item_paths(post)):
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'est plus disponible : recréez la publication.")
    existing = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
    visible = [t for t in existing if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    if not cm_clients.targets(visible):    # groupe sans accès, ou plateformes que le client ne connaît pas
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    # Compléter une publication : il faut pouvoir publier sur au moins un de ses comptes (pas seulement la voir).
    if not any(cm_access.can_edit_account(tenant, t.platform, t.account_id) for t in visible):
        cm_access.require_account(tenant, visible[0].platform, visible[0].account_id, "edit")
    active, wanted, skipped = _split_wanted(tenant, existing, targets, skip_removed)
    if len(active) + len(wanted) > MAX_TARGETS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{MAX_TARGETS} comptes au plus par publication.")
    planned = await _plan_post_targets(db, tenant, post, wanted)
    now = utcnow()
    ready = post.status == POST_READY and post.draft_at is None      # brouillon : la cible ajoutée attend aussi
    added = []
    for t, options, when in planned:
        row = CmTarget(post_id=post.id, platform=t.platform, account_id=t.account_id,
                       scheduled_at=max(when, now) if post.status == POST_READY else when, options=options,
                       status=T_SCHEDULED if ready else T_DRAFT)
        db.add(row)
        added.append(row)
        if ready:
            cm_events.emit_target(row, "scheduled")
    await db.commit()
    if ready:
        for row in added:
            if row.scheduled_at <= now:
                cm_jobs.launch(row.id)
    return added, skipped, visible


async def retry_target(db: AsyncSession, tenant: Tenant, t: CmTarget, post: CmPost,
                       scheduled_at: Optional[datetime]) -> None:
    """Relance une cible en échec, ligne verrouillée par l'appelant : elle repart à `scheduled_at` (vérifiée), sans
    l'état laissé par l'essai raté. Commit fait ; lancée tout de suite si elle est due."""
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_FAILED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Seule une publication en échec peut être relancée.")
    if post.status != POST_READY or not (post.media_path or post.asset_id or (post.archive or {}).get("video_id")
                                         or cm.item_paths(post)):
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'est plus disponible : recréez la publication.")
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    if not cm.can_publish(t.platform, acc):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce compte doit d'abord être reconnecté.")
    if "children" in (t.options or {}):          # carrousel : éléments renvoyés au nouvel essai
        t.options = {k: v for k, v in t.options.items() if k != "children"}
    t.status = T_SCHEDULED
    t.scheduled_at = cm.check_schedule(scheduled_at)
    t.fail_reason = t.error_message = t.notice = None
    t.tiktok_post_id = t.youtube_post_id = None
    t.ig_container_id = None
    t.attempts = 0
    cm_events.emit_target(t, "scheduled")
    await db.commit()
    if t.scheduled_at <= utcnow() + timedelta(seconds=5):
        cm_jobs.launch(t.id)


async def schedule_draft(db: AsyncSession, tenant: Tenant, post: CmPost, *, immediate: bool,
                         scheduled_at: Optional[datetime]) -> list[CmTarget]:
    """Programme un brouillon, ligne verrouillée par l'appelant : ses cibles DRAFT (que la personne peut modifier)
    passent SCHEDULED, à `scheduled_at`, tout de suite (`immediate`), ou sinon chacune à son heure si elle est
    encore à venir (400 sinon). Rend toutes les cibles du post. Commit fait ; les cibles dues sont lancées."""
    cm_access.require(tenant, "edit")
    if post.status != POST_READY or post.draft_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas un brouillon.")
    now = utcnow()
    when = now if immediate else (cm.check_schedule(scheduled_at) if scheduled_at is not None else None)
    targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id).with_for_update())).scalars().all()
    mine = [t for t in targets if t.status == T_DRAFT and cm_access.can_edit_account(tenant, t.platform, t.account_id)]
    if not mine:
        raise HTTPException(status.HTTP_409_CONFLICT, "Rien à programmer dans ce brouillon.")
    if when is None and any(t.scheduled_at <= now for t in mine):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "L'heure prévue est passée : choisissez une nouvelle heure.")
    due = []
    for t in mine:
        t.status = T_SCHEDULED
        cm_events.emit_target(t, "scheduled")
        if when is not None:
            t.scheduled_at = max(when, now)
        if t.scheduled_at <= now:
            due.append(t.id)
    if not any(t.status == T_DRAFT for t in targets):
        post.draft_at = None
    await db.commit()
    for target_id in due:
        cm_jobs.launch(target_id)
    return targets


async def _best_minutes(db: AsyncSession, platform: str, account_id: int) -> list[int]:
    """Heures (minutes après minuit, Paris) des publications du compte qui ont fait le plus de vues."""
    rows = (await db.execute(select(CmVideo.published_at, CmVideo.views).where(
        CmVideo.platform == platform, CmVideo.account_id == account_id, CmVideo.published_at.is_not(None),
        CmVideo.views.is_not(None)).order_by(CmVideo.published_at.desc()).limit(60))).all()
    by: Counter = Counter()
    for at, views in rows:
        p = at.replace(tzinfo=UTC).astimezone(PARIS)
        by[(p.hour * 60 + (p.minute // 15) * 15)] += views or 0
    return [m for m, _ in by.most_common(3)] or list(DEFAULT_HOURS)


async def _slot_minutes(db: AsyncSession, accounts: list[tuple[str, int]]) -> list[int]:
    """Heures à essayer chaque jour, dans l'ordre : meilleures heures de chaque compte, puis DEFAULT_HOURS."""
    minutes: list[int] = []
    for platform, account_id in accounts:
        minutes += [m for m in await _best_minutes(db, platform, account_id) if m not in minutes]
    return minutes + [m for m in DEFAULT_HOURS if m not in minutes]


async def _busy(db: AsyncSession, accounts: list[tuple[str, int]], since: datetime, until: datetime, *,
                live_only: bool) -> list[datetime]:
    """Heures des cibles des comptes entre `since` et `until` ; `live_only` écarte les cibles annulées ou retirées et
    celles d'une publication annulée."""
    out: list[datetime] = []
    for platform, account_id in accounts:
        q = select(CmTarget.scheduled_at).where(
            CmTarget.platform == platform, CmTarget.account_id == account_id, CmTarget.scheduled_at.is_not(None),
            CmTarget.scheduled_at >= since, CmTarget.scheduled_at <= until)
        if live_only:
            q = q.join(CmPost, CmPost.id == CmTarget.post_id).where(
                CmTarget.status != T_CANCELLED, CmTarget.removed_at.is_(None), CmPost.status != POST_CANCELLED)
        out += (await db.execute(q)).scalars()
    return out


def _open_slots(first_day: date, days: int, minutes: list[int], busy: list[datetime],
                earliest: datetime) -> Iterator[tuple[datetime, bool]]:
    """(heure de Paris, parmi les 3 premières heures ?) des créneaux libres, jour par jour, dans l'ordre de
    `minutes` : pas avant `earliest`, à une heure au moins de chaque heure de `busy`."""
    for d in range(days):
        day = first_day + timedelta(days=d)
        for m in minutes:
            local = datetime(day.year, day.month, day.day, m // 60, m % 60, tzinfo=PARIS)
            utc = local.astimezone(UTC).replace(tzinfo=None)
            if utc >= earliest and not any(abs(b - utc) < GAP for b in busy):
                yield local, m in minutes[:3]


async def free_slots(db: AsyncSession, accounts: list[tuple[str, int]], *, first_day: date, days: int,
                     now: datetime) -> list[tuple[datetime, bool]]:
    """Créneaux libres communs aux comptes `(plateforme, id)` sur `days` jours à partir de `first_day` (Paris) : 15
    minutes d'avance sur `now`, une heure d'écart avec toute cible datée des comptes jusqu'à `days` + 15 jours après
    `now`, annulées comprises. Rend (heure de Paris, parmi les 3 premières heures essayées ?)."""
    busy = await _busy(db, accounts, now - GAP, now + timedelta(days=days + 15), live_only=False)
    return list(_open_slots(first_day, days, await _slot_minutes(db, accounts), busy, now + LEAD))


async def next_free_slot(db: AsyncSession, platform: str, account_id: int, *, after: datetime) -> Optional[datetime]:
    """Premier créneau libre du compte (UTC) à 15 minutes au moins de `after` et de maintenant, à une heure au moins
    de ses cibles qui ne sont ni annulées ni retirées et dont la publication n'est pas annulée ; jour après jour,
    meilleures heures du compte d'abord, puis DEFAULT_HOURS. None si aucun sur SLOT_SEARCH_DAYS jours. `after` et le
    résultat sont en UTC naïf, comme les colonnes DateTime."""
    start = max(after, utcnow())
    accounts = [(platform, account_id)]
    busy = await _busy(db, accounts, start - GAP, start + timedelta(days=SLOT_SEARCH_DAYS + 1), live_only=True)
    first_day = start.replace(tzinfo=UTC).astimezone(PARIS).date()
    for local, _ in _open_slots(first_day, SLOT_SEARCH_DAYS, await _slot_minutes(db, accounts), busy, start + LEAD):
        return local.astimezone(UTC).replace(tzinfo=None)
    return None
