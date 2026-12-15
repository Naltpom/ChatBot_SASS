"""Déclencheurs scrutés (Poll) sur un gros volume de relevés, et dedup de chaque événement qu'ils rendent."""
import time
from datetime import timedelta

import pytest
from sqlalchemy import text

from src.core.time import utcnow
from src.models.cm import POST_READY, T_SCHEDULED, CmAccountStat, CmComment, CmPost, CmTarget, InstagramAccount
from src.models.user import User
from src.services import cm_bricks
from src.services.bricks import content_stats

cm_bricks.discover()
BUDGET_SECONDS = 10


async def _videos(db, n: int, snapshots: int) -> tuple[User, InstagramAccount]:
    """`n` vidéos publiées toutes les 5 min avant maintenant, `snapshots` relevés chacune entre sa sortie et
    maintenant."""
    u = User(email="volume@t.dev", name="volume", hashed_password="x", is_active=True)
    db.add(u)
    await db.flush()
    acc = InstagramAccount(owner_user_id=u.id, username="volume", mode="api")
    db.add(acc)
    await db.flush()
    now = utcnow()
    await db.execute(text(
        "INSERT INTO cm_videos (platform, account_id, external_id, published_at, likes, views, stats_updated_at, "
        "created_at) SELECT 'instagram', :acc, 'v' || g, CAST(:now AS timestamp) - g * interval '5 minutes', 5000, "
        "50000, :now, :now "
        "FROM generate_series(1, :n) g"), {"acc": acc.id, "now": now, "n": n})
    await db.execute(text(
        "INSERT INTO cm_video_snapshots (video_id, at, likes, views) "
        "SELECT v.id, v.published_at + (CAST(:now AS timestamp) - v.published_at) * s / (:k + 1), s * 70, s * 700 "
        "FROM cm_videos v, generate_series(1, :k) s WHERE v.account_id = :acc"),
        {"acc": acc.id, "now": now, "k": snapshots})
    await db.commit()
    return u, acc


async def _timed(fn, *args) -> tuple[list, float]:
    start = time.perf_counter()
    out = await fn(*args)
    return out, time.perf_counter() - start


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_age_events_on_2000_videos_with_70_snapshots(pg_session):
    db = pg_session
    await _videos(db, 2000, 70)
    now = utcnow()
    for since in (now - timedelta(minutes=5), now - timedelta(days=7)):
        events, elapsed = await _timed(content_stats.age_events, db, since, now)
        assert events and elapsed < BUDGET_SECONDS, (since, elapsed)
    _, elapsed = await _timed(content_stats.threshold_events, db, now - timedelta(minutes=15), now)
    assert elapsed < BUDGET_SECONDS, elapsed


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_every_poll_event_has_a_dedup(pg_session):
    db = pg_session
    u, acc = await _videos(db, 50, 10)
    now = utcnow()
    db.add_all([CmAccountStat(platform="instagram", account_id=acc.id, day=(now - timedelta(days=1)).date(),
                              followers=90, updated_at=now - timedelta(days=1)),
                CmAccountStat(platform="instagram", account_id=acc.id, day=now.date(), followers=120,
                              updated_at=now - timedelta(minutes=1))])
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="à venir", video_size=1, status=POST_READY)
    db.add(post)
    await db.flush()
    db.add(CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, status=T_SCHEDULED,
                    scheduled_at=now + timedelta(minutes=10)))
    acc.needs_reconnect = True
    db.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id="w1", author_id="a1",
                     status="new", published_at=now - timedelta(hours=3), created_at=now - timedelta(hours=3)))
    await db.commit()

    polled = [b for b in cm_bricks.catalog() if isinstance(b.source, cm_bricks.Poll)]
    keys = set()
    for brick in polled:
        events = await brick.source.fn(db, now - timedelta(days=7), now + timedelta(minutes=1))
        assert all(e.dedup for e in events), brick.key
        keys |= {e.key for e in events}
    assert keys == {b.key for b in polled}
