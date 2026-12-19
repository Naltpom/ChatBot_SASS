import time
import uuid
from datetime import datetime, timedelta
from typing import Literal, Optional
from zoneinfo import ZoneInfo

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import _encode
from src.ghosthands.core.auth import app_user, entitlement, require_app_user
from src.ghosthands.game import challenges
from src.ghosthands.game.models import GhGameScore, GhGameTrial
from src.ghosthands.social.models import GhProfile
from src.models.music import MusicSheet
from src.models.user import User
from src.services import music_service as ms
from src.services.rate_limit import RateLimiter, SingleUseTokens

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-game"])
challenge_limiter = RateLimiter("rl:ghchallenge:", 30, 3600)

Level = Literal["easy", "normal", "hard", "deathmatch", "speedrun"]
SUBSCRIBERS = {"deathmatch", "speedrun"}
SPEEDRUN_TILES = 100
MIN_MS_PER_TILE = 20
TOP = 10
AHEAD, BEHIND = 3, 1
MAX_POINTS_PER_NOTE = 600
RUN_SCOPE = "gh_game_run"
RUN_TTL = timedelta(hours=2)
LATE_S = 3.0
PARIS = ZoneInfo("Europe/Paris")
used_runs = SingleUseTokens("rl:ghrun:", int(RUN_TTL.total_seconds()))
run_limiter = RateLimiter("rl:ghrunstart:", 300, 3600)


class ChallengeIn(BaseModel):
    handle: str = Field(..., max_length=40)
    sheet_id: int
    level: Level


class ScoreIn(BaseModel):
    level: Level
    score: int = Field(..., ge=0)
    stars: int = Field(..., ge=0, le=3)
    run: str = Field(..., max_length=1000)


class RunIn(BaseModel):
    level: Level


def _today():
    return datetime.now(PARIS).date()


async def _trial_left(db: AsyncSession, user_id: int) -> bool:
    return await db.get(GhGameTrial, (user_id, _today())) is None


async def _sheet(db: AsyncSession, sheet_id: int) -> tuple[MusicSheet, dict]:
    s = await db.get(MusicSheet, sheet_id)
    data = ms.load_notes(s.id) if s is not None and s.has_notes and s.published else None
    if data is None:
        raise HTTPException(404, "not_found")
    return s, data


async def _board(db: AsyncSession, sheet_id: int, level: str, user: Optional[User]) -> dict:
    """Classement d'un mode : le top, puis les voisins du joueur (quelques places devant, une derrière) quand il est
    plus bas. Plus haut score d'abord, plus petit chrono d'abord au speedrun."""
    order = GhGameScore.score.asc() if level == "speedrun" else GhGameScore.score.desc()
    ranked = (select(GhGameScore.user_id, GhGameScore.score, GhGameScore.stars, GhProfile.handle,
                     func.rank().over(order_by=order).label("rank"),
                     func.row_number().over(order_by=(order, GhProfile.handle)).label("pos"),
                     func.count().over().label("total"))
              .join(GhProfile, GhProfile.user_id == GhGameScore.user_id)
              .where(GhGameScore.sheet_id == sheet_id, GhGameScore.level == level, GhProfile.hidden_at.is_(None))
              .subquery())
    rows = (await db.execute(select(ranked).where(ranked.c.pos <= TOP).order_by(ranked.c.pos))).all()

    def entry(r) -> dict:
        return {"rank": r.rank, "handle": r.handle, "score": r.score, "stars": r.stars,
                "mine": user is not None and r.user_id == user.id}

    me, around = None, []
    if user is not None:
        mine = (await db.execute(select(ranked).where(ranked.c.user_id == user.id))).first()
        if mine is not None:
            me = entry(mine)
            if mine.pos > TOP:
                near = await db.execute(select(ranked).where(
                    ranked.c.pos > TOP, ranked.c.pos.between(mine.pos - AHEAD, mine.pos + BEHIND)).order_by(ranked.c.pos))
                around = [entry(r) for r in near]
        else:
            own = await db.scalar(select(GhGameScore.score).where(
                GhGameScore.sheet_id == sheet_id, GhGameScore.level == level, GhGameScore.user_id == user.id))
            me = {"rank": None, "handle": None, "score": own, "stars": None, "mine": True} if own is not None else None
    total = rows[0].total if rows else 0
    return {"level": level, "total": total, "top": [entry(r) for r in rows], "around": around, "me": me}


@router.get("/sheets/{sheet_id}/game")
async def leaderboard(sheet_id: int, level: Level = "normal", user: Optional[User] = Depends(app_user),
                      db: AsyncSession = Depends(get_db)):
    await _sheet(db, sheet_id)
    board = await _board(db, sheet_id, level, user)
    if user is not None:
        board["hard_trial_left"] = await _trial_left(db, user.id)
    return board


