"""Clip Maker : état de publication de chaque clip, lu dans le planning de cm (api/src/cm/apps/clip/publications.py).

Règle d'état sans base (fonction pure), puis sur une vraie base : routes de Proto Cut, compteurs de la liste, une seule
requête pour tous les projets, rien d'écrit dans job.json.
"""
from datetime import timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import event

from src.core.database import get_db
from src.core.security import get_current_user
from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED,
    POST_READY,
    POST_RECEIVING,
    T_AWAITING_ROUTINE,
    T_CANCELLED,
    T_DISPATCHING,
    T_DRAFT,
    T_FAILED,
    T_INBOX,
    T_MANUAL,
    T_PUBLISHED,
    T_PUBLISHING,
    T_ROUTINE_CLAIMED,
    T_SCHEDULED,
    CmPost,
    CmTarget,
)
from src.models.user import User
from src.cm.apps.clip import publications

KEYS = {"state", "published", "scheduled", "failed", "removed", "draft", "manual", "next_at", "published_at", "platforms"}
BASE = "/api/cm/admin/proto-cut"


def _row(status, platform="tiktok", *, post_id=1, post_status=POST_READY, variant_of=None, post_created_at=None,
         scheduled_at=None, published_at=None, removed_at=None):
    t0 = utcnow()
    return {"post_id": post_id, "ref": "proto-cut/j/c1", "post_status": post_status, "user_id": 1,
            "post_created_at": post_created_at or t0, "variant_of": variant_of, "platform": platform, "status": status,
            "scheduled_at": scheduled_at or t0, "published_at": published_at, "removed_at": removed_at}


def _counts(p):
    return {k: p[k] for k in ("published", "scheduled", "failed", "removed", "draft", "manual")}


Z = {"published": 0, "scheduled": 0, "failed": 0, "removed": 0, "draft": 0, "manual": 0}


@pytest.mark.parametrize("status,extra,state,counts", [
    (T_PUBLISHED, {}, "published", {"published": 1}),
    (T_CANCELLED, {"published_at": True}, "published", {"published": 1}),
    (T_SCHEDULED, {}, "scheduled", {"scheduled": 1}),
    (T_AWAITING_ROUTINE, {}, "scheduled", {"scheduled": 1}),
    (T_ROUTINE_CLAIMED, {}, "scheduled", {"scheduled": 1}),
    (T_DISPATCHING, {}, "scheduled", {"scheduled": 1}),
    (T_PUBLISHING, {}, "scheduled", {"scheduled": 1}),
    (T_MANUAL, {}, "scheduled", {"scheduled": 1, "manual": 1}),
    (T_INBOX, {}, "scheduled", {"scheduled": 1, "manual": 1}),
    (T_DRAFT, {}, "none", {"draft": 1}),
    (T_FAILED, {}, "failed", {"failed": 1}),
    (T_CANCELLED, {"removed_at": True}, "none", {"removed": 1}),
    (T_CANCELLED, {}, "none", {}),
])
def test_each_target_status_is_classified(status, extra, state, counts):
    kw = {k: utcnow() for k in extra}
    p = publications.clip_publication([_row(status, **kw)], None)
    assert p["state"] == state
    assert _counts(p) == {**Z, **counts}
    assert set(p) == KEYS


def test_no_row_is_none():
    p = publications.clip_publication([], None)
    assert p == {"state": "none", **Z, "next_at": None, "published_at": None, "platforms": []}


def test_partial_publication_counts_published_first():
    t = utcnow()
    rows = [_row(T_PUBLISHED, "tiktok", published_at=t), _row(T_SCHEDULED, "youtube", scheduled_at=t + timedelta(days=1)),
            _row(T_FAILED, "instagram")]
    p = publications.clip_publication(rows, None)
    assert p["state"] == "published" and (p["published"], p["scheduled"], p["failed"]) == (1, 1, 1)
    assert p["platforms"] == ["instagram", "tiktok", "youtube"]
    assert p["published_at"] == t.isoformat(timespec="seconds") + "Z"


def test_states_order_scheduled_before_failed():
    p = publications.clip_publication([_row(T_SCHEDULED, "youtube"), _row(T_FAILED, "tiktok")], None)
    assert p["state"] == "scheduled" and p["failed"] == 1


