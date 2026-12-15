"""Blocs de contrôle de Chain Maker (services/bricks/chain.py, reprise dans cm_chain_runner et cm_chain_engine) :
attente et reprise, événement attendu, si / sinon, boucle, plafond par jour, horloge, notifications. Vraie base
jetable ; registre de test avec les briques `chain`."""
import json
import secrets
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from src.core.time import utcnow
from src.i18n import tr, trf
from src.models.cm_chain import CmChainCursor, CmChainRule, CmChainRun
from src.models.cm_mobile import CmMobileDevice
from src.models.cm_notifications import CmNotification
from src.services import cm_bricks
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import runner as cm_chain_runner
from src.cm.core import notif_email as cm_notif_email
from src.cm.core import push as cm_push
from src.services.bricks import chain as chain_bricks

from chain_helpers import MADE, NOTE, NOTES, block, brick, emit_event, make_rule, make_user, runs_of, steps_of, use_bricks
from src.core.config import settings

CHAIN = [b for b in cm_bricks.catalog() if b.provider == "chain"]
STATUS: dict[int, str] = {}
RETRIES: dict[int, int] = {}


async def _target_vars(ctx, params, event):
    return {"target.id": event.subject[1], "target.status": STATUS.get(event.subject[1])}


async def _retry(ctx, params):
    target = ctx.vars["trigger"]["target.id"]
    RETRIES[target] = RETRIES.get(target, 0) + 1
    return cm_bricks.Outcome("ok", output={"target.id": target})


async def _dry(ctx, params):
    return cm_bricks.Outcome("ok")


TARGET_FAILED = brick("test.target.failed", "trigger", params={"type": "object", "properties": {}},
                       outputs={"target.id": "integer", "target.status": "text"}, source=cm_bricks.Outbox(),
                       run=_target_vars)
RETRY = brick("test.target.retry", "action", params={"type": "object", "properties": {}},
               outputs={"target.id": "integer"}, effect="write", run=_retry, dry_run=_dry)


@pytest.fixture
def registry(monkeypatch):
    bricks = use_bricks(monkeypatch, [*CHAIN, MADE, NOTE, TARGET_FAILED, RETRY])
    cm_bricks.source("members", chain_bricks.members)
    STATUS.clear()
    RETRIES.clear()
    return bricks


