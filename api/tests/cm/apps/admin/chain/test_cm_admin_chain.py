"""Chain Maker — administration des briques et des plans : fiche de chaque brique (entrées, sorties, coût, effet,
version, état global, exceptions, règles qui la citent, plans qui la permettent), plans (création, modification,
suppression, refus), attribution et consommation des titulaires (comptes groupés égaux aux comptes individuels,
nombre de requêtes constant), exception d'une personne pour une brique (hors des comptes « override »), accès réservé
aux admins de cm. Vraie base jetable."""
import dataclasses
import re
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import event

from chain_helpers import MADE, NOTE, block, make_rule, make_user, use_bricks
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm_chain import CmChainRun
from src.models.cm_events import CmEvent
from src.models.user import User, UserApp
from src.services import cm_bricks, cm_plans
from src.cm.apps.admin.chain import service as cm_chain_admin
from src.cm.apps.chain import limits as cm_chain_limits
from src.cm.core import features as cm_features

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

LOOP = dataclasses.replace(NOTE, key="test.thing.loop", params={"type": "object", "properties": {}},
                           outputs={"item": "json", "index": "integer"}, effect="none")
SEND = dataclasses.replace(
    NOTE, key="test.thing.send", effect="external", cost=cm_bricks.Cost({"dm": 1, "claude_eur": 0.02}),
    params={"type": "object", "required": ["to"], "properties": {
        "to": {"type": "string", "title": "Destinataire", "x-source": "contacts"},
        "tags": {"type": "array", "items": {"type": "string", "x-source": "tags"}}, "extra": {}}})
LATER = dataclasses.replace(NOTE, key="test.thing.later", available=lambda: False)
CHAIN = "/api/cm/admin/chain"


