"""Moteur de Chain Maker (cm/apps/chain/engine.py, cm/apps/chain/runner.py) : correspondance des événements,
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

from chain_helpers import (LEVEL, MADE, NOTE, NOTES, block, brick, dry, emit_event, make_rule, make_user, runs_of,
                           steps_of, use_bricks)
from src.core.time import utcnow
from src.models.cm import CmGroup, CmGroupAccount, CmGroupShare
from src.models.cm_chain import CmChainRule
from src.models.cm_events import CmEvent
from src.services import cm_bricks, cm_events
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import runner as cm_chain_runner
from src.cm.core import features as cm_features
from src.cm.core import push as cm_push
from src.cm.core import tenant as cm_tenant

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

_ids = itertools.count(5000)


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


async def _level_is(ctx, params):
    return ctx.vars["trigger"]["level"] == params["level"]


FAILED = brick("test.thing.failed", "trigger", params={"type": "object", "properties": {}},
               outputs={"level": "integer"}, source=cm_bricks.Outbox())
MAKE = brick("test.thing.make", "action", params={"type": "object", "properties": {
    **LEVEL, "mode": {"type": "string", "enum": ["make", "fail", "make_failed"]},
    "account": {"type": "integer", "x-source": "accounts"}}},
    outputs={"thing.id": "integer"}, effect="write", run=_make, dry_run=dry)
LEVEL_IS = brick("test.level.is", "condition", params={"type": "object", "required": ["level"], "properties": LEVEL},
                 outputs={}, evaluate=_level_is)


@pytest.fixture
def registry(monkeypatch):
    bricks = use_bricks(monkeypatch, [MADE, FAILED, MAKE, NOTE, LEVEL_IS])
    cm_bricks.source("accounts", lambda db, tenant: [])
    return bricks


@pytest.fixture
def notified(monkeypatch):
    calls = []

    async def fake(db, user_id, key, **kw):
        calls.append({"user_id": user_id, "key": key, **kw})
        return 0
    monkeypatch.setattr(cm_push, "notify_person", fake)
    return calls


async def _fresh(db, rule):
    return await db.get(CmChainRule, rule.id, populate_existing=True)


async def test_two_concurrent_ticks_run_once(pg_engine, pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")])
    await emit_event(pg_session, u.id)
    sessions = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with sessions() as one, sessions() as two:
        await asyncio.gather(cm_chain_engine.tick(one), cm_chain_engine.tick(two))
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["x"]
    await cm_chain_engine.tick(pg_session)
    assert len(await runs_of(pg_session, rule.id)) == 1


async def test_run_keeps_vars_conditions_and_version(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    conditions = [{"any": [block("test.level.is", level=3), {"not": block("test.level.is", level=0)}]}]
    rule = await make_rule(pg_session, u, block("test.thing.made"),
                       [block("test.thing.note", text="chose {{trigger.thing.id}}"),
                        block("test.thing.note", text="{{steps.1.text}} !")], conditions)
    t = await cm_tenant.tenant(pg_session, u, None)
    rule = await cm_chain.update_rule(pg_session, u, t, rule.id, definition=rule.definition | {"conditions": [
        {"any": [block("test.level.is", level=3), {"not": block("test.level.is", level=1)}]}]})
    await emit_event(pg_session, u.id, level=1)
    await emit_event(pg_session, u.id, thing=1001, level=3)
    await cm_chain_engine.tick(pg_session)
    skipped, done = await runs_of(pg_session, rule.id)
    assert (skipped.status, skipped.error) == ("skipped", cm_chain_runner.CONDITION_FALSE)
    assert done.status == "succeeded" and done.rule_version == 2
    assert NOTES == ["chose 1001", "chose 1001 !"]
    assert done.vars == {"trigger": {"thing.id": 1001, "level": 3},
                         "steps": [{"text": "chose 1001"}, {"text": "chose 1001 !"}]}
    steps = await steps_of(pg_session, done.id)
    assert [(s.idx, s.brick_version, s.status) for s in steps] == [(1, 1, "ok"), (2, 1, "ok")]


async def test_index_follows_rule_changes(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made", level=1), [block("test.thing.note", text="x")])
    await emit_event(pg_session, u.id, level=2)
    await cm_chain_engine.tick(pg_session)
    assert await runs_of(pg_session) == []
    t = await cm_tenant.tenant(pg_session, u, None)
    await cm_chain.update_rule(pg_session, u, t, rule.id, definition=rule.definition | {
        "trigger": block("test.thing.made", level=2)})
    await emit_event(pg_session, u.id, thing=1001, level=2)
    await cm_chain_engine.tick(pg_session)
    assert len(await runs_of(pg_session)) == 2


async def test_object_made_by_a_rule_does_not_retrigger_it(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.failed"), [block("test.thing.make", mode="make_failed")])
    await emit_event(pg_session, u.id, key="test.thing.failed")
    for _ in range(3):
        await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded"
    assert (await pg_session.execute(select(func.count()).select_from(CmEvent)
                                     .where(CmEvent.key == "test.thing.failed"))).scalar_one() == 2


async def test_fourth_chained_rule_hits_depth_max(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rules = [await make_rule(pg_session, u, block("test.thing.made", level=i), [block("test.thing.make", level=i + 1)],
                         title=f"r{i}") for i in range(4)]
    await emit_event(pg_session, u.id, level=0)
    for _ in range(5):
        await cm_chain_engine.tick(pg_session)
    runs = await runs_of(pg_session)
    assert [(r.rule_id, r.depth, r.status, r.error) for r in runs] == [
        (rules[0].id, 0, "succeeded", None), (rules[1].id, 1, "succeeded", None),
        (rules[2].id, 2, "succeeded", None), (rules[3].id, 3, "skipped", "depth_max")]
    assert runs[1].parent_run_id == runs[0].id
    assert await steps_of(pg_session, runs[3].id) == []


async def test_failures_in_row_stop_the_rule_once(pg_session, registry, notified, monkeypatch):
    monkeypatch.setattr(cm_chain_runner, "MAX_FAILURES", 3)
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.make", mode="fail")])
    for thing in range(4):
        await emit_event(pg_session, u.id, thing=thing)
    await cm_chain_engine.tick(pg_session)
    runs = await runs_of(pg_session, rule.id)
    assert [r.status for r in runs] == ["failed"] * 3
    rule = await _fresh(pg_session, rule)
    assert (rule.status, rule.failures_in_row) == ("stopped", 3)
    (note,) = notified
    assert note["key"] == "chain" and note["user_id"] == u.id and note["group"] == f"chain:{rule.id}"
    assert note["data"] == {"rule_id": rule.id, "run_id": runs[-1].id}
    await emit_event(pg_session, u.id, thing=9)
    await cm_chain_engine.tick(pg_session)
    assert len(await runs_of(pg_session, rule.id)) == 3 and len(notified) == 1


async def test_hourly_cap(pg_session, registry, monkeypatch):
    monkeypatch.setattr(cm_chain_engine, "HOURLY_CAP", 2)
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")])
    for thing in range(3):
        await emit_event(pg_session, u.id, thing=thing)
    await cm_chain_engine.tick(pg_session)
    assert [(r.status, r.error) for r in await runs_of(pg_session, rule.id)] == [
        ("succeeded", None), ("succeeded", None), ("skipped", "hourly_cap")]
    assert NOTES == ["x", "x"]


async def test_removed_brick_blocks_once_without_resuming(pg_session, registry, notified):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")])
    registry.remove(NOTE)
    await emit_event(pg_session, u.id, thing=1)
    await emit_event(pg_session, u.id, thing=2)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "brick_missing:test.thing.note")
    (step,) = await steps_of(pg_session, run.id)
    assert (step.idx, step.brick_key, step.status, step.reason_code) == (1, "test.thing.note", "skipped",
                                                                         "brick_missing")
    rule = await _fresh(pg_session, rule)
    assert (rule.status, rule.blocked_reason) == ("blocked", "brick_missing:test.thing.note")
    assert len(notified) == 1 and notified[0]["data"] == {"rule_id": rule.id, "run_id": run.id}
    registry.append(NOTE)
    await emit_event(pg_session, u.id, thing=3)
    await cm_chain_engine.tick(pg_session)
    assert len(await runs_of(pg_session, rule.id)) == 1 and len(notified) == 1
    assert (await _fresh(pg_session, rule)).status == "blocked" and NOTES == []


async def test_new_brick_version_with_migrate(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")])
    registry[registry.index(NOTE)] = dataclasses.replace(NOTE, version=2, migrate=lambda p, v: {"text": p["text"] * 2})
    await emit_event(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    (step,) = await steps_of(pg_session, run.id)
    assert run.status == "succeeded" and step.brick_version == 2 and step.input == {"text": "xx"} and NOTES == ["xx"]


async def test_new_brick_version_without_migrate_blocks(pg_session, registry, notified):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")])
    registry[registry.index(NOTE)] = dataclasses.replace(NOTE, version=2)
    await emit_event(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "brick_outdated:test.thing.note") and NOTES == []
    rule = await _fresh(pg_session, rule)
    assert (rule.status, rule.blocked_reason) == ("blocked", "brick_outdated:test.thing.note")
    assert len(notified) == 1


async def test_cut_trigger_is_muted_and_cut_action_stops_the_run(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    muted = await make_rule(pg_session, u, block("test.thing.failed"), [block("test.thing.note", text="x")])
    rule = await make_rule(pg_session, u, block("test.thing.made"),
                       [block("test.thing.make"), block("test.thing.note", text="après")])
    await cm_features.set_default(pg_session, "brick.test.thing.failed", False, None)
    await cm_features.set_default(pg_session, "brick.test.thing.make", False, None)
    await emit_event(pg_session, u.id, key="test.thing.failed", thing=1)
    await emit_event(pg_session, u.id, key="test.thing.failed", thing=2)
    await emit_event(pg_session, u.id, thing=3)
    await cm_chain_engine.tick(pg_session)
    await cm_chain_engine.tick(pg_session)
    assert await runs_of(pg_session, muted.id) == []
    muted = await _fresh(pg_session, muted)
    assert muted.muted_count == 2 and muted.muted_at is not None and muted.status == "active"
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "brick_cut:test.thing.make")
    (step,) = await steps_of(pg_session, run.id)
    assert (step.idx, step.status, step.reason_code) == (1, "skipped", "brick_cut")
    assert NOTES == [] and (await _fresh(pg_session, rule)).status == "active"


async def test_access_is_read_again_at_each_run(pg_session, registry):
    owner = await make_user(pg_session, "owner@example.test")
    member = await make_user(pg_session, "member@example.test")
    group = CmGroup(owner_user_id=owner.id, name="Groupe")
    pg_session.add(group)
    await pg_session.flush()
    link = CmGroupAccount(group_id=group.id, platform="tiktok", account_id=7)
    share = CmGroupShare(group_id=group.id, email=member.email, user_id=member.id, role="editor", status="accepted")
    pg_session.add_all([link, share])
    definition = {"schema_version": 1, "trigger": block("test.thing.made"), "conditions": [],
                  "steps": [block("test.thing.make", account=7)]}
    rule = CmChainRule(owner_user_id=owner.id, user_id=member.id, title="partagée", enabled=True, status="active",
                       definition=definition, version=1)
    pg_session.add(rule)
    await pg_session.commit()
    await emit_event(pg_session, owner.id, thing=1)
    await cm_chain_engine.tick(pg_session)
    await pg_session.execute(delete(CmGroupAccount).where(CmGroupAccount.id == link.id))
    await emit_event(pg_session, owner.id, thing=2)
    await cm_chain_engine.tick(pg_session)
    await pg_session.execute(delete(CmGroupShare).where(CmGroupShare.id == share.id))
    await emit_event(pg_session, owner.id, thing=3)
    await cm_chain_engine.tick(pg_session)
    ok, step_removed, drawer_removed = await runs_of(pg_session, rule.id)
    assert ok.status == "succeeded"
    assert step_removed.status == "skipped" and step_removed.error == "access_removed"
    (step,) = await steps_of(pg_session, step_removed.id)
    assert (step.status, step.reason_code) == ("skipped", "access_removed")
    assert (drawer_removed.status, drawer_removed.error) == ("skipped", "access_removed")
    assert await steps_of(pg_session, drawer_removed.id) == []


async def test_poll_source_is_emitted_once_per_period(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    calls = []

    async def fn(db, since, until):
        calls.append((since, until))
        return [cm_bricks.Emitted("test.thing.polled", (None, u.id), ("thing", 5), {"level": 0}, dedup="poll:5")]
    polled = cm_bricks.Poll(timedelta(minutes=5), fn)
    registry.append(dataclasses.replace(FAILED, key="test.thing.polled", source=polled))
    rule = await make_rule(pg_session, u, block("test.thing.polled"), [block("test.thing.note", text="x")])
    await cm_chain_engine.tick(pg_session)
    await cm_chain_engine.tick(pg_session)
    assert len(calls) == 1
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded"
    (event,) = (await pg_session.execute(select(CmEvent).where(CmEvent.key == "test.thing.polled"))).scalars()
    assert event.dedup == "poll:5" and run.event_id == event.id


async def test_ten_thousand_events_in_less_than_20_s(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made", level=0), [block("test.thing.note", text="x")])
    now = utcnow()
    await pg_session.execute(insert(CmEvent), [
        {"key": "test.thing.made", "version": 1, "occurred_at": now, "owner_user_id": u.id, "subject_kind": "thing",
         "subject_id": n, "data": {"level": 0 if n % 200 == 0 else 1}} for n in range(10_000)])
    await pg_session.commit()
    started = time.monotonic()
    await cm_chain_engine.tick(pg_session)
    assert time.monotonic() - started < 20
    assert len(await runs_of(pg_session, rule.id)) == 50 and len(NOTES) == 50
    await cm_chain_engine.tick(pg_session)
    assert len(await runs_of(pg_session, rule.id)) == 50
