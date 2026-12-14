"""Podcasts par flux RSS : règles des émissions et des épisodes, audio, images, transcriptions.

Une émission est le compte de la plateforme « podcast » du registre (services/platforms/podcast.py, qui prend ce
module comme module client : is_enabled, PodcastError, ReconnectRequired, clear_tokens). Elle vit dans un tiroir comme
les autres comptes ; cm héberge l'audio et sert un flux RSS par émission (services/cm_podcast_feed.py) que la
personne inscrit une fois à la main sur chaque plateforme (Spotify, Apple Podcasts, Deezer, Amazon Music, YouTube
Music, Podcast Index). Un épisode paraît dans le flux dès que son audio est prêt et que sa date de publication est
passée. Un épisode naît d'une cible « podcast » d'une publication, à son heure (episode_for_target) ; les épisodes
existants se modifient ou se retirent du flux dans les réglages de l'émission. Écoutes : services/cm_podcast_stats.py.

Audio d'un épisode (`audio_state`) :
- publication de nature « audio » (MP3 ou M4A) : gardé tel quel (le MP3 reçoit les tags ID3) ;
- publication vidéo : son extrait par ffmpeg en MP3 128 kb/s, 44,1 kHz, stéréo, loudness −16 LUFS (loudnorm), tags
  ID3 titre / émission / auteur / image ; un épisode existant venu d'un envoi direct ou du Drive se re-prépare de même ;
- rangé dans CM_MEDIA_DIR/podcasts/<émission>/<guid>.mp3|m4a, gardé tant que l'épisode existe.

Les règles partagées avec le site (catégories Apple, limites, plateformes d'inscription) sont aussi dans
shared/cm-core/podcast.ts ; tests/test_cm_podcast.py vérifie que les deux listes sont identiques.
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import shutil
import uuid
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import POST_KIND_AUDIO, T_FAILED, T_PUBLISHED, T_PUBLISHING, CmTarget
from src.models.cm_podcast import (AUDIO_ERROR, AUDIO_PROCESSING, AUDIO_READY, AUDIO_RECEIVING, CmPodcastEpisode,
                                   CmPodcastShow)
from src.services.media_cmd import media_cmd
from src.services import cm_media_store as store
from src.services import cm_remove
from src.services.background import spawn_background

logger = logging.getLogger("cm.podcast")

# Règles (mêmes valeurs que shared/cm-core/podcast.ts)

TITLE_MAX = 255
SUBTITLE_MAX = 255
DESCRIPTION_MAX = 4000            # Apple : 4 000 caractères pour l'émission comme pour l'épisode
AUTHOR_MAX = 255
IMAGE_MIN = 1400                  # Apple : carré de 1 400 à 3 000 px, JPEG ou PNG en RVB
IMAGE_MAX = 3000
IMAGE_MAX_BYTES = 8 * 1024 * 1024
TRANSCRIPT_MAX_BYTES = 2 * 1024 * 1024
CATEGORIES_MAX = 3
SHOWS_MAX = 20                    # émissions par tiroir
SHOW_TYPES = ("episodic", "serial")
EPISODE_TYPES = ("full", "trailer", "bonus")
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,58}[a-z0-9])$")
LANG_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z]{2,4})?$")
EMAIL_RE = re.compile(r"^[^@\s<>\"]+@[^@\s<>\"]+\.[A-Za-z]{2,}$")
REF_RE = re.compile(r"^[^\s/]+/\S+$")

# Liste officielle des catégories Apple Podcasts (catégorie → sous-catégories), textes exacts du flux.
APPLE_CATEGORIES: dict[str, list[str]] = {
    "Arts": ["Books", "Design", "Fashion & Beauty", "Food", "Performing Arts", "Visual Arts"],
    "Business": ["Careers", "Entrepreneurship", "Investing", "Management", "Marketing", "Non-Profit"],
    "Comedy": ["Comedy Interviews", "Improv", "Stand-Up"],
    "Education": ["Courses", "How To", "Language Learning", "Self-Improvement"],
    "Fiction": ["Comedy Fiction", "Drama", "Science Fiction"],
    "Government": [],
    "History": [],
    "Health & Fitness": ["Alternative Health", "Fitness", "Medicine", "Mental Health", "Nutrition", "Sexuality"],
    "Kids & Family": ["Education for Kids", "Parenting", "Pets & Animals", "Stories for Kids"],
    "Leisure": ["Animation & Manga", "Automotive", "Aviation", "Crafts", "Games", "Hobbies", "Home & Garden",
                "Video Games"],
    "Music": ["Music Commentary", "Music History", "Music Interviews"],
    "News": ["Business News", "Daily News", "Entertainment News", "News Commentary", "Politics", "Sports News",
             "Tech News"],
    "Religion & Spirituality": ["Buddhism", "Christianity", "Hinduism", "Islam", "Judaism", "Religion", "Spirituality"],
    "Science": ["Astronomy", "Chemistry", "Earth Sciences", "Life Sciences", "Mathematics", "Natural Sciences",
                "Nature", "Physics", "Social Sciences"],
    "Society & Culture": ["Documentary", "Personal Journals", "Philosophy", "Places & Travel", "Relationships"],
    "Sports": ["Baseball", "Basketball", "Cricket", "Fantasy Sports", "Football", "Golf", "Hockey", "Rugby",
               "Running", "Soccer", "Softball", "Swimming", "Tennis", "Volleyball", "Wilderness", "Wrestling"],
    "Technology": [],
    "True Crime": [],
    "TV & Film": ["After Shows", "Film History", "Film Interviews", "Film Reviews", "TV Reviews"],
}

PLATFORM = "podcast"

# Plateformes où l'émission s'inscrit (fiche « Inscrire mon podcast ») : clés du champ `listings`.
DIRECTORIES = ("spotify", "apple", "deezer", "amazon", "youtube", "podcastindex")

# Natures de fichiers d'une transcription (podcast:transcript) : extension → type MIME.
TRANSCRIPT_TYPES = {"vtt": "text/vtt", "srt": "application/x-subrip", "txt": "text/plain", "json": "application/json"}
AUDIO_EXT = {"audio/mpeg": "mp3", "audio/x-m4a": "m4a"}

# Espace de noms de podcast:guid (Podcasting 2.0).
PODCAST_NS = uuid.UUID("ead4c236-bf58-58c6-a2c6-a6b28d128cb6")


class PodcastError(Exception):
    def __init__(self, message: str, code: str = "invalid", http: int = 400):
        super().__init__(message)
        self.message, self.code, self.http = message, code, http

    def describe(self) -> str:
        return self.message


class ReconnectRequired(PodcastError):
    """Jamais levée : une émission n'a pas d'autorisation qui expire. Le code commun des comptes attend cette classe
    du module client de chaque plateforme."""


def is_enabled() -> bool:
    """Toujours vrai : cm sert lui-même les flux, aucun service extérieur à attendre."""
    return True


def clear_tokens(show: CmPodcastShow) -> None:
    """Une émission n'a pas de jeton : rien à effacer à la déconnexion."""
    return None


