"""Briques de Clip Maker dans de vraies exécutions (services/bricks/clip.py, _clip_start.py, _clip_wait.py) : projet
lancé depuis un webhook pour la personne de la règle, étape rejouée sans 2ᵉ projet, attente des clips, déclencheurs
`clip.job.*` et anti-boucle, projet sans relecture. Vraie base jetable, catalogue réel ; processus de travail, DNS
et notifications simulés : jamais de téléchargement ni d'appel de Claude."""
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import block, make_user, runs_of, steps_of
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_chain import CmChainProduced, CmChainRun
from src.models.cm_events import CmEvent
from src.cm.apps.clip import config, jobs, notify, pipeline, store
from src.services import cm_bricks, cm_events, safe_fetch
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import push as cm_push
from src.cm.core import tenant as cm_tenant
from src.services.bricks import _clip_start
from src.cm.apps.chain.vars import iso

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

URL = "https://www.youtube.com/watch?v=abc123"
HOOK = block("chain.hook.received", url_vars=["video_url"])


@pytest.fixture
def env(pg_session, pg_engine, monkeypatch, tmp_path):
    for name, sub in (("ROOT", ""), ("JOBS", "jobs"), ("UPLOADS", "uploads"), ("MODELS", "models"),
                      ("SETTINGS_FILE", "settings.json"), ("HEAVY_LOCK", ".heavy.lock")):
        monkeypatch.setattr(config, name, tmp_path / sub if sub else tmp_path)
    calls = {"launched": [], "started": [], "notified": []}
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": calls["launched"].append(job_id))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: calls["started"].append(event))

    async def notify_person(db, user_id, kind, **kw):
        calls["notified"].append((user_id, kind, kw.get("ref")))
    monkeypatch.setattr(cm_push, "notify_person", notify_person)

    async def public_ip(url):
        return "93.184.216.34"
    monkeypatch.setattr(safe_fetch, "resolve_public_ip", public_ip)
    monkeypatch.setattr(_clip_start, "AsyncSessionLocal",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    monkeypatch.setattr(settings, "DATABASE_URL", pg_session.bind.url.render_as_string(hide_password=False))
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    return calls


async def _space(db):
    user = await make_user(db, "clip@example.test")
    await db.commit()
    return user, await cm_tenant.tenant(db, user, None)


async def _rule(db, user, tenant, steps, trigger=HOOK, title="r"):
    rule = await cm_chain.create_rule(db, user, tenant, title=title, enabled=True,
                                      definition={"trigger": trigger, "conditions": [], "steps": steps})
    await db.commit()
    return rule


async def _hook(db, user, rule, url=URL):
    await cm_events.emit(db, "chain.hook.received", drawer=(None, user.id), subject=("chain_hook", 1),
                         data={"rule_id": rule.id, "hook_id": 1, "vars": {"video_url": url}, "at": iso(utcnow())})
    await db.commit()
    await cm_chain_engine.tick(db)


async def _resume(db, run):
    await db.execute(update(CmChainRun).where(CmChainRun.id == run.id)
                     .values(resume_at=utcnow() - timedelta(seconds=1)))
    await db.commit()
    await cm_chain_engine.tick(db)
    return (await runs_of(db, run.rule_id))[-1]


def _start(**params):
    return block("clip.job.start", url="{{hook.video_url}}", **params)


def _wait(minutes=360):
    return block("clip.job.wait", job="{{steps.1.job.id}}", minutes=minutes)


def _finish(job_id, status="done", **extra):
    clips = [{"id": "c1", "start": 10, "end": 40, "title": "Un", "score": 80, "status": "done"},
             {"id": "c2", "start": 50, "end": 70, "title": "Deux", "score": 60, "status": "error"}]
    store.patch_job(job_id, status=status, heartbeat=store.now(), clips=clips, **extra)


async def test_project_started_for_the_rule_owner_then_clips_awaited(pg_session, env):
    user, tenant = await _space(pg_session)
    rule = await _rule(pg_session, user, tenant, [_start(), _wait()])
    await _hook(pg_session, user, rule)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting", run.error
    (job,) = store.list_jobs(user.id)
    sid = jobs.subject_id(job["id"])
    assert job["owner_user_id"] == user.id and job["source"] == {"kind": "url", "url": URL}
    assert job["chain"] == {"rule_id": rule.id, "run_id": run.id, "org_id": None, "ref": f"chain/{rule.id}/{run.id}/0"}
    assert job["options"]["review"] is True and env["launched"] == [job["id"]] and env["started"] == ["started"]
    first, second = await steps_of(pg_session, run.id)
    assert first.status == "ok" and first.output["job.id"] == sid and first.output["job.key"] == job["id"]
    assert first.output["job.url"].endswith(f"/clip-maker/{job['id']}") and first.output["review"] is True
    assert second.status == "waiting" and second.output["status"] == "queued"
    assert run.resume_at <= utcnow() + timedelta(seconds=61)
    produced = (await pg_session.execute(select(CmChainProduced.object_kind, CmChainProduced.object_id)
                                         .where(CmChainProduced.run_id == run.id))).all()
    assert [tuple(p) for p in produced] == [("clip_job", sid)]

    store.patch_job(job["id"], status="review", heartbeat=store.now())
    run = await _resume(pg_session, run)
    assert run.status == "waiting"
    _finish(job["id"])
    run = await _resume(pg_session, run)
    assert run.status == "succeeded", run.error
    _, second = await steps_of(pg_session, run.id)
    assert second.status == "ok" and second.output["count"] == 1
    assert second.output["clips"] == [{"job_id": job["id"], "clip_id": "c1", "title": "Un", "score": 80,
                                       "duration": 30.0}]
    assert len(store.list_jobs(user.id)) == 1 and env["launched"] == [job["id"]]


async def test_replayed_step_never_creates_a_second_project(pg_session, env):
    user, tenant = await _space(pg_session)
    rule = await _rule(pg_session, user, tenant, [_start()])
    ctx = cm_bricks.RunContext(db=pg_session, tenant=tenant, owner=user, rule_id=rule.id, run_id=77, path=(0,))
    brick = next(b for b in cm_bricks.catalog() if b.key == "clip.job.start")
    first = await brick.run(ctx, {"url": URL})
    again = await brick.run(ctx, {"url": URL})
    assert first.status == again.status == "ok" and first.output == again.output
    assert first.produced == again.produced == (("clip_job", first.output["job.id"]),)
    assert len(store.list_jobs(user.id)) == 1 and len(env["launched"]) == 1
    reserved = (await pg_session.execute(select(CmEvent).where(CmEvent.key == _clip_start.RESERVED))).scalars().all()
    assert [r.dedup for r in reserved] == [f"clip_job:chain/{rule.id}/77/0"]


async def test_without_review_the_project_does_not_stop(pg_session, env):
    user, tenant = await _space(pg_session)
    rule = await _rule(pg_session, user, tenant, [_start(review="without", clips=4, instructions="Les blagues")])
    await _hook(pg_session, user, rule)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded", run.error
    (job,) = store.list_jobs(user.id)
    assert job["options"]["review"] is False and job["options"]["clips"] == 4
    assert job["options"]["instructions"] == "Les blagues"
    reserved = (await pg_session.execute(select(CmEvent.data).where(CmEvent.key == _clip_start.RESERVED))).scalar_one()
    assert reserved["review"] is False


async def test_events_trigger_other_rules_but_never_the_rule_that_made_the_project(pg_session, env):
    user, tenant = await _space(pg_session)
    maker = await _rule(pg_session, user, tenant, [block("clip.job.start", url=URL)],
                        trigger=block("clip.job.done"), title="relance")
    watcher = await _rule(pg_session, user, tenant, [block("chain.notify.me", text="{{trigger.count}} clips")],
                          trigger=block("clip.job.done", origin="automation", min_count=1), title="veille")
    manual = store.new_job({"kind": "url", "url": URL, "title": "Main"}, jobs.defaults(), owner_user_id=user.id)
    _finish(manual["id"])
    await notify._send(user.id, store.read_job(manual["id"]), "done", "")
    await notify._send(user.id, store.read_job(manual["id"]), "done", "")
    await cm_chain_engine.tick(pg_session)
    (made_run,) = await runs_of(pg_session, maker.id)
    assert made_run.status == "succeeded", made_run.error
    assert await runs_of(pg_session, watcher.id) == []
    made = next(j for j in store.list_jobs(user.id) if j.get("chain"))

    _finish(made["id"])
    await notify._send(user.id, store.read_job(made["id"]), "done", "")
    await cm_chain_engine.tick(pg_session)
    assert len(await runs_of(pg_session, maker.id)) == 1
    (watched,) = await runs_of(pg_session, watcher.id)
    assert watched.status == "succeeded", watched.error
    assert watched.vars["trigger"]["job.id"] == jobs.subject_id(made["id"])
    assert watched.vars["trigger"]["job.key"] == made["id"] and watched.vars["trigger"]["count"] == 1
    assert watched.vars["trigger"]["clips"][0]["clip_id"] == "c1"
    events = (await pg_session.execute(select(CmEvent.key).where(CmEvent.key == "clip.job.done"))).scalars().all()
    assert len(events) == 2


async def test_events_of_projects_in_a_shared_drawer_trigger_the_rules_of_that_drawer(pg_session, env):
    owner, owner_tenant = await _space(pg_session)
    guest = await make_user(pg_session, "invite@example.test")
    await pg_session.commit()
    guest_tenant = await cm_tenant.tenant(pg_session, guest, None)
    notice = [block("chain.notify.me", text="{{trigger.job.key}}")]
    shared_rule = await _rule(pg_session, owner, owner_tenant, notice, trigger=block("clip.job.done"), title="partagé")
    guest_rule = await _rule(pg_session, guest, guest_tenant, notice, trigger=block("clip.job.done"), title="invité")

    scheduled = store.new_job({"kind": "url", "url": URL, "title": "Programmé"},
                              {**jobs.defaults(), "auto_schedule": {"org_id": -owner.id}}, owner_user_id=guest.id)
    _finish(scheduled["id"])
    await notify._send(guest.id, store.read_job(scheduled["id"]), "done", "")

    shared = cm_tenant.Tenant(None, owner.id, None)
    shared.user_id = guest.id
    ctx = cm_bricks.RunContext(db=pg_session, tenant=shared, owner=guest, rule_id=4242, run_id=5, path=(0,))
    made = await next(b for b in cm_bricks.catalog() if b.key == "clip.job.start").run(ctx, {"url": URL})
    launched = store.read_job(made.output["job.key"])
    assert launched["owner_user_id"] == guest.id and launched["chain"]["org_id"] == -owner.id
    _finish(launched["id"])
    await notify._send(guest.id, store.read_job(launched["id"]), "done", "")

    drawers = (await pg_session.execute(select(CmEvent.organization_id, CmEvent.owner_user_id)
                                        .where(CmEvent.key == "clip.job.done"))).all()
    assert [tuple(d) for d in drawers] == [(None, owner.id), (None, owner.id)]
    await cm_chain_engine.tick(pg_session)
    runs = await runs_of(pg_session, shared_rule.id)
    assert len(runs) == 2 and all(r.status == "succeeded" for r in runs)
    assert sorted(r.vars["trigger"]["job.key"] for r in runs) == sorted([scheduled["id"], launched["id"]])
    assert await runs_of(pg_session, guest_rule.id) == []
