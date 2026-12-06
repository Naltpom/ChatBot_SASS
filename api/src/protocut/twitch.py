"""Twitch dans Clip Maker : clips et streams d'une chaîne connectée (services/twitch_service), sources des projets
`twitch_clip` et `twitch_vod`, lecture des copies des streams faites par twitch_copies.py.

- Listes : Get Clips et Get Videos de la chaîne, gardées LIST_TTL_S en mémoire (seau de points de Twitch par jeton).
- Clip : fichier paysage demandé par Get Clips Download au moment du téléchargement du projet, avec le jeton de la
  chaîne ; ce lien temporaire n'est gardé ni dans job.json, ni dans un message, ni dans une réponse.
- Stream : passage (début, fin) coupé dans la copie du serveur si elle existe (ffmpeg, sans réencodage), sinon
  téléchargé par yt-dlp limité au passage.
- Copies : `config.TWITCH/<chaîne>/<vidéo>.mp4`, état de chacune dans `copies.json` du même dossier.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.core.config import settings
from src.models.twitch import TwitchAccount
from src.services import safe_fetch
from src.services import twitch_service as tw

from . import config, source as src_mod, store

log = logging.getLogger(__name__)

CLIP_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
VIDEO_ID = re.compile(r"^[0-9]{1,20}$")
COPY_FILE = re.compile(r"[0-9]{1,20}\.(mp4|mkv|webm)")   # toujours par fullmatch
CLIPS_PER_LAUNCH = tw.CLIP_DOWNLOADS_MAX
PERIOD_DAYS = {"7d": 7, "30d": 30, "all": None}
PAGE_SIZE = 20
LIST_TTL_S = 120
LIST_CACHE_MAX = 256
ARCHIVE_DAYS, PARTNER_ARCHIVE_DAYS = 7, 60
CLIP_MAX_BYTES = 2 * 10**9
CLIP_TYPES = ("video/", "application/octet-stream", "binary/octet-stream")
CLIP_DOWNLOAD_S = 900
PARIS = ZoneInfo("Europe/Paris")
LINK_EXPIRED = "Lien de téléchargement Twitch expiré : relancez le projet."
SHOWN_STATES = ("queued", "downloading", "skipped_disk")


class TwitchSourceError(src_mod.SourceError):
    """Erreur d'un projet Twitch, lisible par la personne, avec un code stable (`job.error_code`)."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


class Gone(Exception):
    """Stream effacé par Twitch, sans copie sur le serveur."""


# --------------------------------------------------------------------------- petites règles

def parse_duration(value: object) -> float:
    """« 3h21m5s » (Get Videos) → secondes."""
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", str(value or ""))
    if not m or not any(m.groups()):
        return 0.0
    h, mi, s = (int(g or 0) for g in m.groups())
    return float(h * 3600 + mi * 60 + s)


def parse_time(value: object) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def expires_at(video: dict, broadcaster_type: str) -> Optional[str]:
    """Archive effacée par Twitch 7 jours après le stream, 60 pour une chaîne partenaire ; les autres vidéos restent."""
    created = parse_time(video.get("created_at"))
    if video.get("type") != "archive" or created is None:
        return None
    return iso(created + timedelta(days=PARTNER_ARCHIVE_DAYS if broadcaster_type == "partner" else ARCHIVE_DAYS))


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def check_passage(start: float, end: float, max_min: int) -> None:
    if end <= start:
        raise Invalid("La fin du passage doit venir après son début.")
    if end - start > max_min * 60:
        raise Invalid(f"Passage trop long ({(end - start) / 60:.0f} min) : {max_min} min au plus (limite de Clip "
                      "Maker).")


def _https(url: object, limit: int = 1024) -> Optional[str]:
    return url if isinstance(url, str) and url.startswith("https://") and len(url) <= limit else None


def _thumb(url: object) -> Optional[str]:
    url = _https(url)
    return url.replace("%{width}", "320").replace("%{height}", "180") if url else None


def video_url(video_id: str) -> str:
    return f"https://www.twitch.tv/videos/{video_id}"


# --------------------------------------------------------------------------- listes

_cache: dict[tuple, tuple[float, dict]] = {}


async def _cached(key: tuple, fetch: Callable) -> dict:
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < LIST_TTL_S:
        return hit[1]
    data = await fetch()
    now = time.time()
    for k in [k for k, (at, _) in _cache.items() if now - at >= LIST_TTL_S]:
        del _cache[k]
    while len(_cache) >= LIST_CACHE_MAX:
        del _cache[min(_cache, key=lambda k: _cache[k][0])]
    _cache[key] = (now, data)
    return data


def _jobs_by(kind: str, field: str, user_id: int) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for j in store.list_jobs(user_id):
        s = j.get("source") or {}
        if s.get("kind") == kind and s.get(field):
            out.setdefault(str(s[field]), []).append(j["id"])
    return out


