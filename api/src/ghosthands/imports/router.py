from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import entitlement, require_app_user
from src.ghosthands.imports import service as imports
from src.ghosthands.imports.models import GhImport
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app/imports", tags=["ghosthands-imports"])
import_limiter = RateLimiter("rl:ghimport:", 20, 86400)
preview_limiter = RateLimiter("rl:ghimport-preview:", 3, 86400)


@router.post("", status_code=202)
async def create_import(files: list[UploadFile] = File(...), title: str = Form(""),
                        instrument: Literal["piano", "guitare", "violon"] = Form("piano"),
                        user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Photos (une par page) ou un PDF d'une partition, ou un enregistrement audio ; la composition arrive dans
    « My songs » une fois lue, en aperçu sans le forfait Créateur."""
    if len(files) > imports.MAX_PAGES:
        raise HTTPException(400, "invalid_files")
    limiter = import_limiter if (await entitlement(db, user))["pro"] else preview_limiter
    if not await limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_imports")
    pages, total = [], 0
    for f in files:
        data = await f.read(imports.MAX_BYTES + 1)
        total += len(data)
        if total > imports.MAX_TOTAL_BYTES:
            raise HTTPException(413, "invalid_files")
        pages.append((f.content_type or "", data))
    return imports.import_out(await imports.create(db, user.id, title or (files[0].filename or ""), instrument, pages))


@router.get("")
async def list_imports(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(GhImport).where(GhImport.user_id == user.id)
                             .order_by(GhImport.id.desc()).limit(10))).scalars().all()
    return {"imports": [imports.import_out(j) for j in rows]}


@router.get("/{import_id}")
async def get_import(import_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    job = await db.get(GhImport, import_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(404, "not_found")
    return imports.import_out(job)
