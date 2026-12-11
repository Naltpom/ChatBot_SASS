"""Options de la cible YouTube propres à ses réglages de Studio, contrôlées par `normalize_options` de l'adaptateur :
catégories proposées, date d'enregistrement, choix « Planifiée » du composeur, playlists, premier commentaire, format
(Short ou vidéo longue), options figées une fois la vidéo envoyée et taille maximale d'une vidéo. Erreurs :
HTTPException 400 (`bad`), messages en français.
"""
import re
from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy import or_
from sqlalchemy.sql.elements import ColumnElement

from src.models.cm import CmPost, CmTarget
from src.services import cm_media_direct
from src.services import youtube_service as yt
from src.services.platforms.base import _bool, bad

BAD_RECORDING_DATE = "YouTube : date d'enregistrement invalide (AAAA-MM-JJ)."
BAD_PUBLISH_AT = "YouTube : date de sortie invalide."
BAD_PLAYLIST = "YouTube : playlist invalide (son id ou son titre)."
PLAYLIST_TITLE_TOO_LONG = "YouTube : titre de playlist trop long (150 caractères au plus)."
TOO_MANY_PLAYLISTS = "YouTube : 5 playlists au plus."
FIRST_COMMENT_TOO_LONG = "YouTube : premier commentaire trop long (10 000 caractères au plus)."
BAD_FORMAT = "YouTube : format inconnu (« short » ou « long »)."
SHORT_TOO_LONG = "YouTube : un Short dure 3 min au plus."
NOTIFY_FROZEN = "YouTube : “Prévenir les abonnés” ne se change plus après l'envoi."
FORMAT_FROZEN = "YouTube : le format (Short ou vidéo) ne se change plus après l'envoi."
FORMATS = (("short", "Short", "Short"), ("long", "Vidéo", "Video"))
PLAYLIST_ID = re.compile(r"^[\w-]{2,64}$")
# Catégories que YouTube laisse choisir pour une vidéo (videoCategories assignables), libellés de YouTube Studio.
CATEGORIES = (
    ("1", "Film et animation", "Film & Animation"), ("2", "Auto et véhicules", "Autos & Vehicles"),
    ("10", "Musique", "Music"), ("15", "Animaux", "Pets & Animals"), ("17", "Sports", "Sports"),
    ("19", "Voyages et événements", "Travel & Events"), ("20", "Jeux vidéo", "Gaming"),
    ("22", "Personnes et blogs", "People & Blogs"), ("23", "Humour", "Comedy"),
    ("24", "Divertissement", "Entertainment"), ("25", "Actualités et politique", "News & Politics"),
    ("26", "Vie pratique et style", "Howto & Style"), ("27", "Éducation", "Education"),
    ("28", "Science et technologie", "Science & Technology"),
    ("29", "Associations et militantisme", "Nonprofits & Activism"),
)


def recording_date(value: Any) -> Optional[str]:
    """Date d'enregistrement AAAA-MM-JJ (une date et heure ISO est ramenée à son jour) ; vide : aucune."""
    if not value:
        return None
    text, day = str(value), str(value)[:10]
    if len(day) != 10 or text[10:11] not in ("", "T", " "):
        raise bad(BAD_RECORDING_DATE)
    try:
        date.fromisoformat(day)
    except ValueError:
        raise bad(BAD_RECORDING_DATE) from None
    return day


def publish_at(value: Any, privacy: str) -> Optional[str]:
    """Choix « Planifiée » du composeur (publique à sa date), gardé et ramené en UTC. cm ne le lit pas : la vidéo
    sort à l'heure de la cible. Sans objet pour une vidéo qui n'est pas publique."""
    if not value:
        return None
    try:
        when = datetime.fromisoformat(str(value))
    except ValueError:
        raise bad(BAD_PUBLISH_AT) from None
    if privacy != "public":
        return None
    if when.tzinfo is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    return when.isoformat(timespec="seconds") + "Z"


def playlists(value: Any) -> list[dict]:
    """Playlists de la vidéo : [{id}] ou [{title}], sans doublon, `yt.PLAYLISTS_MAX` au plus."""
    if not value:
        return []
    if not isinstance(value, list):
        raise bad(BAD_PLAYLIST)
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for ref in value:
        if not isinstance(ref, dict):
            raise bad(BAD_PLAYLIST)
        playlist_id, title = str(ref.get("id") or "").strip(), str(ref.get("title") or "").strip()
        if playlist_id:
            if not PLAYLIST_ID.match(playlist_id):
                raise bad(BAD_PLAYLIST)
            item, key = {"id": playlist_id}, ("id", playlist_id)
        elif title:
            if len(title) > yt.PLAYLIST_TITLE_MAX:
                raise bad(PLAYLIST_TITLE_TOO_LONG)
            item, key = {"title": title}, ("title", title.casefold())
        else:
            raise bad(BAD_PLAYLIST)
        if key not in seen:
            seen.add(key)
            out.append(item)
    if len(out) > yt.PLAYLISTS_MAX:
        raise bad(TOO_MANY_PLAYLISTS)
    return out


def first_comment(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if len(text) > yt.FIRST_COMMENT_MAX:
        raise bad(FIRST_COMMENT_TOO_LONG)
    return text or None


def video_format(value: Any) -> Optional[str]:
    """`format` choisi, « short » ou « long » ; vide : selon la durée."""
    if value in (None, ""):
        return None
    if value not in ("short", "long"):
        raise bad(BAD_FORMAT)
    return value


def is_long(options: Optional[dict], duration_sec: Optional[float]) -> bool:
    """Vidéo traitée en vidéo longue (lien watch?v=, miniature, envoi anticipé) : `format` « long », ou plus de
    yt.MAX_DURATION_SEC quel que soit le choix, YouTube n'en faisant pas un Short."""
    return (options or {}).get("format") == "long" or (duration_sec or 0) > yt.MAX_DURATION_SEC


def long_clause() -> ColumnElement[bool]:
    """`is_long` d'une cible jointe à son post, en SQL."""
    return or_(CmPost.duration_sec > yt.MAX_DURATION_SEC, CmTarget.options["format"].as_string() == "long")


def video_refused(acc: Any, options: Optional[dict], duration_sec: Optional[float]) -> Optional[str]:
    """`PlatformAdapter.video_refused` de YouTube : Short demandé pour une vidéo de plus de yt.MAX_DURATION_SEC."""
    if (options or {}).get("format") == "short" and (duration_sec or 0) > yt.MAX_DURATION_SEC:
        return SHORT_TOO_LONG
    return None


def refuse_frozen(options: dict, changes: dict) -> None:
    """Vidéo déjà envoyée : « Prévenir les abonnés » (paramètre de videos.insert seulement) et `format` (lien,
    miniature et envoi anticipé en dépendent) ne changent plus."""
    notify = changes.get("notify_subscribers")
    if notify is not None and notify != _bool(options.get("notify_subscribers"), True):
        raise bad(NOTIFY_FROZEN)
    if "format" in changes:
        raise bad(FORMAT_FROZEN)


def video_max_bytes() -> int:
    """Limite de YouTube sous le garde-fou CM_DIRECT_MAX_UPLOAD_MB. YOUTUBE_MAX_UPLOAD_MB (`yt.max_upload_bytes`) ne
    vaut que pour le module YouTube de chapote.fr."""
    return min(yt.MAX_VIDEO_SIZE, cm_media_direct.direct_max_bytes())