async def list_clips(db: AsyncSession, acc: TwitchAccount, period: str, after: Optional[str], user_id: int) -> dict:
    """Clips de la chaîne faits par tout le monde, du plus vu au moins vu (ordre de Twitch) : {items, cursor}."""
    async def fetch() -> dict:
        days = PERIOD_DAYS[period]
        now = datetime.now(timezone.utc)
        return await tw.get_clips(db, acc, first=PAGE_SIZE, after=after,
                                  started_at=now - timedelta(days=days) if days else None,
                                  ended_at=now if days else None)
    page = await _cached((acc.id, "clips", period, after), fetch)
    jobs = _jobs_by("twitch_clip", "clip_id", user_id)
    items = []
    for c in page.get("data") or []:
        cid = str(c.get("id") or "")
        if not CLIP_ID.match(cid):
            continue
        items.append({"id": cid, "title": c.get("title") or "", "creator_name": c.get("creator_name") or "",
                      "views": int(c.get("view_count") or 0), "duration": float(c.get("duration") or 0),
                      "created_at": c.get("created_at"), "thumbnail_url": _thumb(c.get("thumbnail_url")),
                      "url": _https(c.get("url")), "has_job": cid in jobs, "job_id": (jobs.get(cid) or [None])[0]})
    return {"items": items, "cursor": (page.get("pagination") or {}).get("cursor") or None}


def live_stream_id(streams: dict) -> Optional[str]:
    live = [s for s in streams.get("data") or [] if isinstance(s, dict) and s.get("type", "live") == "live"]
    return str(live[0].get("id")) if live else None


def _video_out(v: dict, rec: Optional[dict], acc: TwitchAccount, live_id: Optional[str], gone: bool,
               jobs: dict) -> dict:
    vid = str(v["id"])
    path = copy_path(acc.id, vid, rec)
    live = bool(live_id) and str(v.get("stream_id") or "") == live_id
    state = "ready" if path else "none" if live else "expired" if gone else \
        (rec or {}).get("state") if (rec or {}).get("state") in SHOWN_STATES else "none"
    keep_until = None
    if path and rec and rec.get("fetched_at"):
        keep_until = iso(datetime.fromtimestamp(rec["fetched_at"] + config.TWITCH_KEEP_DAYS * 86400, timezone.utc))
    return {"id": vid, "type": v.get("type") or "archive", "title": v.get("title") or "",
            "url": video_url(vid), "thumbnail_url": _thumb(v.get("thumbnail_url")),
            "duration": parse_duration(v.get("duration")) if isinstance(v.get("duration"), str)
            else float(v.get("duration") or 0),
            "created_at": v.get("created_at"), "view_count": int(v.get("view_count") or 0),
            "expires_at": v.get("expires_at", expires_at(v, acc.broadcaster_type or "")),
            "live": live, "gone": gone, "has_job": vid in jobs,
            "copy": {"state": state, "bytes": file_size(path), "keep_until": keep_until,
                     "progress": (rec or {}).get("progress") if state == "downloading" else None,
                     "note": (rec or {}).get("error") if state != "ready" else None}}


async def list_videos(db: AsyncSession, acc: TwitchAccount, video_type: str, after: Optional[str],
                      user_id: int) -> dict:
    """Archives, temps forts et vidéos importées, avec la date d'effacement par Twitch et l'état de la copie ; en
    première page, les archives effacées par Twitch dont le serveur garde l'état (copie utilisable, ou `expired`)."""
    page = await _cached((acc.id, "videos", video_type, after), lambda: tw.get_videos(
        db, acc, video_type=video_type, first=PAGE_SIZE, after=after))
    streams = await _cached((acc.id, "streams"), lambda: tw.get_streams(db, acc))
    live_id = live_stream_id(streams)
    copies = read_copies(acc.id)
    jobs = _jobs_by("twitch_vod", "video_id", user_id)
    listed = [v for v in page.get("data") or [] if VIDEO_ID.match(str(v.get("id") or ""))]
    items = [_video_out(v, copies.get(str(v["id"])), acc, live_id, False, jobs) for v in listed]
    cursor = (page.get("pagination") or {}).get("cursor") or None
    if after is None and video_type in ("all", "archive"):
        seen = {str(v["id"]) for v in listed}
        oldest = min((parse_time(v.get("created_at")) for v in listed if parse_time(v.get("created_at"))),
                     default=None)
        now = datetime.now(timezone.utc)
        for vid, rec in sorted(copies.items(), key=lambda kv: kv[1].get("created_at") or "", reverse=True):
            created, expiry = parse_time(rec.get("created_at")), parse_time(rec.get("expires_at"))
            gone = vid not in seen and ((expiry is not None and expiry <= now) or cursor is None
                                        or (created is not None and oldest is not None and created >= oldest))
            if gone:
                items.append(_video_out({"id": vid, "type": "archive", **{k: rec.get(k) for k in (
                    "title", "created_at", "duration", "expires_at")}}, rec, acc, None, True, jobs))
    return {"items": items, "cursor": cursor}