def test_next_at_is_the_earliest_pending_never_a_manual_one():
    t = utcnow().replace(microsecond=0)
    rows = [_row(T_SCHEDULED, "tiktok", scheduled_at=t + timedelta(hours=5)),
            _row(T_AWAITING_ROUTINE, "instagram", scheduled_at=t + timedelta(hours=2)),
            _row(T_MANUAL, "youtube", scheduled_at=t - timedelta(hours=3)),
            _row(T_INBOX, "tiktok", scheduled_at=t - timedelta(hours=4))]
    p = publications.clip_publication(rows, None)
    assert p["next_at"] == (t + timedelta(hours=2)).isoformat() + "Z"
    assert p["scheduled"] == 4 and p["manual"] == 2


def test_manual_only_is_scheduled_without_date():
    p = publications.clip_publication([_row(T_MANUAL, scheduled_at=utcnow() - timedelta(days=2))], None)
    assert p["state"] == "scheduled" and p["manual"] == p["scheduled"] == 1 and p["next_at"] is None


def test_draft_only_is_none():
    p = publications.clip_publication([_row(T_DRAFT), _row(T_DRAFT, "youtube")], None)
    assert p["state"] == "none" and p["draft"] == 2 and p["platforms"] == [] and p["next_at"] is None


@pytest.mark.parametrize("kw", [{"post_status": POST_RECEIVING}, {"post_status": POST_CANCELLED}, {"variant_of": 7}])
def test_unready_post_and_variant_are_ignored(kw):
    p = publications.clip_publication([_row(T_PUBLISHED, published_at=utcnow(), **kw)], None)
    assert p["state"] == "none" and _counts(p) == Z


def test_post_older_than_the_clip_is_ignored():
    t = utcnow()
    clip_created = t.replace(tzinfo=timezone.utc).timestamp()
    old = _row(T_SCHEDULED, post_created_at=t - timedelta(minutes=1))
    new = _row(T_SCHEDULED, "youtube", post_id=2, post_created_at=t + timedelta(minutes=1))
    p = publications.clip_publication([old, new], clip_created)
    assert p["scheduled"] == 1 and p["platforms"] == ["youtube"]
    assert publications.clip_publication([old], None)["state"] == "scheduled"     # clip sans created_at : tout compte


def test_platforms_are_unique_and_sorted():
    rows = [_row(T_SCHEDULED, "youtube"), _row(T_PUBLISHED, "tiktok", post_id=2), _row(T_SCHEDULED, "tiktok", post_id=3),
            _row(T_DRAFT, "instagram"), _row(T_CANCELLED, "threads", removed_at=utcnow())]
    assert publications.clip_publication(rows, None)["platforms"] == ["tiktok", "youtube"]


def test_summary_counts_none_only_for_done_clips():
    pub = lambda s: {"state": s}
    job = {"clips": [{"status": "draft"}, {"status": "done"}, {"status": "done", "publication": pub("none")},
                     {"status": "draft", "publication": pub("scheduled")}, {"status": "done", "publication": pub("published")},
                     {"status": "error", "publication": pub("failed")}, {"status": "todo"}]}
    assert publications.summary_counts(job) == {"published": 1, "scheduled": 1, "failed": 1, "none": 2}
    assert publications.summary_counts({"clips": []}) == {"published": 0, "scheduled": 0, "failed": 0, "none": 0}


@pytest_asyncio.fixture
async def api(pg_session, tmp_path, monkeypatch):
    """Proto Cut sur un dossier jetable, sans processus de travail ; admin de cm (propriétaire de la plateforme)."""
    from src.cm.apps.clip import config, notify, pipeline
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "HEAVY_LOCK", tmp_path / ".heavy.lock")
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": None)
    monkeypatch.setattr(pipeline, "launch_review", lambda job_id: None)
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: None)
    admin = await _user(pg_session, "admin@test.dev", is_platform_owner=True)
    from src.cm.apps.clip.router import router
    app = FastAPI()
    app.include_router(router)

    async def _db():
        yield pg_session
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[get_db] = _db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        c.admin, c.db = admin, pg_session
        yield c


async def _user(db, email, **kw):
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, **kw)
    db.add(u)
    await db.flush()
    return u


