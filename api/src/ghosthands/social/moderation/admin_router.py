from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import entitlement, music_admin
from src.ghosthands.social.models import GhReport, GhSanction
from src.ghosthands.social.moderation import reviews, sanctions
from src.ghosthands.social.posts import service as posts
from src.models.music import MusicCompositionSubmission as Sub
from src.ghosthands.social.moderation import service as moderation
from src.models.user import User

router = APIRouter(prefix="/api/admin/music/social", tags=["admin-ghosthands-social"],
                   dependencies=[Depends(music_admin)])


@router.get("/reports")
async def list_reports(status: Optional[str] = None, offset: int = 0, db: AsyncSession = Depends(get_db)):
    st = moderation.status_filter(status)
    rows = (await db.execute(select(GhReport).where(GhReport.status == st).order_by(GhReport.id.desc())
                             .offset(max(0, offset)).limit(51))).scalars().all()
    counts = dict((await db.execute(select(GhReport.status, func.count(GhReport.id)).group_by(GhReport.status))).all())
    return {"items": [await moderation.admin_out(db, r) for r in rows[:50]], "counts": counts,
            "next_offset": offset + 50 if len(rows) > 50 else None}


@router.patch("/reports/{report_id}")
async def resolve_report(report_id: int, body: moderation.ResolveIn, background: BackgroundTasks,
                         db: AsyncSession = Depends(get_db)):
    r = await db.get(GhReport, report_id)
    if r is None:
        raise HTTPException(404, "not_found")
    await moderation.resolve(db, r, body.action, background)
    await db.commit()
    return await moderation.admin_out(db, r)


@router.get("/members/{user_id}")
async def member(user_id: int, db: AsyncSession = Depends(get_db)):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "not_found")
    return {**await moderation.member(db, user_id), "entitlement": await entitlement(db, user)}


@router.post("/members/{user_id}/hide", status_code=204)
async def hide_of_member(user_id: int, body: moderation.HideIn, background: BackgroundTasks,
                         db: AsyncSession = Depends(get_db)):
    await moderation.hide_of(db, user_id, body, background)
    await db.commit()


@router.get("/reviews")
async def review_queue(offset: int = 0, db: AsyncSession = Depends(get_db)):
    return await reviews.queue(db, offset)


@router.get("/reviews/{submission_id}")
async def review_detail(submission_id: int, db: AsyncSession = Depends(get_db), admin: User = Depends(music_admin)):
    """À écouter avant de trancher : la fiche publique refuse une publication réservée aux amis ou d'un compte bloqué."""
    s = await db.get(Sub, submission_id)
    if s is None:
        raise HTTPException(404, "not_found")
    return await posts.detail(db, s, admin)


@router.post("/reviews/{submission_id}", status_code=204)
async def review(submission_id: int, body: reviews.ReviewIn, background: BackgroundTasks,
                 db: AsyncSession = Depends(get_db), admin: User = Depends(music_admin)):
    """Vérifié : sort de la file jusqu'au prochain changement. Masquer la publication ou seulement son image
    prévient l'auteur, qui peut contester."""
    s = await db.get(Sub, submission_id)
    if s is None:
        raise HTTPException(404, "not_found")
    if body.action != "ok":
        kind = "post" if body.action == "hide_post" else "image"
        if body.motive not in moderation.MOTIVES_BY_KIND[kind]:
            raise HTTPException(422, "motive_not_allowed")
        await moderation.hide_settled(db, kind, s.id, s, body.motive, background)
    await reviews.mark_checked(db, s, admin.id)
    await db.commit()


@router.get("/appeals")
async def list_appeals(status: Optional[str] = None, offset: int = 0, db: AsyncSession = Depends(get_db)):
    return await sanctions.appeals(db, status or "pending", offset)


@router.patch("/appeals/{sanction_id}")
async def decide_appeal(sanction_id: int, body: sanctions.DecideIn, db: AsyncSession = Depends(get_db)):
    s = await db.get(GhSanction, sanction_id)
    if s is None or s.appeal_status is None:
        raise HTTPException(404, "not_found")
    if s.appeal_status != "pending":
        raise HTTPException(409, "already_decided")
    await moderation.decide_appeal(db, s, body.action)
    await db.commit()
    return await sanctions.admin_out(db, s)
