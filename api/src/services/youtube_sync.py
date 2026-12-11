"""Vidéo YouTube envoyée par cm, tenue à jour avec YouTube Studio et avec cm après sa sortie.

- `sync(db, now)` (planificateur de cm, par l'adaptateur YouTube, après `youtube_ahead.upload_ahead`) :
  - relecture de Studio (`_reread`) toutes les `REREAD_EVERY` à partir de l'envoi, par lots de
    `yt.VIDEOS_LIST_MAX` (`videos.list`, 1 unité par lot), des vidéos envoyées par cm (à l'avance ou à l'heure,
    Shorts compris) pas encore sorties ou sorties depuis moins de `WINDOW`. Un champ changé dans Studio depuis la
    relecture précédente (`YouTubePost.remote`) est repris dans les options de la cible, sauf s'il a aussi changé
    dans cm : cm l'emporte et l'envoie. La visibilité n'est relue qu'après la sortie
    (avant, YouTube la garde privée jusqu'à `publishAt`) ; miniature et playlists ne sont pas relues.
    `options.youtube_upload` reçoit `checked_at` et `age_restricted` (restriction d'âge, posée dans Studio
    seulement). Vidéo absente de la chaîne, absence confirmée par une seconde lecture (`videos.list` peut rendre
    une liste vide par erreur) : cible en échec avant la sortie, notice après.
  - changements faits dans cm sur une vidéo sortie (`_push`) : seuls les champs changés, après lecture (les
    réglages modifiés dans Studio sont gardés) ; visibilité (dépublier, republier) ; couverture remplacée →
    miniature reposée (`youtube_thumbnail`). Vidéos sorties depuis moins de `WINDOW`, ou dont la cible ou la
    couverture a changé dans cm depuis le dernier report (`YouTubePost.push_due_at`, posé par `mark_push`) : une
    vidéo plus ancienne est relue d'abord, comme par `_reread`.
  - sous-titres (`youtube_captions.sync`), playlists et premier commentaire (`youtube_playlists.sync`).
- `push_studio(db)` (avant `youtube_ahead.upload_ahead`) : réglages de `STUDIO` (langue de l'audio, licence,
  intégration, statistiques publiques, date d'enregistrement, placement de produit payant) changés dans cm reportés
  sur une vidéo envoyée à l'avance et pas sortie ; après la sortie, `_push` les envoie avec le reste.
- `withdraw_for_replace(db, t)` (vidéo du post remplacée, PUT /posts/{id}/video avec `replace`) : la vidéo envoyée
  à l'avance et pas sortie est supprimée chez YouTube ; `youtube_ahead.upload_ahead` envoie la nouvelle avec la
  même date, les mêmes options, la couverture et les sous-titres. Une vidéo sortie n'est jamais supprimée.
- `mark_push(db, t)` (PATCH /targets/{id} et couverture d'une cible publiée, par l'adaptateur) : report à faire.

Les options de la cible sont écrites par `youtube_target.keep_options` (une modification commitée pendant les appels
à YouTube est gardée).
"""
import logging
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models import youtube as yt_models
from src.models.cm import POST_CANCELLED, T_PUBLISHED, T_SCHEDULED, CmPost, CmTarget
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_diffusion
from src.services import youtube_ahead
from src.services import youtube_captions
from src.services import youtube_playlists
from src.services import youtube_service as yt
from src.services import youtube_target
from src.services import youtube_thumbnail
from src.services.cm_target_state import fail_target

logger = logging.getLogger(__name__)

REREAD_EVERY = timedelta(minutes=30)
WINDOW = timedelta(days=30)
REREAD_LIMIT = 10 * yt.VIDEOS_LIST_MAX
PUSH_LIMIT = 200
STUDIO_DELETED = "Vidéo supprimée dans YouTube Studio."
REPLACED = "Vidéo remplacée dans cm avant sa sortie : la nouvelle est envoyée à sa place."
REPLACE_REFUSED = ("YouTube : la vidéo déjà envoyée n'a pas pu être retirée de la chaîne. Reconnectez la chaîne puis "
                   "recommencez le remplacement.")
REPLACE_UPLOADING = "YouTube : la vidéo est en cours d'envoi. Recommencez le remplacement dans quelques minutes."
RELEASED = "released"
AGE_RESTRICTED = "ytAgeRestricted"

