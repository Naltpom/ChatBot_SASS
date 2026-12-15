"""Plafonds du plan dans Chain Maker (cm/apps/chain/limits.py) : règles à la création (site et routine),
exécutions du mois civil de Paris par le tick et par un webhook, compte en SQL sans Redis, verrou par personne,
exécutions gardées à la suppression d'une règle (annulations comptées seulement si dues à la suppression), ignorées,
closes puis effacées après le mois civil précédent par le balayage. Vraie base jetable ; briques de test."""
import asyncio
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import MADE, NOTE, NOTES, block, emit_event, make_rule, make_user, runs_of, use_bricks
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm_chain import CmChainRule, CmChainRun, CmChainStep
from src.models.cm_events import CmEvent
from src.services import cm_bricks, cm_plans, rate_limit
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import limits as cm_chain_limits
from src.cm.apps.chain import runner as cm_chain_runner
from src.cm.core import features as cm_features
from src.cm.core import tenant as cm_tenant
from src.services.bricks import chain as chain_bricks

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

SERVICE = "jeton-de-service-plans"
BRICKS = ["brick.test.thing.made", "brick.test.thing.note"]


@pytest.fixture
def registry(monkeypatch):
    return use_bricks(monkeypatch, [MADE, NOTE])


async def _holder(db, email="titulaire@example.test", **limits):
    user = await make_user(db, email)
    plan = await cm_plans.create(db, code=email.split("@")[0], label="10 €", price_cents=1000, features=BRICKS,
                                 limits=limits)
    await cm_plans.assign(db, user.id, plan.id)
    return user


async def _played(db, user_id, n, rule_id=None, at=None, statuses=chain_bricks.COUNTED, prefix="seed"):
    """`n` exécutions de la personne, en un seul INSERT, réparties sur `statuses`."""
    at = at or utcnow()
    await db.execute(CmChainRun.__table__.insert(), [
        {"rule_id": rule_id, "rule_version": 1, "owner_user_id": user_id, "trigger_key": "test.thing.made",
         "source_key": f"{prefix}:{i}", "depth": 0, "status": statuses[i % len(statuses)], "vars": {},
         "started_at": at} for i in range(n)])
    await db.commit()


async def _last_event(db) -> CmEvent:
    return (await db.execute(select(CmEvent).order_by(CmEvent.id.desc()).limit(1))).scalar_one()


async def test_sixth_rule_is_refused_then_allowed_again_after_a_deletion(pg_session, registry):
    db = pg_session
    user = await _holder(db, chain_rules=5)
    tenant = await cm_tenant.tenant(db, user, None)
    rules = [await make_rule(db, user, block("test.thing.made"), [block("test.thing.note", text=str(i))])
             for i in range(5)]
    definition = {"trigger": block("test.thing.made"), "steps": [block("test.thing.note", text="6")]}
    for via in ("site", "app", "routine"):
        with pytest.raises(HTTPException) as e:
            await cm_chain.create_rule(db, user, tenant, title="6", definition=definition, via=via)
        assert e.value.status_code == 403
        assert e.value.detail["code"] == "plan_limit" and e.value.detail["limit"] == 5 and e.value.detail["message"]
    plan = await cm_features.user_plan(db, user.id)
    await cm_plans.update(db, plan.id, limits={"chain_rules": 3})
    assert len(await cm_chain.list_rules(db, tenant)) == 5                   # au-delà du plafond : gardées
    await cm_chain.update_rule(db, user, tenant, rules[0].id, title="renommée")
    await cm_plans.update(db, plan.id, limits={"chain_rules": 5})
    await cm_chain.delete_rule(db, tenant, rules[0].id)
    made = await cm_chain.create_rule(db, user, tenant, title="6", definition=definition)
    assert made.id is not None and len(await cm_chain.list_rules(db, tenant)) == 5


async def test_rule_limit_answers_403_on_the_site_and_routine_routes(pg_session, registry, monkeypatch):
    db = pg_session

    async def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "titulaire@example.test")
    try:
        user = await _holder(db, chain_rules=1)
        await db.commit()
        body = {"title": "r", "definition": {"trigger": block("test.thing.made"), "conditions": [],
                                             "steps": [block("test.thing.note", text="x")]}}
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test",
                                     headers={"X-Chapote-App": "cm"}) as c:
            c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
            assert (await c.post("/api/cm/chain/rules", json=body)).status_code == 201
            r = await c.post("/api/cm/chain/rules", json=body)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "plan_limit" and r.json()["detail"]["limit"] == 1
        async with httpx.AsyncClient(transport=transport, base_url="http://test",
                                     headers={"X-Chapote-App": "cm", "Authorization": f"Bearer {SERVICE}"}) as c:
            r = await c.post("/api/cm/routine/automations", json=body)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "plan_limit"
    finally:
        app.dependency_overrides.pop(get_db, None)


