import time
import uuid
from datetime import datetime, timedelta
from typing import Literal, Optional
from zoneinfo import ZoneInfo

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import _encode
from src.ghosthands.ads import service as ads
from src.ghosthands.core.auth import app_user, entitlement, require_app_user
from src.ghosthands.rewards import service as rewards
from src.ghosthands.game import challenges, season, songs
from src.ghosthands.game.models import GhGameScore, GhGameTrial
from src.ghosthands.game.songs import Song
from src.ghosthands.social.models import GhProfile
from src.models.user import User
from src.services import music_compositions as mc
from src.services.rate_limit import RateLimiter, SingleUseTokens

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-game"])
challenge_limiter = RateLimiter("rl:ghchallenge:", 30, 3600)

Level = Literal["slide", "slide3", "slide4", "easy", "normal", "hard", "deathmatch", "speedrun"]
SUBSCRIBERS = {"deathmatch", "speedrun"}
SPEEDRUN_TILES = 100
MIN_MS_PER_TILE = 20
TOP = 10
AHEAD, BEHIND = 3, 1
MAX_POINTS_PER_NOTE = 600
MIN_POINTS_PER_HIT = 50
STAR_ACCURACY = (0.6, 0.8, 0.95)
RUN_SCOPE = "gh_game_run"
RUN_TTL = timedelta(hours=2)
LATE_S = 3.0
PARIS = ZoneInfo("Europe/Paris")
used_runs = SingleUseTokens("rl:ghrun:", int(RUN_TTL.total_seconds()))
run_limiter = RateLimiter("rl:ghrunstart:", 300, 3600)


class ChallengeIn(BaseModel):
    handle: str = Field(..., max_length=40)
    sheet_id: Optional[int] = None
    post_id: Optional[int] = None
    level: Level


Track = Query(0, ge=0, le=mc.MAX_EXTRA_TRACKS)


class ScoreIn(BaseModel):
    level: Level
    score: int = Field(..., ge=0)
    stars: int = Field(..., ge=0, le=3)
    run: str = Field(..., max_length=1000)


class RunIn(BaseModel):
    level: Level
    points: bool = False
    ad: bool = False


def _today():
    return datetime.now(PARIS).date()


async def _trial_left(db: AsyncSession, user_id: int) -> bool:
    return await db.get(GhGameTrial, (user_id, _today())) is None


async def _board(db: AsyncSession, song: Song, level: str, user: Optional[User]) -> dict:
    """Classement d'un mode : le top, puis les voisins du joueur (quelques places devant, une derrière) quand il est
    plus bas. Plus haut score d'abord, plus petit chrono d'abord au speedrun."""
    order = GhGameScore.score.asc() if level == "speedrun" else GhGameScore.score.desc()
    ranked = (select(GhGameScore.user_id, GhGameScore.score, GhGameScore.stars, GhProfile.handle,
                     func.rank().over(order_by=order).label("rank"),
                     func.row_number().over(order_by=(order, GhProfile.handle)).label("pos"),
                     func.count().over().label("total"))
              .join(GhProfile, GhProfile.user_id == GhGameScore.user_id)
              .where(song.scores(GhGameScore), GhGameScore.level == level, GhProfile.hidden_at.is_(None))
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
                song.scores(GhGameScore), GhGameScore.level == level, GhGameScore.user_id == user.id))
            me = {"rank": None, "handle": None, "score": own, "stars": None, "mine": True} if own is not None else None
    total = rows[0].total if rows else 0
    return {"level": level, "total": total, "top": [entry(r) for r in rows], "around": around, "me": me}


async def _leaderboard(db: AsyncSession, song: Song, level: str, user: Optional[User]) -> dict:
    board = await _board(db, song, level, user)
    if user is not None:
        board["hard_trial_left"] = await _trial_left(db, user.id)
    return board


async def _pay_run(db: AsyncSession, song: Song, level: str, user: User, points: bool, ad: bool) -> None:
    """Partie d'un mode abonné pour un compte gratuit, sur un morceau débloqué : l'essai Difficile du jour d'abord,
    sinon une partie offerte par une pub ou des points, comme le joueur le demande."""
    if not song.free:
        raise HTTPException(403, "full_song_required")
    if level == "hard":
        added = await db.execute(insert(GhGameTrial).values(user_id=user.id, day=_today())
                                 .on_conflict_do_nothing().returning(GhGameTrial.user_id))
        if added.first() is not None:
            await db.commit()
            return
    if ad:
        if not await ads.take_run(db, user.id):
            raise HTTPException(403, "no_ad_run")
        await db.commit()
        return
    if not points:
        raise HTTPException(403, "hard_trial_used" if level == "hard" else "subscription_required")
    try:
        await rewards.spend(db, user.id, rewards.COSTS["run"], "run", uuid.uuid4().hex)
    except rewards.NotEnough:
        raise HTTPException(403, "not_enough_points")
    await db.commit()


async def _start_run(db: AsyncSession, song: Song, level: str, user: User, points: bool = False,
                     ad: bool = False) -> dict:
    """Ouvre une partie : vérifie le mode (abonnés, essai Difficile gratuit du jour, compté ici) et rend le jeton à
    joindre au score, qui date le départ."""
    if not await run_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_runs")
    plan = (await entitlement(db, user))["plan"]
    if plan is None and (level == "hard" or level in SUBSCRIBERS):
        await _pay_run(db, song, level, user, points, ad)
    run = _encode({"sub": str(user.id), "scope": RUN_SCOPE, **song.claim(), "lvl": level,
                   "at": int(time.time() * 1000), "jti": uuid.uuid4().hex}, RUN_TTL)
    return {"run": run}