# Réglages de Studio que `youtube_ahead` ne reporte pas : option de la cible (= colonne du YouTubePost), partie et
# champ de la ressource vidéo de YouTube. Le contenu synthétique n'est pas relu : YouTube ne le renvoie pas.
STUDIO = {"default_audio_language": ("snippet", "defaultAudioLanguage"), "license": ("status", "license"),
          "embeddable": ("status", "embeddable"), "public_stats_viewable": ("status", "publicStatsViewable"),
          "recording_date": ("recordingDetails", "recordingDate"),
          "paid_product_placement": ("paidProductPlacementDetails", "hasPaidProductPlacement")}
_READ = {"title": ("snippet", "title"), "description": ("snippet", "description"), "tags": ("snippet", "tags"),
         "category_id": ("snippet", "categoryId"), "default_language": ("snippet", "defaultLanguage"),
         "made_for_kids": ("status", "selfDeclaredMadeForKids"), "privacy_status": ("status", "privacyStatus"),
         **STUDIO}
# YouTube omet ces champs quand ils sont vides ; les autres absents ne sont pas lisibles et restent tels quels.
_EMPTY_WHEN_ABSENT = ("description", "tags", "default_language", "default_audio_language", "recording_date")
_TRUE_BY_DEFAULT = ("embeddable", "public_stats_viewable")
_SENT = or_(YouTubePost.upload_status.is_(None), YouTubePost.upload_status != "deleted")


def _norm(key: str, value: Any) -> Any:
    """Forme comparable d'un champ, qu'il vienne des options, des colonnes ou de YouTube."""
    if key in ("made_for_kids", "paid_product_placement"):
        return bool(value)
    if key in _TRUE_BY_DEFAULT:
        return True if value is None else bool(value)
    if key == "license":
        return value or yt.DEFAULT_LICENSE
    if key == "recording_date":
        return str(value)[:10] if value else None
    if key == "tags":
        return list(value) if value else None
    return value or None


def _value(source: Any, key: str) -> Any:
    """Champ d'une colonne du YouTubePost ou de `yt.upload_fields`, tel que YouTube le reçoit : la langue de l'audio
    vide vaut celle de la vidéo."""
    get = source.get if isinstance(source, dict) else (lambda k: getattr(source, k))
    value = get(key)
    if key == "default_audio_language":
        value = value or get("default_language")
    return _norm(key, value)


def studio_changes(t: CmTarget, post: CmPost, yp: YouTubePost) -> tuple[dict[str, dict], dict]:
    """(parties de la ressource, colonnes du YouTubePost) : réglages de `STUDIO` changés dans cm depuis le dernier
    envoi. La langue de la vidéo part avec la langue de l'audio quand celle-ci est choisie : `youtube_ahead` donnerait
    à l'audio la langue de la vidéo."""
    wanted = yt.upload_fields(t.options or {}, post.title)
    parts: dict[str, dict] = defaultdict(dict)
    cols: dict[str, Any] = {}
    audio = "default_audio_language"
    if (_value(wanted, audio) != _value(yp, audio) or wanted[audio] != yp.default_audio_language
            or (wanted[audio] and wanted["default_language"] != yp.default_language)):
        cols["default_language"], cols[audio] = wanted["default_language"], wanted[audio]
        parts["snippet"].update(defaultLanguage=wanted["default_language"], defaultAudioLanguage=_value(wanted, audio))
    for key, (part, name) in STUDIO.items():
        if key != audio and _value(wanted, key) != _value(yp, key):
            cols[key] = wanted[key]
            parts[part][name] = yt.recording_datetime(wanted[key]) if key == "recording_date" else wanted[key]
    return dict(parts), cols


def _option(key: str, value: Any) -> Any:
    """Valeur reprise de Studio écrite dans les options de la cible (forme de `normalize_options`)."""
    if key == "description":
        return value or ""
    if key == "tags":
        return value or []
    return value