async def test_run_beyond_the_monthly_cap_is_skipped_by_the_tick_and_by_a_webhook(pg_session, registry, monkeypatch):
    db = pg_session
    user = await _holder(db, chain_runs_month=300)
    rule = await make_rule(db, user, block("test.thing.made"), [block("test.thing.note", text="x")])
    await _played(db, user.id, 300)
    other = await make_rule(db, user, block("test.thing.made", level=99), [block("test.thing.note", text="y")])
    await _played(db, user.id, 20, rule_id=other.id, statuses=("skipped", "cancelled"), prefix="skipped")
    await _played(db, user.id, 20, at=cm_chain_limits.month_start() - timedelta(hours=1), prefix="before")
    assert await cm_chain_limits.runs_month(db, user.id) == 300
    await emit_event(db, user.id, thing=1)
    await cm_chain_engine.tick(db)
    (run,) = await runs_of(db, rule.id)
    assert (run.status, run.error) == ("skipped", "plan_limit") and NOTES == []

    await emit_event(db, user.id, thing=2)
    rule = await db.get(CmChainRule, rule.id)
    run_id, error = await cm_chain_engine.admit(db, rule, await _last_event(db), 0)
    await db.commit()
    assert run_id is not None and error == "plan_limit"

    nextmonth = cm_chain_limits.month_start() + timedelta(days=40)
    monkeypatch.setattr(cm_chain_limits, "utcnow", lambda: nextmonth)
    await emit_event(db, user.id, thing=3)
    await cm_chain_engine.tick(db)
    assert [(r.status, r.error) for r in await runs_of(db, rule.id)] == [
        ("skipped", "plan_limit"), ("skipped", "plan_limit"), ("succeeded", None)]
    assert NOTES == ["x"]


async def test_same_decision_without_redis_and_nothing_reserved_when_the_count_fails(pg_session, registry,
                                                                                    monkeypatch):
    db = pg_session
    user = await _holder(db, chain_runs_month=2)
    rule = await make_rule(db, user, block("test.thing.made"), [block("test.thing.note", text="x")])
    rule_id = rule.id
    await _played(db, user.id, 2)

    def no_redis():
        raise ConnectionError("Redis indisponible")
    monkeypatch.setattr(rate_limit, "_get_redis", no_redis)
    ref = cm_chain_engine._ref(rule, rule.definition["trigger"])
    await emit_event(db, user.id, thing=1)
    _, error = await cm_chain_engine.reserve(db, ref, await _last_event(db), 0)
    await db.commit()
    assert error == "plan_limit"

    async def broken(*args, **kw):
        raise RuntimeError("compte impossible")
    monkeypatch.setattr(cm_chain_limits, "runs_month", broken)
    await emit_event(db, user.id, thing=2)
    with pytest.raises(RuntimeError):
        await cm_chain_engine.reserve(db, ref, await _last_event(db), 0)
    await db.rollback()
    assert len(await runs_of(db, rule_id)) == 1


async def test_two_reservations_at_the_cap_minus_one_play_only_one(pg_session, pg_engine, registry):
    db = pg_session
    user = await _holder(db, chain_runs_month=3)
    rule = await make_rule(db, user, block("test.thing.made"), [block("test.thing.note", text="x")])
    await _played(db, user.id, 2)
    await emit_event(db, user.id, thing=1)
    first = await _last_event(db)
    await emit_event(db, user.id, thing=2)
    second = await _last_event(db)
    ref = cm_chain_engine._ref(rule, rule.definition["trigger"])
    sessions = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    async def reserve(session, row):
        out = await cm_chain_engine.reserve(session, ref, row, 0)
        await asyncio.sleep(0.3)
        await session.commit()
        return out[1]

    async with sessions() as one, sessions() as two:
        errors = await asyncio.gather(reserve(one, first), reserve(two, second))
    assert sorted(e or "" for e in errors) == ["", "plan_limit"]
    assert await cm_chain_limits.runs_month(db, user.id) == 3


async def test_deleted_rule_keeps_its_runs_counted_and_cancels_its_waits(pg_session, registry):
    db = pg_session
    user = await _holder(db, chain_runs_month=10)
    tenant = await cm_tenant.tenant(db, user, None)
    rule = await make_rule(db, user, block("test.thing.made"), [block("test.thing.note", text="x")])
    await _played(db, user.id, 3, rule_id=rule.id, statuses=("succeeded", "failed"))
    await _played(db, user.id, 1, rule_id=rule.id, statuses=("waiting",), prefix="wait")
    await _played(db, user.id, 2, rule_id=rule.id, statuses=("cancelled",), prefix="stopped")  # règle arrêtée avant
    assert await cm_chain_limits.runs_month(db, user.id) == 4
    await cm_chain.delete_rule(db, tenant, rule.id)
    runs = await runs_of(db)
    assert [r.rule_id for r in runs] == [None] * 6
    assert sorted((r.status, r.error or "") for r in runs) == [
        ("cancelled", ""), ("cancelled", ""), ("cancelled", "rule_deleted"), ("failed", ""), ("succeeded", ""),
        ("succeeded", "")]
    assert all(r.finished_at is not None for r in runs if r.error == "rule_deleted")
    assert await cm_chain_limits.runs_month(db, user.id) == 4
    assert await cm_chain_limits.runs_month_by_user(db, [user.id]) == {user.id: 4}


