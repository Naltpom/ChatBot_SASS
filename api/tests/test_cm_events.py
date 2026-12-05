"""Bus d'événements (services/cm_events.py), sur une vraie base."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import POST_READY, T_SCHEDULED, CmPost, CmTarget
from src.models.cm_events import CmEvent
from src.models.user import User
from src.services import cm_events

from test_cm import cmenv  # noqa: F401  (fixture)
from test_tiktok import tiktok  # noqa: F401  (fixture)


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
async def test_emit_target_written_on_commit_with_drawer_of_the_post(pg_session):
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    target_id, owner_id, post_id = t.id, p.owner_user_id, p.id
    assert await _count(db) == 0
    cm_events.emit_target(t, "cancelled")
    await db.rollback()
    assert await _count(db) == 0

    cm_events.emit_target(t, "cancelled", note="x")
    await db.commit()
    ev = (await db.execute(select(CmEvent))).scalar_one()
    assert (ev.key, ev.subject_kind, ev.subject_id, ev.owner_user_id, ev.dedup) == \
        ("content.target.cancelled", "target", target_id, owner_id, f"target:{target_id}:cancelled")
    assert ev.data == {"platform": "tiktok", "account_id": 7, "post_id": post_id, "note": "x", "ref": "kiwi/1"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_emit_checks_drawer_kind_and_session(pg_session):
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    with pytest.raises(ValueError):
        cm_events.emit_sync(t, "content.test", kind="target")              # cible : tiroir sur sa publication
    with pytest.raises(ValueError):
        cm_events.emit_sync(t, "content.test", kind="Target", drawer=p)
    with pytest.raises(ValueError):
        await cm_events.emit(db, "content.test", drawer=("x", 1))
    with pytest.raises(ValueError):
        await cm_events.emit(db, "content.test", drawer=p, subject=(None, p.id))
    with pytest.raises(TypeError):
        await cm_events.emit(object(), "content.test", drawer=p)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_subject_without_id_at_write_raises(pg_session):
    db = pg_session
    p = await _post(db)
    q = CmPost(owner_user_id=p.owner_user_id, user_id=p.user_id, title="jamais ajouté", video_size=1,
               status=POST_READY)
    await cm_events.emit(db, "content.test", drawer=p, subject=("post", q))
    with pytest.raises(RuntimeError):
        await db.commit()
    await db.rollback()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rolled_back_savepoint_drops_its_events(pg_session):
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    await cm_events.emit(db, "content.before", drawer=p)
    try:
        async with db.begin_nested():
            t.attempts = 3
            cm_events.emit_target(t, "failed")
            await db.flush()
            raise RuntimeError
    except RuntimeError:
        pass
    await db.refresh(t)
    async with db.begin_nested():
        cm_events.emit_target(t, "cancelled")
    await db.commit()
    assert [e.key for e in await _events(db)] == ["content.before", "content.target.cancelled"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_emit_sync_follows_the_state_change_flush(pg_session):
    db = pg_session
    p = await _post(db)
    t = await _target(db, p)
    t.attempts = 1
    cm_events.emit_sync(t, "content.test", kind="target", drawer=p)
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
    cm_events.emit_sync(t, "content.test.sync", kind="target", drawer=p, dedup="target:{id}:sync")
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
async def test_fail_target_emits_failed_once_per_failure_and_retry_emits_scheduled(pg_session, monkeypatch):
    from src.services import cm_jobs, cm_posts
    from src.services.cm_tenant import Tenant
    from test_tiktok import _account
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    db = pg_session
    p = await _post(db)
    owner = await db.get(User, p.owner_user_id)
    acc = await _account(db, owner=owner)
    p.media_path = "/tmp/clip.mp4"
    t = CmTarget(post_id=p.id, platform="tiktok", account_id=acc.id, status=T_SCHEDULED, scheduled_at=utcnow())
    db.add(t)
    await db.commit()
    t.attempts = 1
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")
    await db.commit()
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")      # déjà en échec : pas de 2e événement
    await db.commit()
    await cm_posts.retry_target(db, Tenant(None, p.owner_user_id, None), t, p, utcnow() + timedelta(hours=1))
    assert t.attempts == 0
    t.attempts = 1
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")
    await db.commit()
    events = await _events(db)
    assert [(e.key, e.dedup) for e in events] == [("content.target.failed", None), ("content.target.scheduled", None),
                                                 ("content.target.failed", None)]
    assert events[0].data == {"platform": "tiktok", "account_id": acc.id, "post_id": p.id, "ref": "kiwi/1",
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
        [("content.target.scheduled", t.id, None)]


async def _scheduled(db) -> list[int]:
    return [e.subject_id for e in await _events(db, "content.target.scheduled")]


def _later(hours=2) -> str:
    return (utcnow() + timedelta(hours=hours)).isoformat() + "Z"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_hold_then_schedule_and_resend_draft_emit_scheduled(pg_session, cmenv, tiktok):
    from src.models.cm import T_INBOX
    from test_cm import _publish, _tt_target
    from test_tiktok import Client, _account, _user, mp4_bytes
    u = await _user(pg_session, "a@t.dev")
    acc = await _account(pg_session, owner=u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        post_id, r = await _publish(h, [_tt_target(acc.id, scheduled_at=_later())], mp4_bytes(10_000))
        tid = r.json()["targets"][0]["id"]
        assert await _scheduled(pg_session) == [tid]
        assert (await h.post(f"/api/cm/posts/{post_id}/hold")).status_code == 200
        assert await _scheduled(pg_session) == [tid]
        r = await h.post(f"/api/cm/posts/{post_id}/schedule", json={"scheduled_at": _later(3)})
        assert r.status_code == 200, r.text
        assert await _scheduled(pg_session) == [tid, tid]

        t = await pg_session.get(CmTarget, tid)
        t.status = T_INBOX
        await pg_session.commit()
        assert (await h.post(f"/api/cm/targets/{tid}/resend-draft")).status_code == 200
        assert await _scheduled(pg_session) == [tid, tid, tid]
    assert {e.dedup for e in await _events(pg_session)} == {None}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_done_emits_published(pg_session, cmenv):
    from src.models.cm import T_ROUTINE_CLAIMED
    from test_cm import _ig_routine, _service
    from test_tiktok import Client, _user
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    p = CmPost(owner_user_id=u.id, user_id=u.id, title="routine", video_size=1, status=POST_READY, ref="kiwi/9")
    pg_session.add(p)
    await pg_session.flush()
    t = CmTarget(post_id=p.id, platform="instagram", account_id=ig.id, status=T_ROUTINE_CLAIMED, scheduled_at=utcnow())
    pg_session.add(t)
    await pg_session.commit()
    tid, ig_id = t.id, ig.id
    async with Client(pg_session) as c:
        r = await _service(c.http).post(f"/api/cm/routine/targets/{tid}/done",
                                        json={"url": "https://www.instagram.com/reel/XYZ/"})
        assert r.status_code == 200, r.text
    events = await _events(pg_session)
    assert [(e.key, e.subject_id, e.owner_user_id, e.dedup) for e in events] == \
        [("content.target.published", tid, u.id, f"target:{tid}:published")]
    assert events[0].data == {"platform": "instagram", "account_id": ig_id, "post_id": p.id, "ref": "kiwi/9",
                              "url": "https://www.instagram.com/reel/XYZ/", "external_id": "XYZ"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_add_targets_emits_scheduled_only_when_ready(pg_session, cmenv, tiktok):
    from test_cm import _ig_routine, _send, _tt_target
    from test_tiktok import Client, _account, _user, mp4_bytes
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    tk = await _account(pg_session, owner=u)
    await pg_session.commit()
    data = mp4_bytes(10_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post("/api/cm/posts", json={
            "title": "Clair de lune", "caption": "Debussy", "file_name": "a.mp4", "video_size": len(data),
            "targets": [{"platform": "instagram", "account": f"instagram:@{ig.username}", "scheduled_at": _later(),
                         "options": {}}]})
        pid = r.json()["post_id"]
        r = await h.post(f"/api/cm/posts/{pid}/targets", json={"targets": [_tt_target(tk.id, scheduled_at=_later())]})
        assert [t["status"] for t in r.json()["added"]] == ["DRAFT"]
        assert await _events(pg_session) == []
        await _send(h, pid, data)
        assert (await h.post(f"/api/cm/posts/{pid}/submit")).status_code == 200
        first = sorted(await _scheduled(pg_session))
        assert len(first) == 2
        tt_id = r.json()["added"][0]["id"]
        assert (await h.post(f"/api/cm/targets/{tt_id}/cancel")).status_code == 200
        r = await h.post(f"/api/cm/posts/{pid}/targets", json={"targets": [_tt_target(tk.id, scheduled_at=_later())]})
        assert [t["status"] for t in r.json()["added"]] == ["SCHEDULED"]
        assert sorted(await _scheduled(pg_session)) == sorted(first + [r.json()["added"][0]["id"]])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_create_from_asset_and_text_emit_scheduled_except_drafts(pg_session, cmenv):
    from types import SimpleNamespace
    from src.models.cm import CmAsset, CmSource
    from src.routers import cm as cm_router
    from src.services.cm_tenant import Tenant
    from test_tiktok import _account, _user
    u = await _user(pg_session, "a@t.dev")
    acc = await _account(pg_session, owner=u)
    src = CmSource(owner_user_id=u.id, folder_id="f1", provider="gdrive")
    pg_session.add(src)
    await pg_session.flush()
    asset = CmAsset(source_id=src.id, file_id="v1", name="clip.mp4", size=10, mime_type="video/mp4", duration_sec=10)
    pg_session.add(asset)
    await pg_session.commit()
    tenant = Tenant(None, u.id, None)

    def planned():
        return [(SimpleNamespace(platform="tiktok", account_id=acc.id), {}, utcnow() + timedelta(hours=2))]

    made = []
    for draft in (False, True):
        out = await cm_router._create_from_asset(pg_session, tenant, u, asset, "vidéo", "", planned(), draft=draft)
        made.append(out["post"]["targets"][0]["id"])
        out = await cm_router._create_text(pg_session, tenant, u, "texte", "Bonjour", planned(), None, {}, draft=draft)
        made.append(out["post"]["targets"][0]["id"])
    assert await _scheduled(pg_session) == made[:2]