@pytest.fixture
def cmenv(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")


@pytest.fixture
def mails(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(cm_notif_email, "send_account_email",
                        lambda to, subject, text, **kw: sent.append({"to": to, "subject": subject, "text": text}))
    return sent


@pytest.fixture
def expo(monkeypatch):
    sent: list[dict] = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        sent.extend(body)
        return httpx.Response(200, json={"data": [{"status": "ok"} for _ in body]})
    monkeypatch.setattr(cm_push, "_transport", httpx.MockTransport(handler))
    return sent


@pytest.fixture
def notified(monkeypatch):
    calls = []
    real = cm_push.notify_person

    async def spy(db, user_id, key, **kw):
        calls.append({"user_id": user_id, "key": key, **kw})
        return await real(db, user_id, key, **kw)
    monkeypatch.setattr(cm_push, "notify_person", spy)
    return calls


def _flow(key, children=None, **params):
    return {**block(key, **params), **(children or {})}


async def _time_passes(db):
    await db.execute(update(CmChainRun).where(CmChainRun.status == "waiting")
                     .values(resume_at=utcnow() - timedelta(seconds=1)))
    await db.commit()


async def _raw_rule(db, user, definition):
    rule = CmChainRule(owner_user_id=user.id, user_id=user.id, title="brute", enabled=True, status="active",
                       definition={"schema_version": 1, "conditions": [], **definition}, version=1)
    db.add(rule)
    await db.commit()
    return rule


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retry_wait_then_notify_if_still_failed(pg_session, registry, cmenv, mails, expo, notified):
    u = await make_user(pg_session, "a@example.test")
    pg_session.add(CmMobileDevice(user_id=u.id, token_hash=secrets.token_hex(32),
                                  push_token="ExponentPushToken[aaaaaaaaaaaa]"))
    rule = await make_rule(pg_session, u, block("test.target.failed"), [
        block("test.target.retry"), block("chain.flow.wait", minutes=30),
        _flow("chain.flow.if", {"then": [block("chain.notify.me", text="Toujours en échec")]},
              value="{{trigger.target.status}}", op="=", than="failed")])
    STATUS.update({1: "failed", 2: "failed"})
    await emit_event(pg_session, u.id, key="test.target.failed", thing=1)
    await emit_event(pg_session, u.id, key="test.target.failed", thing=2)
    await cm_chain_engine.tick(pg_session)
    still, fixed = await runs_of(pg_session, rule.id)
    assert (still.status, fixed.status) == ("waiting", "waiting") and RETRIES == {1: 1, 2: 1}
    assert abs(still.resume_at - still.started_at - timedelta(minutes=30)) < timedelta(seconds=30)
    assert [(s.idx, s.brick_key, s.status) for s in await steps_of(pg_session, still.id)] == [
        (1, "test.target.retry", "ok"), (2, "chain.flow.wait", "waiting")]
    await cm_chain_engine.tick(pg_session)
    assert [r.status for r in await runs_of(pg_session, rule.id)] == ["waiting", "waiting"] and notified == []

    STATUS[2] = "published"
    await _time_passes(pg_session)
    await cm_chain_engine.tick(pg_session)
    still, fixed = await runs_of(pg_session, rule.id)
    assert (still.status, fixed.status) == ("succeeded", "succeeded") and RETRIES == {1: 1, 2: 1}
    assert [(s.idx, s.brick_key, s.status) for s in await steps_of(pg_session, still.id)] == [
        (1, "test.target.retry", "ok"), (2, "chain.flow.wait", "ok"), (3, "chain.flow.if", "ok"),
        (4, "chain.notify.me", "ok")]
    assert [s.brick_key for s in await steps_of(pg_session, fixed.id)] == [
        "test.target.retry", "chain.flow.wait", "chain.flow.if"]
    (call,) = notified
    assert call["user_id"] == u.id and call["group"] == f"chain:{rule.id}"
    assert call["data"] == {"rule_id": rule.id, "run_id": still.id} and call["link"] == f"/chain/{rule.id}"
    (bell,) = (await pg_session.execute(select(CmNotification).where(CmNotification.user_id == u.id))).scalars()
    assert bell.kind == "chain" and bell.data["run_id"] == still.id and bell.body == "Toujours en échec"
    assert [m["data"]["type"] for m in expo] == ["chain"] and len(mails) == 1
    await _time_passes(pg_session)
    await cm_chain_engine.tick(pg_session)
    assert RETRIES == {1: 1, 2: 1} and len(notified) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_wait_event_resumes_on_the_correlated_event(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [
        block("chain.flow.wait_event", event="test.thing.done", same="subject", minutes=60),
        block("test.thing.note", text="fini {{steps.1.subject.id}}")])
    await emit_event(pg_session, u.id, thing=1)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and run.resume_on["wait"]["key"] == "test.thing.done"
    await emit_event(pg_session, u.id, key="test.thing.done", thing=2)
    await cm_chain_engine.tick(pg_session)
    assert (await runs_of(pg_session, rule.id))[0].status == "waiting" and NOTES == []
    await emit_event(pg_session, u.id, key="test.thing.done", thing=1)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["fini 1"] and run.resume_on is None
    wait, note = await steps_of(pg_session, run.id)
    assert wait.status == "ok" and wait.output["subject.id"] == 1 and note.status == "ok"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_wait_event_timeout(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [
        block("chain.flow.wait_event", event="test.thing.done", minutes=60), block("test.thing.note", text="x")])
    await emit_event(pg_session, u.id, thing=1)
    await cm_chain_engine.tick(pg_session)
    await _time_passes(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "timeout") and run.finished_at is not None and NOTES == []
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.reason_code) == ("skipped", "timeout")
    await emit_event(pg_session, u.id, key="test.thing.done", thing=1)
    await cm_chain_engine.tick(pg_session)
    assert (await runs_of(pg_session, rule.id))[0].status == "skipped" and NOTES == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_if_else_and_stop(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [
        _flow("chain.flow.if", {"then": [block("test.thing.note", text="haut")],
                                "else": [block("test.thing.note", text="bas"), block("chain.flow.stop")]},
              value="{{trigger.level}}", op=">=", than="2"),
        block("test.thing.note", text="fin {{steps.1.result}}")])
    await emit_event(pg_session, u.id, thing=1, level=3)
    await emit_event(pg_session, u.id, thing=2, level=1)
    await cm_chain_engine.tick(pg_session)
    high, low = await runs_of(pg_session, rule.id)
    assert (high.status, low.status) == ("succeeded", "succeeded")
    assert NOTES == ["haut", "fin True", "bas"]
    assert [(s.idx, s.brick_key) for s in await steps_of(pg_session, low.id)] == [
        (1, "chain.flow.if"), (2, "test.thing.note"), (3, "chain.flow.stop")]
    assert high.vars["steps"] == [{"result": True}, {"text": "fin True"}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_for_each_plays_its_steps_per_item_and_resumes_mid_loop(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await _raw_rule(pg_session, u, {"trigger": block("test.thing.made"), "steps": [
        _flow("chain.flow.for_each", {"steps": [block("test.thing.note", text="n° {{steps.1.index}}"),
                                                block("chain.flow.wait", minutes=5)]},
              items=[{"n": 1}, {"n": 2}]),
        block("test.thing.note", text="fin {{steps.1.count}}")]})
    await emit_event(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and run.resume_on["at"] == [0, "steps", 0, 1] and NOTES == ["n° 0"]
    await _time_passes(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and run.resume_on["at"] == [0, "steps", 1, 1] and NOTES == ["n° 0", "n° 1"]
    await _time_passes(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["n° 0", "n° 1", "fin 2"]
    assert [s.idx for s in await steps_of(pg_session, run.id)] == [1, 2, 3, 4, 5, 6]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_for_each_from_validated_rule(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [
        _flow("chain.flow.for_each", {"steps": [block("test.thing.note", text="x")]}, items=[1, 2, 3])])
    await emit_event(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["x", "x", "x"]
    assert run.vars["steps"] == [{"count": 3, "items": [1, 2, 3]}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_daily_max_skips_the_third_run(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("test.thing.made"), [block("test.thing.note", text="x")],
                       [block("chain.runs.daily_max", max=2)])
    for thing in range(3):
        await emit_event(pg_session, u.id, thing=thing)
    await cm_chain_engine.tick(pg_session)
    assert [(r.status, r.error) for r in await runs_of(pg_session, rule.id)] == [
        ("succeeded", None), ("succeeded", None), ("skipped", cm_chain_runner.CONDITION_FALSE)]
    assert NOTES == ["x", "x"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_daily_clock_fires_once_at_its_time(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    now = utcnow()
    at = chain_bricks.local(now - timedelta(minutes=3)).strftime("%H:%M")
    other = (chain_bricks.local(now) + timedelta(hours=2)).strftime("%H:%M")
    rule = await make_rule(pg_session, u, block("chain.clock.daily", time=at),
                       [block("test.thing.note", text="il est {{trigger.at}}")])
    later = await make_rule(pg_session, u, block("chain.clock.daily", time=other), [block("test.thing.note", text="non")])
    await pg_session.execute(update(CmChainRule).values(updated_at=now - timedelta(hours=1)))
    pg_session.add(CmChainCursor(source=cm_chain_engine.CLOCK_CURSOR, cursor=(now - timedelta(minutes=10)).isoformat(),
                                 updated_at=now))
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and await runs_of(pg_session, later.id) == []
    text = run.vars["trigger"]["at"]
    moment = datetime.fromisoformat(text).replace(tzinfo=None)
    assert text.endswith("Z") and chain_bricks.local(moment).strftime("%H:%M") == at and NOTES == [f"il est {text}"]


def test_clock_occurrences_in_paris_time():
    week = (datetime(2026, 12, 6, 23), datetime(2026, 12, 13, 23))
    assert chain_bricks.occurrences("chain.clock.weekly", {"days": ["mon", "thu"], "time": "10:00"}, *week) == [
        datetime(2026, 12, 7, 9), datetime(2026, 12, 10, 9)]
    assert len(chain_bricks.occurrences("chain.clock.daily", {"time": "07:30"}, *week)) == 7
    assert chain_bricks.occurrences("chain.clock.at", {"at": "2026-07-14T22:00"}, datetime(2026, 7, 14),
                                    datetime(2026, 7, 15)) == [datetime(2026, 7, 14, 20)]
    assert chain_bricks.occurrences("chain.clock.daily", {"time": "25h"}, *week) == []


def test_compare():
    assert chain_bricks.compare("12", ">=", 10) and not chain_bricks.compare(None, ">", 0)
    assert chain_bricks.compare("failed", "=", "failed") and not chain_bricks.compare("a", "<", "b")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_notify_member_outside_the_drawer_is_skipped(pg_session, registry, notified):
    u = await make_user(pg_session, "a@example.test")
    stranger = await make_user(pg_session, "b@example.test")
    rule = await _raw_rule(pg_session, u, {"trigger": block("test.thing.made"), "steps": [
        block("chain.notify.member", member=stranger.id, text="coucou"), block("test.thing.note", text="x")]})
    await emit_event(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error) == ("skipped", "access_removed") and notified == [] and NOTES == []


def test_notification_texts_in_english():
    for head, body in cm_chain_runner.NOTICE.values():
        assert trf(head, "en", "r") != head.format("r") and tr(body, "en") != body
    assert trf(chain_bricks.NOTIFY_TITLE, "en", "r") == "Automation “r”"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_run_stops_past_its_call_budget(pg_session, registry, monkeypatch):
    monkeypatch.setattr(cm_chain_runner, "MAX_CALLS_PER_RUN", 5)
    u = await make_user(pg_session, "a@example.test")
    rule = await _raw_rule(pg_session, u, {"trigger": block("test.thing.made"), "steps": [
        _flow("chain.flow.for_each", {"steps": [block("test.thing.note", text="n° {{steps.1.index}}")]},
              items=list(range(10)))]})
    await emit_event(pg_session, u.id)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "failed" and len(NOTES) == 4