async def test_runs_without_a_rule_are_ignored_by_tick_resumes_sweep_and_routes(pg_session, registry):
    db = pg_session
    user = await make_user(db, "a@example.test")
    tenant = await cm_tenant.tenant(db, user, None)
    rule = await make_rule(db, user, block("test.thing.made"), [block("test.thing.note", text="x")])
    old = utcnow() - timedelta(hours=3)
    db.add_all([
        CmChainRun(rule_id=None, rule_version=1, owner_user_id=user.id, trigger_key="test.thing.made",
                   source_key="orphan:wait", status="waiting", resume_at=old, vars={},
                   resume_on={"at": [0], "wait": {"key": "test.thing.made", "since": old.isoformat()}}),
        CmChainRun(rule_id=None, rule_version=1, owner_user_id=user.id, trigger_key="test.thing.made",
                   source_key="orphan:running", status="running", started_at=old, vars={}),
        CmChainRun(rule_id=None, rule_version=1, owner_user_id=user.id, trigger_key="test.thing.made",
                   source_key="orphan:fresh", status="running", vars={})])
    await db.commit()
    await emit_event(db, user.id, thing=1)
    await cm_chain_engine.tick(db)
    orphans = {r.source_key: r for r in await runs_of(db) if r.rule_id is None}
    # Ni reprise due, ni événement attendu : le balayage la clôt comme la suppression de sa règle.
    assert (orphans["orphan:wait"].status, orphans["orphan:wait"].error) == ("cancelled", "rule_deleted")
    assert (orphans["orphan:running"].status, orphans["orphan:running"].error) == ("failed", "internal")
    assert [(r.status, r.error) for r in await runs_of(db, rule.id)] == [("succeeded", None)] and NOTES == ["x"]
    assert [r.id for r in await cm_chain.runs(db, tenant, rule.id)] == [r.id for r in await runs_of(db, rule.id)]
    with pytest.raises(HTTPException) as e:
        await cm_chain.get_run(db, tenant, orphans["orphan:wait"].id)
    assert e.value.status_code == 404 and e.value.detail["code"] == "run_not_found"
    event = cm_bricks.Emitted("test.thing.made", (None, user.id))
    status = await cm_chain_runner.execute(db, orphans["orphan:fresh"], event, {}, cm_chain.open_bricks)
    assert status == "cancelled" and orphans["orphan:fresh"].error == "rule_deleted"
    assert (await db.execute(select(func.count()).select_from(CmChainRun))).scalar_one() == 4


async def test_sweep_erases_runs_without_a_rule_older_than_the_previous_month(pg_session, registry):
    db = pg_session
    user = await make_user(db, "a@example.test")
    rule = await make_rule(db, user, block("test.thing.made"), [block("test.thing.note", text="x")])
    now = utcnow()
    this_month = cm_chain_limits.month_start(now)
    previous = cm_chain_limits.month_start(this_month - timedelta(days=1))
    await _played(db, user.id, 2, at=previous - timedelta(days=1), statuses=("succeeded", "cancelled"), prefix="old")
    await _played(db, user.id, 1, at=previous + timedelta(hours=1), prefix="previous")
    await _played(db, user.id, 1, rule_id=rule.id, at=previous - timedelta(days=1), prefix="kept")
    old = [r.id for r in await runs_of(db) if r.source_key.startswith("old:")]
    db.add_all([CmChainStep(run_id=run_id, idx=0, brick_key=NOTE.key, brick_version=1, status="ok",
                            input={"text": "secret"}, output={"text": "secret"}) for run_id in old])
    await db.commit()
    await cm_chain_engine._sweep(db, now)
    assert sorted(r.source_key for r in await runs_of(db)) == ["kept:0", "previous:0"]
    left = (await db.execute(select(func.count()).select_from(CmChainStep).where(CmChainStep.run_id.in_(old))))
    assert left.scalar_one() == 0


async def test_failed_run_of_a_rule_deleted_meanwhile_counts_nothing(pg_session, registry):
    db = pg_session
    user = await make_user(db, "a@example.test")
    tenant = await cm_tenant.tenant(db, user, None)
    rule = await make_rule(db, user, block("test.thing.made"), [block("test.thing.note", text="x")])
    await _played(db, user.id, 1, rule_id=rule.id, statuses=("running",))
    run = (await runs_of(db))[0]
    gone = SimpleNamespace(id=rule.id, user_id=rule.user_id, owner_user_id=rule.owner_user_id, title=rule.title)
    await cm_chain.delete_rule(db, tenant, rule.id)
    await cm_chain_runner.count_run(db, gone, "failed", run.id)
    assert (await db.execute(select(func.count()).select_from(CmChainRule))).scalar_one() == 0
