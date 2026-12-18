from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import require_app_user
from src.ghosthands.social.friends import service as friends
from src.ghosthands.social.models import GhBlock, GhProfile
from src.ghosthands.social.moderation import sanctions, service as moderation
from src.ghosthands.social.profiles import service as profiles
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-social"])
report_limiter = RateLimiter("rl:ghreport:", 30, 3600)


@router.post("/reports", status_code=204)
async def report(body: moderation.ReportIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    if not await report_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_reports")
    await moderation.report(db, user.id, body)
    await db.commit()


@router.get("/blocks")
async def list_blocks(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(GhProfile).join(GhBlock, GhBlock.blocked_id == GhProfile.user_id)
                             .where(GhBlock.blocker_id == user.id).order_by(GhProfile.handle))).scalars()
    return {"users": [profiles.public_out(p) for p in rows]}


@router.put("/blocks/{handle}", status_code=204)
async def block(handle: str, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Bloquer retire l'amitié et coupe publications, commentaires et messages entre les deux comptes."""
    other = await profiles.by_handle(db, handle)
    if other.user_id == user.id:
        raise HTTPException(422, "self")
    if await db.get(GhBlock, (user.id, other.user_id)) is None:
        db.add(GhBlock(blocker_id=user.id, blocked_id=other.user_id))
    await friends.remove(db, user.id, other.user_id)
    await db.commit()


@router.delete("/blocks/{handle}", status_code=204)
async def unblock(handle: str, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    other = await profiles.by_handle(db, handle)
    await db.execute(delete(GhBlock).where(GhBlock.blocker_id == user.id, GhBlock.blocked_id == other.user_id))
    await db.commit()


@router.get("/sanctions")
async def my_sanctions(mark: bool = True, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Contenus du compte retirés par la modération ; les voir les marque comme lus, sauf `mark=false` (pastille)."""
    out = await sanctions.mine(db, user.id)
    if mark:
        await sanctions.mark_seen(db, user.id)
        await db.commit()
    return out


@router.post("/sanctions/{sanction_id}/appeal")
async def appeal(sanction_id: int, body: sanctions.AppealIn, user: User = Depends(require_app_user),
                 db: AsyncSession = Depends(get_db)):
    s = await sanctions.appeal(db, user.id, sanction_id, body)
    await db.commit()
    return sanctions.out(s)
