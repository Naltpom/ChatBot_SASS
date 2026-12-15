"""Routes de Chain Maker (cm/apps/chain/router.py) : accès, catalogue, automatisations, essai, exécutions, routine.
Vraie base jetable ; registre de briques de test."""
import sys
import textwrap
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app_admins import make_admin
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmGroup, CmGroupShare
from src.models.cm_chain import CmChainRun, CmChainStep
from src.models.user import User, UserApp
from src.services import bricks as bricks_pkg
from src.services import cm_bricks, cm_events
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import features as cm_features

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

SERVICE = "jeton-de-service-chain"
ADMIN = "admin@example.test"
EXTRA = "zz_chain_routes_extra"
# Modules de briques réels importés avant que les tests remplacent le registre.
cm_bricks.catalog()


async def _views(ctx, params, event):
    return {"video.views": event.data.get("views", 0), "video.account": 7}


async def _dry(ctx, params):
    return cm_bricks.Outcome("ok")


async def _run(ctx, params):
    raise AssertionError("run appelé")


def _brick(key, kind, **fields):
    return cm_bricks.Brick(key=key, kind=kind, version=1, provider="test", label=key, label_en=f"{key} (en)",
                           summary=key, summary_en=key, **fields)


TRIGGER = _brick("test.video.age", "trigger", params={"type": "object", "properties": {}},
                 outputs={"video.views": "number", "video.account": "account"}, source=cm_bricks.Outbox(),
                 run=_views)
ACTION = _brick("test.post.add", "action", params={"type": "object", "required": ["account"], "properties": {
    "account": {"type": "integer", "x-source": "accounts"}}}, outputs={"post.id": "post"}, effect="write",
    run=_run, dry_run=_dry)
DEFINITION = {"trigger": {"key": "test.video.age", "version": 1, "params": {}}, "conditions": [],
              "steps": [{"key": "test.post.add", "version": 1, "params": {"account": "{{trigger.video.account}}"}}]}