# --------------------------------------------------------------------------- sources des projets

async def clip_sources(db: AsyncSession, acc: TwitchAccount, clip_ids: list[str]) -> list[dict]:
    """Fiche de chaque clip choisi (Get Clips par id) ; un clip d'une autre chaîne ou inconnu : NotFound."""
    data = (await tw.call(db, acc, "/clips", {"id": list(clip_ids)})).get("data") or []
    found = {str(c.get("id")): c for c in data if isinstance(c, dict)}
    out = []
    for cid in clip_ids:
        c = found.get(cid)
        if not c or str(c.get("broadcaster_id")) != acc.twitch_user_id:
            raise NotFound(cid)
        out.append({"kind": "twitch_clip", "account_id": acc.id, "clip_id": cid, "id": cid,
                    "title": (c.get("title") or "Clip Twitch")[:200], "channel": c.get("broadcaster_name") or acc.login,
                    "creator": c.get("creator_name") or "", "duration": round(float(c.get("duration") or 0), 2),
                    "views": int(c.get("view_count") or 0), "upload_date": c.get("created_at"),
                    "url": _https(c.get("url")), "thumbnail": _thumb(c.get("thumbnail_url")),
                    "license": "Clip Twitch de votre chaîne"})
    return out


async def vod_source(db: AsyncSession, acc: TwitchAccount, video_id: str, start: float, end: float) -> dict:
    """Passage d'un stream de la chaîne. Stream effacé par Twitch : la copie du serveur, sinon Gone."""
    try:
        data = (await tw.call(db, acc, "/videos", {"id": video_id})).get("data") or []
    except tw.TwitchError as e:
        if e.status != 404:
            raise
        data = []
    v = data[0] if data and isinstance(data[0], dict) else None
    if v is None:
        rec = read_copies(acc.id).get(video_id)
        if not copy_path(acc.id, video_id, rec):
            raise Gone(video_id)
        v = {"id": video_id, "user_id": acc.twitch_user_id, **{k: rec.get(k) for k in ("title", "created_at")},
             "duration": rec.get("duration")}
    if str(v.get("user_id")) != acc.twitch_user_id:
        raise NotFound(video_id)
    duration = parse_duration(v["duration"]) if isinstance(v.get("duration"), str) else float(v.get("duration") or 0)
    if duration and end > duration + 1:
        raise Invalid(f"Le passage dépasse la fin du stream ({clock(duration)}).")
    created = parse_time(v.get("created_at"))
    day = created.astimezone(PARIS).strftime("%d/%m/%Y") if created else "?"
    title = f"Stream du {day} : {v.get('title') or 'sans titre'} ({clock(start)}–{clock(end)})"
    return {"kind": "twitch_vod", "account_id": acc.id, "video_id": video_id, "id": video_id,
            "start": round(start, 2), "end": round(end, 2), "duration": round(end - start, 2),
            "title": title[:250], "channel": acc.display_name or acc.login, "upload_date": v.get("created_at"),
            "url": video_url(video_id), "thumbnail": _thumb(v.get("thumbnail_url")),
            "license": "Stream de votre chaîne Twitch"}


@contextlib.asynccontextmanager
async def db_session():
    """Connexion à la base depuis le processus de travail ou le fil des copies (moteur jetable, comme notify.py)."""
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as db:
            yield db
    finally:
        await engine.dispose()


def _twitch_failure(e: Exception) -> TwitchSourceError:
    if isinstance(e, tw.ReconnectRequired):
        return TwitchSourceError("L'autorisation Twitch a expiré : reconnectez la chaîne dans Réglages, puis relancez "
                                 "le projet.", "twitch_reconnect")
    if getattr(e, "status", 0) == 403:
        return TwitchSourceError("Twitch refuse le téléchargement de ce clip : seuls la chaîne et ses éditeurs peuvent "
                                 "le télécharger. Reconnectez la chaîne avec son propre compte Twitch.",
                                 "twitch_forbidden")
    if getattr(e, "code", "") == "rate_limited":
        return TwitchSourceError("Trop de requêtes vers Twitch : relancez le projet dans quelques minutes.",
                                 "twitch_rate_limited")
    return TwitchSourceError("Twitch ne répond pas pour le moment : relancez le projet dans quelques minutes.",
                             "twitch_unavailable")


