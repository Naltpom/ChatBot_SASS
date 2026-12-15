"""Chain Maker, webhooks entrants : gestion (cm/apps/chain/hooks/router.py, cm/apps/chain/hooks/service.py) et réception
`POST /api/cm/hooks/{public_id}` jusqu'à l'exécution jouée en tâche de fond. Vraie base jetable."""
import asyncio
import hashlib
import hmac
import json
import logging
import time
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import NOTE, NOTES, block, brick, dry, make_rule, make_user, runs_of, steps_of, use_bricks
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm_chain import CmChainHook, CmChainHookCall, CmChainRule
from src.models.cm_events import CmEvent
from src.services import background, cm_bricks, crypto
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain.hooks import service as cm_chain_hooks

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

SERVICE = "jeton-de-service-chain-hooks"
ADMIN = "admin@example.test"
CHAIN = [b for b in cm_bricks.catalog() if b.provider == "chain"]
PUBLISH = brick("test.post.publish", "action", params={"type": "object", "properties": {}}, outputs={},
                effect="publish", run=dry, dry_run=dry)
TRIGGER = block("chain.hook.received", text_vars=["titre"], number_vars=["vues"], url_vars=["lien", "video_url"])
NOTE_STEP = block("test.thing.note", text="{{hook.titre}} : {{hook.vues}}")


@pytest.fixture
def env(pg_session, pg_engine, monkeypatch):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", ADMIN)
    monkeypatch.setattr(settings, "CM_URL", "https://cm.example.test")
    monkeypatch.setattr(cm_chain_hooks, "LIMITERS", cm_chain_hooks.make_limiters())
    monkeypatch.setattr(cm_chain_hooks, "AsyncSessionLocal",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    use_bricks(monkeypatch, [*CHAIN, NOTE, PUBLISH])
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


def _client(user: int = None, *, token=None) -> httpx.AsyncClient:
    """`user` : id de la personne ; un refus de la réception annule la transaction de la session partagée et
    expire ses objets."""
    headers = {"X-Chapote-App": "cm"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user))
    return c


async def _settle():
    while background._background_tasks:
        await asyncio.gather(*list(background._background_tasks))


async def _setup(db, mode="token", steps=None, email=ADMIN):
    u = await make_user(db, email)
    rule = (await make_rule(db, u, TRIGGER, steps or [NOTE_STEP])).id
    await db.commit()
    uid, rule_id = u.id, rule
    async with _client(uid) as c:
        r = await c.post(f"/api/cm/chain/rules/{rule_id}/hook", json={"mode": mode})
    assert r.status_code == 201, r.text
    return uid, rule_id, r.json()


def _signed(secret, body: bytes, *, ts=None, event="evt-1", signature=None) -> dict:
    ts = str(int(time.time()) if ts is None else ts)
    sig = signature or "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    headers = {"X-Chapote-Timestamp": ts, "X-Chapote-Signature": sig, "Content-Type": "application/json"}
    if event is not None:
        headers["X-Chapote-Event-Id"] = event
    return headers


