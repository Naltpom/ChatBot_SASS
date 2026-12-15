"""Essai de Chain Maker sur 7 jours (cm/apps/chain/trial.py) : passages comptés, exemples, aucune écriture hors
`last_trial`, déclencheur `Poll` rejoué par `history`, plafond par jour à l'heure de l'événement. Vraie base jetable ;
registre de briques de test."""
from datetime import datetime, time, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app_admins import make_admin
from src.core.time import utcnow
from src.models.cm import CmTarget
from src.models.cm_chain import CmChainRule, CmChainRun, CmChainStep
from src.models.cm_events import CmEvent
from src.models.cm_notifications import CmNotification
from src.models.user import User, UserApp
from src.services import cm_bricks, cm_events
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import trial as cm_chain_trial
from src.cm.core import tenant as cm_tenant
from src.services.bricks import chain as chain_bricks

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

CHAIN = [b for b in cm_bricks.catalog() if b.provider == "chain"]
RUNS: list = []
POLLED: list = []
HISTORY: list = []


async def _vars(ctx, params, event):
    return {"thing.id": event.subject[1] if event.subject else None, "level": event.data.get("level", 0)}


async def _level_is(ctx, params):
    return ctx.vars["trigger"]["level"] == params["level"]


async def _run(ctx, params):
    RUNS.append(params)
    raise AssertionError("run appelé pendant un essai")


async def _dry(ctx, params):
    return cm_bricks.Outcome("ok", output={"thing.id": params.get("thing")})


async def _poll(db, since, until):
    POLLED.append((since, until))
    return []


async def _history(db, since, until):
    return list(HISTORY)


def _brick(key, kind, **fields):
    return cm_bricks.Brick(key=key, kind=kind, version=1, provider="test", label=key, label_en=key, summary=key,
                           summary_en=key, **fields)


LEVEL = {"level": {"type": "integer", "minimum": 0}}
MADE = _brick("test.thing.made", "trigger", params={"type": "object", "properties": {}},
              outputs={"thing.id": "integer", "level": "integer"}, source=cm_bricks.Outbox(), run=_vars)
AGED = _brick("test.thing.aged", "trigger", params={"type": "object", "properties": {}},
              outputs={"thing.id": "integer", "level": "integer"},
              source=cm_bricks.Poll(every=timedelta(minutes=5), fn=_poll), run=_vars, history=_history)
LEVEL_IS = _brick("test.level.is", "condition", params={"type": "object", "required": ["level"], "properties": LEVEL},
                  outputs={}, evaluate=_level_is)
async def _secret_vars(ctx, params, event):
    return {"thing.id": event.subject[1], "auth.token": "jeton-secret"}


async def _leaky(ctx, params):
    return cm_bricks.Outcome("ok", output={"headers": {"Cookie": "session=abc"}, "thing.id": 1})


SECRET = _brick("test.thing.secret", "trigger", params={"type": "object", "properties": {}},
                outputs={"thing.id": "integer", "auth.token": "text"}, source=cm_bricks.Outbox(), run=_secret_vars)
LEAKY = _brick("test.thing.leaky", "action", params={"type": "object", "properties": {}},
               outputs={"thing.id": "integer"}, run=_leaky, dry_run=_leaky)
PUBLISH = _brick("test.thing.publish", "action", params={"type": "object", "properties": {
    "thing": {"type": "integer"}}}, outputs={"thing.id": "integer"}, effect="publish", run=_run, dry_run=_dry)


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
    bricks = [*CHAIN, MADE, AGED, LEVEL_IS, PUBLISH, SECRET, LEAKY]
    cm_bricks.producer(lambda: list(bricks))
    RUNS.clear()
    POLLED.clear()
    HISTORY.clear()
    return bricks


@pytest.fixture
def no_http(monkeypatch):
    calls = []

    async def send(self, request, **kw):
        calls.append(str(request.url))
        raise AssertionError("appel HTTP pendant un essai")
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return calls


