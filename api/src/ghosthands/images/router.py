from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.core.database import get_db
from src.ghosthands.core.auth import entitlement, require_app_user
from src.ghosthands.images import service as images
from src.models.music import MusicComposition, MusicCompositionSubmission as Sub
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-images"])
limiter = RateLimiter("rl:ghimage:", 30, 3600)


async def _own(db: AsyncSession, user: User, comp_id: int) -> tuple[MusicComposition, Sub | None]:
    c = await db.get(MusicComposition, comp_id)
    if c is None or c.owner_id != user.id:
        raise HTTPException(404, "not_found")
    s = (await db.execute(select(Sub).where(Sub.composition_id == c.id))).scalar_one_or_none()
    return c, s


async def _set(db: AsyncSession, c: MusicComposition, s: Sub | None, name: str | None) -> dict:
    """L'image suit aussi la publication déjà en ligne, sans changer sa version : la vérification la revoit."""
    old, posted = c.image, (s.snapshot or {}).get("image") if s is not None else None
    c.image = name
    if s is not None:
        s.snapshot = {**s.snapshot, "image": name}
    await db.commit()
    images.drop(old, name)
    if posted != old:
        images.drop(posted, name)
    return {"image": images.url_of(name)}


@router.put("/compositions/{comp_id}/image")
async def put_image(comp_id: int, file: UploadFile = File(...), user: User = Depends(require_app_user),
                    db: AsyncSession = Depends(get_db)):
    if not (await entitlement(db, user))["pro"]:
        raise HTTPException(403, "pro_required")
    c, s = await _own(db, user, comp_id)
    if not await limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_images")
    data = await file.read(images.MAX_BYTES + 1)
    if not data or len(data) > images.MAX_BYTES:
        raise HTTPException(413, "image_too_large")
    try:
        jpeg = await run_in_threadpool(images.to_jpeg, data)
    except Exception:
        raise HTTPException(415, "bad_image")
    return await _set(db, c, s, await run_in_threadpool(images.save, jpeg))


@router.delete("/compositions/{comp_id}/image")
async def delete_image(comp_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c, s = await _own(db, user, comp_id)
    return await _set(db, c, s, None)


@router.get("/images/{name}")
async def get_image(name: str):
    path = images.path_of(name)
    if path is None or not path.is_file():
        raise HTTPException(404, "not_found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})
