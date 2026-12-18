from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.social.models import GhReport
from src.ghosthands.social.moderation import service as moderation
from src.models.user import User
from src.services import memberships

router = APIRouter(prefix="/api/admin/music/social", tags=["admin-ghosthands-social"],
                   dependencies=[Depends(memberships.require_admin("music"))])


@router.get("/reports")
async def list_reports(status: Optional[str] = None, offset: int = 0, db: AsyncSession = Depends(get_db)):
    st = moderation.status_filter(status)
    rows = (await db.execute(select(GhReport).where(GhReport.status == st).order_by(GhReport.id.desc())
                             .offset(max(0, offset)).limit(51))).scalars().all()
    counts = dict((await db.execute(select(GhReport.status, func.count(GhReport.id)).group_by(GhReport.status))).all())
    return {"items": [await moderation.admin_out(db, r) for r in rows[:50]], "counts": counts,
            "next_offset": offset + 50 if len(rows) > 50 else None}


@router.patch("/reports/{report_id}")
async def resolve_report(report_id: int, body: moderation.ResolveIn, db: AsyncSession = Depends(get_db)):
    r = await db.get(GhReport, report_id)
    if r is None:
        raise HTTPException(404, "not_found")
    await moderation.resolve(db, r, body.action)
    await db.commit()
    return await moderation.admin_out(db, r)


@router.get("/members/{user_id}")
async def member(user_id: int, db: AsyncSession = Depends(get_db)):
    if await db.get(User, user_id) is None:
        raise HTTPException(404, "not_found")
    return await moderation.member(db, user_id)


@router.post("/members/{user_id}/hide", status_code=204)
async def hide_of_member(user_id: int, body: moderation.HideIn, db: AsyncSession = Depends(get_db)):
    await moderation.hide_of(db, user_id, body)
    await db.commit()
