from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.core.database import get_db
from src.ghosthands.core.auth import music_admin, require_app_user
from src.ghosthands.feedback import service
from src.ghosthands.feedback.models import GhFeedback, GhFeedbackImage
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app/feedback", tags=["ghosthands-feedback"])
admin_router = APIRouter(prefix="/api/admin/music/feedback", tags=["admin-ghosthands-feedback"],
                         dependencies=[Depends(music_admin)])
limiter = RateLimiter("rl:ghfeedback:", 20, 3600)


async def _limited(user: User = Depends(require_app_user)) -> User:
    if not await limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_requests")
    return user


@router.get("")
async def my_feedback(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return {"items": await service.mine(db, user.id)}


@router.post("", status_code=201)
async def send(body: service.FeedbackIn, background: BackgroundTasks, user: User = Depends(_limited),
               db: AsyncSession = Depends(get_db)):
    f = await service.create(db, background, user, body.kind, body, body.body, screen=body.screen, song=body.song)
    await db.commit()
    return {"id": f.id}


@router.put("/{feedback_id}/image", status_code=204)
async def attach(feedback_id: int, file: UploadFile = File(...), user: User = Depends(_limited),
                 db: AsyncSession = Depends(get_db)):
    f = await db.get(GhFeedback, feedback_id)
    if f is None or f.user_id != user.id:
        raise HTTPException(404, "not_found")
    data = await file.read(service.MAX_IMAGE_BYTES + 1)
    if not data or len(data) > service.MAX_IMAGE_BYTES:
        raise HTTPException(413, "image_too_large")
    try:
        jpeg = await run_in_threadpool(service.to_jpeg, data)
    except Exception:
        raise HTTPException(415, "bad_image")
    await db.merge(GhFeedbackImage(feedback_id=f.id, jpeg=jpeg))
    await db.commit()


@router.post("/{feedback_id}/messages", status_code=201)
async def write_back(feedback_id: int, body: service.MessageIn, background: BackgroundTasks, user: User = Depends(_limited),
                     db: AsyncSession = Depends(get_db)):
    return await service.write_back(db, background, user, feedback_id, body.body)


@router.get("/ask")
async def ask(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return {"due": await service.should_ask(db, user.id)}


@router.post("/ask/seen", status_code=204)
async def asked(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    await service.mark_asked(db, user.id)
    await db.commit()


@router.post("/rating", status_code=204)
async def rate(body: service.RatingIn, background: BackgroundTasks, user: User = Depends(_limited),
               db: AsyncSession = Depends(get_db)):
    await service.create(db, background, user, "rating", body, body.body, ratings=body.scores())
    await service.mark_asked(db, user.id)
    await db.commit()


@admin_router.get("")
async def list_feedback(status: service.Status = "new", offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    return await service.page(db, status, offset)


@admin_router.get("/ratings")
async def ratings(db: AsyncSession = Depends(get_db)):
    return await service.averages(db)


@admin_router.patch("/{feedback_id}")
async def answer(feedback_id: int, body: service.ReplyIn, background: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    return await service.answer(db, background, feedback_id, body)


@admin_router.get("/{feedback_id}/image")
async def image(feedback_id: int, db: AsyncSession = Depends(get_db)):
    row = await db.get(GhFeedbackImage, feedback_id)
    if row is None:
        raise HTTPException(404, "not_found")
    return Response(row.jpeg, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
