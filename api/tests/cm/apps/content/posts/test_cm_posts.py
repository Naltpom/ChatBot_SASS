"""Service des publications : prochain créneau libre d'un compte (`next_free_slot`), sur une vraie base."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED, POST_READY, T_CANCELLED, T_DRAFT, T_FAILED, T_PUBLISHED, T_SCHEDULED, CmPost, CmTarget, CmVideo,
)
from src.models.user import User
from src.cm.apps.content.posts.service import GAP, LEAD, next_free_slot

PARIS = ZoneInfo("Europe/Paris")
UTC = ZoneInfo("UTC")
ACCOUNT = 7


def _utc(day: date, hour: int, minute: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=PARIS).astimezone(UTC).replace(tzinfo=None)


def _day() -> date:
    return utcnow().replace(tzinfo=UTC).astimezone(PARIS).date() + timedelta(days=2)


async def _post(db, status=POST_READY) -> CmPost:
    u = User(email=f"slots-{status.lower()}@t.dev", name="slots", hashed_password="x", is_active=True)
    db.add(u)
    await db.flush()
    p = CmPost(owner_user_id=u.id, user_id=u.id, title="planning", video_size=1, status=status)
    db.add(p)
    await db.flush()
    return p


def _target(post, at, status=T_SCHEDULED, account_id=ACCOUNT, **kw) -> CmTarget:
    return CmTarget(post_id=post.id, platform="tiktok", account_id=account_id, status=status, scheduled_at=at, **kw)


async def _next(db, after):
    return await next_free_slot(db, "tiktok", ACCOUNT, after=after)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_one_hour_from_live_targets_only(pg_session):
    db, day = pg_session, _day()
    p = await _post(db)
    live = [_target(p, _utc(day, 11, 31), T_PUBLISHED),          # 59 min avant 12:30 : le créneau est pris
            _target(p, _utc(day, 19, 30))]                       # 60 min pile après 18:30 : le créneau reste libre
    db.add_all(live + [_target(p, _utc(day, 18, 30), T_CANCELLED),
                       _target(p, _utc(day, 18, 40), removed_at=utcnow()),
                       _target(p, _utc(day, 18, 30), account_id=ACCOUNT + 1)])
    await db.commit()
    slot = await _next(db, _utc(day, 0, 0))
    assert slot == _utc(day, 18, 30)
    assert all(abs(t.scheduled_at - slot) >= GAP for t in live)

    db.add(_target(p, _utc(day, 18, 0), T_DRAFT))                 # brouillon à venir : compte aussi
    await db.commit()
    assert await _next(db, _utc(day, 0, 0)) == _utc(day, 20, 30)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_targets_of_cancelled_post_do_not_count(pg_session):
    db, day = pg_session, _day()
    cancelled = await _post(db, POST_CANCELLED)
    db.add_all([_target(cancelled, _utc(day, 12, 30), T_SCHEDULED),
                _target(cancelled, _utc(day, 18, 0), T_DRAFT),
                _target(cancelled, _utc(day, 20, 30), T_FAILED)])
    await db.commit()
    assert await _next(db, _utc(day, 12, 0)) == _utc(day, 12, 30)
    assert await _next(db, _utc(day, 16, 0)) == _utc(day, 18, 30)
    assert await _next(db, _utc(day, 19, 0)) == _utc(day, 20, 30)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_upcoming_failed_target_of_ready_post_counts(pg_session):
    db, day = pg_session, _day()
    p = await _post(db)
    db.add(_target(p, _utc(day, 12, 30), T_FAILED))
    await db.commit()
    assert await _next(db, _utc(day, 12, 0)) == _utc(day, 18, 30)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_fifteen_minutes_ahead_of_after(pg_session):
    db, day = pg_session, _day()
    assert await _next(db, _utc(day, 12, 15)) == _utc(day, 12, 30)
    assert await _next(db, _utc(day, 12, 20)) == _utc(day, 18, 30)
    past = await _next(db, utcnow() - timedelta(days=3))
    assert past >= utcnow() + LEAD - timedelta(seconds=5)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_best_hours_first_then_default_hours(pg_session):
    db, day = pg_session, _day()
    p = await _post(db)
    before = day - timedelta(days=10)
    db.add_all([CmVideo(platform="tiktok", account_id=ACCOUNT, external_id="v1", views=1000,
                        published_at=_utc(before, 17, 10)),
                CmVideo(platform="tiktok", account_id=ACCOUNT, external_id="v2", views=500,
                        published_at=_utc(before + timedelta(days=1), 9, 50)),
                CmVideo(platform="tiktok", account_id=ACCOUNT + 1, external_id="v3", views=10 ** 6,
                        published_at=_utc(before, 6, 0))])
    await db.commit()
    # Meilleure heure du compte (17:00) avant une heure plus tôt mais moins vue (9:45).
    assert await _next(db, _utc(day, 0, 0)) == _utc(day, 17, 0)
    db.add(_target(p, _utc(day, 17, 0)))
    await db.commit()
    assert await _next(db, _utc(day, 0, 0)) == _utc(day, 9, 45)
    db.add(_target(p, _utc(day, 9, 45)))
    await db.commit()
    assert await _next(db, _utc(day, 0, 0)) == _utc(day, 12, 30)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_full_day_moves_to_next_day(pg_session):
    db, day = pg_session, _day()
    p = await _post(db)
    db.add_all([_target(p, _utc(day, 12, 30)), _target(p, _utc(day, 18, 30)), _target(p, _utc(day, 20, 30))])
    await db.commit()
    assert await _next(db, _utc(day, 0, 0)) == _utc(day + timedelta(days=1), 12, 30)
    assert await _next(db, _utc(day, 21, 0)) == _utc(day + timedelta(days=1), 12, 30)
