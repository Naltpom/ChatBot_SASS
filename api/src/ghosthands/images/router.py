from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.core.database import get_db
from src.ghosthands.backdrops import service as backdrops
from src.ghosthands.core.auth import entitlement, require_app_user
from src.ghosthands.images import service as images
from src.ghosthands.imports import service as imports
from src.models.music import MusicComposition, MusicCompositionSubmission as Sub
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-images"])
limiter = RateLimiter("rl:ghimage:", 30, 3600)
Field = Literal["image", "background"]
SIZES = {"image": (images.SIZE, images.SIZE), "background": images.BACKGROUND}


async def _own(db: AsyncSession, user: User, comp_id: int) -> tuple[MusicComposition, Sub | None]:
    c = await db.get(MusicComposition, comp_id)
    if c is None or c.owner_id != user.id:
        raise HTTPException(404, "not_found")
    s = (await db.execute(select(Sub).where(Sub.composition_id == c.id))).scalar_one_or_none()
    return c, s


async def _set(db: AsyncSession, c: MusicComposition, s: Sub | None, field: Field, name: str | None) -> dict:
    """Le fichier suit aussi la publication déjà en ligne, sans changer sa version : la vérification la revoit."""
    old, posted = getattr(c, field), (s.snapshot or {}).get(field) if s is not None else None
    setattr(c, field, name)
    if s is not None:
        s.snapshot = {**s.snapshot, field: name}
    await db.commit()
    images.drop(old, name)
    if posted != old:
        images.drop(posted, name)
    return {field: images.url_of(name)}


async def _upload(db: AsyncSession, user: User, comp_id: int, file: UploadFile, field: Field) -> dict:
    c, s = await _own(db, user, comp_id)
    if await imports.locked(db, user, c.id):
        raise HTTPException(403, "pro_required")
    if not await limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_images")
    data = await file.read(images.MAX_BYTES + 1)
    if not data or len(data) > images.MAX_BYTES:
        raise HTTPException(413, "image_too_large")
    try:
        jpeg = await run_in_threadpool(images.to_jpeg, data, SIZES[field])
    except Exception:
        raise HTTPException(415, "bad_image")
    return await _set(db, c, s, field, await run_in_threadpool(images.save, jpeg))


@router.put("/compositions/{comp_id}/image")
async def put_image(comp_id: int, file: UploadFile = File(...), user: User = Depends(require_app_user),
                    db: AsyncSession = Depends(get_db)):
    return await _upload(db, user, comp_id, file, "image")


@router.delete("/compositions/{comp_id}/image")
async def delete_image(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c, s = await _own(db, user, comp_id)
    return await _set(db, c, s, "image", None)


@router.put("/compositions/{comp_id}/background")
async def put_background(comp_id: int, file: UploadFile = File(...), user: User = Depends(require_app_user),
                         db: AsyncSession = Depends(get_db)):
    return await _upload(db, user, comp_id, file, "background")


@router.delete("/compositions/{comp_id}/background")
async def delete_background(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c, s = await _own(db, user, comp_id)
    return await _set(db, c, s, "background", None)


class BackdropIn(BaseModel):
    backdrop: Optional[str] = None


@router.put("/compositions/{comp_id}/backdrop")
async def put_backdrop(comp_id: int, body: BackdropIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Fond du morceau dans le feed (`null` = décor choisi par l'app) : réservé à l'offre Créateur."""
    if body.backdrop is not None and body.backdrop not in backdrops.CHOICES:
        raise HTTPException(422, "bad_backdrop")
    if not (await entitlement(db, user))["pro"]:
        raise HTTPException(403, "pro_required")
    c, s = await _own(db, user, comp_id)
    c.backdrop = body.backdrop
    if s is not None:
        s.snapshot = {**s.snapshot, "backdrop": body.backdrop or "auto"}
    await db.commit()
    return {"backdrop": c.backdrop}


@router.get("/images/{name}")
async def get_image(name: str):
    path = images.path_of(name)
    if path is None or not path.is_file():
        raise HTTPException(404, "not_found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})