@pytest.fixture
def db_app(pg_session, monkeypatch):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    use_bricks(monkeypatch, [MADE, NOTE, LOOP, SEND, LATER])
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _member(db, email: str, name: str = "Membre Test") -> User:
    u = User(email=email, hashed_password="x", name=name, is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.commit()
    return u


def _client(user: User) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _runs(db, user_id: int, rule_id, n: int, status: str = "succeeded", at=None, prefix: str = "admin",
                error=None) -> None:
    await db.execute(CmChainRun.__table__.insert(), [
        {"rule_id": rule_id, "rule_version": 1, "owner_user_id": user_id, "trigger_key": MADE.key, "error": error,
         "source_key": f"{prefix}:{i}", "depth": 0, "status": status, "vars": {}, "started_at": at or utcnow()}
        for i in range(n)])
    await db.commit()


async def _clips(db, n: int, at=None, **owner) -> None:
    db.add_all([CmEvent(key=cm_chain_limits.CLIP_RESERVED, occurred_at=at or utcnow(), data={}, **owner)
                for _ in range(n)])
    await db.commit()


async def test_admin_chain_is_refused_to_a_member(db_app):
    member = await _member(db_app, "membre@t.dev")
    routes = [("GET", "/bricks", None), ("GET", "/plans", None), ("POST", "/plans", {"code": "p", "label": "P"}),
              ("PATCH", "/plans/1", {"label": "P"}), ("DELETE", "/plans/1", None),
              ("PUT", f"/users/{member.id}/plan", {"plan_id": None})]
    async with _client(member) as c:
        for method, path, body in routes:
            r = await c.request(method, CHAIN + path, json=body)
            assert r.status_code == 403 and r.json()["detail"] == "Réservé aux administrateurs", path


async def test_brick_exception_per_person_is_accepted_and_left_out_of_override_counts(db_app):
    db = db_app
    boss = await make_user(db, "boss@t.dev")
    anna = await _member(db, "anna@t.dev", "Anna Test")
    key = f"brick.{SEND.key}"
    async with _client(boss) as c:
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/{key}", json={"enabled": True, "note": "essai"})
        assert r.status_code == 200 and set(r.json()["features"]) == {f.key for f in cm_features.REGISTRY}
        assert await cm_features.has(db, anna, key)
        assert (await c.get("/api/cm/admin")).json()["users"]["overrides"] == 0
        assert (await c.get("/api/cm/admin/users", params={"filter": "override"})).json()["total"] == 0
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/{key}", json={"enabled": None})
        assert r.status_code == 200 and not await cm_features.has(db, anna, key)


async def test_brick_sheet_lists_every_brick_with_its_rules_exceptions_and_plans(db_app):
    db = db_app
    boss = await make_user(db, "boss@t.dev")
    anna = await _member(db, "anna@t.dev", "Anna Test")
    await make_rule(db, boss, block(MADE.key), [{**block(LOOP.key), "steps": [block(NOTE.key, text="a"),
                                                                              block(NOTE.key, text="b")]}])
    await make_rule(db, boss, block(MADE.key), [block(NOTE.key, text="c")])
    async with _client(boss) as c:
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/brick.{SEND.key}",
                        json={"enabled": True, "note": "essai"})
        assert r.status_code == 200
        assert (await c.put(f"/api/cm/admin/features/brick.{NOTE.key}", json={"default": False})).status_code == 200
        plan = (await c.post(f"{CHAIN}/plans", json={"code": "pro", "label": "Pro",
                                                       "features": [f"brick.{SEND.key}"]})).json()
        body = (await c.get(f"{CHAIN}/bricks")).json()["bricks"]
    by_key = {b["key"]: b for b in body}
    assert list(by_key) == [MADE.key, NOTE.key, LOOP.key, SEND.key, LATER.key]
    assert {k: by_key[k]["rules"] for k in by_key} == {MADE.key: 2, NOTE.key: 2, LOOP.key: 1, SEND.key: 0,
                                                       LATER.key: 0}
    send = by_key[SEND.key]
    assert {k: send[k] for k in ("feature", "kind", "provider", "version", "label", "summary_en", "usable", "effect",
                                 "default", "auto")} == {
        "feature": f"brick.{SEND.key}", "kind": "action", "provider": "test", "version": 1, "label": NOTE.label,
        "summary_en": NOTE.summary_en, "usable": True, "effect": "external", "default": None, "auto": "Admins de CM"}
    assert send["inputs"] == [
        {"name": "to", "type": "string", "required": True, "title": "Destinataire", "source": "contacts"},
        {"name": "tags", "type": "array", "required": False, "title": None, "source": "tags"},
        {"name": "extra", "type": "json", "required": False, "title": None, "source": None}]
    assert send["outputs"] == [{"name": "text", "type": "text"}] and send["cost"] == {"dm": 1, "claude_eur": 0.02}
    assert [(e["user_id"], e["name"], e["email"], e["enabled"], e["note"]) for e in send["exceptions"]] == [
        (anna.id, "Anna Test", "anna@t.dev", True, "essai")]
    assert send["plans"] == [{"id": plan["id"], "code": "pro", "label": "Pro"}]
    assert by_key[NOTE.key]["default"] is False and by_key[NOTE.key]["plans"] == []
    assert by_key[MADE.key]["outputs"] == [{"name": "thing.id", "type": "integer"},
                                           {"name": "level", "type": "integer"}]
    assert by_key[LATER.key]["usable"] is False and by_key[MADE.key]["cost"] == {}
    assert await cm_features.has(db, anna, f"brick.{SEND.key}")