def _job(clips, status="done"):
    from src.cm.apps.clip import store
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 600, "title": "V"},
                        {"clips": 3, "min_sec": 20, "max_sec": 60, "style": "karaoke", "layout": "auto", "review": True})

    def fn(j):
        j.update(status=status, baselines={}, clips=clips)
        j["steps"]["transcribe"] = {"status": "done", "progress": 1.0}
    store.update_job(job["id"], fn)
    return job["id"]


def _clip(cid, status="done", start=10, **kw):
    return {"id": cid, "start": start, "end": start + 30, "title": cid, "hook": "", "status": status,
            "kpis": {}, "montage_kpi": {}, **kw}


async def _post(db, owner, ref, targets, *, status=POST_READY, user=None, created_at=None, variant_of=None):
    """`targets` : (plateforme, statut cible[, champs de la cible])."""
    post = CmPost(owner_user_id=owner.id, user_id=(user or owner).id, title="Clip", video_size=10, status=status,
                  ref=ref, variant_of=variant_of, created_at=created_at or utcnow() - timedelta(seconds=5))
    db.add(post)
    await db.flush()
    out = []
    for platform, st, *rest in targets:
        fields = {"scheduled_at": utcnow() + timedelta(days=1), **(rest[0] if rest else {})}
        t = CmTarget(post_id=post.id, platform=platform, account_id=1, status=st, options={}, **fields)
        db.add(t)
        out.append(t)
    await db.flush()
    return post, out


async def _clips(c, jid):
    r = await c.get(f"{BASE}/jobs/{jid}")
    assert r.status_code == 200, r.text
    return {x["id"]: x["publication"] for x in r.json()["clips"]}


async def _counts_of(c, jid):
    items = (await c.get(f"{BASE}/jobs")).json()["items"]
    return next(i["publications"] for i in items if i["id"] == jid)