def base_url() -> str:
    return settings.CM_URL.rstrip("/")


def feed_url(slug: str) -> str:
    return f"{base_url()}/podcast/{slug}.xml"


def guid_for(slug: str) -> str:
    """podcast:guid : UUID v5 de l'adresse du flux sans protocole ni « / » final (règle Podcasting 2.0)."""
    url = re.sub(r"^[a-zA-Z]+://", "", feed_url(slug)).rstrip("/")
    return str(uuid.uuid5(PODCAST_NS, url))


def slugify(text: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60].strip("-")
    return s if len(s) >= 3 else (s + "-podcast")[:60]


# Validation

def _text(value, field: str, maximum: int, required: bool = False) -> Optional[str]:
    v = (value or "").strip() if isinstance(value, str) or value is None else None
    if v is None:
        raise PodcastError(f"{field} : texte attendu.")
    if required and not v:
        raise PodcastError(f"{field} : obligatoire.")
    if len(v) > maximum:
        raise PodcastError(f"{field} : {maximum} caractères au plus.")
    return v or None


def check_categories(cats) -> list[list[Optional[str]]]:
    if not isinstance(cats, list) or not 1 <= len(cats) <= CATEGORIES_MAX:
        raise PodcastError(f"Catégories : de 1 à {CATEGORIES_MAX}, dans la liste d'Apple Podcasts.")
    out = []
    for c in cats:
        if isinstance(c, str):
            c = [c, None]
        if not isinstance(c, (list, tuple)) or not c or len(c) > 2:
            raise PodcastError("Catégorie invalide.")
        main, sub = c[0], (c[1] if len(c) > 1 else None) or None
        if main not in APPLE_CATEGORIES:
            raise PodcastError(f"Catégorie inconnue d'Apple Podcasts : « {main} ».")
        if sub is not None and sub not in APPLE_CATEGORIES[main]:
            raise PodcastError(f"Sous-catégorie inconnue pour « {main} » : « {sub} ».")
        if [main, sub] in out:
            continue
        out.append([main, sub])
    return out


def check_url(value: Optional[str], field: str) -> Optional[str]:
    v = (value or "").strip()
    if not v:
        return None
    if not re.match(r"^https?://[^\s<>\"]+$", v) or len(v) > 500:
        raise PodcastError(f"{field} : adresse web invalide (https://…).")
    return v