async def test_plans_are_created_updated_and_deleted_with_their_refusals(db_app):
    db = db_app
    boss = await make_user(db, "boss@t.dev")
    async with _client(boss) as c:
        r = await c.post(f"{CHAIN}/plans", json={"code": " Pro ", "label": "Pro", "price_cents": 900,
                                                  "features": [f"brick.{SEND.key}", f"brick.{NOTE.key}"],
                                                  "limits": {"chain_rules": 10}})
        assert r.status_code == 201
        plan = r.json()
        assert {k: plan[k] for k in ("code", "label", "price_cents", "features", "limits")} == {
            "code": "pro", "label": "Pro", "price_cents": 900, "features": [f"brick.{NOTE.key}", f"brick.{SEND.key}"],
            "limits": {"chain_rules": 10, "chain_runs_month": None, "clip_jobs_month": None}}
        refusals = [({"code": "pro", "label": "Bis"}, 409, "plan_code_taken"),
                    ({"code": "a b", "label": "X"}, 422, "plan_code_invalid"),
                    ({"code": "x", "label": ""}, 422, "plan_label_invalid"),
                    ({"code": "x", "label": "X", "price_cents": -1}, 422, "plan_price_invalid"),
                    ({"code": "x", "label": "X", "features": ["flags"]}, 422, "plan_feature_invalid"),
                    ({"code": "x", "label": "X", "features": ["brick.test.nope"]}, 422, "plan_feature_unknown"),
                    ({"code": "x", "label": "X", "limits": {"chain_rules": "5"}}, 422, "plan_limit_invalid"),
                    ({"code": "x", "label": "X", "limits": {"seats": 5}}, 422, "plan_limit_unknown")]
        for payload, code, error in refusals:
            r = await c.post(f"{CHAIN}/plans", json=payload)
            assert (r.status_code, r.json()["detail"]["code"]) == (code, error), payload
            assert r.json()["detail"]["message"]
        assert (await c.post(f"{CHAIN}/plans", json={"code": "x", "label": "X",
                                                     "limits": {"seats": 5}})).json()["detail"]["key"] == "seats"

        r = await c.patch(f"{CHAIN}/plans/{plan['id']}", json={"label": "Pro+", "limits": {"chain_runs_month": 50}})
        assert r.status_code == 200 and r.json()["label"] == "Pro+" and r.json()["price_cents"] == 900
        assert r.json()["limits"] == {"chain_rules": None, "chain_runs_month": 50, "clip_jobs_month": None}
        other = (await c.post(f"{CHAIN}/plans", json={"code": "base", "label": "Base"})).json()
        r = await c.patch(f"{CHAIN}/plans/{other['id']}", json={"code": "pro"})
        assert (r.status_code, r.json()["detail"]["code"]) == (409, "plan_code_taken")
        r = await c.patch(f"{CHAIN}/plans/999999", json={"label": "X"})
        assert (r.status_code, r.json()["detail"]["code"]) == (404, "plan_not_found")

        listed = (await c.get(f"{CHAIN}/plans")).json()
        assert listed["limits"] == ["chain_rules", "chain_runs_month", "clip_jobs_month"]
        assert [p["code"] for p in listed["plans"]] == ["base", "pro"]
        assert all(p["holders"] == [] for p in listed["plans"])
        assert (await c.delete(f"{CHAIN}/plans/{other['id']}")).json() == {"ok": True}
        r = await c.delete(f"{CHAIN}/plans/{other['id']}")
        assert (r.status_code, r.json()["detail"]["code"]) == (404, "plan_not_found")


async def test_assigned_plan_shows_its_holders_usage_and_cannot_be_deleted(db_app):
    db = db_app
    boss = await make_user(db, "boss@t.dev")
    anna = await make_user(db, "anna@t.dev")
    rule = await make_rule(db, anna, block(MADE.key), [block(NOTE.key, text="x")])
    await _runs(db, anna.id, rule.id, 3)
    async with _client(boss) as c:
        plan = (await c.post(f"{CHAIN}/plans", json={"code": "pro", "label": "Pro",
                                                       "limits": {"chain_rules": 5, "chain_runs_month": 100}})).json()
        r = await c.put(f"{CHAIN}/users/{anna.id}/plan", json={"plan_id": plan["id"]})
        assert r.status_code == 200
        usage = {"chain_rules": {"used": 1, "max": 5}, "chain_runs_month": {"used": 3, "max": 100},
                 "clip_jobs_month": {"used": 0, "max": None}}
        assert r.json()["user_id"] == anna.id and r.json()["plan"]["code"] == "pro" and r.json()["usage"] == usage

        holders = (await c.get(f"{CHAIN}/plans")).json()["plans"][0]["holders"]
        assert [(h["user_id"], h["email"], h["usage"]) for h in holders] == [(anna.id, "anna@t.dev", usage)]
        assert holders[0]["since"]
        r = await c.delete(f"{CHAIN}/plans/{plan['id']}")
        assert (r.status_code, r.json()["detail"]["code"]) == (409, "plan_in_use")

        r = await c.put(f"{CHAIN}/users/{anna.id}/plan", json={"plan_id": 999999})
        assert (r.status_code, r.json()["detail"]["code"]) == (404, "plan_not_found")
        r = await c.put(f"{CHAIN}/users/999999/plan", json={"plan_id": plan["id"]})
        assert (r.status_code, r.json()["detail"]["code"]) == (404, "user_not_found")

        r = await c.put(f"{CHAIN}/users/{anna.id}/plan", json={"plan_id": None})
        assert r.json() == {"user_id": anna.id, "plan": None, "usage": None}
        assert (await c.get(f"{CHAIN}/plans")).json()["plans"][0]["holders"] == []
        assert (await c.delete(f"{CHAIN}/plans/{plan['id']}")).status_code == 200


