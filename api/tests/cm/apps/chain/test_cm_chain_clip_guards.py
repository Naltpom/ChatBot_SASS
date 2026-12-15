"""Garde-fous des briques de Clip Maker : plafonds par jour, sans relecture et du plan (réservations cm_events), lien
refusé avant ou après la résolution DNS, projet bloqué, supprimé ou d'une autre personne, délai dépassé avec une seule
notification, webhook en mode jeton refusé, accès (Chain Maker, app Clip coupée). Vraie base jetable, catalogue
réel ; processus de travail, DNS et notifications simulés."""
import asyncio
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import block, make_user, runs_of, steps_of
from src.core.time import utcnow
from src.models.cm_chain import CmChainRun
from src.models.cm_events import CmEvent
from src.models.user import User, UserApp
from src.cm.apps.clip import config, jobs, notify, pipeline, store
from src.services import cm_bricks, cm_events, cm_plans, safe_fetch
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain.hooks import service as cm_chain_hooks
from src.cm.core import features as cm_features
from src.cm.core import push as cm_push
from src.cm.core import tenant as cm_tenant
from src.services.bricks import _clip_start, _clip_wait
from src.cm.apps.chain.vars import iso

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

URL = "https://www.youtube.com/watch?v=abc123"
HOOK = block("chain.hook.received", url_vars=["video_url"])
CLIP_KEYS = {"clip.job.start", "clip.job.wait", "clip.job.review", "clip.job.done", "clip.job.blocked"}


