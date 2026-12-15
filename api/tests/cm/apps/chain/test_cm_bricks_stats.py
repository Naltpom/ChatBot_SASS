"""Briques des relevés (services/bricks/content_stats.py, services/bricks/account.py) : âge et paliers des vidéos,
heure d'une cible, abonnés, compte à reconnecter, Drive presque plein."""
import itertools
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import (
    IG_MODE_API, IG_MODE_ROUTINE, POST_READY, T_DRAFT, T_SCHEDULED, CmAccountStat, CmDriveLink, CmGroup,
    CmGroupAccount, CmPost, CmTarget, CmVideo, CmVideoSnapshot, InstagramAccount,
)
from src.models.cm_events import CmEvent
from src.models.user import User
from src.services import cm_bricks, cm_events
from src.cm import platforms
from src.services.bricks import account, content_stats
from src.services.cm_bricks_check import check
from src.services.cm_tenant import Tenant
from src.cm.platforms import base

cm_bricks.discover()
_ids = itertools.count(1)

KEYS = ("content.video.age", "content.video.threshold", "content.target.time", "content.video.metric",
        "account.followers.threshold", "account.reconnect.needed", "storage.drive.almost_full")


@pytest.fixture
def sources(monkeypatch):
    registered = cm_bricks.sources()
    for name in ("platforms", "accounts", "groups"):
        if name not in registered:
            monkeypatch.setitem(cm_bricks._SOURCES, name, lambda db, tenant: [])


def _brick(key: str) -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == key)


def _ctx(db, user, trigger=None) -> cm_bricks.RunContext:
    return cm_bricks.RunContext(db=db, tenant=Tenant(None, user.id, None), owner=user, rule_id=None, run_id=None,
                                vars={"trigger": trigger} if trigger else {})


async def _user(db) -> User:
    u = User(email="stats@t.dev", name="stats", hashed_password="x", is_active=True)
    db.add(u)
    await db.flush()
    return u


async def _ig(db, user, mode=IG_MODE_API, **fields) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=user.id, username=f"compte{next(_ids)}", mode=mode, **fields)
    db.add(acc)
    await db.flush()
    return acc


async def _video(db, acc, published_at, **fields) -> CmVideo:
    v = CmVideo(platform="instagram", account_id=acc.id, external_id=f"m{next(_ids)}", published_at=published_at,
                **fields)
    db.add(v)
    await db.flush()
    return v


async def _store(db, events) -> int:
    for e in events:
        await cm_events.emit(db, e.key, drawer=e.drawer, subject=e.subject, data=e.data, dedup=e.dedup)
    await db.commit()
    return (await db.execute(select(func.count()).select_from(CmEvent))).scalar_one()


