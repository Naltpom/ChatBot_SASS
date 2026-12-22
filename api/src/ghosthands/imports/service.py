"""File des imports : la demande est enregistrée avec ses pages (ou son enregistrement audio), une tâche de fond les
envoie au service OMR puis crée la composition dans « My songs ». Une seule lecture à la fois par compte."""
import asyncio
import logging
from typing import Optional

import httpx
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.ghosthands.core.auth import entitlement
from src.ghosthands.imports import grid
from src.ghosthands.imports.models import DONE, FAILED, QUEUED, RUNNING, GhImport, GhImportPage
from src.models.music import MusicComposition
from src.models.user import User
from src.services import music_compositions as mc

logger = logging.getLogger(__name__)
TYPES = {"application/pdf", "image/jpeg", "image/png"}
MAX_PAGES = 8
MAX_BYTES = 15 * 1024 * 1024
MAX_TOTAL_BYTES = 40 * 1024 * 1024
POLL_SECONDS = 5
OMR_TIMEOUT_S = 900
_task: Optional[asyncio.Task] = None


def is_audio(content_type: str) -> bool:
    return content_type.startswith("audio/")


def import_out(job: GhImport) -> dict:
    return {"id": job.id, "title": job.title, "instrument": job.instrument, "status": job.status, "error": job.error,
            "composition_id": job.composition_id, "created_at": job.created_at.isoformat() + "Z"}


async def locked(db: AsyncSession, user: User, composition_id: int) -> bool:
    """Un morceau lu d'une photo, d'un PDF ou d'un audio reste un aperçu (écoute et jeu) sans le forfait Créateur."""
    if (await entitlement(db, user))["pro"]:
        return False
    return (await db.execute(select(GhImport.id).where(GhImport.composition_id == composition_id))).first() is not None


async def require_room(db: AsyncSession, user_id: int) -> None:
    count = (await db.execute(select(func.count(MusicComposition.id))
                              .where(MusicComposition.owner_id == user_id))).scalar_one()
    if count >= mc.MAX_COMPOSITIONS:
        raise HTTPException(409, "too_many_compositions")


async def create(db: AsyncSession, user_id: int, title: str, instrument: str,
                 pages: list[tuple[str, bytes]]) -> GhImport:
    if not 1 <= len(pages) <= MAX_PAGES or any(not (t in TYPES or is_audio(t)) or not 0 < len(b) <= MAX_BYTES
                                               for t, b in pages):
        raise HTTPException(400, "invalid_files")
    if len(pages) > 1 and any(t == "application/pdf" or is_audio(t) for t, _ in pages):
        raise HTTPException(400, "one_pdf")
    busy = (await db.execute(select(GhImport.id).where(GhImport.user_id == user_id,
                                                       GhImport.status.in_((QUEUED, RUNNING))))).first()
    if busy:
        raise HTTPException(409, "import_running")
    await require_room(db, user_id)
    job = GhImport(user_id=user_id, title=grid.clean_title(title), instrument=instrument, status=QUEUED)
    db.add(job)
    await db.flush()
    db.add_all(GhImportPage(import_id=job.id, position=i, content_type=t, data=b) for i, (t, b) in enumerate(pages))
    await db.commit()
    await db.refresh(job)
    return job


async def _read(pages: list[GhImportPage]) -> dict:
    """Partition lue page par page, ou enregistrement transcrit en une seule partie (brouillon à retoucher)."""
    if is_audio(pages[0].content_type):
        path, files = "/transcribe", [("file", ("audio", pages[0].data, pages[0].content_type))]
    else:
        path, files = "/read", [("files", (f"page{p.position}", p.data, p.content_type)) for p in pages]
    async with httpx.AsyncClient(timeout=OMR_TIMEOUT_S) as client:
        r = await client.post(f"{settings.GHOSTHANDS_OMR_URL}{path}", files=files)
    if r.status_code in (400, 422):
        raise ValueError("unreadable")
    r.raise_for_status()
    return r.json()


async def _claim(db: AsyncSession) -> Optional[GhImport]:
    job = (await db.execute(select(GhImport).where(GhImport.status == QUEUED).order_by(GhImport.id)
                            .limit(1).with_for_update(skip_locked=True))).scalar_one_or_none()
    if job is not None:
        job.status = RUNNING
        await db.commit()
    return job


async def process(db: AsyncSession, job: GhImport, read=_read) -> None:
    pages = (await db.execute(select(GhImportPage).where(GhImportPage.import_id == job.id)
                              .order_by(GhImportPage.position))).scalars().all()
    try:
        body = grid.to_composition(await read(pages), job.instrument, job.title)
        if not body.clean_notes():
            raise ValueError("no_notes")
        await require_room(db, job.user_id)
        comp = MusicComposition(owner_id=job.user_id, version=1)
        mc.apply(comp, body)
        db.add(comp)
        await db.flush()
        job.composition_id, job.status = comp.id, DONE
    except (ValueError, HTTPException) as e:
        job.status, job.error = FAILED, (e.args[0] if isinstance(e, ValueError) else e.detail)[:40]
    except Exception:
        logger.exception("ghost hands : import %s en échec", job.id)
        job.status, job.error = FAILED, "server"
    job.finished_at = utcnow()
    await db.execute(delete(GhImportPage).where(GhImportPage.import_id == job.id))
    await db.commit()


async def run_once() -> bool:
    async with AsyncSessionLocal() as db:
        job = await _claim(db)
        if job is None:
            return False
        await process(db, job)
        return True


async def requeue_interrupted(db: AsyncSession) -> None:
    """Lectures coupées par un arrêt du worker, seul à lire la file : ses pages sont encore là, elles repartent."""
    await db.execute(update(GhImport).where(GhImport.status == RUNNING).values(status=QUEUED))
    await db.commit()


async def _loop() -> None:
    fresh = True
    while True:
        try:
            if fresh:
                async with AsyncSessionLocal() as db:
                    await requeue_interrupted(db)
                fresh = False
            if not await run_once():
                await asyncio.sleep(POLL_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ghost hands : file des imports en échec")
            await asyncio.sleep(POLL_SECONDS)


def start_worker() -> None:
    global _task
    if _task is None:
        _task = asyncio.create_task(_loop())


async def stop_worker() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
