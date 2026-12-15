"""Garde-fous du moteur de Chain Maker (cm/apps/chain/engine.py, cm/apps/chain/runner.py) : tiroirs séparés,
plafond horaire, droits relus, budget du tick, sources scrutées, horloge après une panne, exécutions interrompues,
état d'attente borné, journal expurgé. Vraie base jetable ; registre de briques de test."""
import dataclasses
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, update

from chain_helpers import (MADE, NOTE, NOTES, block, brick, emit_event, make_rule, make_user, runs_of, steps_of,
                           use_bricks)
from src.core.time import utcnow
from src.i18n import LANG
from src.models.cm_chain import CmChainCursor, CmChainRule, CmChainRun
from src.models.cm_events import CmEvent
from src.services import cm_bricks
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import runner as cm_chain_runner
from src.cm.core import features as cm_features
from src.cm.core import tenant as cm_tenant
from src.services.bricks import chain as chain_bricks

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

CHAIN = [b for b in cm_bricks.catalog() if b.provider == "chain"]
EVENTS_SOURCE = cm_bricks.sources()["chain.events"]
POLLS: list = []
POLLS_OWNER: list = []


async def _leaky(ctx, params):
    return cm_bricks.Outcome("ok", output={"headers": {"Cookie": "session=abc", "Accept": "json"}, "code": 200})


async def _polled(db, since, until):
    POLLS.append((since, until))
    return [cm_bricks.Emitted("test.thing.polled", (None, POLLS_OWNER[0]), ("thing", 5), {"level": 0},
                              dedup="poll:5")]


LEAKY = brick("test.thing.leaky", "action", params={"type": "object", "properties": {}},
              outputs={"code": "integer"}, run=_leaky, dry_run=_leaky)
POLLED = brick("test.thing.polled", "trigger", params={"type": "object", "properties": {}},
               outputs={"level": "integer"}, source=cm_bricks.Poll(timedelta(minutes=5), _polled))


@pytest.fixture
def registry(monkeypatch):
    POLLS.clear()
    POLLS_OWNER.clear()
    bricks = use_bricks(monkeypatch, [*CHAIN, MADE, NOTE, LEAKY, POLLED])
    cm_bricks.source("chain.events", EVENTS_SOURCE)
    return bricks


async def _time_passes(db):
    await db.execute(update(CmChainRun).where(CmChainRun.status == "waiting")
                     .values(resume_at=utcnow() - timedelta(seconds=1)))
    await db.commit()


async def _fresh(db, rule):
    return await db.get(CmChainRule, rule.id, populate_existing=True)


async def test_events_of_another_drawer_neither_fire_nor_wake(pg_session, registry):
    a = await make_user(pg_session, "a@example.test")
    b = await make_user(pg_session, "b@example.test")
    rule = await make_rule(pg_session, a, block("test.thing.made"), [
        block("chain.flow.wait_event", event="test.thing.done", same="none", minutes=60),
        block("test.thing.note", text="fin")])
    await emit_event(pg_session, b.id, thing=1)
    await cm_chain_engine.tick(pg_session)
    assert await runs_of(pg_session, rule.id) == []
    await emit_event(pg_session, a.id, thing=2)
    await cm_chain_engine.tick(pg_session)
    await emit_event(pg_session, b.id, key="test.thing.done", thing=3)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and NOTES == []
    await emit_event(pg_session, a.id, key="test.thing.done", thing=4)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["fin"]


async def test_hourly_cap_counts_only_played_runs(pg_session, registry, monkeypatch):
    monkeypatch.setattr(cm_chain_engine, "HOURLY_CAP", 2)
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")],
                           [block("chain.value.compare", value="{{trigger.level}}", op=">=", than=3)])
    for thing in range(3):
        await emit_event(pg_session, u.id, thing=thing, level=1)
    await cm_chain_engine.tick(pg_session)
    for thing in range(3, 6):
        await emit_event(pg_session, u.id, thing=thing, level=5)
    await cm_chain_engine.tick(pg_session)
    assert [(r.status, r.error) for r in await runs_of(pg_session, rule.id)] == [
        ("skipped", "condition_false")] * 3 + [("succeeded", None)] * 2 + [("skipped", "hourly_cap")]
    assert NOTES == ["x", "x"]


async def test_owner_without_app_chain_fires_nothing_and_waiting_run_stops(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [
        block("chain.flow.wait", minutes=30), block("test.thing.note", text="x")])
    await emit_event(pg_session, u.id, thing=1)
    await cm_chain_engine.tick(pg_session)
    await cm_features.set_user(pg_session, u.id, "app_chain", False)
    await emit_event(pg_session, u.id, thing=2)
    await _time_passes(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "access_removed") and NOTES == []


async def test_budget_reached_the_cursor_still_moves_on(pg_session, registry, monkeypatch):
    monkeypatch.setattr(cm_chain_engine, "BATCH", 2)
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=-1))
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")])
    for thing in range(5):
        await emit_event(pg_session, u.id, thing=thing)
    counts = []
    for _ in range(4):
        await cm_chain_engine.tick(pg_session)
        counts.append(len(await runs_of(pg_session, rule.id)))
    assert counts == [2, 4, 5, 5] and len(NOTES) == 5


