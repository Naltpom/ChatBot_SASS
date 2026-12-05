"""Moteur de Chain Maker (services/cm_chain_engine.py, services/cm_chain_runner.py) : correspondance des événements,
exécution unique, anti-boucle, garde-fous, briques disparues, changées ou coupées, droits relus. Vraie base jetable ;
registre de briques de test."""
import asyncio
import dataclasses
import itertools
import time
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app_admins import make_admin
from src.core.time import utcnow
from src.models.cm import CmGroup, CmGroupAccount, CmGroupShare
from src.models.cm_chain import CmChainRule, CmChainRun, CmChainStep
from src.models.cm_events import CmEvent
from src.models.user import User, UserApp
from src.services import (cm_bricks, cm_chain, cm_chain_engine, cm_chain_runner, cm_events, cm_features, cm_push,
                          cm_tenant)

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

NOTES: list = []
_ids = itertools.count(5000)


async def _trigger_vars(ctx, params, event):
    return {"thing.id": event.subject[1] if event.subject else None, "level": event.data.get("level", 0)}


async def _trigger_filter(ctx, params, event):
    return "level" not in params or event.data.get("level", 0) == params["level"]


async def _make(ctx, params):
    account = params.get("account")
    if account is not None and ctx.tenant.allowed is not None and ("tiktok", account) not in ctx.tenant.allowed:
        return cm_bricks.Outcome("skipped", reason=cm_bricks.Reason.ACCESS_REMOVED)
    mode = params.get("mode", "make")
    if mode == "fail":
        return cm_bricks.Outcome("failed", reason="boom")
    thing = next(_ids)
    key = "test.thing.failed" if mode == "make_failed" else "test.thing.made"
    await cm_events.emit(ctx.db, key, drawer=(ctx.tenant.org_id, ctx.tenant.owner_user_id), subject=("thing", thing),
                         data={"level": params.get("level", 0)})
    return cm_bricks.Outcome("ok", output={"thing.id": thing}, produced=(("thing", thing),))


async def _note(ctx, params):
    NOTES.append(params.get("text"))
    return cm_bricks.Outcome("ok", output={"text": params.get("text")})


async def _level_is(ctx, params):
    return ctx.vars["trigger"]["level"] == params["level"]


async def _dry(ctx, params):
    return cm_bricks.Outcome("ok")


def _brick(key, kind, **fields):
    return cm_bricks.Brick(key=key, kind=kind, version=1, provider="test", label=key, label_en=key, summary=key,
                           summary_en=key, **fields)


LEVEL = {"level": {"type": "integer", "minimum": 0}}
MADE = _brick("test.thing.made", "trigger", params={"type": "object", "properties": LEVEL},
              outputs={"thing.id": "integer", "level": "integer"}, source=cm_bricks.Outbox(),
              evaluate=_trigger_filter, run=_trigger_vars)
FAILED = _brick("test.thing.failed", "trigger", params={"type": "object", "properties": {}},
                outputs={"level": "integer"}, source=cm_bricks.Outbox())
MAKE = _brick("test.thing.make", "action", params={"type": "object", "properties": {
    **LEVEL, "mode": {"type": "string", "enum": ["make", "fail", "make_failed"]},
    "account": {"type": "integer", "x-source": "accounts"}}},
    outputs={"thing.id": "integer"}, effect="write", run=_make, dry_run=_dry)
NOTE = _brick("test.thing.note", "action", params={"type": "object", "properties": {"text": {"type": "string"}}},
              outputs={"text": "text"}, effect="notify", run=_note, dry_run=_dry)
LEVEL_IS = _brick("test.level.is", "condition", params={"type": "object", "required": ["level"], "properties": LEVEL},
                  outputs={}, evaluate=_level_is)


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_SOURCES", {})
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [cm_bricks._declared])
    monkeypatch.setattr(cm_bricks, "_discovered", True)
    monkeypatch.setattr(cm_bricks, "_feature_index", ((), {}))
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    bricks = [MADE, FAILED, MAKE, NOTE, LEVEL_IS]
    cm_bricks.producer(lambda: list(bricks))
    cm_bricks.source("accounts", lambda db, tenant: [])
    NOTES.clear()
    return bricks


@pytest.fixture
def notified(monkeypatch):
    calls = []

    async def fake(db, user_id, key, **kw):
        calls.append({"user_id": user_id, "key": key, **kw})
        return 0
    monkeypatch.setattr(cm_push, "notify_person", fake)
    return calls