async def _check_run(token: str, user: User, song: Song, level: str) -> float:
    """Secondes écoulées entre le départ de la partie et ce score ; 422 si le jeton ne vaut pas pour ce score."""
    invalid = HTTPException(422, "invalid_run")
    try:
        claims = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise invalid
    mine = song.claim()
    same_song = all(claims.get(k) == mine.get(k) for k in ("sid", "pid", "trk"))
    if (claims.get("scope") != RUN_SCOPE or claims.get("sub") != str(user.id) or not same_song
            or claims.get("lvl") != level or not isinstance(claims.get("at"), int)):
        raise invalid
    if not await used_runs.claim(str(claims.get("jti"))):
        raise invalid
    return max(0.0, time.time() - claims["at"] / 1000)


def _stars(stars: int, score: int, reached: int, played: int) -> int:
    """Étoiles retenues pour la saison : pas plus que ce que permettent les notes atteintes depuis le départ et le
    score (chaque note réussie rapporte au moins 50 points), pour qu'un score nul ne rapporte pas 3 étoiles."""
    hits = min(reached, score // MIN_POINTS_PER_HIT)
    return min(stars, sum(1 for a in STAR_ACCURACY if hits >= a * played))


async def _submit(db: AsyncSession, background: BackgroundTasks, song: Song, body: ScoreIn, user: User) -> dict:
    """Garde le meilleur score du compte. Un aperçu (morceau non débloqué) ne compte pas : le classement compare des
    parties sur le morceau entier. Deathmatch et speedrun, réservés aux abonnés, s'ouvrent aussi contre des points : le
    jeton de partie, rendu seulement après cette vérification, en fait foi."""
    plan = (await entitlement(db, user))["plan"]
    if not (song.free or plan is not None):
        raise HTTPException(403, "full_song_required")
    elapsed = await _check_run(body.run, user, song, body.level)
    played = len(song.onsets)
    speedrun = body.level == "speedrun"
    reached = sum(1 for t in song.onsets if t <= elapsed + LATE_S)
    if speedrun:
        # Le chrono compte les pénalités (une seconde par faute) : seul le plancher par tuile le borne.
        out = body.score < MIN_MS_PER_TILE * min(played, SPEEDRUN_TILES)
    else:
        out = body.score > MAX_POINTS_PER_NOTE * reached
    if out:
        raise HTTPException(422, "score_out_of_range")
    row = await db.scalar(select(GhGameScore).where(
        song.scores(GhGameScore), GhGameScore.level == body.level, GhGameScore.user_id == user.id))
    before = row.score if row is not None else None
    if row is None:
        db.add(GhGameScore(**song.keys(), track=song.track, level=body.level, user_id=user.id, score=body.score,
                           stars=body.stars))
    elif body.score < row.score if speedrun else body.score > row.score:
        row.score, row.stars = body.score, body.stars
    stars = body.stars if speedrun else _stars(body.stars, body.score, reached, played)
    await season.record(db, user.id, f"{song.kind[0]}{song.id}", body.level, stars)
    await db.commit()
    best = body.score if before is None or challenges.better(body.level, body.score, before) else before
    if not song.track:
        await challenges.after_score(db, background, user.id, song, body.level, before, best)
    return await _board(db, song, body.level, user)


@router.get("/sheets/{sheet_id}/game")
async def leaderboard(sheet_id: int, level: Level = "normal", user: Optional[User] = Depends(app_user),
                      db: AsyncSession = Depends(get_db)):
    return await _leaderboard(db, await songs.sheet(db, sheet_id, user), level, user)


@router.post("/sheets/{sheet_id}/game/runs", status_code=201)
async def start_run(sheet_id: int, body: RunIn, user: User = Depends(require_app_user),
                    db: AsyncSession = Depends(get_db)):
    return await _start_run(db, await songs.sheet(db, sheet_id, user), body.level, user, body.points, body.ad)


@router.put("/sheets/{sheet_id}/game")
async def submit_score(sheet_id: int, body: ScoreIn, background: BackgroundTasks, user: User = Depends(require_app_user),
                       db: AsyncSession = Depends(get_db)):
    return await _submit(db, background, await songs.sheet(db, sheet_id, user), body, user)


@router.get("/community/{post_id}/game")
async def post_leaderboard(post_id: int, level: Level = "normal", track: int = Track,
                           user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    return await _leaderboard(db, await songs.post(db, post_id, user, track), level, user)


@router.post("/community/{post_id}/game/runs", status_code=201)
async def post_start_run(post_id: int, body: RunIn, track: int = Track, user: User = Depends(require_app_user),
                         db: AsyncSession = Depends(get_db)):
    return await _start_run(db, await songs.post(db, post_id, user, track), body.level, user, body.points, body.ad)


@router.put("/community/{post_id}/game")
async def post_submit_score(post_id: int, body: ScoreIn, background: BackgroundTasks, track: int = Track,
                            user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return await _submit(db, background, await songs.post(db, post_id, user, track), body, user)


@router.get("/season")
async def season_board(level: Level = "normal", user: Optional[User] = Depends(app_user),
                       db: AsyncSession = Depends(get_db)):
    return await season.board(db, level, user)


@router.post("/challenges", status_code=201)
async def challenge(body: ChallengeIn, background: BackgroundTasks, user: User = Depends(require_app_user),
                    db: AsyncSession = Depends(get_db)):
    if not await challenge_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_requests")
    if (body.sheet_id is None) == (body.post_id is None):
        raise HTTPException(422, "one_song")
    song = await songs.sheet(db, body.sheet_id, user) if body.sheet_id is not None else await songs.post(db, body.post_id, user)
    return await challenges.send(db, background, user.id, body.handle, song, body.level)


@router.get("/challenges")
async def my_challenges(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return {"items": await challenges.incoming(db, user.id)}
