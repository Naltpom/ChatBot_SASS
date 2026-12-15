"""Chain Maker, webhooks entrants : cas limites de la réception `POST /api/cm/hooks/{public_id}`
(cm/apps/chain/hooks/service.py) : corps envoyé en morceaux, anti-rejeu en mode jeton, déclencheur coupé, plafonds,
secret perdu, exécution qui lève, nombres hors bornes, appels simultanés. Vraie base jetable."""
import asyncio
import hashlib
import hmac
import json
import time
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import NOTE, NOTES, block, make_rule, make_user, runs_of, use_bricks
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm_chain import CmChainHook, CmChainHookCall, CmChainRule
from src.models.cm_events import CmEvent
from src.services import background, cm_bricks
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain.hooks import service as cm_chain_hooks
from src.cm.core import features as cm_features

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

ADMIN = "admin@example.test"
CHAIN = [b for b in cm_bricks.catalog() if b.provider == "chain"]
TRIGGER = block("chain.hook.received", text_vars=["titre"], number_vars=["vues"])
NOTE_STEP = block("test.thing.note", text="{{hook.titre}} : {{hook.vues}}")


@pytest.fixture
def env(pg_session, pg_engine, monkeypatch):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_URL", "https://cm.example.test")
    monkeypatch.setattr(cm_chain_hooks, "LIMITERS", cm_chain_hooks.make_limiters())
    monkeypatch.setattr(cm_chain_hooks, "AsyncSessionLocal",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    use_bricks(monkeypatch, [*CHAIN, NOTE])
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _settle():
    while background._background_tasks:
        await asyncio.gather(*list(background._background_tasks), return_exceptions=True)


async def _setup(db, mode="token"):
    u = await make_user(db, ADMIN)
    rule_id = (await make_rule(db, u, TRIGGER, [NOTE_STEP])).id
    await db.commit()
    uid = u.id
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers={"X-Chapote-App": "cm"}) as c:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(uid))
        r = await c.post(f"/api/cm/chain/rules/{rule_id}/hook", json={"mode": mode})
    assert r.status_code == 201, r.text
    return rule_id, r.json()


