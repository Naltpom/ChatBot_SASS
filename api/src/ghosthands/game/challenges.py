"""Défis entre amis et alerte « score battu » : quand un compte passe devant un ami sur un morceau et un mode, l'ami
est prévenu (une fois par jour, morceau et mode) ; les défis reçus que ce score bat sont marqués gagnés."""
from datetime import timedelta
from typing import Optional

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.game.models import GhChallenge, GhGameScore
from src.ghosthands.notify import service as notify
from src.ghosthands.social.friends import service as friends
from src.ghosthands.social.models import GhFriendship, GhProfile
from src.models.music import MusicSheet

KEEP = timedelta(days=30)


def better(level: str, a: int, b: int) -> bool:
    return a < b if level == "speedrun" else a > b


async def _best(db: AsyncSession, user_id: int, sheet_id: int, level: str) -> Optional[int]:
    return await db.scalar(select(GhGameScore.score).where(
        GhGameScore.user_id == user_id, GhGameScore.sheet_id == sheet_id, GhGameScore.level == level))


async def send(db: AsyncSession, background: BackgroundTasks, me: int, handle: str, sheet_id: int, level: str) -> dict:
    other = await friends.other_of(db, handle)
    if not await friends.are_friends(db, me, other.user_id):
        raise HTTPException(403, "not_friends")
    score = await _best(db, me, sheet_id, level)
    if score is None:
        raise HTTPException(409, "no_score")
    c = GhChallenge(from_id=me, to_id=other.user_id, sheet_id=sheet_id, level=level, score=score)
    db.add(c)
    await db.commit()
    sheet = await db.get(MusicSheet, sheet_id)
    await notify.notify(db, background, other.user_id, "challenge",
                        {"handle": await notify.handle_of(db, me) or "", "title": sheet.piece_title if sheet else ""},
                        f"/game/{sheet_id}?level={level}", sender_id=me)
    return {"id": c.id, "score": score}


async def incoming(db: AsyncSession, me: int) -> list[dict]:
    rows = (await db.execute(
        select(GhChallenge, GhProfile.handle, MusicSheet.piece_title)
        .join(GhProfile, GhProfile.user_id == GhChallenge.from_id)
        .join(MusicSheet, MusicSheet.id == GhChallenge.sheet_id)
        .where(GhChallenge.to_id == me, GhChallenge.created_at >= utcnow() - KEEP, GhProfile.hidden_at.is_(None))
        .order_by(GhChallenge.created_at.desc()).limit(50))).all()
    return [{"id": c.id, "from": handle, "sheet_id": c.sheet_id, "title": title, "level": c.level, "score": c.score,
             "beaten": c.beaten_at is not None, "created_at": c.created_at.isoformat() + "Z"} for c, handle, title in rows]


async def after_score(db: AsyncSession, background: BackgroundTasks, me: int, sheet_id: int, level: str,
                      before: Optional[int], now_best: int) -> None:
    if before is not None and not better(level, now_best, before):
        return
    await db.execute(update(GhChallenge).where(
        GhChallenge.to_id == me, GhChallenge.sheet_id == sheet_id, GhChallenge.level == level,
        GhChallenge.beaten_at.is_(None),
        GhChallenge.score > now_best if level == "speedrun" else GhChallenge.score < now_best).values(beaten_at=utcnow()))
    await db.commit()
    mine = or_(GhFriendship.low_id == me, GhFriendship.high_id == me)
    pals = select(GhFriendship.low_id + GhFriendship.high_id - me).where(mine, GhFriendship.status == "accepted")
    passed = (GhGameScore.score > now_best) if level == "speedrun" else (GhGameScore.score < now_best)
    if before is not None:
        passed = and_(passed, (GhGameScore.score <= before) if level == "speedrun" else (GhGameScore.score >= before))
    rows = (await db.execute(select(GhGameScore.user_id).where(
        GhGameScore.sheet_id == sheet_id, GhGameScore.level == level, GhGameScore.user_id.in_(pals), passed))).scalars().all()
    if not rows:
        return
    sheet = await db.get(MusicSheet, sheet_id)
    values = {"handle": await notify.handle_of(db, me) or "", "title": sheet.piece_title if sheet else ""}
    day = utcnow().date().isoformat()
    for friend_id in rows:
        await notify.notify(db, background, friend_id, "beaten", values, f"/game/{sheet_id}?level={level}", sender_id=me,
                            once=f"beaten:{me}:{friend_id}:{sheet_id}:{level}:{day}")