def apply_show(show: CmPodcastShow, data: dict, *, creating: bool) -> None:
    """Pose les champs donnés (création : tous les obligatoires) ; PodcastError si une règle n'est pas tenue."""
    if creating or "title" in data:
        show.title = _text(data.get("title"), "Titre", TITLE_MAX, True)
    if "subtitle" in data:
        show.subtitle = _text(data.get("subtitle"), "Sous-titre", SUBTITLE_MAX)
    if creating or "description" in data:
        show.description = _text(data.get("description"), "Description", DESCRIPTION_MAX, True)
    if creating or "author" in data:
        show.author = _text(data.get("author"), "Auteur", AUTHOR_MAX, True)
    if "owner_name" in data:
        show.owner_name = _text(data.get("owner_name"), "Nom du propriétaire", AUTHOR_MAX)
    if creating or "owner_email" in data:
        email = (data.get("owner_email") or "").strip()
        if not EMAIL_RE.match(email) or len(email) > 255:
            raise PodcastError("E-mail du propriétaire : obligatoire et valide (Spotify et Apple y envoient leur code "
                               "de vérification).")
        show.owner_email = email
    if creating or "language" in data:
        lang = (data.get("language") or "fr").strip()
        if not LANG_RE.match(lang):
            raise PodcastError("Langue invalide (ex. fr, en, fr-CA).")
        show.language = lang
    if creating or "categories" in data:
        show.categories = check_categories(data.get("categories"))
    if "explicit" in data or creating:
        show.explicit = bool(data.get("explicit", False))
    if "show_type" in data or creating:
        t = data.get("show_type") or "episodic"
        if t not in SHOW_TYPES:
            raise PodcastError("Type d'émission : episodic ou serial.")
        show.show_type = t
    if "website" in data:
        show.website = check_url(data.get("website"), "Site")
    if "copyright" in data:
        show.copyright = _text(data.get("copyright"), "Droits", 255)
    if "locked" in data or creating:
        show.locked = bool(data.get("locked", True))
    if "listings" in data:
        show.listings = check_listings(data.get("listings"), show.listings or {})


def check_listings(given, current: dict) -> dict:
    if not isinstance(given, dict):
        raise PodcastError("Adresses des plateformes : objet attendu.")
    out = dict(current)
    for key, url in given.items():
        if key not in DIRECTORIES:
            raise PodcastError(f"Plateforme inconnue : « {key} ».")
        u = check_url(url, "Adresse de l'émission")
        if u and not u.startswith("https://"):
            raise PodcastError("Adresse de l'émission : https:// obligatoire.")
        if u:
            out[key] = u
        else:
            out.pop(key, None)
    return out


def check_slug(slug: str) -> str:
    s = (slug or "").strip().lower()
    if not SLUG_RE.match(s):
        raise PodcastError("Adresse du flux : 3 à 60 lettres minuscules, chiffres ou tirets (ex. contes-d-automne).")
    return s


_ALLOWED_TAGS = {"p", "br", "b", "strong", "i", "em", "ul", "ol", "li", "a"}


class _Clean(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in _ALLOWED_TAGS:
            return
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if not re.match(r"^https?://", href):
                return
            self.out.append(f'<a href="{html.escape(href, quote=True)}">')
        else:
            self.out.append(f"<{tag}>" if tag != "br" else "<br>")
        if tag != "br":
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in self.open:
            while self.open:
                t = self.open.pop()
                self.out.append(f"</{t}>")
                if t == tag:
                    break

    def handle_data(self, data):
        self.out.append(html.escape(data, quote=False))


def clean_html(value: Optional[str]) -> Optional[str]:
    """HTML court d'un épisode (content:encoded) : seulement p, br, b, strong, i, em, ul, ol, li, a (http/https)."""
    v = (value or "").strip()
    if not v:
        return None
    p = _Clean()
    p.feed(v)
    p.close()
    out = "".join(p.out) + "".join(f"</{t}>" for t in reversed(p.open))
    if len(out) > DESCRIPTION_MAX:
        raise PodcastError(f"Description HTML : {DESCRIPTION_MAX} caractères au plus.")
    return out or None


def apply_episode(ep: CmPodcastEpisode, data: dict, *, creating: bool) -> None:
    if creating or "title" in data:
        ep.title = _text(data.get("title"), "Titre", TITLE_MAX, True)
    if creating or "description" in data:
        ep.description = _text(data.get("description"), "Description", DESCRIPTION_MAX, True)
    if "description_html" in data:
        ep.description_html = clean_html(data.get("description_html"))
    if "publish_at" in data:
        ep.publish_at = data.get("publish_at")
    for key, label in (("episode_number", "Numéro d'épisode"), ("season_number", "Numéro de saison")):
        if key in data:
            v = data.get(key)
            if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 100000):
                raise PodcastError(f"{label} : nombre entier de 1 à 100 000.")
            setattr(ep, key, v)
    if "episode_type" in data or creating:
        t = data.get("episode_type") or "full"
        if t not in EPISODE_TYPES:
            raise PodcastError("Type d'épisode : full, trailer ou bonus.")
        ep.episode_type = t
    if "explicit" in data:
        v = data.get("explicit")
        ep.explicit = None if v is None else bool(v)
    if "ref" in data:
        ref = (data.get("ref") or "").strip() or None
        if ref is not None and (len(ref) > 200 or not REF_RE.match(ref)):
            raise PodcastError("Référence : « compte/id » attendu.")
        ep.ref = ref


# États et sorties

def episode_state(ep: CmPodcastEpisode, now: Optional[datetime] = None) -> str:
    """deleted | error | receiving | processing | draft | scheduled | published."""
    now = now or utcnow()
    if ep.deleted_at is not None:
        return "deleted"
    if ep.audio_state == AUDIO_ERROR:
        return "error"
    if ep.audio_state != AUDIO_READY:
        return ep.audio_state
    if ep.publish_at is None:
        return "draft"
    return "published" if ep.publish_at <= now else "scheduled"