@pytest.fixture
def env(pg_session, monkeypatch):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", ADMIN)
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_SOURCES", {})
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [cm_bricks._declared])
    monkeypatch.setattr(cm_bricks, "_discovered", True)
    monkeypatch.setattr(cm_bricks, "_feature_index", ((), {}))
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    bricks = [TRIGGER, ACTION]
    cm_bricks.producer(lambda: list(bricks))
    cm_bricks.source("accounts", lambda db, tenant: [{"value": 7, "label": "@ghost"}])
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email=ADMIN, admin=True) -> User:
    u = User(email=email, hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        await make_admin(db, u, ("cm",))
    await db.commit()
    return u


def _client(user=None, *, token=None, app_header="cm") -> httpx.AsyncClient:
    headers = {"X-Chapote-App": app_header}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _create(c, **body):
    r = await c.post("/api/cm/chain/rules", json={"title": "Rattrapage", "definition": DEFINITION, **body})
    assert r.status_code == 201, r.text
    return r.json()


async def test_non_admin_with_app_chain_forced_gets_403_everywhere(env):
    u = await _user(env, "member@example.test", admin=False)
    await cm_features.set_user(env, u.id, "app_chain", True)
    calls = [("get", "/chain/catalog"), ("get", "/chain/rules"), ("post", "/chain/rules"), ("get", "/chain/rules/1"),
             ("patch", "/chain/rules/1"), ("delete", "/chain/rules/1"), ("post", "/chain/rules/1/enabled"),
             ("post", "/chain/rules/1/reactivate"), ("post", "/chain/rules/1/trial"), ("get", "/chain/rules/1/runs"),
             ("get", "/chain/rules/1/versions"), ("get", "/chain/runs/1")]
    bodies = {"post": {"title": "x", "definition": DEFINITION, "enabled": False}, "patch": {"title": "x"}}
    async with _client(u) as c:
        for method, path in calls:
            kw = {"json": bodies[method]} if method in bodies else {}
            r = await c.request(method.upper(), f"/api/cm{path}", **kw)
            assert r.status_code == 403 and r.json()["detail"]["code"] == "chain_forbidden", (method, path, r.text)
    await env.refresh(u)
    u.email = ADMIN
    await env.commit()
    async with _client(token=SERVICE) as c:
        for path in ("/routine/automations", "/routine/automations/catalog", "/routine/automations/1",
                     "/routine/automations/1/runs"):
            assert (await c.get(f"/api/cm{path}")).status_code == 403, path


async def test_brick_from_a_new_module_appears_in_catalog(env, monkeypatch, tmp_path):
    u = await _user(env)
    (tmp_path / f"{EXTRA}.py").write_text(textwrap.dedent('''
        from src.services import cm_bricks as b

        async def _dry(ctx, params):
            return b.Outcome("ok")

        b.action("test.extra.ping", version=1, provider="test", label="Ping", label_en="Ping (en)",
                 summary="ping", summary_en="ping", params={"type": "object", "properties": {}}, outputs={},
                 run=_dry, dry_run=_dry)
    '''))
    monkeypatch.setattr(bricks_pkg, "__path__", [*bricks_pkg.__path__, str(tmp_path)])
    monkeypatch.setattr(cm_bricks, "_discovered", False)
    monkeypatch.setattr(cm_bricks, "_FAILED", set())
    try:
        async with _client(u) as c:
            r = await c.get("/api/cm/chain/catalog", headers={"X-Chapote-Lang": "en"})
    finally:
        sys.modules.pop(f"{bricks_pkg.__name__}.{EXTRA}", None)
    assert r.status_code == 200, r.text
    bricks = {b["key"]: b for b in r.json()["bricks"]}
    assert set(bricks) >= {"test.video.age", "test.post.add", "test.extra.ping"}
    assert bricks["test.extra.ping"]["label"] == "Ping (en)"
    assert r.json()["choices"] == {"accounts": [{"value": 7, "label": "@ghost"}]}


async def test_rules_crud_and_origin(env):
    u = await _user(env)
    async with _client(u) as c:
        rule = await _create(c, enabled=True)
        assert rule["created_via"] == "site" and rule["enabled"] is True and rule["version"] == 1
        assert set(rule) == {"id", "title", "enabled", "status", "blocked_reason", "definition", "version",
                             "failures_in_row", "muted_count", "muted_at", "last_trial", "created_via", "created_at",
                             "updated_at"}
        changed = {**DEFINITION, "steps": [{"key": "test.post.add", "version": 1, "params": {"account": 7}}]}
        r = await c.patch(f"/api/cm/chain/rules/{rule['id']}", json={"definition": changed})
        assert r.status_code == 200 and r.json()["version"] == 2
        r = await c.get(f"/api/cm/chain/rules/{rule['id']}/versions")
        assert [v["version"] for v in r.json()] == [2, 1] and set(r.json()[0]) == {"version", "definition",
                                                                                    "by_user_id", "at"}
        r = await c.post(f"/api/cm/chain/rules/{rule['id']}/enabled", json={"enabled": False})
        assert r.status_code == 200 and r.json()["enabled"] is False
        r = await c.post(f"/api/cm/chain/rules/{rule['id']}/reactivate")
        assert r.status_code == 200 and r.json()["id"] == rule["id"]
        assert [x["id"] for x in (await c.get("/api/cm/chain/rules")).json()] == [rule["id"]]
        r = await c.delete(f"/api/cm/chain/rules/{rule['id']}")
        assert r.status_code == 200 and r.json() == {"ok": True}
        assert (await c.get(f"/api/cm/chain/rules/{rule['id']}")).status_code == 404
    async with _client(u, app_header="cm-mobile") as c:
        assert (await _create(c))["created_via"] == "app"


async def test_variable_type_422_is_relayed(env):
    u = await _user(env)
    mistyped = {**DEFINITION, "steps": [{"key": "test.post.add", "version": 1,
                                         "params": {"account": "{{trigger.video.views}}"}}]}
    async with _client(u) as c:
        r = await c.post("/api/cm/chain/rules", json={"title": "x", "definition": mistyped})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "variable_type" and r.json()["detail"]["path"] == "steps.1.params.account"
    assert "ne convient pas" in r.json()["detail"]["message"]


async def test_trial_route(env):
    u = await _user(env)
    for views in (10, 20):
        await cm_events.emit(env, "test.video.age", drawer=(None, u.id), data={"views": views})
    await env.commit()
    async with _client(u) as c:
        rule = await _create(c)
        r = await c.post(f"/api/cm/chain/rules/{rule['id']}/trial")
        assert r.status_code == 200, r.text
        trial = r.json()
        assert set(trial) == {"version", "count", "examples", "at"}
        assert (trial["version"], trial["count"], len(trial["examples"])) == (1, 2, 2)
        assert (await c.get(f"/api/cm/chain/rules/{rule['id']}")).json()["last_trial"] == trial


async def test_runs_pages_and_detail(env):
    u = await _user(env)
    async with _client(u) as c:
        rule = await _create(c)
        start = utcnow() - timedelta(hours=1)
        for i in range(55):
            env.add(CmChainRun(rule_id=rule["id"], rule_version=1, owner_user_id=u.id, trigger_key="test.video.age",
                               source_key=f"event:{i}", status="skipped" if i == 54 else "succeeded",
                               error="brick_missing:test.post.add" if i == 54 else None,
                               started_at=start + timedelta(seconds=i)))
        await env.commit()
        page = (await c.get(f"/api/cm/chain/rules/{rule['id']}/runs")).json()
        assert len(page) == 50 and page[0]["reason_code"] == "brick_missing"
        assert page[0]["error"] == "brick_missing:test.post.add" and "steps" not in page[0]
        assert set(page[0]) == {"id", "rule_id", "rule_version", "trigger_key", "parent_run_id", "depth", "status",
                                "reason_code", "resume_at", "error", "started_at", "finished_at"}
        rest = (await c.get(f"/api/cm/chain/rules/{rule['id']}/runs?before={page[-1]['id']}")).json()
        assert len(rest) == 5 and rest[0]["id"] < page[-1]["id"]
        assert (await c.get(f"/api/cm/chain/rules/{rule['id']}/runs?before={rest[-1]['id']}")).json() == []
        env.add(CmChainStep(run_id=page[0]["id"], idx=1, brick_key="test.post.add", brick_version=1,
                            status="skipped", reason_code="brick_missing"))
        await env.commit()
        run = (await c.get(f"/api/cm/chain/runs/{page[0]['id']}")).json()
        assert [(s["idx"], s["reason_code"]) for s in run["steps"]] == [(1, "brick_missing")]
        assert set(run["steps"][0]) == {"idx", "brick_key", "brick_version", "status", "reason_code", "input",
                                        "output", "attempts", "started_at", "finished_at"}
    other = await _user(env, "other@example.test")
    async with _client(other) as c:
        assert (await c.get(f"/api/cm/chain/runs/{page[0]['id']}")).status_code == 404
        assert (await c.get(f"/api/cm/chain/rules/{rule['id']}/runs")).status_code == 404


async def test_routine_sees_the_same_data_and_creates_inactive_rules(env):
    u = await _user(env)
    async with _client() as c:
        assert (await c.get("/api/cm/routine/automations")).status_code == 401
    async with _client(token=SERVICE) as c:
        r = await c.post("/api/cm/routine/automations", json={"title": "r", "definition": DEFINITION, "enabled": True})
        assert r.status_code == 201, r.text
        made = r.json()
        assert made["enabled"] is False and made["created_via"] == "routine"
        r = await c.patch(f"/api/cm/routine/automations/{made['id']}", json={"title": "renommée"})
        assert r.status_code == 200 and r.json()["title"] == "renommée"
        routine = (await c.get("/api/cm/routine/automations")).json()
        one = (await c.get(f"/api/cm/routine/automations/{made['id']}")).json()
        runs = (await c.get(f"/api/cm/routine/automations/{made['id']}/runs")).json()
        catalog = (await c.get("/api/cm/routine/automations/catalog")).json()
    async with _client(u) as c:
        assert (await c.get("/api/cm/chain/rules")).json() == routine
        assert (await c.get(f"/api/cm/chain/rules/{made['id']}")).json() == one
        assert runs == [] == (await c.get(f"/api/cm/chain/rules/{made['id']}/runs")).json()
        assert (await c.get("/api/cm/chain/catalog")).json() == catalog


async def test_shared_drawer_shows_no_automation(env):
    owner = await _user(env)
    reader = await _user(env, "reader@example.test")
    group = CmGroup(owner_user_id=owner.id, name="Partagé")
    env.add(group)
    await env.flush()
    env.add(CmGroupShare(group_id=group.id, email=reader.email, user_id=reader.id, role="admin", status="accepted"))
    await env.commit()
    async with _client(owner) as c:
        rule = await _create(c)
    env.add(CmChainRun(rule_id=rule["id"], rule_version=1, owner_user_id=owner.id, trigger_key="test.video.age",
                       source_key="event:1", status="succeeded", started_at=utcnow()))
    await env.commit()
    run_id = (await env.execute(select(CmChainRun.id).where(CmChainRun.rule_id == rule["id"]))).scalar_one()
    space = f"?org_id=-{owner.id}"
    async with _client(reader) as c:
        for method, path in (("GET", "/chain/rules"), ("GET", "/chain/catalog"), ("POST", "/chain/rules")):
            kw = {"json": {"title": "x", "definition": DEFINITION}} if method == "POST" else {}
            r = await c.request(method, f"/api/cm{path}{space}", **kw)
            assert r.status_code == 403 and r.json()["detail"]["code"] == "chain_forbidden", (path, r.text)
        for method, path in (("GET", ""), ("PATCH", ""), ("DELETE", ""), ("GET", "/runs"), ("GET", "/versions"),
                             ("POST", "/enabled"), ("POST", "/reactivate"), ("POST", "/trial")):
            kw = {"json": {"enabled": True, "title": "x"}} if method in ("PATCH", "POST") else {}
            r = await c.request(method, f"/api/cm/chain/rules/{rule['id']}{path}{space}", **kw)
            assert r.status_code == 404 and r.json()["detail"]["code"] == "rule_not_found", (path, r.text)
        r = await c.get(f"/api/cm/chain/runs/{run_id}{space}")
        assert r.status_code == 404 and r.json()["detail"]["code"] == "run_not_found"


async def test_service_token_never_enables_deletes_or_tries(env):
    u = await _user(env)
    async with _client(token=SERVICE) as c:
        made = (await c.post("/api/cm/routine/automations", json={"title": "r", "definition": DEFINITION})).json()
        base = f"/api/cm/chain/rules/{made['id']}"
        for method, path, body in (("POST", "/enabled", {"enabled": True}), ("POST", "/reactivate", None),
                                   ("POST", "/trial", None), ("DELETE", "", None)):
            r = await c.request(method, f"{base}{path}", json=body)
            assert r.status_code == 403 and r.json()["detail"]["code"] == "chain_forbidden", (path, r.text)
    async with _client(u) as c:
        rule = (await c.get(base)).json()
    assert rule["enabled"] is False and rule["last_trial"] is None


async def test_routine_change_turns_an_active_rule_off(env):
    u = await _user(env)
    async with _client(u) as c:
        rule = await _create(c, enabled=True)
    changed = {**DEFINITION, "steps": [{"key": "test.post.add", "version": 1, "params": {"account": 7}}]}
    async with _client(token=SERVICE) as c:
        r = await c.patch(f"/api/cm/routine/automations/{rule['id']}", json={"title": "renommée"})
        assert r.json()["enabled"] is True
        r = await c.patch(f"/api/cm/routine/automations/{rule['id']}", json={"definition": changed})
        assert r.status_code == 200 and (r.json()["enabled"], r.json()["version"]) == (False, 2)


async def test_dates_are_utc_with_z(env):
    u = await _user(env)
    async with _client(u) as c:
        rule = await _create(c)
        trial = (await c.post(f"/api/cm/chain/rules/{rule['id']}/trial")).json()
        versions = (await c.get(f"/api/cm/chain/rules/{rule['id']}/versions")).json()
    assert rule["created_at"].endswith("Z") and rule["updated_at"].endswith("Z")
    assert trial["at"].endswith("Z") and versions[0]["at"].endswith("Z")
