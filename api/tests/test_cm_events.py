"""Bus d'événements (services/cm_events.py), sur une vraie base."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import POST_READY, T_SCHEDULED, CmPost, CmTarget
from src.models.cm_events import CmEvent
from src.models.user import User
from src.services import cm_events


async def _post(db, ref="kiwi/1") -> CmPost:
    u = User(email="events@t.dev", name="events", hashed_password="x", is_active=True)
    db.add(u)
    await db.flush()
    p = CmPost(owner_user_id=u.id, user_id=u.id, title="événements", video_size=1, status=POST_READY, ref=ref)
    db.add(p)
    await db.flush()
    return p


async def _target(db, post) -> CmTarget:
    t = CmTarget(post_id=post.id, platform="tiktok", account_id=7, status=T_SCHEDULED, scheduled_at=utcnow())
    db.add(t)
    await db.commit()
    return t


async def _count(db) -> int:
    return (await db.execute(select(func.count()).select_from(CmEvent))).scalar_one()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_emit_rolled_back_with_the_transaction(pg_session):
    db = pg_session
    p = await _post(db)
    await db.commit()
    post_id, owner_id = p.id, p.owner_user_id
    await cm_events.emit(db, "content.test", drawer=p, subject=("post", post_id), data={"a": 1})
    await db.rollback()
    assert await _count(db) == 0

    await cm_events.emit(db, "content.test", drawer=(None, owner_id), subject=("post", post_id), data={"a": 1})
    await db.commit()
    ev = (await db.execute(select(CmEvent))).scalar_one()
    assert (ev.key, ev.owner_user_id, ev.organization_id, ev.subject_kind, ev.subject_id, ev.data) == \
        ("content.test", owner_id, None, "post", post_id, {"a": 1})


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_same_dedup_twice_gives_one_row(pg_session):
    db = pg_session
    p = await _post(db)
    for _ in range(2):
        await cm_events.emit(db, "content.test", drawer=(None, p.owner_user_id), subject=("post", p.id), dedup="x:1")
    await db.commit()
    await cm_events.emit(db, "content.test", drawer=(None, p.owner_user_id), subject=("post", p.id), dedup="x:1")
    await db.commit()
    assert await _count(db) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_emit_sync_written_on_commit_with_drawer_of_the_post(pg_session):
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    target_id, owner_id = t.id, p.owner_user_id
    assert await _count(db) == 0
    cm_events.emit_sync(t, "content.test", kind="target", data={"platform": "tiktok"}, dedup=f"target:{target_id}:x")
    await db.rollback()
    assert await _count(db) == 0

    cm_events.emit_sync(t, "content.test", kind="target", data={"platform": "tiktok"}, dedup=f"target:{target_id}:y")
    await db.commit()
    ev = (await db.execute(select(CmEvent))).scalar_one()
    assert (ev.subject_kind, ev.subject_id, ev.owner_user_id, ev.dedup) == \
        ("target", target_id, owner_id, f"target:{target_id}:y")
    assert ev.data == {"platform": "tiktok", "ref": "kiwi/1"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_emit_sync_follows_the_state_change_flush(pg_session):
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    t.attempts = 1
    cm_events.emit_sync(t, "content.test", kind="target")
    await db.flush()
    assert await _count(db) == 1
    await db.rollback()
    assert await _count(db) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_subject_id_resolved_at_flush(pg_session):
    db = pg_session
    p = await _post(db)
    q = CmPost(owner_user_id=p.owner_user_id, user_id=p.user_id, title="neuf", video_size=1, status=POST_READY)
    db.add(q)
    await cm_events.emit(db, "content.test", drawer=p, subject=("post", q))
    t = CmTarget(post_id=p.id, platform="tiktok", account_id=7, status=T_SCHEDULED, scheduled_at=utcnow())
    db.add(t)
    cm_events.emit_sync(t, "content.test.sync", kind="target", dedup="target:{id}:sync")
    await db.commit()
    rows = {ev.key: (ev.subject_id, ev.dedup) for ev in (await db.execute(select(CmEvent))).scalars()}
    assert q.id is not None and t.id is not None
    assert rows == {"content.test": (q.id, None), "content.test.sync": (t.id, f"target:{t.id}:sync")}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_keeps_eight_days(pg_session):
    db = pg_session
    now = utcnow()
    db.add_all([CmEvent(key="old", occurred_at=now - timedelta(days=9), data={}),
                CmEvent(key="recent", occurred_at=now - timedelta(days=7), data={})])
    await db.commit()
    await cm_events.purge(db, now)
    await db.commit()
    assert [e.key for e in (await db.execute(select(CmEvent))).scalars()] == ["recent"]


async def _events(db, key=None) -> list[CmEvent]:
    q = select(CmEvent).order_by(CmEvent.id)
    if key:
        q = q.where(CmEvent.key == key)
    return list((await db.execute(q)).scalars())


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_fail_target_emits_failed_once_per_attempt(pg_session):
    from src.services import cm_jobs
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    t.attempts = 1
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")
    await db.commit()
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")      # même essai relu : pas de 2e événement
    await db.commit()
    t.status, t.attempts = T_SCHEDULED, 2                          # relancée puis de nouveau en échec
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")
    await db.commit()
    events = await _events(db, "content.target.failed")
    assert [e.dedup for e in events] == [f"target:{t.id}:failed:1", f"target:{t.id}:failed:2"]
    assert events[0].data == {"platform": "tiktok", "account_id": 7, "post_id": p.id, "ref": "kiwi/1",
                              "fail_reason": "upload_failed"}
    assert (events[0].owner_user_id, events[0].subject_kind, events[0].subject_id) == (p.owner_user_id, "target", t.id)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_record_published_twice_gives_one_event(pg_session):
    from src.services import cm_jobs
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    t.url, t.external_id = "https://www.tiktok.com/@kiwi/video/1", "1"
    for _ in range(2):
        await cm_jobs._record_published(db, t, p)
        await db.commit()
    events = await _events(db)
    assert [e.key for e in events] == ["content.target.published"]
    assert events[0].data["url"] == "https://www.tiktok.com/@kiwi/video/1" and events[0].data["external_id"] == "1"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_remove_online_emits_removed(pg_session):
    from src.services import cm_remove
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    t.external_id = "9"
    await db.commit()
    await cm_remove.remove_online(db, p.owner_user_id, "tiktok", 7, "9", target=t)
    await db.commit()
    assert [(e.key, e.subject_id, e.dedup) for e in await _events(db)] == \
        [("content.target.removed", t.id, f"target:{t.id}:removed")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_schedule_draft_emits_scheduled(pg_session):
    from src.models.cm import T_DRAFT
    from src.services import cm_posts
    from src.services.cm_tenant import Tenant
    db = pg_session
    p = await _post(db)
    p.draft_at = utcnow()
    t = CmTarget(post_id=p.id, platform="tiktok", account_id=7, status=T_DRAFT,
                 scheduled_at=utcnow() + timedelta(hours=3))
    db.add(t)
    await db.commit()
    await cm_posts.schedule_draft(db, Tenant(None, p.owner_user_id, None), p, immediate=False, scheduled_at=None)
    assert [(e.key, e.subject_id, e.dedup) for e in await _events(db)] == \
        [("content.target.scheduled", t.id, f"target:{t.id}:scheduled:0")]