async def _post(hook, *, body=b"", token=None, query_token=None, headers=None):
    path = f"/api/cm/hooks/{hook['public_id']}"
    params = {"token": query_token} if query_token else None
    h = dict(headers or {})
    if token:
        h["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        return await c.post(path, content=body, params=params, headers=h)


async def _calls(db):
    return list((await db.execute(select(CmChainHookCall).order_by(CmChainHookCall.id)
                                  .execution_options(populate_existing=True))).scalars())


async def test_create_shows_secrets_once_and_stores_them_safely(env):
    u, rule, hook = await _setup(env)
    assert set(hook) == {"public_id", "url", "mode", "enabled", "rotated_at", "last_called_at", "token", "secret"}
    assert hook["url"] == f"https://cm.example.test/api/cm/hooks/{hook['public_id']}" and hook["mode"] == "token"
    async with _client(u) as c:
        r = await c.get(f"/api/cm/chain/rules/{rule}/hook")
        assert r.status_code == 200 and "token" not in r.json() and "secret" not in r.json()
        r = await c.post(f"/api/cm/chain/rules/{rule}/hook", json={"mode": "signed"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "hook_exists"
        r = await c.patch(f"/api/cm/chain/rules/{rule}/hook", json={"mode": "webhook"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "mode"
    row = (await env.execute(select(CmChainHook))).scalar_one()
    assert row.token_hash == hashlib.sha256(hook["token"].encode()).hexdigest()
    assert row.secret_enc != hook["secret"] and crypto.decrypt_secret(row.secret_enc) == hook["secret"]


async def test_token_mode_by_query_and_bearer_runs_the_rule(env):
    u, rule, hook = await _setup(env)
    r1 = await _post(hook, query_token=hook["token"], body=json.dumps({"titre": "Live", "vues": 12}).encode())
    r2 = await _post(hook, token=hook["token"])
    assert r1.status_code == 202 and r2.status_code == 202, (r1.text, r2.text)
    await _settle()
    runs = await runs_of(env, rule)
    assert [r.id for r in runs] == [r1.json()["run_id"], r2.json()["run_id"]]
    assert [r.status for r in runs] == ["succeeded", "succeeded"] and NOTES[0] == "Live : 12"
    assert (await steps_of(env, runs[0].id))[0].input == {"text": "Live : 12"}
    event = (await env.execute(select(CmEvent).order_by(CmEvent.id))).scalars().first()
    assert event.key == "chain.hook.received" and (event.subject_kind, event.owner_user_id) == ("chain_hook", u)
    assert set(event.data) == {"rule_id", "hook_id", "vars", "at"} and event.data["rule_id"] == rule
    assert event.data["vars"] == {"titre": "Live", "vues": 12} and event.data["at"].endswith("Z")
    async with _client(u) as c:
        r = await c.get(f"/api/cm/chain/runs/{runs[0].id}")
        assert r.json()["status"] == "succeeded" and r.json()["steps"][0]["status"] == "ok"
        page = (await c.get(f"/api/cm/chain/rules/{rule}/hook/calls")).json()
        assert [set(p) for p in page] == [{"id", "at", "status", "bytes", "run_id"}] * 2
        assert [p["run_id"] for p in page] == [runs[1].id, runs[0].id] and page[1]["bytes"] > 0
        assert (await c.get(f"/api/cm/chain/rules/{rule}/hook/calls?before={page[0]['id']}")).json() == page[1:]
        assert (await c.get(f"/api/cm/chain/rules/{rule}/hook")).json()["last_called_at"] is not None
    await cm_chain_engine.tick(env)
    assert len(await runs_of(env, rule)) == 2


async def test_bad_token_disabled_inactive_or_unknown_hook_give_the_same_404(env):
    u, rule, hook = await _setup(env)
    bodies = [await _post(hook, token="mauvais"), await _post(hook)]
    bodies.append(await _post({"public_id": "inconnu"}, token=hook["token"]))
    async with _client(u) as c:
        await c.patch(f"/api/cm/chain/rules/{rule}/hook", json={"enabled": False})
        bodies.append(await _post(hook, token=hook["token"]))
        await c.patch(f"/api/cm/chain/rules/{rule}/hook", json={"enabled": True})
        await c.post(f"/api/cm/chain/rules/{rule}/enabled", json={"enabled": False})
        bodies.append(await _post(hook, token=hook["token"]))
    assert {r.status_code for r in bodies} == {404} and len({r.content for r in bodies}) == 1
    assert [c.status for c in await _calls(env)] == [404, 404, 404, 404]
    assert await runs_of(env) == []


async def test_signed_mode_signature_time_event_id_and_replay(env):
    _, rule, hook = await _setup(env, mode="signed")
    body = json.dumps({"titre": "Live"}).encode()
    secret = hook["secret"]
    assert (await _post(hook, body=body, headers=_signed(secret, body, signature="sha256=00"))).status_code == 401
    old = int(time.time()) - 301
    assert (await _post(hook, body=body, headers=_signed(secret, body, ts=old))).status_code == 401
    assert (await _post(hook, body=body, headers=_signed(secret, body, event=None))).status_code == 401
    assert (await _post(hook, body=body, headers=_signed(secret, body, event="e" * 101))).status_code == 401
    assert (await _post(hook, body=body, token=hook["token"])).status_code == 401
    first = await _post(hook, body=body, headers=_signed(secret, body))
    again = await _post(hook, body=body, headers=_signed(secret, body))
    assert first.status_code == 202 and again.status_code == 409, (first.text, again.text)
    await _settle()
    (run,) = await runs_of(env, rule)
    assert run.status == "succeeded" and NOTES == ["Live : "]
    calls = await _calls(env)
    assert [c.status for c in calls] == [401, 401, 401, 401, 401, 202, 409]
    assert calls[5].nonce == "evt-1" and calls[5].run_id == run.id and calls[6].nonce is None


async def test_limits_size_and_received_values(env):
    _, rule, hook = await _setup(env)
    token = hook["token"]
    huge = json.dumps({"titre": "x" * (cm_chain_hooks.BODY_MAX)}).encode()[:cm_chain_hooks.BODY_MAX + 1]
    assert (await _post(hook, token=token, body=huge)).status_code == 413
    for payload, code in (({"intrus": 1}, "unknown_variable"), ({"vues": "12"}, "variable_type"),
                          ({"titre": "x" * 501}, "too_long"), ({"lien": "http://exemple.test"}, "url_https"),
                          ([1, 2], "hook_body"), ({"video_url": "https://exemple.test/v.mp4"}, "signed_required")):
        r = await _post(hook, token=token, body=json.dumps(payload).encode())
        assert r.status_code == 422 and r.json()["detail"]["code"] == code, (payload, r.text)
    for _ in range(cm_chain_hooks.TOKEN_PER_MINUTE - 6):
        assert (await _post(hook, token=token)).status_code == 202
    assert (await _post(hook, token=token)).status_code == 429
    await _settle()
    assert [c.status for c in await _calls(env)][-2:] == [202, 429]
    assert (await _calls(env))[0].bytes == cm_chain_hooks.BODY_MAX + 1


async def test_publishing_rule_requires_the_signed_mode(env):
    user = await make_user(env, ADMIN)
    flow = {**block("chain.flow.if", value="1", op="=", than="1"), "then": [block("test.post.publish")]}
    rule = (await make_rule(env, user, TRIGGER, [flow])).id
    other = (await make_rule(env, user, block("chain.clock.daily", time="07:30"),
                             [block("test.thing.note", text="x")])).id
    u = user.id
    await env.commit()
    async with _client(u) as c:
        r = await c.post(f"/api/cm/chain/rules/{rule}/hook", json={"mode": "token"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "signed_required"
        r = await c.post(f"/api/cm/chain/rules/{other}/hook", json={"mode": "signed"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "hook_trigger"
        hook = (await c.post(f"/api/cm/chain/rules/{rule}/hook", json={"mode": "signed"})).json()
        r = await c.patch(f"/api/cm/chain/rules/{rule}/hook", json={"mode": "token"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "signed_required"
    await env.execute(update(CmChainHook).values(mode="token"))
    await env.commit()
    r = await _post(hook, token=hook["token"])
    assert r.status_code == 422 and r.json()["detail"]["code"] == "signed_required"


async def test_depth_header_reaches_the_depth_guard(env):
    _, rule, hook = await _setup(env)
    r = await _post(hook, token=hook["token"], headers={"X-Chapote-Chain-Depth": "3"})
    assert r.status_code == 202
    await _settle()
    (run,) = await runs_of(env, rule)
    assert r.json()["run_id"] == run.id and run.status == "skipped" and run.error == "depth_max" and run.depth == 3
    assert NOTES == []


async def test_rotate_refuses_the_old_token(env):
    u, rule, hook = await _setup(env)
    async with _client(u) as c:
        r = await c.post(f"/api/cm/chain/rules/{rule}/hook/rotate")
    fresh = r.json()
    assert r.status_code == 200 and fresh["token"] != hook["token"] and fresh["secret"] != hook["secret"]
    assert fresh["public_id"] == hook["public_id"] and fresh["rotated_at"] is not None
    assert (await _post(hook, token=hook["token"])).status_code == 404
    assert (await _post(hook, token=fresh["token"])).status_code == 202
    await _settle()


async def test_token_and_secret_appear_nowhere(env, caplog):
    caplog.set_level(logging.DEBUG)
    _, rule, hook = await _setup(env)
    body = json.dumps({"titre": "Live"}).encode()
    assert (await _post(hook, query_token=hook["token"], body=body)).status_code == 202
    assert (await _post(hook, token=hook["token"], body=body)).status_code == 202
    await _settle()
    logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "POST",
                                             f"/api/cm/hooks/{hook['public_id']}?token={hook['token']}", "1.1", 202)
    stored = [*(await _calls(env)), *(await env.execute(select(CmEvent))).scalars(), *(await runs_of(env))]
    for run in await runs_of(env):
        stored.extend(await steps_of(env, run.id))
    dump = " ".join(repr({k: v for k, v in vars(o).items() if not k.startswith("_")}) for o in stored)
    for value in (hook["token"], hook["secret"]):
        assert value not in dump and value not in caplog.text


async def test_management_routes_refuse_the_service_token_and_other_drawers(env):
    _, rule, _ = await _setup(env)
    other = (await make_user(env, "autre@example.test")).id
    await env.commit()
    paths = [("GET", ""), ("POST", ""), ("PATCH", ""), ("DELETE", ""), ("POST", "/rotate"), ("GET", "/calls")]
    async with _client(token=SERVICE) as c:
        for method, tail in paths:
            r = await c.request(method, f"/api/cm/chain/rules/{rule}/hook{tail}", json={})
            assert r.status_code == 403 and r.json()["detail"]["code"] == "chain_forbidden", (method, tail)
    async with _client(other) as c:
        for method, tail in paths:
            r = await c.request(method, f"/api/cm/chain/rules/{rule}/hook{tail}", json={})
            assert r.status_code == 404 and r.json()["detail"]["code"] == "rule_not_found", (method, tail)


async def test_delete_and_purge_of_old_calls(env):
    u, rule, hook = await _setup(env)
    assert (await _post(hook, token=hook["token"])).status_code == 202
    await _settle()
    env.add(CmChainHookCall(hook_id=(await env.execute(select(CmChainHook.id))).scalar_one(), status=202,
                            at=utcnow() - cm_chain_engine.HOOK_CALLS_KEPT - timedelta(minutes=1)))
    await env.commit()
    await cm_chain_engine.tick(env)
    assert len(await _calls(env)) == 1
    async with _client(u) as c:
        assert (await c.delete(f"/api/cm/chain/rules/{rule}/hook")).json() == {"ok": True}
        assert (await c.get(f"/api/cm/chain/rules/{rule}/hook")).status_code == 404
    assert (await _post(hook, token=hook["token"])).status_code == 404
    assert await _calls(env) == [] and (await env.get(CmChainRule, rule)) is not None