async def test_poll_window_overlaps_and_dedup_keeps_one_run(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    POLLS_OWNER.append(u.id)
    rule = await make_rule(pg_session, u, block("test.thing.polled"), [block("test.thing.note", text="x")])
    await cm_chain_engine.tick(pg_session)
    first_until = POLLS[0][1]
    cursor = await pg_session.get(CmChainCursor, "poll:test.thing.polled")
    cursor.cursor = (first_until - timedelta(minutes=5)).isoformat()
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    assert len(POLLS) == 2
    assert POLLS[1][0] == first_until - timedelta(minutes=5) - cm_chain_engine.POLL_MARGIN
    assert len((await pg_session.execute(select(CmEvent).where(CmEvent.key == "test.thing.polled"))).all()) == 1
    assert [r.status for r in await runs_of(pg_session, rule.id)] == ["succeeded"]


async def test_clock_catches_up_only_the_last_missed_occurrence(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    now = utcnow()
    at = chain_bricks.local(now - timedelta(minutes=3)).strftime("%H:%M")
    rule = await make_rule(pg_session, u, block("chain.clock.daily", time=at), [block("test.thing.note", text="x")])
    await pg_session.execute(update(CmChainRule).values(updated_at=now - timedelta(days=4)))
    pg_session.add(CmChainCursor(source=cm_chain_engine.CLOCK_CURSOR, cursor=(now - timedelta(days=3)).isoformat(),
                                 updated_at=now))
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["x"]


async def test_interrupted_and_stale_runs_fail_and_count(pg_session, registry, monkeypatch):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")])
    pg_session.add(CmChainRun(rule_id=rule.id, rule_version=1, owner_user_id=u.id, trigger_key="test.thing.made",
                              source_key="event:lost", status="running", started_at=utcnow() - timedelta(hours=2)))
    await pg_session.commit()

    async def broken(*args, **kw):
        raise RuntimeError("worker arrêté")
    monkeypatch.setattr(cm_chain_runner, "execute", broken)
    await emit_event(pg_session, u.id, thing=1)
    await cm_chain_engine.tick(pg_session)
    runs = await runs_of(pg_session, rule.id)
    assert [(r.status, r.error) for r in runs] == [("failed", "internal")] * 2
    assert (await _fresh(pg_session, rule)).failures_in_row == 2


async def test_big_event_data_keeps_the_wait_and_its_timeout(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [
        block("chain.flow.wait_event", event="test.thing.done", minutes=60),
        block("test.thing.note", text="fin {{trigger.thing.id}}")])
    other = await make_rule(pg_session, u, block("test.thing.made"), [
        block("chain.flow.wait_event", event="test.thing.done", minutes=60), block("test.thing.note", text="non")],
        title="délai")
    await emit_event(pg_session, u.id, thing=1, **{f"blob{i}": "x" * 600 for i in range(50)})
    await cm_chain_engine.tick(pg_session)
    run = (await runs_of(pg_session, rule.id))[0]
    assert run.resume_on["at"] == [0] and run.resume_on["wait"]["key"] == "test.thing.done"
    assert run.resume_on["event"]["data"] == cm_chain_runner.TRUNCATED
    await pg_session.execute(update(CmChainRun).where(CmChainRun.rule_id == other.id)
                             .values(resume_at=utcnow() - timedelta(seconds=1)))
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    await emit_event(pg_session, u.id, key="test.thing.done", thing=1)
    await cm_chain_engine.tick(pg_session)
    (done,) = await runs_of(pg_session, rule.id)
    (late,) = await runs_of(pg_session, other.id)
    assert done.status == "succeeded" and NOTES == ["fin 1"]
    assert (late.status, late.error) == ("skipped", "timeout")


async def test_lost_wait_state_fails_without_replaying(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    items = [{"text": "y" * 600} for _ in range(50)]
    rule = await make_rule(pg_session, u, block("test.thing.made"), [
        {**block("chain.flow.for_each", items=items), "steps": [block("test.thing.note", text="x")]},
        block("chain.flow.wait", minutes=5), block("test.thing.note", text="fin")])
    await emit_event(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and run.resume_on["at"] == [1] and len(NOTES) == 50
    await _time_passes(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error) == ("failed", "state_lost") and len(NOTES) == 50


async def test_step_output_is_redacted_in_the_journal(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.leaky")])
    await emit_event(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    (step,) = await steps_of(pg_session, run.id)
    assert step.output == {"headers": {"Cookie": "***", "Accept": "json"}, "code": 200}


async def test_redact_hides_secret_keys():
    value = {"Set-Cookie": "a", "user": {"Bearer": "b", "Private_Key": "c", "passwd": "d", "credentials": ["e"]},
             "list": [{"api_key": "f", "name": "g"}]}
    assert cm_chain_runner.redact(value) == {
        "Set-Cookie": "***", "user": {"Bearer": "***", "Private_Key": "***", "passwd": "***", "credentials": "***"},
        "list": [{"api_key": "***", "name": "g"}]}


async def test_events_source_in_the_reader_language_and_open_bricks_only(pg_session, registry):
    registry[registry.index(MADE)] = dataclasses.replace(MADE, label="Chose faite", label_en="Thing made")
    u = await make_user(pg_session, "a@example.test")
    await cm_features.set_default(pg_session, "brick.test.thing.polled", False, None)
    tenant = await cm_tenant.tenant(pg_session, u, None)
    token = LANG.set("en")
    try:
        english = await cm_bricks.choices_for("chain.events", pg_session, tenant)
    finally:
        LANG.reset(token)
    assert english == [{"value": "test.thing.made", "label": "Thing made"}]
    assert await cm_bricks.choices_for("chain.events", pg_session, tenant) == [
        {"value": "test.thing.made", "label": "Chose faite"}]


async def test_clock_and_wait_dates_are_utc_with_z():
    data = chain_bricks.clock_data(3, datetime(2026, 7, 14, 20))
    assert data == {"rule_id": 3, "at": "2026-07-14T20:00:00Z"}