def _merge(t: CmTarget, post: CmPost, yp: YouTubePost, item: dict, released: bool, now: datetime) -> list[str]:
    """Champs changés dans Studio depuis la relecture précédente repris dans la cible, sauf ceux que cm a changés et
    pas encore envoyés (cm l'emporte). Pas de commit. Rend les clés d'options écrites."""
    wanted = yt.upload_fields(t.options or {}, post.title)
    previous = yp.remote or {}
    seen: dict[str, Any] = {}
    options = dict(t.options or {})
    written = [youtube_ahead.UPLOAD_KEY]
    for key, (part, name) in _READ.items():
        values = item.get(part) or {}
        if (key == "privacy_status" and not released) or (name not in values and key not in _EMPTY_WHEN_ABSENT):
            continue
        studio = seen[key] = _norm(key, values.get(name))
        sent = _value(yp, key)
        if studio == previous.get(key, sent) or _value(wanted, key) != sent:
            continue
        options[key] = _option(key, studio)
        written.append(key)
        setattr(yp, key, studio)
        if key == "privacy_status":
            yp.final_privacy = studio
            if studio != "public":      # le choix « Planifiée » du composeur ne vaut que pour une vidéo publique
                options.pop("publish_at", None)
                written.append("publish_at")
    rating = ((item.get("contentDetails") or {}).get("contentRating") or {}).get("ytRating")
    upload = {**(options.get(youtube_ahead.UPLOAD_KEY) or {}), "checked_at": cm_diffusion.iso(now),
              "age_restricted": rating == AGE_RESTRICTED}
    t.options = {**options, youtube_ahead.UPLOAD_KEY: upload}
    yp.remote = seen
    return written


def _deleted(t: CmTarget, yp: YouTubePost, released: bool) -> None:
    """Vidéo supprimée dans Studio : la cible pas encore sortie échoue (un nouvel essai la renvoie) ; sortie, elle
    reste publiée avec une notice. Plus suivie ensuite."""
    yp.upload_status = "deleted"
    if released:
        t.notice = STUDIO_DELETED
        return
    yp.status, yp.fail_reason, yp.error_message = yt_models.POST_FAILED, "deleted", STUDIO_DELETED
    fail_target(t, "deleted", STUDIO_DELETED)
    youtube_ahead.forget(t)


async def _missing(token: str, video_id: str) -> bool:
    """Absence de la vidéo confirmée par une seconde lecture ; illisible : pas confirmée."""
    try:
        return await yt.video_status(token, video_id) is None
    except yt.YouTubeError:
        return False


async def _read(db: AsyncSession, token: str, rows: list, now: datetime) -> None:
    """Vidéos de `rows` [(cible, YouTubePost)] d'une chaîne relues et reprises dans les cibles (pas de commit)."""
    items = await yt.videos_list(token, [yp.video_id for _, yp in rows])
    for t, yp in rows:
        yp.remote_read_at = now
        released = t.status == T_PUBLISHED
        item = items.get(yp.video_id)
        written = [youtube_ahead.UPLOAD_KEY]
        if item is None:
            if await _missing(token, yp.video_id):
                _deleted(t, yp, released)
        else:
            written = _merge(t, await db.get(CmPost, t.post_id), yp, item, released, now)
        await youtube_target.keep_options(db, t, written)


async def _reread_channel(db: AsyncSession, account_id: int, rows: list, now: datetime) -> None:
    acc = await db.get(YouTubeAccount, account_id)
    if acc is not None and acc.revoked_at is None and not acc.needs_reconnect:
        try:
            with youtube_target.target_first(db):
                await _read(db, await yt.valid_access_token(db, acc), rows, now)
        except yt.ReconnectRequired:
            pass
        except yt.YouTubeError as e:
            logger.warning("YouTube : relecture de la chaîne %s en échec (%s, HTTP %s)", account_id, e.code,
                           e.http_status)
    for _, yp in rows:
        yp.remote_read_at = now
    await db.commit()


async def _reread(db: AsyncSession, now: datetime) -> None:
    """Vidéos envoyées par cm, à relire : chaque chaîne lit les siennes, par lots."""
    rows = (await db.execute(
        select(CmTarget, YouTubePost).join(YouTubePost, YouTubePost.id == CmTarget.youtube_post_id)
        .where(CmTarget.platform == "youtube", YouTubePost.video_id.is_not(None),
               YouTubePost.status != yt_models.POST_FAILED, _SENT,
               or_(CmTarget.status == T_SCHEDULED,
                   and_(CmTarget.status == T_PUBLISHED, CmTarget.published_at >= now - WINDOW)),
               func.coalesce(YouTubePost.remote_read_at, YouTubePost.created_at) <= now - REREAD_EVERY)
        .order_by(YouTubePost.remote_read_at.nulls_first(), YouTubePost.id).limit(REREAD_LIMIT)
    )).all()
    by_channel: dict[int, list] = defaultdict(list)
    for t, yp in rows:
        by_channel[yp.youtube_account_id].append((t, yp))
    for account_id, channel_rows in by_channel.items():
        try:
            await _reread_channel(db, account_id, channel_rows, now)
        except Exception:
            logger.exception("YouTube : relecture de la chaîne %s en échec", account_id)
            await db.rollback()