def test_bricks_pass_check(sources):
    for key in KEYS:
        assert check(_brick(key)) == [], key


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_video_at_48h_gives_one_event(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc, other = await _ig(db, u), await _ig(db, u)
    group, empty = CmGroup(owner_user_id=u.id, name="Ghost"), CmGroup(owner_user_id=u.id, name="Vide")
    db.add_all([group, empty])
    await db.flush()
    db.add(CmGroupAccount(group_id=group.id, platform="instagram", account_id=acc.id))
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="reel", video_size=1, status=POST_READY)
    db.add(post)
    await db.flush()
    target = CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, status=T_SCHEDULED, scheduled_at=now)
    db.add(target)
    await db.flush()
    published = now - timedelta(hours=48, minutes=1)
    v = await _video(db, acc, published, target_id=target.id, likes=150, stats_updated_at=now)
    db.add(CmVideoSnapshot(video_id=v.id, at=published + timedelta(hours=40), likes=80))
    await db.commit()

    first = await content_stats.age_events(db, now - timedelta(minutes=5), now)
    again = await content_stats.age_events(db, now - timedelta(minutes=3), now + timedelta(minutes=1))
    assert [e.dedup for e in first] == [e.dedup for e in again] == [f"video:{v.id}:age:48"]
    assert first[0].data["likes"] == 80 and first[0].drawer == (None, u.id)
    assert await _store(db, first + again) == 1

    brick, event = _brick("content.video.age"), first[0]
    ctx = _ctx(db, u)
    assert await brick.evaluate(ctx, {"hours": 48}, event)
    assert not await brick.evaluate(ctx, {"hours": 24}, event)
    assert await brick.evaluate(ctx, {"hours": 48, "groups": [group.id]}, event)
    assert not await brick.evaluate(ctx, {"hours": 48, "groups": [empty.id]}, event)
    assert not await brick.evaluate(ctx, {"hours": 48, "platforms": ["tiktok"]}, event)
    assert not await brick.evaluate(ctx, {"hours": 48, "accounts": [f"instagram:{other.id}"]}, event)
    out = await brick.run(ctx, {"hours": 48}, event)
    assert (out["video.id"], out["video.account"], out["post.id"], out["target.id"]) == \
        (v.id, f"instagram:{acc.id}", post.id, target.id)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_100_likes_within_48h(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u)
    published = now - timedelta(hours=30)
    v = await _video(db, acc, published, likes=120, stats_updated_at=now - timedelta(minutes=2))
    db.add_all([CmVideoSnapshot(video_id=v.id, at=published + timedelta(hours=10), likes=40),
                CmVideoSnapshot(video_id=v.id, at=now - timedelta(minutes=2), likes=120)])
    await db.commit()

    events = await content_stats.threshold_events(db, now - timedelta(minutes=15), now)
    assert sorted({e.dedup for e in events}) == [f"video:{v.id}:likes:100", f"video:{v.id}:likes:50"]
    event = next(e for e in events if e.data["step"] == 100)
    brick, ctx = _brick("content.video.threshold"), _ctx(db, u)
    assert await brick.evaluate(ctx, {"metric": "likes", "value": 100, "hours": 48}, event)
    assert not await brick.evaluate(ctx, {"metric": "likes", "value": 100, "hours": 24}, event)
    assert not await brick.evaluate(ctx, {"metric": "views", "value": 100, "hours": 48}, event)

    metric = _brick("content.video.metric")
    trigger = await brick.run(ctx, {}, event)
    assert await metric.evaluate(_ctx(db, u, trigger), {"metric": "likes", "value": 100})
    assert not await metric.evaluate(_ctx(db, u, trigger), {"metric": "likes", "value": 200})
    assert await metric.evaluate(_ctx(db, u, {"video.id": v.id}), {"metric": "likes", "value": 100})
    assert not await metric.evaluate(_ctx(db, u, {"video.id": v.id}), {"metric": "views", "value": 0})


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_history_over_7_days_from_snapshots(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u)
    published = now - timedelta(days=5)
    v = await _video(db, acc, published)
    await _video(db, acc, now - timedelta(days=20))
    db.add_all([CmVideoSnapshot(video_id=v.id, at=published + timedelta(hours=h), likes=n)
                for h, n in ((1, 5), (24, 60), (72, 300))])
    await db.commit()
    since = now - timedelta(days=7)

    ages = await _brick("content.video.age").history(db, since, now)
    assert sorted(e.data["hours"] for e in ages) == [h for h in content_stats.AGES if h <= 120]
    assert next(e for e in ages if e.data["hours"] == 48).data["likes"] == 60
    steps = await _brick("content.video.threshold").history(db, since, now)
    assert sorted(e.data["step"] for e in steps) == [10, 25, 50, 100, 250]
    assert next(e for e in steps if e.data["step"] == 100).data["age_hours"] == 72


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_follower_milestone_crossed_once(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc, fresh = await _ig(db, u), await _ig(db, u)
    today, yesterday = now.date(), (now - timedelta(days=1)).date()
    db.add_all([
        CmAccountStat(platform="instagram", account_id=acc.id, day=yesterday, followers=990,
                      updated_at=now - timedelta(days=1)),
        CmAccountStat(platform="instagram", account_id=acc.id, day=today, followers=1005,
                      updated_at=now - timedelta(minutes=1)),
        CmAccountStat(platform="instagram", account_id=fresh.id, day=today, followers=5000,
                      updated_at=now - timedelta(minutes=1)),
    ])
    await db.commit()

    first = await account.followers_events(db, now - timedelta(hours=1), now)
    stat = (await db.execute(select(CmAccountStat).where(CmAccountStat.day == today,
                                                         CmAccountStat.account_id == acc.id))).scalar_one()
    stat.followers, stat.updated_at = 1010, now + timedelta(minutes=1)
    await db.commit()
    again = await account.followers_events(db, now, now + timedelta(hours=1))
    assert [e.dedup for e in first] == [e.dedup for e in again] == [f"account:instagram:{acc.id}:followers:1000"]
    assert await _store(db, first + again) == 1

    brick, ctx = _brick("account.followers.threshold"), _ctx(db, u)
    assert await brick.evaluate(ctx, {"value": 1000}, first[0])
    assert not await brick.evaluate(ctx, {"value": 500}, first[0])
    out = await brick.run(ctx, {"value": 1000}, again[0])
    assert (out["account.account"], out["account.followers"]) == (f"instagram:{acc.id}", 1010)
    assert first[0].subject == ("instagram_account", acc.id)


class _Podcast(base.PlatformAdapter):
    name = "podcastfake"
    label = "Podcast"

    def account_name(self, acc):
        return None

    def slug_handle(self, acc):
        return ""

    def avatar(self, acc):
        return None

    def stats_available(self, acc):
        return False

    def can_publish(self, acc):
        return False

    def view_extras(self, acc):
        return {}

    def normalize_options(self, acc, options, post_title, post_caption):
        return {}

    def check_video(self, acc, mime, duration, size):
        return None

    async def dispatch(self, db, t, post):
        return None

    async def follow(self, db, t, post, now):
        return None

    async def sync_stats(self, db, acc, full=False):
        return None

    async def valid_token(self, db, acc):
        return ""

    def inbox_capabilities(self, acc):
        return {}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reconnect_signalled_once_per_occurrence(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u, needs_reconnect=True)
    await _ig(db, u, needs_reconnect=True, revoked_at=now)
    await db.commit()
    window = (now - timedelta(minutes=15), now + timedelta(minutes=1))

    with platforms.registered(_Podcast()):
        first = await account.reconnect_events(db, *window)
    again = await account.reconnect_events(db, *window)
    assert [e.subject for e in first] == [e.subject for e in again] == [("instagram_account", acc.id)]
    assert await _store(db, first + again) == 1

    found = []
    for at, since, until in ((datetime(2026, 1, 5, 10), datetime(2026, 1, 5), datetime(2026, 1, 5, 12)),
                             (datetime(2026, 1, 5, 18), datetime(2026, 1, 5, 12), datetime(2026, 1, 6)),
                             (datetime(2026, 1, 6, 9), datetime(2026, 1, 6), datetime(2026, 1, 7))):
        acc.updated_at = at
        await db.commit()
        found += await account.reconnect_events(db, since, until)
    assert len(found) == 3 and found[0].dedup == found[1].dedup != found[2].dedup
    assert await _store(db, found) == 3
    out = await _brick("account.reconnect.needed").run(_ctx(db, u), {}, found[2])
    assert out["account.account"] == f"instagram:{acc.id}"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_routine_without_figures_gives_no_event(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u, mode=IG_MODE_ROUTINE)
    await _video(db, acc, now - timedelta(hours=10))
    await db.commit()
    window = (now - timedelta(days=7), now)
    assert await content_stats.threshold_events(db, *window) == []
    assert await account.followers_events(db, *window) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_30_minutes_before(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u)
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="à venir", video_size=1, status=POST_READY, ref="kiwi/1")
    db.add(post)
    await db.flush()
    at = now + timedelta(minutes=28)
    target = CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, status=T_SCHEDULED, scheduled_at=at)
    db.add_all([target, CmTarget(post_id=post.id, platform="tiktok", account_id=1, status=T_DRAFT, scheduled_at=at)])
    await db.commit()

    events = await content_stats.target_time_events(db, now - timedelta(minutes=5), now)
    assert [(e.subject, e.data["minutes"]) for e in events] == [(("target", target.id), -30)]
    brick, ctx = _brick("content.target.time"), _ctx(db, u)
    assert await brick.evaluate(ctx, {"minutes": -30}, events[0])
    assert not await brick.evaluate(ctx, {"minutes": -15}, events[0])
    out = await brick.run(ctx, {"minutes": -30}, events[0])
    assert (out["post.id"], out["post.ref"], out["target.id"]) == (post.id, "kiwi/1", target.id)
    assert set(out) == set(brick.outputs) and out["target.scheduled_at"] == at.isoformat() + "Z"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drive_almost_full_reads_the_storage_event(pg_session):
    db = pg_session
    u = await _user(db)
    link = CmDriveLink(owner_user_id=u.id, refresh_token_enc="x", name="Drive principal")
    db.add(link)
    await db.flush()
    await cm_events.emit(db, "storage.drive.almost_full", drawer=link, subject=("drive", link.id),
                         data={"state": "almost_full"}, dedup=f"drive:{link.id}:1")
    await db.commit()
    row = (await db.execute(select(CmEvent))).scalar_one()
    brick = _brick("storage.drive.almost_full")
    assert isinstance(brick.source, cm_bricks.Outbox) and row.key == brick.key
    out = await brick.run(_ctx(db, u), {}, cm_bricks.Emitted.from_row(row))
    assert out == {"drive.id": link.id, "drive.name": "Drive principal", "drive.state": "almost_full"}
    assert await brick.evaluate(_ctx(db, u), {}, cm_bricks.Emitted.from_row(row))
    stranger = User(email="autre@t.dev", name="autre", hashed_password="x", is_active=True)
    db.add(stranger)
    await db.flush()
    assert not await brick.evaluate(_ctx(db, stranger), {}, cm_bricks.Emitted.from_row(row))
    assert (await brick.run(_ctx(db, stranger), {}, cm_bricks.Emitted.from_row(row)))["drive.name"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_video_of_another_drawer_is_refused(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    stranger = User(email="autre@t.dev", name="autre", hashed_password="x", is_active=True)
    db.add(stranger)
    await db.flush()
    v = await _video(db, await _ig(db, u), now - timedelta(hours=48, minutes=1), likes=500, stats_updated_at=now)
    await db.commit()
    event = (await content_stats.age_events(db, now - timedelta(minutes=5), now))[0]
    assert await _brick("content.video.age").evaluate(_ctx(db, u), {"hours": 48}, event)
    assert not await _brick("content.video.age").evaluate(_ctx(db, stranger), {"hours": 48}, event)
    metric = _brick("content.video.metric")
    assert await metric.evaluate(_ctx(db, u, {"video.id": v.id}), {"metric": "likes", "value": 100})
    assert not await metric.evaluate(_ctx(db, stranger, {"video.id": v.id}), {"metric": "likes", "value": 100})


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_milestone_is_not_crossed_again_after_a_drop(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u)
    published = now - timedelta(hours=30)
    v = await _video(db, acc, published)
    db.add_all([CmVideoSnapshot(video_id=v.id, at=published + timedelta(hours=h), likes=n)
                for h, n in ((1, 5), (10, 120), (20, 90))])
    db.add(CmVideoSnapshot(video_id=v.id, at=now - timedelta(minutes=2), likes=130))
    await db.commit()
    assert await content_stats.threshold_events(db, now - timedelta(minutes=15), now) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_first_snapshot_of_an_old_video_is_only_a_base(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u)
    v = await _video(db, acc, now - timedelta(days=5))
    db.add(CmVideoSnapshot(video_id=v.id, at=now - timedelta(minutes=2), likes=300))
    await db.commit()
    assert await content_stats.threshold_events(db, now - timedelta(minutes=15), now) == []
    db.add(CmVideoSnapshot(video_id=v.id, at=now + timedelta(minutes=10), likes=520))
    await db.commit()
    later = await content_stats.threshold_events(db, now, now + timedelta(minutes=15))
    assert [e.data["step"] for e in later] == [500]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_first_snapshot_a_little_late_still_crosses_steps(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u)
    late = await _video(db, acc, now - timedelta(minutes=72))
    too_late = await _video(db, acc, now - timedelta(minutes=80))
    db.add_all([CmVideoSnapshot(video_id=v.id, at=now - timedelta(minutes=2), likes=30) for v in (late, too_late)])
    await db.commit()
    events = await content_stats.threshold_events(db, now - timedelta(minutes=15), now)
    assert sorted((e.subject[1], e.data["step"]) for e in events) == [(late.id, 10), (late.id, 25)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_follower_milestone_below_an_older_best_is_not_crossed(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db)
    acc = await _ig(db, u)
    db.add_all([CmAccountStat(platform="instagram", account_id=acc.id, day=(now - timedelta(days=d)).date(),
                              followers=n, updated_at=now - timedelta(days=d, minutes=1))
                for d, n in ((2, 1100), (1, 990), (0, 1005))])
    await db.commit()
    assert await account.followers_events(db, now - timedelta(hours=1), now) == []