def _ref(jid, cid):
    return f"proto-cut/{jid}/{cid}"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_list_counts_follow_the_planning(api):
    """CA1, CA2, CA3 : 5 clips créés, 3 programmés, puis une publication supprimée dans le planning."""
    jid = _job([_clip(f"c{i}", start=10 * i) for i in range(1, 6)])
    assert await _counts_of(api, jid) == {"published": 0, "scheduled": 0, "failed": 0, "none": 5}
    posts = [await _post(api.db, api.admin, _ref(jid, f"c{i}"), [("tiktok", T_SCHEDULED)]) for i in range(1, 4)]
    assert await _counts_of(api, jid) == {"published": 0, "scheduled": 3, "failed": 0, "none": 2}
    t = posts[0][1][0]
    t.status, t.removed_at = T_CANCELLED, utcnow()
    await api.db.flush()
    assert await _counts_of(api, jid) == {"published": 0, "scheduled": 2, "failed": 0, "none": 3}
    pub = (await _clips(api, jid))["c1"]
    assert pub["state"] == "none" and pub["removed"] == 1 and set(pub) == KEYS


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_none_counts_only_created_clips(api):
    """CA24 : brouillon d'éditeur pas compté « non programmé » ; programmé puis rouvert : reste compté planifié."""
    jid = _job([_clip("c1", status="draft"), _clip("c2", start=50), _clip("c3", start=90)])
    assert await _counts_of(api, jid) == {"published": 0, "scheduled": 0, "failed": 0, "none": 2}
    await _post(api.db, api.admin, _ref(jid, "c1"), [("youtube", T_SCHEDULED)])
    assert await _counts_of(api, jid) == {"published": 0, "scheduled": 1, "failed": 0, "none": 2}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_removed_targets_and_one_target_cancelled(api):
    """CA3 (toutes les cibles retirées), CA4 (une cible sur deux annulée, puis la seconde)."""
    jid = _job([_clip("c1"), _clip("c2", start=50)])
    gone = utcnow()
    await _post(api.db, api.admin, _ref(jid, "c1"),
                [("tiktok", T_CANCELLED, {"removed_at": gone}), ("youtube", T_CANCELLED, {"removed_at": gone})])
    _, t2 = await _post(api.db, api.admin, _ref(jid, "c2"), [("tiktok", T_CANCELLED, {"removed_at": gone}), ("youtube", T_SCHEDULED)])
    pubs = await _clips(api, jid)
    assert pubs["c1"]["state"] == "none" and pubs["c1"]["removed"] == 2
    assert pubs["c2"]["state"] == "scheduled" and pubs["c2"]["platforms"] == ["youtube"] and pubs["c2"]["removed"] == 1
    t2[1].status = T_CANCELLED
    await api.db.flush()
    assert (await _clips(api, jid))["c2"]["state"] == "none"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_next_at_follows_the_planning(api):
    """CA5 : l'heure changée dans le planning est celle qui s'affiche."""
    jid = _job([_clip("c1")])
    first = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    _, (t,) = await _post(api.db, api.admin, _ref(jid, "c1"), [("tiktok", T_SCHEDULED, {"scheduled_at": first})])
    assert (await _clips(api, jid))["c1"]["next_at"] == first.isoformat() + "Z"
    later = first + timedelta(hours=3)
    t.scheduled_at = later
    await api.db.flush()
    assert (await _clips(api, jid))["c1"]["next_at"] == later.isoformat() + "Z"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_published_partial_failed_and_removed_online(api):
    """CA6, CA7, CA8, CA9."""
    jid = _job([_clip(f"c{i}", start=10 * i) for i in range(1, 5)])
    at = utcnow().replace(microsecond=0) - timedelta(hours=1)
    await _post(api.db, api.admin, _ref(jid, "c1"), [("tiktok", T_PUBLISHED, {"published_at": at})])
    await _post(api.db, api.admin, _ref(jid, "c2"), [("tiktok", T_PUBLISHED, {"published_at": at}),
                                                     ("youtube", T_SCHEDULED), ("instagram", T_FAILED)])
    await _post(api.db, api.admin, _ref(jid, "c3"), [("tiktok", T_FAILED), ("youtube", T_FAILED)])
    await _post(api.db, api.admin, _ref(jid, "c4"),
                [("tiktok", T_CANCELLED, {"published_at": at, "removed_at": utcnow()})])
    pubs = await _clips(api, jid)
    assert pubs["c1"]["state"] == "published" and pubs["c1"]["published_at"] == at.isoformat() + "Z"
    assert pubs["c2"]["state"] == "published" and (pubs["c2"]["published"], pubs["c2"]["scheduled"], pubs["c2"]["failed"]) == (1, 1, 1)
    assert pubs["c3"]["state"] == "failed" and pubs["c3"]["failed"] == 2
    assert pubs["c4"]["state"] == "published"
    assert await _counts_of(api, jid) == {"published": 3, "scheduled": 0, "failed": 1, "none": 0}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_receiving_cancelled_posts_and_drafts_are_not_scheduled(api):
    """CA10 (envoi abandonné, publication annulée), CA20 (brouillon dans le planning)."""
    jid = _job([_clip("c1"), _clip("c2", start=50), _clip("c3", start=90)])
    await _post(api.db, api.admin, _ref(jid, "c1"), [("tiktok", T_SCHEDULED)], status=POST_RECEIVING)
    await _post(api.db, api.admin, _ref(jid, "c2"), [("tiktok", T_SCHEDULED)], status=POST_CANCELLED)
    await _post(api.db, api.admin, _ref(jid, "c3"), [("tiktok", T_DRAFT), ("youtube", T_DRAFT)])
    pubs = await _clips(api, jid)
    assert pubs["c1"]["state"] == pubs["c2"]["state"] == pubs["c3"]["state"] == "none"
    assert pubs["c3"]["draft"] == 2
    assert await _counts_of(api, jid) == {"published": 0, "scheduled": 0, "failed": 0, "none": 3}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_same_ref_in_two_spaces(api):
    """CA12 : deux publications de même référence dans deux tiroirs ; l'une supprimée, le clip reste planifié."""
    other = await _user(api.db, "autre@test.dev")
    jid = _job([_clip("c1")])
    await _post(api.db, api.admin, _ref(jid, "c1"), [("tiktok", T_SCHEDULED)])
    _, (t2,) = await _post(api.db, other, _ref(jid, "c1"), [("youtube", T_SCHEDULED)])
    pub = (await _clips(api, jid))["c1"]
    assert pub["scheduled"] == 2 and pub["platforms"] == ["tiktok", "youtube"]
    t2.status, t2.removed_at = T_CANCELLED, utcnow()
    await api.db.flush()
    pub = (await _clips(api, jid))["c1"]
    assert pub["state"] == "scheduled" and pub["platforms"] == ["tiktok"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_id_without_ref_is_checked(api):
    """CA13 : publication sans référence lue par `scheduled.post_id` ; CA23 : celle d'un autre ou d'une autre
    référence est ignorée."""
    other = await _user(api.db, "autre@test.dev")
    mine, _ = await _post(api.db, api.admin, None, [("tiktok", T_SCHEDULED)])
    theirs, _ = await _post(api.db, other, None, [("tiktok", T_SCHEDULED)])
    elsewhere, _ = await _post(api.db, api.admin, "kiwi/123", [("tiktok", T_SCHEDULED)])
    sched = lambda pid: {"post_id": pid, "at": "2026-12-10T08:00:00Z", "accounts": [], "by": api.admin.id, "saved_at": 1}
    jid = _job([_clip("c1", scheduled=sched(mine.id)), _clip("c2", start=50, scheduled=sched(theirs.id)),
                _clip("c3", start=90, scheduled=sched(elsewhere.id)), _clip("c4", start=130, scheduled=sched(99999))])
    pubs = await _clips(api, jid)
    assert pubs["c1"]["state"] == "scheduled"
    assert pubs["c2"]["state"] == pubs["c3"]["state"] == pubs["c4"]["state"] == "none"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_id_out_of_int32_is_ignored(api):
    """Un `scheduled.post_id` hors de l'int32 de `cm_posts.id` déjà dans job.json ne casse ni la liste ni le projet,
    et la route `scheduled` le refuse."""
    mine, _ = await _post(api.db, api.admin, None, [("tiktok", T_SCHEDULED)])
    sched = lambda pid: {"post_id": pid, "at": "2026-12-10T08:00:00Z", "accounts": [], "by": api.admin.id, "saved_at": 1}
    jid = _job([_clip("c1", scheduled=sched(2**40)), _clip("c2", start=50, scheduled=sched(True)),
                _clip("c3", start=90, scheduled=sched(-1)), _clip("c4", start=130, scheduled=sched(mine.id))])
    r = await api.get(f"{BASE}/jobs")
    assert r.status_code == 200, r.text
    assert await _counts_of(api, jid) == {"published": 0, "scheduled": 1, "failed": 0, "none": 3}
    pubs = await _clips(api, jid)
    assert pubs["c1"]["state"] == pubs["c2"]["state"] == pubs["c3"]["state"] == "none"
    assert pubs["c4"]["state"] == "scheduled"
    for bad in (2**40, 2**31, 0, -1):
        r = await api.post(f"{BASE}/jobs/{jid}/clips/c1/scheduled", json={"post_id": bad, "at": "2026-12-10T08:25:00Z"})
        assert r.status_code == 422, (bad, r.text)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reused_clip_id_inherits_nothing(api):
    """CA22 : publication plus ancienne que le clip ignorée ; clip supprimé puis ajouté (même id) sans état hérité."""
    from src.cm.apps.clip import store
    jid = _job([_clip("c1", created_at=store.now())])
    await _post(api.db, api.admin, _ref(jid, "c1"), [("tiktok", T_SCHEDULED)], created_at=utcnow() - timedelta(minutes=5))
    assert (await _clips(api, jid))["c1"]["state"] == "none"

    jid2 = _job([_clip("c1")])
    await _post(api.db, api.admin, _ref(jid2, "c1"), [("tiktok", T_SCHEDULED)], created_at=utcnow() - timedelta(seconds=5))
    assert (await _clips(api, jid2))["c1"]["state"] == "scheduled"
    r = await api.delete(f"{BASE}/jobs/{jid2}/clips/c1")
    assert r.status_code == 200 and r.json()["clips"] == []
    r = await api.post(f"{BASE}/jobs/{jid2}/clips", json={"start": 20, "end": 50})
    assert r.status_code == 200, r.text
    (c1,) = r.json()["clips"]
    assert c1["id"] == "c1" and c1["publication"]["state"] == "none"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_one_query_for_all_jobs(api, pg_engine):
    """CA14 : 10 projets de 10 clips → une seule instruction sur cm_posts / cm_targets ; aucune sans clip."""
    jids = [_job([_clip(f"c{i}", start=10 * i) for i in range(1, 11)]) for _ in range(10)]
    await _post(api.db, api.admin, _ref(jids[3], "c2"), [("tiktok", T_SCHEDULED)])
    seen = []

    def count(conn, cursor, statement, params, context, executemany):
        if "cm_posts" in statement or "cm_targets" in statement:
            seen.append(statement)
    event.listen(pg_engine.sync_engine, "before_cursor_execute", count)
    try:
        items = (await api.get(f"{BASE}/jobs")).json()["items"]
        assert len(items) == 10 and len(seen) == 1
        assert sum(i["publications"]["scheduled"] for i in items) == 1
        assert sum(i["publications"]["none"] for i in items) == 99
        from src.cm.apps.clip import store
        for jid in jids:
            store.update_job(jid, lambda j: j.update(clips=[]))
        seen.clear()
        items = (await api.get(f"{BASE}/jobs")).json()["items"]
        assert len(items) == 10 and seen == []
    finally:
        event.remove(pg_engine.sync_engine, "before_cursor_execute", count)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_project_routes_return_publication_never_saved(api):
    """CA15 : PATCH, validate, finalize et scheduled rendent `publication` ; job.json n'en garde rien, `created_at` y est."""
    from src.cm.apps.clip import store
    jid = _job([_clip("c1", created_at=store.now() - 60), _clip("c2", status="draft", start=100, created_at=store.now() - 60)],
               status="review")
    await _post(api.db, api.admin, _ref(jid, "c1"), [("tiktok", T_SCHEDULED)])
    post, _ = await _post(api.db, api.admin, None, [("youtube", T_SCHEDULED)])

    r = await api.patch(f"{BASE}/jobs/{jid}/clips/c1", json={"caption": "Nouvelle légende"})
    assert r.status_code == 200, r.text
    assert all(set(x["publication"]) == KEYS for x in r.json()["clips"])

    r = await api.post(f"{BASE}/jobs/{jid}/clips/c1/scheduled", json={"post_id": post.id, "at": "2026-12-10T08:25:00Z"})
    assert r.status_code == 200, r.text
    c1 = next(x for x in r.json()["clips"] if x["id"] == "c1")
    assert c1["publication"]["state"] == "scheduled" and c1["publication"]["platforms"] == ["tiktok", "youtube"]

    r = await api.post(f"{BASE}/jobs/{jid}/clips/c2/validate", json={"clip": {"start": 100, "end": 130}})
    assert r.status_code == 200, r.text
    assert all("publication" in x for x in r.json()["clips"])

    store.update_job(jid, lambda j: j.update(render_active=False, clips=[x for x in j["clips"] if x["id"] == "c1"]))
    body = {"clips": [{"id": "c1", "start": 10, "end": 40}, {"start": 200, "end": 230, "title": "Nouveau"}]}
    r = await api.post(f"{BASE}/jobs/{jid}/finalize", json=body)
    assert r.status_code == 200, r.text
    assert [x["publication"]["state"] for x in r.json()["clips"]] == ["scheduled", "none"]

    saved = store.raw_job(jid)
    assert all("publication" not in x for x in saved["clips"])
    assert all(isinstance(x.get("created_at"), float) for x in saved["clips"])
    assert "publication" not in (store.job_dir(jid) / "job.json").read_text("utf-8")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_only_the_owners_publications_count(api):
    """Une publication d'une autre personne qui recopie la référence d'un clip ne change pas son état, même notée
    dans `scheduled` ; celles du propriétaire comptent."""
    from src.cm.apps.clip import store
    jid = _job([_clip("c1"), _clip("c2", start=50)])
    store.patch_job(jid, owner_user_id=api.admin.id)
    other = await _user(api.db, "b@test.dev")
    copied, _ = await _post(api.db, other, _ref(jid, "c1"), [("tiktok", T_PUBLISHED, {"published_at": utcnow()})])
    store.update_job(jid, lambda j: j["clips"][1].update(scheduled={"post_id": copied.id, "by": other.id}))
    clips = await _clips(api, jid)
    assert clips["c1"]["state"] == "none" and clips["c2"]["state"] == "none"
    await _post(api.db, api.admin, _ref(jid, "c1"), [("youtube", T_SCHEDULED)])
    clips = await _clips(api, jid)
    assert clips["c1"]["state"] == "scheduled" and clips["c1"]["platforms"] == ["youtube"]
