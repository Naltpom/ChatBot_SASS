"""Ce que l'app montre d'un morceau du catalogue en plus de ses notes : niveau, son de la vidéo, posts de la vidéo."""
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.ghosthands.catalog.access import is_free
from src.ghosthands.catalog.difficulty import sheet_level
from src.models.music import MusicSheet
from src.services import music_service as ms

PLATFORMS = {"instagram": ("instagram.com",), "youtube": ("youtube.com", "youtu.be"), "tiktok": ("tiktok.com",)}


def platform_of(url: str) -> Optional[str]:
    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme != "https":
        return None
    return next((p for p, hosts in PLATFORMS.items() if any(host == h or host.endswith("." + h) for h in hosts)), None)


def clean_videos(urls: list[str]) -> list[dict]:
    """Une adresse https par réseau connu, la première gagne ; le reste est ignoré."""
    out: dict[str, str] = {}
    for url in urls:
        url = (url or "").strip()
        p = platform_of(url)
        if p and p not in out:
            out[p] = url[:500]
    return [{"platform": p, "url": u} for p, u in out.items()]


def videos_of(s: MusicSheet) -> list[dict]:
    """Le Reel déclaré par la production compte comme le post Instagram tant que l'admin n'en a pas donné un."""
    return clean_videos([v.get("url", "") for v in (s.videos or [])] + [s.reel_url or ""])


def _compute(sheet_id: int, instrument: str) -> Optional[int]:
    data = ms.load_notes(sheet_id)
    return sheet_level(data, instrument) if data else None


async def fill_levels(db: AsyncSession, sheets: list[MusicSheet]) -> None:
    """Niveau calculé une fois par partition, puis gardé ; l'ingestion de nouvelles notes le remet à NULL."""
    missing = [s for s in sheets if s.level is None and s.has_notes]
    for s in missing:
        s.level = await run_in_threadpool(_compute, s.id, s.instrument)
    if missing:
        await db.commit()


def audio_url(s: MusicSheet, full: bool) -> Optional[str]:
    if full and ms.audio_path(s.id).exists():
        return f"/api/music/app/sheets/{s.id}/audio.mp3"
    if ms.audio_path(s.id, True).exists():
        return f"/api/music/app/sheets/{s.id}/preview.mp3"
    return None


def summary(s: MusicSheet, bpm: Optional[int] = None) -> dict:
    return {"id": s.id, "piece_slug": s.piece_slug, "title": s.piece_title, "composer": s.composer, "instrument": s.instrument,
            "instrument_label": s.instrument_label, "free": is_free(s), "has_cover": s.has_cover, "cover": ms.app_cover_url(s),
            "likes": s.instagram_likes, "released_at": s.released_at.isoformat() + "Z" if s.released_at else None,
            "level": s.level, "preview_audio": audio_url(s, False), "bpm": bpm, "origin": s.origin}