async def _clip_link(db: AsyncSession, acc: TwitchAccount, clip_id: str) -> str:
    try:
        data = (await tw.get_clip_downloads(db, acc, [clip_id])).get("data") or []
    except (tw.TwitchError, tw.ReconnectRequired) as e:
        raise _twitch_failure(e) from None
    link = next((_https(d.get("landscape_download_url"), 4096) for d in data
                 if isinstance(d, dict) and str(d.get("clip_id")) == clip_id), None)
    if not link:
        raise TwitchSourceError("Twitch ne donne pas le fichier de ce clip.", "twitch_no_file")
    return link


async def _fetch_clip(job: dict, dest: Path) -> Path:
    s = job["source"]
    async with db_session() as db:
        acc = await db.get(TwitchAccount, int(s["account_id"]))
        if acc is None or acc.owner_user_id != job.get("owner_user_id"):
            raise TwitchSourceError("Chaîne Twitch déconnectée : reconnectez-la dans Réglages, puis relancez le "
                                    "projet.", "twitch_not_found")
        if not tw.is_enabled():
            raise TwitchSourceError("La connexion Twitch n'est pas disponible sur ce serveur.", "twitch_disabled")
        for _ in range(2):
            try:
                await safe_fetch.download(await _clip_link(db, acc, s["clip_id"]), dest, CLIP_MAX_BYTES, CLIP_TYPES,
                                          timeout=CLIP_DOWNLOAD_S)
                return dest
            except safe_fetch.HttpError as e:
                if e.status not in (403, 404):
                    raise TwitchSourceError(f"Téléchargement du clip Twitch impossible (erreur {e.status}).",
                                            "twitch_file_error") from None
            except safe_fetch.FetchError as e:
                raise TwitchSourceError(f"Téléchargement du clip Twitch impossible ({e.reason}).",
                                        "twitch_file_error") from None
    raise TwitchSourceError(LINK_EXPIRED, "twitch_link_expired")


def fetch_clip(job: dict, dest: Path) -> Path:
    """Fichier paysage d'un clip (processus de travail) ; lien refusé (403, 404 : expiré) : un nouveau lien, une fois."""
    return asyncio.run(_fetch_clip(job, dest))


def _cut(copy: Path, start: float, end: float, dest: Path) -> bool:
    try:
        r = subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-ss", f"{start:.2f}", "-i", str(copy),
                            "-t", f"{end - start:.2f}", "-c", "copy", "-avoid_negative_ts", "make_zero", str(dest)],
                           capture_output=True, check=False, timeout=1800)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if r.returncode != 0 or not dest.exists():
        dest.unlink(missing_ok=True)
        return False
    return True


def fetch_vod(job: dict, dest: Path, progress: Callable[[float, str], None]) -> Path:
    """Passage d'un stream : coupé dans la copie du serveur, sinon téléchargé par yt-dlp limité au passage."""
    s = job["source"]
    account_id, video_id, start, end = int(s["account_id"]), str(s["video_id"]), float(s["start"]), float(s["end"])
    if not VIDEO_ID.match(video_id):
        raise src_mod.SourceError("Stream Twitch inconnu.")
    copy = copy_path(account_id, video_id, read_copies(account_id).get(video_id))
    if copy:
        progress(0.1, "Passage coupé dans la copie du stream")
        if _cut(copy, start, end, dest):
            return dest
    progress(0.0, "Téléchargement du passage depuis Twitch")
    return src_mod.download_direct(video_url(video_id), dest, progress, section=(start, end))


# --------------------------------------------------------------------------- copies des streams

def account_dir(account_id: int) -> Path:
    return config.TWITCH / str(int(account_id))


def _copies_file(account_id: int) -> Path:
    return account_dir(account_id) / "copies.json"


def read_copies(account_id: int) -> dict:
    try:
        data = store._read(_copies_file(account_id), {})
    except OSError:
        return {}
    return {k: v for k, v in data.items() if VIDEO_ID.match(k) and isinstance(v, dict)} if isinstance(data, dict) \
        else {}


def update_copies(account_id: int, fn: Callable[[dict], None]) -> dict:
    path = _copies_file(account_id)
    with store.locked(path):
        data = read_copies(account_id)
        fn(data)
        store._write(path, data)
        return data


def copy_path(account_id: int, video_id: str, rec: Optional[dict]) -> Optional[Path]:
    """Fichier d'une copie prête, s'il est sur le disque."""
    if not rec or rec.get("state") != "ready" or not COPY_FILE.fullmatch(str(rec.get("file") or "")) \
            or not str(rec["file"]).startswith(f"{video_id}."):
        return None
    path = account_dir(account_id) / rec["file"]
    return path if path.is_file() else None


def file_size(path: Optional[Path]) -> int:
    """Taille d'une copie, 0 si elle vient d'être effacée."""
    try:
        return path.stat().st_size if path else 0
    except FileNotFoundError:
        return 0