@pytest.fixture
def env(pg_session, pg_engine, monkeypatch, tmp_path):
    for name, sub in (("ROOT", ""), ("JOBS", "jobs"), ("UPLOADS", "uploads"), ("MODELS", "models"),
                      ("SETTINGS_FILE", "settings.json"), ("HEAVY_LOCK", ".heavy.lock")):
        monkeypatch.setattr(config, name, tmp_path / sub if sub else tmp_path)
    calls = {"launched": [], "notified": [], "resolved": [], "bodies": []}
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": calls["launched"].append(job_id))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: None)

    async def notify_person(db, user_id, kind, **kw):
        calls["notified"].append((user_id, kind, kw.get("ref")))
        calls["bodies"].append(kw["body"]("en"))
    monkeypatch.setattr(cm_push, "notify_person", notify_person)

    async def public_ip(url):
        calls["resolved"].append(url)
        return "93.184.216.34"
    monkeypatch.setattr(safe_fetch, "resolve_public_ip", public_ip)
    monkeypatch.setattr(_clip_start, "AsyncSessionLocal",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    return calls


async def _space(db, email="clip@example.test"):
    user = await make_user(db, email)
    await db.commit()
    return user, await cm_tenant.tenant(db, user, None)


async def _rule(db, user, tenant, steps):
    rule = await cm_chain.create_rule(db, user, tenant, title="r", enabled=True,
                                      definition={"trigger": HOOK, "conditions": [], "steps": steps})
    await db.commit()
    return rule


async def _hook(db, user, rule, url=URL):
    await cm_events.emit(db, "chain.hook.received", drawer=(None, user.id), subject=("chain_hook", 1),
                         data={"rule_id": rule.id, "hook_id": 1, "vars": {"video_url": url}, "at": iso(utcnow())})
    await db.commit()
    await cm_chain_engine.tick(db)
    return (await runs_of(db, rule.id))[-1]


async def _resume(db, run):
    await db.execute(update(CmChainRun).where(CmChainRun.id == run.id)
                     .values(resume_at=utcnow() - timedelta(seconds=1)))
    await db.commit()
    await cm_chain_engine.tick(db)
    return (await runs_of(db, run.rule_id))[-1]


def _ctx(db, tenant, user, run_id=1, path=(0,)):
    return cm_bricks.RunContext(db=db, tenant=tenant, owner=user, rule_id=9, run_id=run_id, path=path)


def _brick(key):
    return next(b for b in cm_bricks.catalog() if b.key == key)


async def _reserved(db, user_id, n, ago=timedelta(0), review=True):
    db.add_all([CmEvent(key=_clip_start.RESERVED, occurred_at=utcnow() - ago, owner_user_id=user_id,
                        data={"review": review}, dedup=f"test:{user_id}:{i}:{ago}:{review}") for i in range(n)])
    await db.commit()


async def _reservations(db) -> int:
    return (await db.execute(select(func.count()).select_from(CmEvent).where(CmEvent.key == _clip_start.RESERVED))
            ).scalar_one()


async def test_eleventh_project_of_the_day_is_refused(pg_session, env):
    user, tenant = await _space(pg_session)
    await _reserved(pg_session, user.id, _clip_start.CHAIN_JOBS_DAY_MAX)
    out = await _brick("clip.job.start").run(_ctx(pg_session, tenant, user), {"url": URL})
    assert (out.status, out.reason) == ("skipped", "quota")
    assert store.list_jobs(user.id) == [] and env["resolved"] == [] and await _reservations(pg_session) == 10
    dry = await _brick("clip.job.start").dry_run(_ctx(pg_session, tenant, user), {"url": URL})
    assert (dry.status, dry.reason) == ("skipped", "quota")


async def test_eleventh_unreviewed_project_in_seven_days_is_refused(pg_session, env):
    user, tenant = await _space(pg_session)
    await _reserved(pg_session, user.id, _clip_start.UNREVIEWED_WEEK_MAX, ago=timedelta(days=2), review=False)
    await _reserved(pg_session, user.id, 3, ago=timedelta(days=8), review=False)
    start = _brick("clip.job.start")
    out = await start.run(_ctx(pg_session, tenant, user), {"url": URL, "review": "without"})
    assert (out.status, out.reason) == ("skipped", "quota") and store.list_jobs(user.id) == []
    out = await start.run(_ctx(pg_session, tenant, user), {"url": URL, "review": "with"})
    assert out.status == "ok" and len(store.list_jobs(user.id)) == 1


async def test_third_project_of_the_month_is_refused_by_the_plan(pg_session, env):
    user, tenant = await _space(pg_session)
    plan = await cm_plans.create(pg_session, code="clips", label="Clips", features=["brick.clip.job.start"],
                                 limits={"clip_jobs_month": 2})
    await cm_plans.assign(pg_session, user.id, plan.id)
    await _reserved(pg_session, user.id, 2)
    await _reserved(pg_session, user.id, 3, ago=timedelta(days=35))
    start = _brick("clip.job.start")
    out = await start.run(_ctx(pg_session, tenant, user), {"url": URL})
    assert (out.status, out.reason) == ("skipped", "plan_limit") and out.output["message"].startswith("2 projets")
    assert store.list_jobs(user.id) == [] and env["resolved"] == [] and await _reservations(pg_session) == 5
    dry = await start.dry_run(_ctx(pg_session, tenant, user), {"url": URL})
    assert (dry.status, dry.reason) == ("skipped", "plan_limit")
    await cm_plans.update(pg_session, plan.id, limits={"clip_jobs_month": 3})
    out = await start.run(_ctx(pg_session, tenant, user), {"url": URL})
    assert out.status == "ok" and len(store.list_jobs(user.id)) == 1 and await _reservations(pg_session) == 6


async def test_two_steps_at_the_tenth_project_of_the_day_only_one_passes(pg_session, pg_engine, env):
    user, tenant = await _space(pg_session)
    await _reserved(pg_session, user.id, _clip_start.CHAIN_JOBS_DAY_MAX - 1)
    sessions = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    start = _brick("clip.job.start")
    async with sessions() as one, sessions() as two:
        outs = await asyncio.gather(start.run(_ctx(one, tenant, user, run_id=1), {"url": URL}),
                                    start.run(_ctx(two, tenant, user, run_id=2), {"url": URL}))
    assert sorted((o.status, o.reason or "") for o in outs) == [("ok", ""), ("skipped", "quota")]
    assert len(store.list_jobs(user.id)) == 1 and await _reservations(pg_session) == 10


async def test_replay_with_its_reservation_already_made_creates_one_project(pg_session, env):
    user, tenant = await _space(pg_session)
    await _reserved(pg_session, user.id, _clip_start.CHAIN_JOBS_DAY_MAX - 1)
    await cm_events.emit(pg_session, _clip_start.RESERVED, drawer=(None, user.id), dedup="clip_job:chain/9/1/0",
                         data={"review": True})
    await pg_session.commit()
    out = await _brick("clip.job.start").run(_ctx(pg_session, tenant, user), {"url": URL})
    assert out.status == "ok", out
    assert len(store.list_jobs(user.id)) == 1 and await _reservations(pg_session) == 10


@pytest.mark.parametrize("created", [False, True])
async def test_failed_start_withdraws_the_reservation_only_without_a_project(pg_session, env, monkeypatch, created):
    user, tenant = await _space(pg_session)
    real = jobs.start

    async def broken(db, source, options, owner_user_id, **kw):
        if created:
            await real(db, source, options, owner_user_id, **kw)
        raise RuntimeError("panne")
    monkeypatch.setattr(jobs, "start", broken)
    with pytest.raises(RuntimeError):
        await _brick("clip.job.start").run(_ctx(pg_session, tenant, user), {"url": URL})
    assert len(store.list_jobs(user.id)) == await _reservations(pg_session) == (1 if created else 0)


async def test_link_refused_before_and_after_dns(pg_session, env, monkeypatch):
    user, tenant = await _space(pg_session)
    rule = await _rule(pg_session, user, tenant, [block("clip.job.start", url="{{hook.video_url}}")])
    run = await _hook(pg_session, user, rule, url="https://10.0.0.7/v.mp4")
    (step,) = await steps_of(pg_session, run.id)
    assert (run.status, step.status, step.reason_code) == ("failed", "failed", "url_refused:not_public")

    async def private(url):
        raise safe_fetch.NotPublic("Adresse non publique (refusée)")
    monkeypatch.setattr(safe_fetch, "resolve_public_ip", private)
    out = await _brick("clip.job.start").run(_ctx(pg_session, tenant, user), {"url": "https://intranet.example/v"})
    assert (out.status, out.reason) == ("failed", "url_refused:not_public")
    out = await _brick("clip.job.start").run(_ctx(pg_session, tenant, user), {"url": "http://example.com/v"})
    assert (out.status, out.reason) == ("failed", "url_refused:scheme")
    assert store.list_jobs(user.id) == [] and await _reservations(pg_session) == 0 and env["launched"] == []


async def test_blocked_project_fails_at_once(pg_session, env):
    user, tenant = await _space(pg_session)
    rule = await _rule(pg_session, user, tenant, [block("clip.job.start", url="{{hook.video_url}}"),
                                                  block("clip.job.wait", job="{{steps.1.job.id}}", minutes=360)])
    run = await _hook(pg_session, user, rule)
    (job,) = store.list_jobs(user.id)
    store.patch_job(job["id"], status="error", error="Relais du PC injoignable", heartbeat=store.now())
    run = await _resume(pg_session, run)
    _, wait = await steps_of(pg_session, run.id)
    assert (run.status, wait.status, wait.reason_code) == ("failed", "failed", "clip_blocked:Relais du PC injoignable")


async def test_removed_project_and_project_of_another_person(pg_session, env):
    user, tenant = await _space(pg_session)
    other, _ = await _space(pg_session, "other@example.test")
    rule = await _rule(pg_session, user, tenant, [block("clip.job.start", url="{{hook.video_url}}"),
                                                  block("clip.job.wait", job="{{steps.1.job.id}}", minutes=360)])
    run = await _hook(pg_session, user, rule)
    (job,) = store.list_jobs(user.id)
    store.delete_job(job["id"])
    run = await _resume(pg_session, run)
    _, wait = await steps_of(pg_session, run.id)
    assert (run.status, wait.reason_code) == ("skipped", "removed")

    theirs = store.new_job({"kind": "url", "url": URL}, {}, owner_user_id=other.id)
    out = await _brick("clip.job.wait").run(_ctx(pg_session, tenant, user), {"job": jobs.subject_id(theirs["id"])})
    assert (out.status, out.reason) == ("skipped", "not_found")
    out = await _brick("clip.job.wait").run(_ctx(pg_session, tenant, user), {"job": 12345})
    assert (out.status, out.reason) == ("skipped", "not_found")


async def test_timeout_skips_the_run_with_a_single_notification(pg_session, env, monkeypatch):
    user, tenant = await _space(pg_session)
    rule = await _rule(pg_session, user, tenant, [block("clip.job.start", url="{{hook.video_url}}"),
                                                  block("clip.job.wait", job="{{steps.1.job.id}}", minutes=10)])
    run = await _hook(pg_session, user, rule)
    assert run.status == "waiting"
    later = utcnow() + timedelta(minutes=11)
    monkeypatch.setattr(_clip_wait, "utcnow", lambda: later)
    run = await _resume(pg_session, run)
    _, wait = await steps_of(pg_session, run.id)
    assert (run.status, run.error, wait.status, wait.reason_code) == ("skipped", "timeout", "skipped", "timeout")
    assert env["notified"] == [(user.id, "chain", f"chain:{rule.id}:clip_timeout:{run.id}")]
    assert env["bodies"] == ["The Clip Maker clips were not ready in time: the automation stopped."]


async def test_token_webhook_refused_for_a_rule_that_starts_clip_maker(pg_session, env):
    user, tenant = await _space(pg_session)
    rule = await _rule(pg_session, user, tenant, [block("clip.job.start", url="https://example.com/v")])
    with pytest.raises(HTTPException) as refused:
        await cm_chain_hooks.create(pg_session, tenant, rule.id, "token")
    assert refused.value.status_code == 422 and refused.value.detail["code"] == "signed_required"
    hook, _ = await cm_chain_hooks.create(pg_session, tenant, rule.id, "signed")
    assert hook.mode == "signed"


async def test_clip_bricks_follow_the_clip_app_and_chain_maker_access(pg_session, env):
    user, tenant = await _space(pg_session)
    assert CLIP_KEYS <= set(await cm_chain.open_bricks(pg_session, user))
    rule = await _rule(pg_session, user, tenant, [block("clip.job.start", url="{{hook.video_url}}")])

    await cm_features.set_user(pg_session, user.id, "app_clip", False)
    await pg_session.commit()
    assert not CLIP_KEYS & set(await cm_chain.open_bricks(pg_session, user))
    with pytest.raises(HTTPException) as refused:
        await _rule(pg_session, user, tenant, [block("clip.job.start", url="{{hook.video_url}}")])
    assert refused.value.status_code == 422 and refused.value.detail["code"] == "brick_unavailable"
    await pg_session.rollback()
    for obj in (user, rule):
        await pg_session.refresh(obj)
    run = await _hook(pg_session, user, rule)
    assert (run.status, run.error) == ("skipped", "brick_cut:clip.job.start") and store.list_jobs(user.id) == []

    guest = User(email="guest@example.test", hashed_password="x", name="G", is_active=True)
    pg_session.add(guest)
    await pg_session.flush()
    pg_session.add(UserApp(user_id=guest.id, app="cm"))
    await pg_session.commit()
    with pytest.raises(HTTPException) as refused:
        await cm_chain.require_access(pg_session, guest)
    assert refused.value.status_code == 403 and refused.value.detail["code"] == "chain_forbidden"