async def _reread_one(db: AsyncSession, t: CmTarget, yp: YouTubePost, now: datetime) -> bool:
    """Vidéo sortie depuis plus de `WINDOW` (que `_reread` ne relit plus) relue avant d'y écrire : un champ changé
    dans Studio n'est pas écrasé par la valeur que cm en garde. False : vidéo illisible, rien ne doit être écrit."""
    if yp.remote_read_at is not None and yp.remote_read_at > now - REREAD_EVERY:
        return True
    acc = await db.get(YouTubeAccount, yp.youtube_account_id)
    if acc is None or acc.revoked_at is not None or acc.needs_reconnect:
        return False
    try:
        await _read(db, await yt.valid_access_token(db, acc), [(t, yp)], now)
    except (yt.ReconnectRequired, yt.YouTubeError) as e:
        logger.info("YouTube : vidéo de la cible %s pas relue avant le report (%s)", t.id, type(e).__name__)
        return False
    return yp.upload_status != youtube_ahead.DELETED


async def _push_one(db: AsyncSession, t: CmTarget, post: CmPost, yp: YouTubePost, now: datetime) -> bool:
    """Vidéo sortie : ce qui a changé dans cm depuis le dernier envoi est reporté chez YouTube. `publishAt` ne se
    pose plus : la visibilité voulue est donnée telle quelle. Rend True quand tout est reporté (rien n'attend un
    nouvel essai)."""
    if t.published_at is not None and t.published_at < now - WINDOW and not await _reread_one(db, t, yp, now):
        return False
    snippet, status, cols = youtube_ahead._changes(t, post, yp, now)
    for col, key in (("publish_at", "publishAt"), ("privacy_status", "privacyStatus")):
        cols.pop(col, None)
        status.pop(key, None)
    privacy = yt.upload_fields(t.options or {}, post.title)["privacy_status"]
    if privacy != yp.privacy_status:
        cols["privacy_status"] = status["privacyStatus"] = privacy
        status["publishAt"] = None
    parts, studio_cols = studio_changes(t, post, yp)
    snippet.update(parts.pop("snippet", {}))
    status.update(parts.pop("status", {}))
    cols.update(studio_cols)
    found = True
    if cols:
        found = await youtube_ahead._youtube(db, t, yp, lambda token, video_id: yt.update_video(
            token, video_id, snippet, status, synthetic=yp.synthetic_media, **parts))
        if found is False:
            _deleted(t, yp, True)
            return True
        if found:
            for col, value in cols.items():
                setattr(yp, col, value)
            if "privacy_status" in cols:
                yp.final_privacy = privacy
    await youtube_thumbnail.thumbnail(db, t, post, yp)
    return bool(found) and not youtube_thumbnail.pending(t)


async def _push(db: AsyncSession, now: datetime) -> None:
    ids = (await db.execute(
        select(CmTarget.id).join(YouTubePost, YouTubePost.id == CmTarget.youtube_post_id)
        .where(CmTarget.platform == "youtube", CmTarget.status == T_PUBLISHED, YouTubePost.video_id.is_not(None),
               YouTubePost.status != yt_models.POST_FAILED, _SENT,
               or_(CmTarget.published_at >= now - WINDOW, YouTubePost.push_due_at.is_not(None)))
        .order_by(CmTarget.updated_at.desc()).limit(PUSH_LIMIT)
    )).scalars().all()
    for target_id in ids:
        try:
            # `due` lu avant la cible : un changement commité entre les deux est vu par le report, ou laissé noté.
            due = (await db.execute(select(YouTubePost.push_due_at).join(
                CmTarget, CmTarget.youtube_post_id == YouTubePost.id).where(CmTarget.id == target_id))).scalar()
            t = await db.get(CmTarget, target_id, populate_existing=True)
            yp = await db.get(YouTubePost, t.youtube_post_id, populate_existing=True)
            post = await db.get(CmPost, t.post_id, populate_existing=True)
            with youtube_target.target_first(db):
                done = await _push_one(db, t, post, yp, now)
                await youtube_target.keep_options(db, t)
            if done and due is not None:
                # Un changement noté pendant ce report (PATCH /targets) a une heure plus récente : il reste à
                # reporter au passage suivant.
                await db.execute(update(YouTubePost).where(YouTubePost.id == yp.id, YouTubePost.push_due_at <= due)
                                 .values(push_due_at=None).execution_options(synchronize_session=False))
            await db.commit()
        except Exception:
            logger.exception("YouTube : report sur la vidéo publiée de la cible %s en échec", target_id)
            await db.rollback()