async def _post(hook, *, body=b"", token=None, headers=None):
    h = dict(headers or {})
    if token:
        h["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        return await c.post(f"/api/cm/hooks/{hook['public_id']}", content=body, headers=h)


async def _calls(db):
    return list((await db.execute(select(CmChainHookCall).order_by(CmChainHookCall.id)
                                  .execution_options(populate_existing=True))).scalars())


async def test_chunked_body_without_length_is_cut_at_the_limit(env):
    _, hook = await _setup(env)
    sent = []

    async def chunks():
        for _ in range(5):
            sent.append(16 * 1024)
            yield b"x" * (16 * 1024)

    r = await _post(hook, token=hook["token"], body=chunks())
    assert r.status_code == 413 and r.json()["detail"]["code"] == "body_too_large"
    assert sum(sent) > cm_chain_hooks.BODY_MAX
    (call,) = await _calls(env)
    assert (call.status, call.bytes) == (413, cm_chain_hooks.BODY_MAX + 1)


async def test_token_mode_event_id_replay_and_length(env):
    rule, hook = await _setup(env)
    first = await _post(hook, token=hook["token"], headers={"X-Chapote-Event-Id": "evt-1"})
    again = await _post(hook, token=hook["token"], headers={"X-Chapote-Event-Id": "evt-1"})
    long = await _post(hook, token=hook["token"], headers={"X-Chapote-Event-Id": "e" * 101})
    assert first.status_code == 202 and again.status_code == 409 and again.json()["detail"]["code"] == "replayed"
    assert long.status_code == 401 and long.json()["detail"]["code"] == "bad_signature"
    await _settle()
    (run,) = await runs_of(env, rule)
    assert run.id == first.json()["run_id"] and run.status == "succeeded" and len(NOTES) == 1
    assert [c.status for c in await _calls(env)] == [202, 409, 401]


async def test_muted_trigger_answers_without_run_and_is_counted_once(env):
    rule, hook = await _setup(env)
    await cm_features.set_default(env, "brick.chain.hook.received", False, None)
    await env.commit()
    r = await _post(hook, token=hook["token"])
    assert r.status_code == 202 and r.json() == {"run_id": None}
    await _settle()
    await cm_chain_engine.tick(env)
    await cm_chain_engine.tick(env)
    assert await runs_of(env, rule) == [] and NOTES == []
    muted = await env.get(CmChainRule, rule, populate_existing=True)
    assert muted.muted_count == 1 and muted.muted_at is not None


async def test_refused_calls_are_logged_sixty_per_minute_at_most(env):
    _, hook = await _setup(env)
    for _ in range(cm_chain_hooks.REFUSED_LOGGED_PER_MINUTE + 2):
        assert (await _post(hook, token="mauvais")).status_code == 404
    calls = await _calls(env)
    assert len(calls) == cm_chain_hooks.REFUSED_LOGGED_PER_MINUTE == 60 and {c.status for c in calls} == {404}


async def test_unreadable_secret_refuses_signed_calls(env):
    rule, hook = await _setup(env, mode="signed")
    await env.execute(update(CmChainHook).values(secret_enc="indechiffrable"))
    await env.commit()
    body = json.dumps({"titre": "Live"}).encode()
    ts = str(int(time.time()))
    sig = "sha256=" + hmac.new(hook["secret"].encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    r = await _post(hook, body=body, headers={"X-Chapote-Timestamp": ts, "X-Chapote-Signature": sig,
                                              "X-Chapote-Event-Id": "evt-1"})
    assert r.status_code == 401 and r.json()["detail"]["code"] == "bad_signature"
    assert await runs_of(env, rule) == [] and [c.status for c in await _calls(env)] == [401]


async def test_broken_execution_ends_failed_internal(env, monkeypatch):
    rule, hook = await _setup(env)

    async def explode(*a, **k):
        raise RuntimeError("panne")

    monkeypatch.setattr(cm_chain_engine.runner, "execute", explode)
    r = await _post(hook, token=hook["token"])
    assert r.status_code == 202
    await _settle()
    (run,) = await runs_of(env, rule)
    assert (run.id, run.status, run.error) == (r.json()["run_id"], "failed", cm_chain_engine.INTERNAL)


async def test_play_that_raises_is_swept_failed_internal(env, monkeypatch):
    rule, hook = await _setup(env)

    async def explode(*a, **k):
        raise RuntimeError("panne")

    monkeypatch.setattr(cm_chain_engine, "play", explode)
    r = await _post(hook, token=hook["token"])
    assert r.status_code == 202
    await _settle()
    (run,) = await runs_of(env, rule)
    assert run.status == "running"
    await cm_chain_engine._sweep(env, utcnow() + cm_chain_engine.STALE + timedelta(minutes=1))
    (run,) = await runs_of(env, rule)
    assert (run.status, run.error) == ("failed", cm_chain_engine.INTERNAL) and NOTES == []


async def test_hourly_cap_reached_by_the_reception(env, monkeypatch):
    monkeypatch.setattr(cm_chain_engine, "HOURLY_CAP", 1)
    rule, hook = await _setup(env)
    first = await _post(hook, token=hook["token"])
    capped = await _post(hook, token=hook["token"])
    assert first.status_code == 202 and capped.status_code == 202 and capped.json()["run_id"] is not None
    await _settle()
    runs = await runs_of(env, rule)
    assert [(r.status, r.error) for r in runs] == [("succeeded", None), ("skipped", "hourly_cap")]
    assert len(NOTES) == 1


@pytest.mark.parametrize("payload", ['{"vues": ' + "9" * 400 + "}", '{"vues": -9007199254740993}',
                                     '{"vues": NaN}', '{"vues": Infinity}', '{"vues": true}'])
async def test_number_out_of_bounds_is_refused(env, payload):
    _, hook = await _setup(env)
    r = await _post(hook, token=hook["token"], body=payload.encode())
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == {"code": "variable_type", "message": "Type attendu pour vues : number.",
                                  "path": "vues"}


async def test_number_bounds_are_inclusive(env):
    rule, hook = await _setup(env)
    for value in (2 ** 53, -(2 ** 53), 1.5e308):
        r = await _post(hook, token=hook["token"], body=json.dumps({"vues": value}).encode())
        assert r.status_code == 202, (value, r.text)
    await _settle()
    assert [r.status for r in await runs_of(env, rule)] == ["succeeded"] * 3


async def test_only_replay_constraints_mean_replayed(env):
    _, hook = await _setup(env)
    hook_id, owner = (await env.execute(select(CmChainHook.id, CmChainRule.owner_user_id)
                                        .join(CmChainRule, CmChainRule.id == CmChainHook.rule_id))).one()
    env.add(CmChainHookCall(hook_id=hook_id, at=utcnow(), status=202, nonce="n"))
    await env.commit()
    env.add(CmEvent(key="chain.hook.received", owner_user_id=owner, dedup="hook:double"))
    await env.commit()
    errors = []
    for row in (CmChainHookCall(at=utcnow(), status=202, hook_id=hook_id, nonce="n"),
                CmChainHookCall(at=utcnow(), status=202, hook_id=hook_id + 1000, nonce="m"),
                CmEvent(key="chain.hook.received", owner_user_id=owner, dedup="hook:double")):
        env.add(row)
        with pytest.raises(IntegrityError) as e:
            await env.flush()
        errors.append(e.value)
        await env.rollback()
    assert cm_chain_hooks.REPLAY_CONSTRAINTS == ("uq_cm_chain_hook_calls_hook_nonce",)
    assert [cm_chain_hooks._replayed(e) for e in errors] == [True, False, False]


async def test_simultaneous_calls_respect_the_hourly_cap(env, pg_engine, monkeypatch):
    monkeypatch.setattr(cm_chain_engine, "HOURLY_CAP", 1)
    hourly = cm_chain_engine._hourly

    async def slow_hourly(db, rule_id):
        n = await hourly(db, rule_id)
        await asyncio.sleep(0.2)
        return n

    monkeypatch.setattr(cm_chain_engine, "_hourly", slow_hourly)
    rule, hook = await _setup(env)
    sessions = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    async def body():
        yield b""

    async def call():
        async with sessions() as db:
            return await cm_chain_hooks.receive(db, hook["public_id"], token=None, body=body(), ip="203.0.113.7",
                                                headers={"authorization": f"Bearer {hook['token']}"})

    answers = await asyncio.gather(*(call() for _ in range(4)))
    assert all(a["run_id"] is not None for a in answers)
    await _settle()
    runs = await runs_of(env, rule)
    assert sorted(r.error or "" for r in runs) == ["", "hourly_cap", "hourly_cap", "hourly_cap"]