async def _user(db, email: str) -> User:
    u = User(email=email, hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    await make_admin(db, u, ("cm",))
    return u


def _block(key, **params):
    return {"key": key, "version": 1, "params": params}


async def _rule(db, user, trigger, steps, conditions=None, title="r"):
    tenant = await cm_tenant.tenant(db, user, None)
    definition = {"trigger": trigger, "steps": steps, "conditions": conditions or []}
    return await cm_chain.create_rule(db, user, tenant, title=title, definition=definition, enabled=True)


async def _emit(db, owner_id, key="test.thing.made", thing=1000, **data):
    await cm_events.emit(db, key, drawer=(None, owner_id), subject=("thing", thing), data=data)
    await db.commit()


async def _runs(db, rule_id=None):
    q = select(CmChainRun).order_by(CmChainRun.id).execution_options(populate_existing=True)
    if rule_id is not None:
        q = q.where(CmChainRun.rule_id == rule_id)
    return list((await db.execute(q)).scalars())


async def _steps(db, run_id):
    return list((await db.execute(select(CmChainStep).where(CmChainStep.run_id == run_id)
                                  .order_by(CmChainStep.idx))).scalars())


async def _fresh(db, rule):
    return await db.get(CmChainRule, rule.id, populate_existing=True)


async def test_two_concurrent_ticks_run_once(pg_engine, pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.made"), [_block("test.thing.note", text="x")])
    await _emit(pg_session, u.id)
    sessions = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with sessions() as one, sessions() as two:
        await asyncio.gather(cm_chain_engine.tick(one), cm_chain_engine.tick(two))
    (run,) = await _runs(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["x"]
    await cm_chain_engine.tick(pg_session)
    assert len(await _runs(pg_session, rule.id)) == 1


async def test_run_keeps_vars_conditions_and_version(pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    conditions = [{"any": [_block("test.level.is", level=3), {"not": _block("test.level.is", level=0)}]}]
    rule = await _rule(pg_session, u, _block("test.thing.made"),
                       [_block("test.thing.note", text="chose {{trigger.thing.id}}"),
                        _block("test.thing.note", text="{{steps.1.text}} !")], conditions)
    t = await cm_tenant.tenant(pg_session, u, None)
    rule = await cm_chain.update_rule(pg_session, u, t, rule.id, definition=rule.definition | {"conditions": [
        {"any": [_block("test.level.is", level=3), {"not": _block("test.level.is", level=1)}]}]})
    await _emit(pg_session, u.id, level=1)
    await _emit(pg_session, u.id, thing=1001, level=3)
    await cm_chain_engine.tick(pg_session)
    skipped, done = await _runs(pg_session, rule.id)
    assert (skipped.status, skipped.error) == ("skipped", cm_chain_runner.CONDITION_FALSE)
    assert done.status == "succeeded" and done.rule_version == 2
    assert NOTES == ["chose 1001", "chose 1001 !"]
    assert done.vars == {"trigger": {"thing.id": 1001, "level": 3},
                         "steps": [{"text": "chose 1001"}, {"text": "chose 1001 !"}]}
    steps = await _steps(pg_session, done.id)
    assert [(s.idx, s.brick_version, s.status) for s in steps] == [(1, 1, "ok"), (2, 1, "ok")]


async def test_index_follows_rule_changes(pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.made", level=1), [_block("test.thing.note", text="x")])
    await _emit(pg_session, u.id, level=2)
    await cm_chain_engine.tick(pg_session)
    assert await _runs(pg_session) == []
    t = await cm_tenant.tenant(pg_session, u, None)
    await cm_chain.update_rule(pg_session, u, t, rule.id, definition=rule.definition | {
        "trigger": _block("test.thing.made", level=2)})
    await _emit(pg_session, u.id, thing=1001, level=2)
    await cm_chain_engine.tick(pg_session)
    assert len(await _runs(pg_session)) == 2


async def test_object_made_by_a_rule_does_not_retrigger_it(pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.failed"), [_block("test.thing.make", mode="make_failed")])
    await _emit(pg_session, u.id, key="test.thing.failed")
    for _ in range(3):
        await cm_chain_engine.tick(pg_session)
    (run,) = await _runs(pg_session, rule.id)
    assert run.status == "succeeded"
    assert (await pg_session.execute(select(func.count()).select_from(CmEvent)
                                     .where(CmEvent.key == "test.thing.failed"))).scalar_one() == 2


async def test_fourth_chained_rule_hits_depth_max(pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    rules = [await _rule(pg_session, u, _block("test.thing.made", level=i), [_block("test.thing.make", level=i + 1)],
                         title=f"r{i}") for i in range(4)]
    await _emit(pg_session, u.id, level=0)
    for _ in range(5):
        await cm_chain_engine.tick(pg_session)
    runs = await _runs(pg_session)
    assert [(r.rule_id, r.depth, r.status, r.error) for r in runs] == [
        (rules[0].id, 0, "succeeded", None), (rules[1].id, 1, "succeeded", None),
        (rules[2].id, 2, "succeeded", None), (rules[3].id, 3, "skipped", "depth_max")]
    assert runs[1].parent_run_id == runs[0].id
    assert await _steps(pg_session, runs[3].id) == []


async def test_failures_in_row_stop_the_rule_once(pg_session, registry, notified, monkeypatch):
    monkeypatch.setattr(cm_chain_runner, "MAX_FAILURES", 3)
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.made"), [_block("test.thing.make", mode="fail")])
    for thing in range(4):
        await _emit(pg_session, u.id, thing=thing)
    await cm_chain_engine.tick(pg_session)
    runs = await _runs(pg_session, rule.id)
    assert [r.status for r in runs] == ["failed"] * 3
    rule = await _fresh(pg_session, rule)
    assert (rule.status, rule.failures_in_row) == ("stopped", 3)
    (note,) = notified
    assert note["key"] == "chain" and note["user_id"] == u.id and note["group"] == f"chain:{rule.id}"
    assert note["data"] == {"rule_id": rule.id, "run_id": runs[-1].id}
    await _emit(pg_session, u.id, thing=9)
    await cm_chain_engine.tick(pg_session)
    assert len(await _runs(pg_session, rule.id)) == 3 and len(notified) == 1


async def test_hourly_cap(pg_session, registry, monkeypatch):
    monkeypatch.setattr(cm_chain_engine, "HOURLY_CAP", 2)
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.made"), [_block("test.thing.note", text="x")])
    for thing in range(3):
        await _emit(pg_session, u.id, thing=thing)
    await cm_chain_engine.tick(pg_session)
    assert [(r.status, r.error) for r in await _runs(pg_session, rule.id)] == [
        ("succeeded", None), ("succeeded", None), ("skipped", "hourly_cap")]
    assert NOTES == ["x", "x"]


async def test_removed_brick_blocks_once_without_resuming(pg_session, registry, notified):
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.made"), [_block("test.thing.note", text="x")])
    registry.remove(NOTE)
    await _emit(pg_session, u.id, thing=1)
    await _emit(pg_session, u.id, thing=2)
    await cm_chain_engine.tick(pg_session)
    (run,) = await _runs(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "brick_missing:test.thing.note")
    (step,) = await _steps(pg_session, run.id)
    assert (step.idx, step.brick_key, step.status, step.reason_code) == (1, "test.thing.note", "skipped",
                                                                         "brick_missing")
    rule = await _fresh(pg_session, rule)
    assert (rule.status, rule.blocked_reason) == ("blocked", "brick_missing:test.thing.note")
    assert len(notified) == 1 and notified[0]["data"] == {"rule_id": rule.id, "run_id": run.id}
    registry.append(NOTE)
    await _emit(pg_session, u.id, thing=3)
    await cm_chain_engine.tick(pg_session)
    assert len(await _runs(pg_session, rule.id)) == 1 and len(notified) == 1
    assert (await _fresh(pg_session, rule)).status == "blocked" and NOTES == []


async def test_new_brick_version_with_migrate(pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.made"), [_block("test.thing.note", text="x")])
    registry[registry.index(NOTE)] = dataclasses.replace(NOTE, version=2, migrate=lambda p, v: {"text": p["text"] * 2})
    await _emit(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await _runs(pg_session, rule.id)
    (step,) = await _steps(pg_session, run.id)
    assert run.status == "succeeded" and step.brick_version == 2 and step.input == {"text": "xx"} and NOTES == ["xx"]


async def test_new_brick_version_without_migrate_blocks(pg_session, registry, notified):
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.made"), [_block("test.thing.note", text="x")])
    registry[registry.index(NOTE)] = dataclasses.replace(NOTE, version=2)
    await _emit(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await _runs(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "brick_outdated:test.thing.note") and NOTES == []
    rule = await _fresh(pg_session, rule)
    assert (rule.status, rule.blocked_reason) == ("blocked", "brick_outdated:test.thing.note")
    assert len(notified) == 1


async def test_cut_trigger_is_muted_and_cut_action_stops_the_run(pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    muted = await _rule(pg_session, u, _block("test.thing.failed"), [_block("test.thing.note", text="x")])
    rule = await _rule(pg_session, u, _block("test.thing.made"),
                       [_block("test.thing.make"), _block("test.thing.note", text="après")])
    await cm_features.set_default(pg_session, "brick.test.thing.failed", False, None)
    await cm_features.set_default(pg_session, "brick.test.thing.make", False, None)
    await _emit(pg_session, u.id, key="test.thing.failed", thing=1)
    await _emit(pg_session, u.id, key="test.thing.failed", thing=2)
    await _emit(pg_session, u.id, thing=3)
    await cm_chain_engine.tick(pg_session)
    await cm_chain_engine.tick(pg_session)
    assert await _runs(pg_session, muted.id) == []
    muted = await _fresh(pg_session, muted)
    assert muted.muted_count == 2 and muted.muted_at is not None and muted.status == "active"
    (run,) = await _runs(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "brick_cut:test.thing.make")
    (step,) = await _steps(pg_session, run.id)
    assert (step.idx, step.status, step.reason_code) == (1, "skipped", "brick_cut")
    assert NOTES == [] and (await _fresh(pg_session, rule)).status == "active"


async def test_access_is_read_again_at_each_run(pg_session, registry):
    owner = await _user(pg_session, "owner@example.test")
    member = await _user(pg_session, "member@example.test")
    group = CmGroup(owner_user_id=owner.id, name="Groupe")
    pg_session.add(group)
    await pg_session.flush()
    link = CmGroupAccount(group_id=group.id, platform="tiktok", account_id=7)
    share = CmGroupShare(group_id=group.id, email=member.email, user_id=member.id, role="editor", status="accepted")
    pg_session.add_all([link, share])
    definition = {"schema_version": 1, "trigger": _block("test.thing.made"), "conditions": [],
                  "steps": [_block("test.thing.make", account=7)]}
    rule = CmChainRule(owner_user_id=owner.id, user_id=member.id, title="partagée", enabled=True, status="active",
                       definition=definition, version=1)
    pg_session.add(rule)
    await pg_session.commit()
    await _emit(pg_session, owner.id, thing=1)
    await cm_chain_engine.tick(pg_session)
    await pg_session.execute(delete(CmGroupAccount).where(CmGroupAccount.id == link.id))
    await _emit(pg_session, owner.id, thing=2)
    await cm_chain_engine.tick(pg_session)
    await pg_session.execute(delete(CmGroupShare).where(CmGroupShare.id == share.id))
    await _emit(pg_session, owner.id, thing=3)
    await cm_chain_engine.tick(pg_session)
    ok, step_removed, drawer_removed = await _runs(pg_session, rule.id)
    assert ok.status == "succeeded"
    assert step_removed.status == "skipped" and step_removed.error == "access_removed"
    (step,) = await _steps(pg_session, step_removed.id)
    assert (step.status, step.reason_code) == ("skipped", "access_removed")
    assert (drawer_removed.status, drawer_removed.error) == ("skipped", "access_removed")
    assert await _steps(pg_session, drawer_removed.id) == []


async def test_poll_source_is_emitted_once_per_period(pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    calls = []

    async def fn(db, since, until):
        calls.append((since, until))
        return [cm_bricks.Emitted("test.thing.polled", (None, u.id), ("thing", 5), {"level": 0}, dedup="poll:5")]
    polled = cm_bricks.Poll(timedelta(minutes=5), fn)
    registry.append(dataclasses.replace(FAILED, key="test.thing.polled", source=polled))
    rule = await _rule(pg_session, u, _block("test.thing.polled"), [_block("test.thing.note", text="x")])
    await cm_chain_engine.tick(pg_session)
    await cm_chain_engine.tick(pg_session)
    assert len(calls) == 1
    (run,) = await _runs(pg_session, rule.id)
    assert run.status == "succeeded"
    (event,) = (await pg_session.execute(select(CmEvent).where(CmEvent.key == "test.thing.polled"))).scalars()
    assert event.dedup == "poll:5" and run.event_id == event.id


async def test_ten_thousand_events_in_less_than_20_s(pg_session, registry):
    u = await _user(pg_session, "a@example.test")
    rule = await _rule(pg_session, u, _block("test.thing.made", level=0), [_block("test.thing.note", text="x")])
    now = utcnow()
    await pg_session.execute(insert(CmEvent), [
        {"key": "test.thing.made", "version": 1, "occurred_at": now, "owner_user_id": u.id, "subject_kind": "thing",
         "subject_id": n, "data": {"level": 0 if n % 200 == 0 else 1}} for n in range(10_000)])
    await pg_session.commit()
    started = time.monotonic()
    await cm_chain_engine.tick(pg_session)
    assert time.monotonic() - started < 20
    assert len(await _runs(pg_session, rule.id)) == 50 and len(NOTES) == 50
    await cm_chain_engine.tick(pg_session)
    assert len(await _runs(pg_session, rule.id)) == 50