def in_feed(ep: CmPodcastEpisode, now: datetime) -> bool:
    return episode_state(ep, now) == "published"


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def _stamp(dt: Optional[datetime]) -> str:
    return str(int(dt.timestamp())) if dt else "0"


def show_image_url(show: CmPodcastShow) -> Optional[str]:
    if not show.image_path:
        return None
    ext = "png" if show.image_mime == "image/png" else "jpg"
    return f"{base_url()}/podcast/{show.slug}/cover-{_stamp(show.image_at)}.{ext}"


def episode_audio_url(show: CmPodcastShow, ep: CmPodcastEpisode) -> str:
    return f"{base_url()}/podcast/{show.slug}/{ep.guid}.{AUDIO_EXT.get(ep.audio_mime or '', 'mp3')}"


def episode_image_url(show: CmPodcastShow, ep: CmPodcastEpisode) -> Optional[str]:
    if not ep.image_path:
        return None
    ext = "png" if ep.image_mime == "image/png" else "jpg"
    return f"{base_url()}/podcast/{show.slug}/{ep.guid}-{_stamp(ep.image_at)}.{ext}"


def episode_transcript_url(show: CmPodcastShow, ep: CmPodcastEpisode) -> Optional[str]:
    if not ep.transcript_path:
        return None
    ext = next((k for k, v in TRANSCRIPT_TYPES.items() if v == ep.transcript_mime), "txt")
    return f"{base_url()}/podcast/{show.slug}/{ep.guid}.{ext}"


def show_out(show: CmPodcastShow, counts: Optional[dict] = None, space_id=None) -> dict:
    return {
        "id": show.id, "org_id": space_id, "slug": show.slug, "guid": show.guid, "feed_url": feed_url(show.slug),
        "title": show.title, "subtitle": show.subtitle, "description": show.description, "author": show.author,
        "owner_name": show.owner_name, "owner_email": show.owner_email, "language": show.language,
        "categories": show.categories or [], "explicit": show.explicit, "show_type": show.show_type,
        "website": show.website, "copyright": show.copyright, "locked": show.locked,
        "image_url": show_image_url(show), "image_size": show.image_size, "listings": show.listings or {},
        "created_at": _iso(show.created_at), "updated_at": _iso(show.updated_at), **(counts or {}),
    }


def episode_out(show: CmPodcastShow, ep: CmPodcastEpisode, now: Optional[datetime] = None) -> dict:
    now = now or utcnow()
    state = episode_state(ep, now)
    return {
        "id": ep.id, "show_id": ep.show_id, "guid": ep.guid, "ref": ep.ref, "title": ep.title,
        "description": ep.description, "description_html": ep.description_html, "publish_at": _iso(ep.publish_at),
        "episode_number": ep.episode_number, "season_number": ep.season_number, "episode_type": ep.episode_type,
        "explicit": ep.explicit, "state": state, "audio_state": ep.audio_state, "audio_error": ep.audio_error,
        "audio_mime": ep.audio_mime, "audio_size": ep.audio_size, "duration_sec": ep.duration_sec,
        "source": ep.source, "image_url": episode_image_url(show, ep), "transcript_url": episode_transcript_url(show, ep),
        "audio_url": episode_audio_url(show, ep) if ep.audio_state == AUDIO_READY else None,
        "in_feed": state == "published", "target_id": ep.target_id, "created_at": _iso(ep.created_at),
        "updated_at": _iso(ep.updated_at),
    }


# Accès : une émission suit la règle des comptes (son tiroir, restreint aux groupes partagés par `tenant.allowed`).

async def visible_shows(db: AsyncSession, tenant) -> list[CmPodcastShow]:
    """Émissions du périmètre, déconnectées comprises (leur flux reste servi), dans l'ordre de création."""
    from src.services import cm_access
    rows = (await db.execute(select(CmPodcastShow).where(tenant.where(CmPodcastShow))
                             .order_by(CmPodcastShow.created_at))).scalars().all()
    return [s for s in rows if cm_access.account_allowed(tenant, PLATFORM, s.id)]


# Fichiers

def _show_path(show_id: int) -> Path:
    from src.services import cm_service as cm
    return cm.media_dir() / "podcasts" / str(show_id)


def show_dir(show_id: int) -> Path:
    p = _show_path(show_id)
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def unlink(path: Optional[str]) -> None:
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass


async def show_files(db: AsyncSession, show: CmPodcastShow) -> list[str]:
    """Fichiers de l'émission sur le serveur : son image, et le son, l'envoi, l'image et la transcription de chaque
    épisode (retirés du flux compris)."""
    paths = [show.image_path]
    for ep in (await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.show_id == show.id))).scalars():
        paths += [ep.audio_path, ep.upload_path, ep.image_path, ep.transcript_path]
    return [p for p in paths if p]


def _inside(path: Path, folder: Path) -> bool:
    try:
        return path.resolve().is_relative_to(folder.resolve())
    except OSError:
        return False