async def _user(db, email="admin@example.test") -> User:
    u = User(email=email, hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    await make_admin(db, u, ("cm",))
    return u


def _block(key, **params):
    return {"key": key, "version": 1, "params": params}


async def _rule(db, user, trigger, steps, conditions=None):
    tenant = await cm_tenant.tenant(db, user, None)
    rule = await cm_chain.create_rule(db, user, tenant, title="r", enabled=True, definition={
        "trigger": trigger, "steps": steps, "conditions": conditions or []})
    return rule, tenant


async def _emit(db, owner_id, ages_h: list[float], level=1, key="test.thing.made"):
    """Un événement par âge (en heures), sujets 1000, 1001, …"""
    for i, _ in enumerate(ages_h):
        await cm_events.emit(db, key, drawer=(None, owner_id), subject=("thing", 1000 + i), data={"level": level})
    await db.commit()
    rows = (await db.execute(select(CmEvent).where(CmEvent.owner_user_id == owner_id, CmEvent.key == key)
                             .order_by(CmEvent.id.desc()).limit(len(ages_h)))).scalars().all()
    for row, age in zip(reversed(rows), ages_h):
        row.occurred_at = utcnow() - timedelta(hours=age)
    await db.commit()


async def _count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def test_counts_passages_and_keeps_ten_examples(pg_session, registry):
    u = await _user(pg_session)
    other = await _user(pg_session, "other@example.test")
    await _emit(pg_session, u.id, [1 + i for i in range(12)])
    await _emit(pg_session, u.id, [2, 3, 4], level=2)
    await _emit(pg_session, u.id, [24 * 8])
    await _emit(pg_session, other.id, [1, 2])
    rule, tenant = await _rule(pg_session, u, _block("test.thing.made"),
                               [_block("test.thing.publish", thing="{{trigger.thing.id}}")],
                               [_block("test.level.is", level=1)])
    result = await cm_chain_trial.trial(pg_session, u, tenant, rule.id)
    assert result["count"] == 12 and len(result["examples"]) == 10
    newest = result["examples"][0]
    assert newest["trigger"] == {"thing.id": 1000, "level": 1}
    assert newest["steps"] == [{"key": "test.thing.publish", "status": "ok", "reason": None,
                                "input": {"thing": 1000}, "output": {"thing.id": 1000}}]
    assert [x["at"] for x in result["examples"]] == sorted((x["at"] for x in result["examples"]), reverse=True)


async def test_trial_writes_nothing_but_last_trial(pg_session, registry, no_http):
    u = await _user(pg_session)
    await _emit(pg_session, u.id, [1, 2, 3])
    steps = [_block("test.thing.publish", thing="{{trigger.thing.id}}"), _block("chain.flow.wait", minutes=30),
             _block("chain.notify.me", text="essai")]
    rule, tenant = await _rule(pg_session, u, _block("test.thing.made"), steps)
    before = {m: await _count(pg_session, m) for m in (CmTarget, CmNotification, CmChainRun, CmChainStep)}
    updated_at = rule.updated_at
    result = await cm_chain_trial.trial(pg_session, u, tenant, rule.id)
    assert result["count"] == 3
    assert [s["key"] for s in result["examples"][0]["steps"]] == [b["key"] for b in steps]
    assert {m: await _count(pg_session, m) for m in before} == before == {m: 0 for m in before}
    assert RUNS == [] and no_http == []
    stored = (await pg_session.execute(select(CmChainRule).where(CmChainRule.id == rule.id)
                                       .execution_options(populate_existing=True))).scalar_one()
    assert stored.last_trial == result and stored.updated_at == updated_at


async def test_last_trial_carries_the_tested_version(pg_session, registry):
    u = await _user(pg_session)
    await _emit(pg_session, u.id, [1])
    rule, tenant = await _rule(pg_session, u, _block("test.thing.made"), [_block("test.thing.publish", thing=1)])
    await cm_chain.update_rule(pg_session, u, tenant, rule.id, definition={
        "trigger": _block("test.thing.made"), "steps": [_block("test.thing.publish", thing=2)]})
    result = await cm_chain_trial.trial(pg_session, u, tenant, rule.id)
    assert result["version"] == 2 == rule.version
    assert (await cm_chain.get_rule(pg_session, tenant, rule.id)).last_trial["version"] == 2


async def test_poll_trigger_is_replayed_by_history(pg_session, registry):
    u = await _user(pg_session)
    now = utcnow()
    yesterday = (now - timedelta(days=1)).isoformat()
    HISTORY.extend([cm_bricks.Emitted("test.thing.aged", (None, u.id), ("thing", 7), {"level": 1, "at": yesterday}),
                    cm_bricks.Emitted("test.thing.aged", (None, u.id), ("thing", 8), {"level": 1}),
                    cm_bricks.Emitted("test.thing.aged", (None, u.id + 1), ("thing", 9), {"level": 1})])
    rule, tenant = await _rule(pg_session, u, _block("test.thing.aged"), [_block("test.thing.publish", thing=1)])
    result = await cm_chain_trial.trial(pg_session, u, tenant, rule.id)
    assert result["count"] == 2 and POLLED == []
    assert sorted(x["trigger"]["thing.id"] for x in result["examples"]) == [7, 8]


async def test_daily_max_counts_per_day_of_the_event(pg_session, registry):
    u = await _user(pg_session)
    now = utcnow()
    noon = chain_bricks.utc(datetime.combine(chain_bricks.local(now).date() - timedelta(days=3), time(12)))
    age = (now - noon).total_seconds() / 3600
    await _emit(pg_session, u.id, [age, age + 0.5, age + 1, age + 24])
    rule, tenant = await _rule(pg_session, u, _block("test.thing.made"), [_block("test.thing.publish", thing=1)],
                               [_block("chain.runs.daily_max", max=2)])
    assert (await cm_chain_trial.trial(pg_session, u, tenant, rule.id))["count"] == 3


async def test_examples_are_redacted_and_dated_in_utc(pg_session, registry):
    u = await _user(pg_session)
    await _emit(pg_session, u.id, [1], key="test.thing.secret")
    rule, tenant = await _rule(pg_session, u, _block("test.thing.secret"), [_block("test.thing.leaky")])
    result = await cm_chain_trial.trial(pg_session, u, tenant, rule.id)
    (example,) = result["examples"]
    assert example["trigger"] == {"thing.id": 1000, "auth.token": "***"}
    assert example["steps"][0]["output"] == {"headers": {"Cookie": "***"}, "thing.id": 1}
    assert result["at"].endswith("Z") and example["at"].endswith("Z")