async def mark_push(db: AsyncSession, t: CmTarget) -> None:
    """Cible publiée ou couverture changée dans cm : report à faire au passage suivant, même pour une vidéo sortie
    depuis plus de `WINDOW`. Pas de commit."""
    if t.youtube_post_id is not None:
        await db.execute(update(YouTubePost).where(YouTubePost.id == t.youtube_post_id)
                         .values(push_due_at=utcnow()).execution_options(synchronize_session=False))


async def push_studio(db: AsyncSession) -> None:
    """Vidéos envoyées à l'avance et pas sorties : réglages de `STUDIO` changés dans cm reportés chez YouTube (le
    reste est reporté par `youtube_ahead`). Une vidéo introuvable est laissée à `youtube_ahead` et à la
    relecture."""
    ids = (await db.execute(
        select(CmTarget.id).join(YouTubePost, YouTubePost.id == CmTarget.youtube_post_id)
        .join(CmPost, CmPost.id == CmTarget.post_id)
        .where(CmTarget.platform == "youtube", CmTarget.status == T_SCHEDULED, CmPost.status != POST_CANCELLED,
               YouTubePost.publish_at.is_not(None), YouTubePost.video_id.is_not(None),
               YouTubePost.status != yt_models.POST_FAILED, _SENT)
        .order_by(CmTarget.updated_at.desc()).limit(PUSH_LIMIT)
    )).scalars().all()
    for target_id in ids:
        try:
            t = await db.get(CmTarget, target_id)
            yp = await db.get(YouTubePost, t.youtube_post_id)
            parts, cols = studio_changes(t, await db.get(CmPost, t.post_id), yp)
            snippet, status = parts.pop("snippet", {}), parts.pop("status", {})
            if cols and await youtube_ahead._youtube(db, t, yp, lambda token, video_id: yt.update_video(
                    token, video_id, snippet, status, synthetic=yp.synthetic_media, **parts)):
                for col, value in cols.items():
                    setattr(yp, col, value)
            await youtube_target.keep_options(db, t)
            await db.commit()
        except Exception:
            logger.exception("YouTube : réglages de Studio de la cible %s pas reportés", target_id)
            await db.rollback()


async def sync(db: AsyncSession, now: datetime) -> None:
    await _reread(db, now)
    await _push(db, now)
    await youtube_captions.sync(db, now)
    await youtube_playlists.sync(db, now)


async def withdraw_for_replace(db: AsyncSession, t: CmTarget) -> Optional[str]:
    """Vidéo du post remplacée : celle envoyée à l'avance pour la cible `t`, même notée en échec par cm, est supprimée
    chez YouTube et la cible détachée (pas de commit). Rend None (rien à retirer, ou retirée), `RELEASED` (déjà
    sortie) ou le message du refus."""
    yp = await db.get(YouTubePost, t.youtube_post_id) if t.youtube_post_id else None
    if yp is None or yp.publish_at is None or yp.upload_status == youtube_ahead.DELETED:
        return None
    if not yp.video_id:
        return None if yp.status == yt_models.POST_FAILED else REPLACE_UPLOADING
    refusal = await youtube_ahead.withdraw_for_retry(db, t)
    if refusal == youtube_ahead.RETRY_RELEASED:
        return RELEASED
    if refusal:
        return REPLACE_REFUSED
    yp.fail_reason, yp.error_message = "replaced", REPLACED
    return None