async def test_grouped_usage_counts_equal_the_individual_counts(db_app):
    db = db_app
    anna, bob = await make_user(db, "anna@t.dev"), await make_user(db, "bob@t.dev")
    idle = await _member(db, "idle@t.dev")
    kept = await make_rule(db, anna, block(MADE.key), [block(NOTE.key, text="a")])
    await make_rule(db, anna, block(MADE.key), [block(NOTE.key, text="b")])
    bob_rule = await make_rule(db, bob, block(MADE.key), [block(NOTE.key, text="c")])
    last_month = utcnow() - timedelta(days=40)
    await _runs(db, anna.id, kept.id, 3, prefix="ok")
    await _runs(db, anna.id, kept.id, 2, status="skipped", prefix="skip")
    await _runs(db, anna.id, kept.id, 1, status="cancelled", prefix="cancel")
    await _runs(db, anna.id, None, 2, status="cancelled", prefix="orphan", error=cm_chain_limits.RULE_DELETED)
    await _runs(db, anna.id, None, 1, status="cancelled", prefix="stopped")
    await _runs(db, anna.id, kept.id, 2, at=last_month, prefix="old")
    await _runs(db, bob.id, bob_rule.id, 1, status="failed", prefix="bob")
    await _clips(db, 2, owner_user_id=anna.id)
    await _clips(db, 1, at=last_month, owner_user_id=anna.id)
    await _clips(db, 1, owner_user_id=anna.id, organization_id=1)
    ids = [anna.id, bob.id, idle.id]
    grouped = await cm_chain_admin.used_by(db, ids)
    assert grouped[anna.id] == {"chain_rules": 2, "chain_runs_month": 5, "clip_jobs_month": 2}
    for uid in ids:
        assert grouped[uid] == {"chain_rules": await cm_chain_limits.rules_count(db, uid),
                                "chain_runs_month": await cm_chain_limits.runs_month(db, uid),
                                "clip_jobs_month": await cm_chain_limits.clip_jobs_month(db, uid)}, uid
    assert grouped[idle.id] == {"chain_rules": 0, "chain_runs_month": 0, "clip_jobs_month": 0}
    assert await cm_chain_admin.used_by(db, []) == {}


async def test_plans_list_reads_usage_in_constant_queries(db_app):
    db = db_app
    boss = await make_user(db, "boss@t.dev")
    plan = await cm_plans.create(db, code="pro", label="Pro", limits={"chain_rules": 5})
    engine = db.bind.sync_engine
    usage_tables = re.compile(r"FROM (cm_chain_rules|cm_chain_runs|cm_events)\b")

    async def listed(holders: int) -> tuple[int, int]:
        """Statements de `GET /plans` (tous, et ceux qui lisent la consommation) une fois `holders` titulaires."""
        while len((await cm_chain_admin.plans(db))[0]["holders"]) < holders:
            await cm_plans.assign(db, (await _member(db, f"h{utcnow().timestamp()}@t.dev")).id, plan.id)
        statements: list[str] = []

        def count(conn, cursor, statement, *args):
            statements.append(statement)
        event.listen(engine, "before_cursor_execute", count)
        try:
            async with _client(boss) as c:
                body = (await c.get(f"{CHAIN}/plans")).json()
        finally:
            event.remove(engine, "before_cursor_execute", count)
        assert len(body["plans"][0]["holders"]) == holders
        return len(statements), sum(1 for s in statements if usage_tables.search(s))

    async with _client(boss) as c:
        assert (await c.get(f"{CHAIN}/plans")).status_code == 200      # caches de premier appel remplis hors mesure
    one, five = await listed(1), await listed(5)
    assert one == five and one[1] == 3
