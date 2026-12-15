from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.social.daily import service as daily
from src.ghosthands.social.models import GhDailyPick
from src.ghosthands.social.posts import service as posts
from src.models.music import SUBMISSION_PENDING, MusicCompositionSubmission as Sub
from src.services import memberships
from src.services import music_compositions as mc

router = APIRouter(prefix="/api/admin/music/social/daily", tags=["admin-ghosthands-social"],
                   dependencies=[Depends(memberships.require_admin("music"))])


class PickIn(BaseModel):
    submission_id: int


@router.get("")
async def overview(db: AsyncSession = Depends(get_db)):
    conf = await daily.settings_row(db)
    await db.commit()
    picks = (await db.execute(select(GhDailyPick).order_by(GhDailyPick.day.desc()).limit(30))).scalars().all()
    cands = await daily.candidates(db)
    return {"settings": {"daily_auto": conf.daily_auto, "daily_hour": conf.daily_hour}, "today": daily.today().isoformat(),
            "picks": [daily.pick_out(p) for p in picks],
            "candidates": [{**item, "recent_votes": n} for item, (_, n) in zip(await posts.outs(db, cands, None), cands)]}


@router.put("/settings")
async def save_settings(body: daily.SettingsIn, db: AsyncSession = Depends(get_db)):
    conf = await daily.settings_row(db)
    conf.daily_auto, conf.daily_hour = body.daily_auto, body.daily_hour
    await db.commit()
    return {"daily_auto": conf.daily_auto, "daily_hour": conf.daily_hour}


@router.post("/pick", status_code=201)
async def pick(body: PickIn, db: AsyncSession = Depends(get_db)):
    return daily.pick_out(await daily.pick(db, body.submission_id))


@router.put("/{day}/videos")
async def set_videos(day: date, body: daily.VideosIn, db: AsyncSession = Depends(get_db)):
    """Liens des vidéos publiées, montrés sur la fiche avec « Élu par la communauté le … »."""
    p = await db.get(GhDailyPick, day)
    if p is None:
        raise HTTPException(404, "not_found")
    p.videos = [{"platform": v.platform, "url": str(v.url)} for v in body.videos]
    await db.commit()
    return daily.pick_out(p)


@router.delete("/{day}", status_code=204)
async def unpick(day: date, db: AsyncSession = Depends(get_db)):
    p = await db.get(GhDailyPick, day)
    if p is None:
        raise HTTPException(404, "not_found")
    s = await db.get(Sub, p.submission_id)
    if s is not None:
        s.status = SUBMISSION_PENDING
    await db.delete(p)
    await db.commit()


@router.get("/{day}/notes.json")
async def notes(day: date, db: AsyncSession = Depends(get_db)):
    """Partition élue au format de production des vidéos."""
    p = await db.get(GhDailyPick, day)
    s = await db.get(Sub, p.submission_id) if p is not None else None
    if s is None:
        raise HTTPException(404, "not_found")
    return {**mc.production_notes(s.snapshot), "credit": s.credit_name, "submission_id": s.id, "day": day.isoformat()}