@router.post("/sheets/{sheet_id}/game/runs", status_code=201)
async def start_run(sheet_id: int, body: RunIn, user: User = Depends(require_app_user),
                    db: AsyncSession = Depends(get_db)):
    """Ouvre une partie : vérifie le mode (abonnés, essai Difficile gratuit du jour, compté ici) et rend le jeton à
    joindre au score, qui date le départ."""
    s, _ = await _sheet(db, sheet_id)
    if not await run_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_runs")
    plan = (await entitlement(db, user))["plan"]
    if body.level in SUBSCRIBERS and plan is None:
        raise HTTPException(403, "subscription_required")
    if body.level == "hard" and plan is None and not s.public_domain:
        raise HTTPException(403, "full_song_required")
    if body.level == "hard" and plan is None:
        added = await db.execute(insert(GhGameTrial).values(user_id=user.id, day=_today())
                                 .on_conflict_do_nothing().returning(GhGameTrial.user_id))
        if added.first() is None:
            raise HTTPException(403, "hard_trial_used")
        await db.commit()
    run = _encode({"sub": str(user.id), "scope": RUN_SCOPE, "sid": sheet_id, "lvl": body.level,
                   "at": int(time.time() * 1000), "jti": uuid.uuid4().hex}, RUN_TTL)
    return {"run": run}


async def _check_run(token: str, user: User, sheet_id: int, level: str) -> float:
    """Secondes écoulées entre le départ de la partie et ce score ; 422 si le jeton ne vaut pas pour ce score."""
    invalid = HTTPException(422, "invalid_run")
    try:
        claims = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise invalid
    if (claims.get("scope") != RUN_SCOPE or claims.get("sub") != str(user.id) or claims.get("sid") != sheet_id
            or claims.get("lvl") != level or not isinstance(claims.get("at"), int)):
        raise invalid
    if not await used_runs.claim(str(claims.get("jti"))):
        raise invalid
    return max(0.0, time.time() - claims["at"] / 1000)


@router.put("/sheets/{sheet_id}/game")
async def submit_score(sheet_id: int, body: ScoreIn, background: BackgroundTasks, user: User = Depends(require_app_user),
                       db: AsyncSession = Depends(get_db)):
    """Garde le meilleur score du compte. Un aperçu (morceau non débloqué) ne compte pas : le classement compare des
    parties sur le morceau entier. Deathmatch et speedrun sont réservés aux abonnés."""
    s, data = await _sheet(db, sheet_id)
    plan = (await entitlement(db, user))["plan"]
    if body.level in SUBSCRIBERS and plan is None:
        raise HTTPException(403, "subscription_required")
    if not (s.public_domain or plan is not None):
        raise HTTPException(403, "full_song_required")
    elapsed = await _check_run(body.run, user, sheet_id, body.level)
    played = sum(1 for n in data["notes"] if n[5] == 1)
    speedrun = body.level == "speedrun"
    if speedrun:
        # Le chrono compte les pénalités (une seconde par faute) : seul le plancher par tuile le borne.
        out = body.score < MIN_MS_PER_TILE * min(played, SPEEDRUN_TILES)
    else:
        reached = sum(1 for n in data["notes"] if n[5] == 1 and n[0] <= elapsed + LATE_S)
        out = body.score > MAX_POINTS_PER_NOTE * reached
    if out:
        raise HTTPException(422, "score_out_of_range")
    row = await db.scalar(select(GhGameScore).where(
        GhGameScore.sheet_id == sheet_id, GhGameScore.level == body.level, GhGameScore.user_id == user.id))
    before = row.score if row is not None else None
    if row is None:
        db.add(GhGameScore(sheet_id=sheet_id, level=body.level, user_id=user.id, score=body.score, stars=body.stars))
    elif body.score < row.score if speedrun else body.score > row.score:
        row.score, row.stars = body.score, body.stars
    await db.commit()
    best = body.score if before is None or challenges.better(body.level, body.score, before) else before
    await challenges.after_score(db, background, user.id, sheet_id, body.level, before, best)
    return await _board(db, sheet_id, body.level, user)


@router.post("/challenges", status_code=201)
async def challenge(body: ChallengeIn, background: BackgroundTasks, user: User = Depends(require_app_user),
                    db: AsyncSession = Depends(get_db)):
    if not await challenge_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_requests")
    await _sheet(db, body.sheet_id)
    return await challenges.send(db, background, user.id, body.handle, body.sheet_id, body.level)


@router.get("/challenges")
async def my_challenges(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return {"items": await challenges.incoming(db, user.id)}