def remove_files(show_id: int, paths: list[str]) -> None:
    """Efface les fichiers d'une émission supprimée, puis tout son dossier (fichiers temporaires d'une préparation
    interrompue compris), après le commit de la suppression. Rien hors du dossier des podcasts n'est jamais effacé."""
    from src.services import cm_service as cm
    root = cm.media_dir() / "podcasts"
    folder = _show_path(show_id)
    for p in paths:
        if _inside(Path(p), folder):
            unlink(p)
        else:
            logger.warning("podcast : fichier hors du dossier de l'émission %s gardé", show_id)
    if not folder.exists():
        return
    if folder.is_symlink() or not _inside(folder, root) or folder.resolve() == root.resolve():
        logger.warning("podcast : dossier de l'émission %s hors des podcasts, gardé", show_id)
        return
    shutil.rmtree(folder, ignore_errors=True)


async def withdraw_episode(db: AsyncSession, show: CmPodcastShow, ep: CmPodcastEpisode,
                           user_id: Optional[int]) -> list[str]:
    """Retire un épisode du flux ; sa ligne reste (`deleted_at`) pour que son guid ne serve jamais deux fois. Un épisode
    publié sort aussi du planning et des chiffres, comme une vidéo retirée (services/cm_remove.py). Pas de commit ;
    rend les fichiers à effacer après le commit."""
    now = utcnow()
    if in_feed(ep, now):
        target = await db.get(CmTarget, ep.target_id) if ep.target_id else None
        await cm_remove.remove_online(db, user_id, PLATFORM, show.id, ep.guid, target=target)
    paths = [p for p in (ep.audio_path, ep.upload_path, ep.image_path, ep.transcript_path) if p]
    ep.deleted_at = ep.updated_at = now
    ep.audio_path = ep.upload_path = ep.image_path = ep.transcript_path = None
    show.updated_at = now                          # le flux change (lastBuildDate)
    return paths


def check_disk(size: int) -> None:
    from src.services import cm_service as cm
    if shutil.disk_usage(cm.media_dir()).free < size + cm.DISK_MARGIN:
        raise PodcastError("Envoi impossible pour le moment (capacité temporairement atteinte). Réessayez plus tard.",
                           "no_space", 503)


def save_image(data: bytes, dest_base: Path) -> tuple[str, str, int]:
    """Image d'émission ou d'épisode : JPEG ou PNG, carré de 1 400 à 3 000 px, RVB (sinon convertie en JPEG RVB).
    Rend (chemin, type MIME, côté)."""
    from io import BytesIO
    from PIL import Image, UnidentifiedImageError
    if not data:
        raise PodcastError("Choisissez une image.")
    if len(data) > IMAGE_MAX_BYTES:
        raise PodcastError("Image trop lourde (8 Mo au plus).")
    try:
        im = Image.open(BytesIO(data))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise PodcastError("Image illisible : JPEG ou PNG attendu.")
    if im.format not in ("JPEG", "PNG"):
        raise PodcastError("Image : JPEG ou PNG seulement.")
    # Taille lue dans l'en-tête, avant de décoder : une petite image très compressée peut peser des Go en mémoire.
    w, h = im.size
    if w != h:
        raise PodcastError(f"Image carrée obligatoire ({w} × {h} px reçue).")
    if not IMAGE_MIN <= w <= IMAGE_MAX:
        raise PodcastError(f"Image de {IMAGE_MIN} à {IMAGE_MAX} px de côté ({w} px reçue).")
    try:
        im.load()
    except (OSError, Image.DecompressionBombError):
        raise PodcastError("Image illisible : JPEG ou PNG attendu.")
    if im.mode == "RGB":
        ext, mime = ("png", "image/png") if im.format == "PNG" else ("jpg", "image/jpeg")
        path = f"{dest_base}.{ext}"
        with open(path, "wb") as f:
            f.write(data)
    else:                                   # CMJN, niveaux de gris, transparence : JPEG RVB sur fond blanc
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        path, mime = f"{dest_base}.jpg", "image/jpeg"
        bg.save(path, "JPEG", quality=92)
    os.chmod(path, 0o600)
    return path, mime, w


def save_transcript(data: bytes, fmt: str, dest_base: Path) -> tuple[str, str]:
    if fmt not in TRANSCRIPT_TYPES:
        raise PodcastError("Transcription : vtt, srt, txt ou json.")
    if not data:
        raise PodcastError("Transcription vide.")
    if len(data) > TRANSCRIPT_MAX_BYTES:
        raise PodcastError("Transcription trop lourde (2 Mo au plus).")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise PodcastError("Transcription : texte UTF-8 attendu.")
    if "\x00" in text:
        raise PodcastError("Transcription : texte UTF-8 attendu.")
    if fmt == "vtt" and not text.lstrip("﻿").startswith("WEBVTT"):
        raise PodcastError("Transcription WebVTT : le fichier doit commencer par « WEBVTT ».")
    if fmt == "json":
        try:
            json.loads(text)
        except ValueError:
            raise PodcastError("Transcription JSON illisible.")
    path = f"{dest_base}.{fmt}"
    with open(path, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)
    return path, TRANSCRIPT_TYPES[fmt]


# Audio (ffmpeg / ffprobe)

_SLOTS = asyncio.Semaphore(2)          # préparations simultanées au plus
FFMPEG_TIMEOUT = 1800
SLOT_WAIT_TOUCH = 60                   # secondes : l'attente d'une place rafraîchit l'épisode à ce rythme


async def _run(*cmd: str, timeout: int = FFMPEG_TIMEOUT) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(*media_cmd(*cmd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                stdin=asyncio.subprocess.DEVNULL)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "délai dépassé"
    return proc.returncode, (out or b"").decode("utf-8", "replace") + (err or b"").decode("utf-8", "replace")[-2000:]


async def probe_audio(path: str) -> dict:
    """{format, audio_codec, has_video, duration, channels} ; PodcastError si le fichier n'a pas de son."""
    code, out = await _run("ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path,
                           timeout=120)
    try:
        data = json.loads(out[:out.rindex("}") + 1]) if code == 0 else None
    except ValueError:
        data = None
    if not data:
        raise PodcastError("Fichier illisible : envoyez un MP3, un M4A ou une vidéo.")
    streams = data.get("streams") or []
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if audio is None:
        raise PodcastError("Ce fichier n'a pas de son.")
    video = [s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    try:
        duration = float((data.get("format") or {}).get("duration") or audio.get("duration") or 0)
    except ValueError:
        duration = 0.0
    if duration < 1:
        raise PodcastError("Son trop court ou durée illisible.")
    return {"format": (data.get("format") or {}).get("format_name") or "", "audio_codec": audio.get("codec_name"),
            "has_video": bool(video), "duration": duration, "channels": audio.get("channels") or 2}


def _tags(show: CmPodcastShow, ep: CmPodcastEpisode) -> list[str]:
    tags = {"title": ep.title, "album": show.title, "artist": show.author, "album_artist": show.author,
            "genre": "Podcast", "date": str((ep.publish_at or utcnow()).year)}
    if ep.episode_number:
        tags["track"] = str(ep.episode_number)
    out: list[str] = []
    for k, v in tags.items():
        out += ["-metadata", f"{k}={v}"]
    return out


def _cover_args(show: CmPodcastShow, ep: CmPodcastEpisode) -> tuple[list[str], list[str]]:
    cover = ep.image_path if ep.image_path and os.path.exists(ep.image_path) else show.image_path
    if not cover or not os.path.exists(cover):
        return [], []
    return (["-i", cover],
            ["-map", "1:v:0", "-c:v", "mjpeg", "-vf", "scale=600:600", "-disposition:v", "attached_pic",
             "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"])


async def encode_mp3(src: str, dest: str, show: CmPodcastShow, ep: CmPodcastEpisode) -> None:
    """Son extrait : MP3 128 kb/s, 44,1 kHz, stéréo, loudness −16 LUFS, tags ID3 v2.3 (titre, émission, image)."""
    cover_in, cover_map = _cover_args(show, ep)
    code, out = await _run("ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", src, *cover_in,
                           "-map", "0:a:0", *cover_map,
                           "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "2",
                           "-c:a", "libmp3lame", "-b:a", "128k", "-id3v2_version", "3", "-write_id3v1", "1",
                           *_tags(show, ep), "-f", "mp3", dest)
    if code != 0:
        logger.warning("podcast : ffmpeg a échoué (%s) : %s", code, out[-500:])
        raise PodcastError("Extraction du son impossible : fichier abîmé ou format non pris en charge.", "ffmpeg")


async def tag_mp3(src: str, dest: str, show: CmPodcastShow, ep: CmPodcastEpisode) -> None:
    """MP3 envoyé tel quel : son gardé (pas de réencodage), tags ID3 posés."""
    cover_in, cover_map = _cover_args(show, ep)
    code, out = await _run("ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", src, *cover_in,
                           "-map", "0:a:0", *cover_map, "-c:a", "copy", "-id3v2_version", "3",
                           *_tags(show, ep), "-f", "mp3", dest)
    if code != 0:
        logger.info("podcast : tags ID3 impossibles (%s), MP3 gardé tel quel", out[-300:])
        shutil.copyfile(src, dest)


def kept_mime(info: dict) -> Optional[str]:
    """Type gardé sans réencodage : MP3, ou AAC dans un M4A sans image vidéo."""
    if info["has_video"]:
        return None
    if info["audio_codec"] == "mp3" and "mp3" in info["format"]:
        return "audio/mpeg"
    if info["audio_codec"] == "aac" and ("mp4" in info["format"] or "m4a" in info["format"]):
        return "audio/x-m4a"
    return None


async def _source_file(db: AsyncSession, ep: CmPodcastEpisode) -> tuple[str, bool, bool]:
    """(chemin du fichier source, à effacer après, son gardé tel quel s'il est MP3 ou M4A)."""
    src = ep.source or {}
    kind = src.get("kind")
    if kind == "upload":
        if not ep.upload_path or not os.path.exists(ep.upload_path):
            raise PodcastError("Le fichier envoyé n'est plus sur le serveur : renvoyez-le.", "media_missing")
        return ep.upload_path, True, True
    if kind == "post":
        from src.services import cm_library
        from src.services import cm_post_store
        from src.services import cm_service as cm
        try:
            post = await cm_library.ensure_media(db, int(src["id"]))
        except cm_library.MediaError as e:
            raise PodcastError(e.message, e.code)
        if not store.is_stored(post.media_path):
            return post.media_path, False, post.kind == POST_KIND_AUDIO
        # Objet du magasin : copie de passage, effacée après la préparation.
        path = str(cm.media_dir() / f"podcast-{uuid.uuid4().hex}{os.path.splitext(post.media_path)[1]}")
        try:
            await cm_post_store.copy_media_to(post.media_path, path)
        except BaseException:
            unlink(path)
            raise
        return path, True, post.kind == POST_KIND_AUDIO
    if kind == "asset":
        from src.models.cm import CmAsset
        from src.services import cm_service as cm
        from src.services import gdrive_service as gd
        asset = await db.get(CmAsset, int(src["id"]))
        if asset is None or asset.removed_at is not None:
            raise PodcastError("La vidéo n'est plus dans la bibliothèque.", "asset_removed")
        check_disk(asset.size or 0)
        path = str(cm.media_dir() / f"podcast-{uuid.uuid4().hex}.mp4")
        try:
            await gd.download(asset.file_id, path, cm.max_upload_bytes())
        except gd.DriveError as e:
            unlink(path)
            raise PodcastError(f"Vidéo du Drive illisible ({e.describe()}).", "drive_error")
        return path, True, False
    raise PodcastError("Source de l'audio inconnue.")


async def prepare_audio(db: AsyncSession, episode_id: int) -> CmPodcastEpisode:
    """Prépare l'audio d'un épisode (état « processing ») : vérifie, extrait ou garde, range, mesure. Commit à la fin ;
    sur erreur, l'épisode passe « error » avec le message (jamais d'exception)."""
    ep = await db.get(CmPodcastEpisode, episode_id)
    if ep is None or ep.audio_state != AUDIO_PROCESSING:
        return ep
    show = await db.get(CmPodcastShow, ep.show_id)
    await _take_slot(db, ep)
    src_path, drop, direct, tmp, failure = None, False, False, None, None
    try:
        ep.updated_at = utcnow()                   # début réel de la préparation (voir stale)
        await db.commit()
        src_path, drop, direct = await _source_file(db, ep)
        info = await probe_audio(src_path)
        if await _withdrawn(db, episode_id):
            # Émission supprimée entre-temps : son dossier, déjà effacé, n'est pas recréé.
            if drop:
                unlink(src_path)
            return ep
        folder = show_dir(show.id)
        kept = kept_mime(info) if direct else None
        ext = AUDIO_EXT.get(kept or "audio/mpeg", "mp3")
        final = folder / f"{ep.guid}.{ext}"
        tmp = folder / f".{ep.guid}.{uuid.uuid4().hex}.{ext}"
        if kept == "audio/mpeg":
            await tag_mp3(src_path, str(tmp), show, ep)
        elif kept == "audio/x-m4a":
            shutil.copyfile(src_path, tmp)
        else:
            await encode_mp3(src_path, str(tmp), show, ep)
        done = await probe_audio(str(tmp))
        if await _withdrawn(db, ep.id):
            # Retiré du flux pendant la préparation : le retrait a déjà effacé ses fichiers, rien n'est écrit.
            if drop:
                unlink(src_path)
            return ep
        os.chmod(tmp, 0o600)
        os.replace(tmp, final)
        if ep.audio_path and ep.audio_path != str(final):
            unlink(ep.audio_path)
        ep.audio_path, ep.audio_mime = str(final), kept or "audio/mpeg"
        ep.audio_size = final.stat().st_size
        ep.duration_sec = round(done["duration"], 2)
        ep.audio_state, ep.audio_error = AUDIO_READY, None
        if drop:
            unlink(src_path)
            if src_path == ep.upload_path:
                ep.upload_path = None
    except PodcastError as e:
        failure = e.message
        if drop and not direct:
            unlink(src_path)
    except Exception:      # jamais d'épisode bloqué en « processing »
        logger.exception("podcast : préparation de l'épisode %s", episode_id)
        failure = "Préparation du son impossible. Relancez-la."
    finally:
        _SLOTS.release()
        if tmp is not None:
            unlink(str(tmp))                       # déjà renommé si tout s'est bien passé
    if failure is not None:
        # Une ligne effacée entre-temps (émission supprimée) ferait échouer le commit de l'erreur.
        with db.no_autoflush:
            if await _withdrawn(db, episode_id):
                return ep
        ep.audio_state, ep.audio_error = AUDIO_ERROR, failure
    ep.updated_at = utcnow()
    await db.commit()
    return ep


async def _withdrawn(db: AsyncSession, episode_id: int) -> bool:
    """Épisode retiré du flux (ou son émission supprimée) depuis le début de la préparation, relu en base."""
    row = (await db.execute(select(CmPodcastEpisode.deleted_at).where(CmPodcastEpisode.id == episode_id))).first()
    return row is None or row[0] is not None


async def _take_slot(db: AsyncSession, ep: CmPodcastEpisode) -> None:
    """Attend une place de préparation en rafraîchissant `updated_at` : une file longue ne passe pas pour une
    préparation interrompue (stale)."""
    while True:
        try:
            await asyncio.wait_for(_SLOTS.acquire(), SLOT_WAIT_TOUCH)
            return
        except asyncio.TimeoutError:
            ep.updated_at = utcnow()
            await db.commit()


async def _prepare_in_own_session(episode_id: int) -> None:
    async with AsyncSessionLocal() as db:
        await prepare_audio(db, episode_id)


def start_processing(episode_id: int) -> None:
    """Lance la préparation en tâche de fond, avec sa propre session (la requête a déjà répondu)."""
    spawn_background(_prepare_in_own_session(episode_id),
                     error_label=f"podcast : préparation de l'épisode {episode_id} en échec")


STALE_PROCESSING_MIN = 45
INTERRUPTED = "audio_interrupted"


def stale(ep: CmPodcastEpisode, now: datetime) -> bool:
    """Préparation interrompue (redémarrage du serveur) : « processing » depuis trop longtemps."""
    return ep.audio_state == AUDIO_PROCESSING and (now - (ep.updated_at or now)).total_seconds() > STALE_PROCESSING_MIN * 60


# Épisode d'une cible de publication (plateforme « podcast » du registre : services/platforms/podcast.py)

def _clip(text: Optional[str], maximum: int) -> str:
    return (text or "").strip()[:maximum].strip()


def episode_fields(options: Optional[dict], post_title: str, post_caption: Optional[str]) -> dict:
    """Textes et numéros d'un épisode d'après les options de sa cible. Titre absent : celui du post ; description
    absente : la légende du post, sinon son titre (le flux exige une description), coupés aux limites d'Apple."""
    o = options or {}
    title = (o.get("title") or "").strip() or _clip(post_title, TITLE_MAX)
    description = (o.get("description") or "").strip() or _clip(post_caption or post_title, DESCRIPTION_MAX)
    explicit = o.get("explicit")
    return {"title": title, "description": description, "episode_number": o.get("episode_number"),
            "season_number": o.get("season_number"), "episode_type": o.get("episode_type") or "full",
            "explicit": None if explicit is None else bool(explicit)}


async def episode_of_target(db: AsyncSession, target_id: int) -> Optional[CmPodcastEpisode]:
    return (await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.target_id == target_id))
            ).scalar_one_or_none()


async def episode_for_target(db: AsyncSession, target, post, show: CmPodcastShow,
                             now: Optional[datetime] = None) -> tuple[CmPodcastEpisode, bool]:
    """(épisode de la cible, préparation à lancer). L'épisode est retrouvé par `target_id`, sinon créé une seule fois
    avec un guid neuf : une relance re-prépare le même épisode, jamais un deuxième. Son prêt, préparation en cours, ou
    épisode retiré du flux par la personne : rien ne change. Sinon (nouveau, en échec, préparation interrompue) : textes
    repris des options de la cible, son tiré du fichier du post, date de publication à maintenant, état
    « processing » ; l'appelant lance alors start_processing après son commit. Pas de commit."""
    now = now or utcnow()
    fields = episode_fields(target.options, post.title, post.caption)
    ep = await episode_of_target(db, target.id)
    if ep is None:
        ep = CmPodcastEpisode(show_id=show.id, user_id=post.user_id, target_id=target.id, guid=str(uuid.uuid4()),
                              received_bytes=0, audio_state=AUDIO_RECEIVING, **fields)
        try:
            async with db.begin_nested():
                db.add(ep)
        except IntegrityError:          # envoi simultané de la même cible : l'autre a créé l'épisode
            ep = await episode_of_target(db, target.id)
    if ep.deleted_at is not None or ep.audio_state == AUDIO_READY \
            or (ep.audio_state == AUDIO_PROCESSING and not stale(ep, now)):
        return ep, False
    for key, value in fields.items():
        setattr(ep, key, value)
    ep.source = {"kind": "post", "id": post.id, "file_name": post.title}
    ep.publish_at = now.replace(microsecond=0)
    ep.audio_state, ep.audio_error = AUDIO_PROCESSING, None
    ep.updated_at = now
    return ep, True


def target_state(ep: Optional[CmPodcastEpisode],
                 now: Optional[datetime] = None) -> tuple[str, Optional[str], Optional[str]]:
    """État de la cible d'après celui de son épisode : (statut, code d'échec, message d'échec)."""
    now = now or utcnow()
    if ep is None:
        return T_FAILED, "lost", "Épisode introuvable."
    if ep.deleted_at is not None:
        return T_FAILED, "episode_removed", "L'épisode a été retiré du flux."
    if ep.audio_state == AUDIO_ERROR:
        return T_FAILED, "audio_error", ep.audio_error or "Préparation du son impossible. Relancez-la."
    if ep.audio_state == AUDIO_READY:
        return T_PUBLISHED, None, None
    if stale(ep, now):
        return T_FAILED, INTERRUPTED, "Préparation du son interrompue : relancez la publication."
    return T_PUBLISHING, None, None

