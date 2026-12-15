"""Chain Maker, secrets du tiroir : routes `/api/cm/chain/secrets` (cm/apps/chain/hooks/router.py) et service
cm_chain_secrets (valeur chiffrée, jamais rendue, source `chain.secrets`). Vraie base jetable."""
import httpx
import pytest
from sqlalchemy import select

from chain_helpers import make_user
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.cm_chain import CmChainSecret
from src.models.user import User
from src.services import cm_bricks, crypto
from src.cm.apps.chain import secrets as cm_chain_secrets
from src.cm.core import tenant as cm_tenant

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

SERVICE = "jeton-de-service-chain-secrets"
ADMIN = "admin@example.test"
VALUE = "valeur-secrete-0123456789"


@pytest.fixture
def env(pg_session, monkeypatch):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", ADMIN)
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


def _client(user: int = None, *, token=None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": "cm"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user))
    return c


async def _admin(db, email=ADMIN) -> int:
    u = await make_user(db, email)
    await db.commit()
    return u.id


async def _rows(db) -> list[CmChainSecret]:
    return list((await db.execute(select(CmChainSecret).order_by(CmChainSecret.id)
                                  .execution_options(populate_existing=True))).scalars())


async def test_put_list_replace_and_delete_never_show_the_value(env):
    u = await _admin(env)
    async with _client(u) as c:
        r = await c.put("/api/cm/chain/secrets/discord", json={"value": f"  {VALUE}  "})
        assert r.status_code == 200 and set(r.json()) == {"name", "updated_at"} and r.json()["name"] == "discord"
        assert (await c.put("/api/cm/chain/secrets/zapier", json={"value": "autre-valeur"})).status_code == 200
        r = await c.get("/api/cm/chain/secrets")
        assert r.status_code == 200 and [s["name"] for s in r.json()] == ["discord", "zapier"]
        assert all(set(s) == {"name", "updated_at"} for s in r.json()) and VALUE not in r.text
        (row, _) = await _rows(env)
        assert row.value_enc != VALUE and crypto.decrypt_secret(row.value_enc) == VALUE

        assert (await c.put("/api/cm/chain/secrets/discord", json={"value": "nouvelle-valeur"})).status_code == 200
        rows = await _rows(env)
        assert len(rows) == 2 and crypto.decrypt_secret(rows[0].value_enc) == "nouvelle-valeur"

        assert (await c.delete("/api/cm/chain/secrets/discord")).json() == {"ok": True}
        r = await c.delete("/api/cm/chain/secrets/discord")
        assert r.status_code == 404 and r.json()["detail"]["code"] == "secret_not_found"
        assert [s["name"] for s in (await c.get("/api/cm/chain/secrets")).json()] == ["zapier"]


@pytest.mark.parametrize("name", ["Discord", "1abc", "mon-secret", "a" * 41, "é"])
async def test_invalid_name_is_refused(env, name):
    u = await _admin(env)
    async with _client(u) as c:
        r = await c.put(f"/api/cm/chain/secrets/{name}", json={"value": VALUE})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "secret_name"
    assert await _rows(env) == []


@pytest.mark.parametrize("value", [None, "", "   ", "clé-accentuée", "ligne\nsuivante", "x" * 7, "  1234567  ",
                                   "x" * (cm_chain_secrets.VALUE_MAX + 1)])
async def test_invalid_value_is_refused(env, value):
    u = await _admin(env)
    async with _client(u) as c:
        r = await c.put("/api/cm/chain/secrets/discord", json={"value": value})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "secret_value"


async def test_service_token_is_refused_everywhere(env):
    u = await _admin(env)
    async with _client(u) as c:
        await c.put("/api/cm/chain/secrets/discord", json={"value": VALUE})
    async with _client(token=SERVICE) as c:
        for method, json_body in (("GET", None), ("PUT", {"value": "x"}), ("DELETE", None)):
            path = "/api/cm/chain/secrets" if method == "GET" else "/api/cm/chain/secrets/discord"
            r = await c.request(method, path, json=json_body)
            assert r.status_code == 403 and r.json()["detail"]["code"] == "chain_forbidden", method
    assert crypto.decrypt_secret((await _rows(env))[0].value_enc) == VALUE


async def test_secrets_stay_in_their_drawer(env):
    alice, bob = await _admin(env, "alice@example.test"), await _admin(env, "bob@example.test")
    async with _client(alice) as c:
        await c.put("/api/cm/chain/secrets/discord", json={"value": VALUE})
    async with _client(bob) as c:
        assert (await c.get("/api/cm/chain/secrets")).json() == []
        assert (await c.delete("/api/cm/chain/secrets/discord")).status_code == 404
        assert (await c.put("/api/cm/chain/secrets/discord", json={"value": "secret de bob"})).status_code == 200
        r = await c.get("/api/cm/chain/secrets", params={"org_id": -alice})
        assert r.status_code == 404 and VALUE not in r.text
    users = {u.id: u for u in (await env.execute(select(User))).scalars()}
    alice_drawer = await cm_tenant.tenant(env, users[alice], None)
    bob_drawer = await cm_tenant.tenant(env, users[bob], None)
    assert await cm_chain_secrets.value(env, alice_drawer, "discord") == VALUE
    assert await cm_chain_secrets.value(env, bob_drawer, "discord") == "secret de bob"
    assert await cm_chain_secrets.value(env, bob_drawer, "absent") is None
    assert await cm_bricks.choices_for("chain.secrets", env, alice_drawer) == [{"value": "discord", "label": "discord"}]


async def test_secrets_per_drawer_are_capped(env, monkeypatch):
    monkeypatch.setattr(cm_chain_secrets, "SECRETS_MAX", 2)
    u = await _admin(env)
    async with _client(u) as c:
        for name in ("un", "deux"):
            assert (await c.put(f"/api/cm/chain/secrets/{name}", json={"value": "valeur-v1"})).status_code == 200
        r = await c.put("/api/cm/chain/secrets/trois", json={"value": "valeur-v1"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "secrets_max"
        assert (await c.put("/api/cm/chain/secrets/deux", json={"value": "valeur-w1"})).status_code == 200


async def test_value_of_eight_characters_is_accepted(env):
    u = await _admin(env)
    async with _client(u) as c:
        r = await c.put("/api/cm/chain/secrets/court", json={"value": " 12345678 "})
    assert r.status_code == 200 and crypto.decrypt_secret((await _rows(env))[0].value_enc) == "12345678"


async def test_same_name_added_at_the_same_time_is_replaced(env, monkeypatch):
    u = await _admin(env)
    tenant = await cm_tenant.tenant(env, await env.get(User, u), None)
    await cm_chain_secrets.put(env, tenant, "discord", VALUE)
    real_row, seen = cm_chain_secrets._row, []

    async def not_yet_visible(db, drawer, name):
        seen.append(name)
        return None if len(seen) == 1 else await real_row(db, drawer, name)

    monkeypatch.setattr(cm_chain_secrets, "_row", not_yet_visible)
    row = await cm_chain_secrets.put(env, tenant, "discord", "valeur-concurrente")
    rows = await _rows(env)
    assert len(seen) == 2 and len(rows) == 1 and rows[0].id == row.id
    assert crypto.decrypt_secret(rows[0].value_enc) == "valeur-concurrente"


async def test_count_is_made_under_the_drawer_lock(env, monkeypatch):
    u = await _admin(env)
    tenant = await cm_tenant.tenant(env, await env.get(User, u), None)
    statements = []

    def spy(real):
        async def run(statement, *a, **k):
            statements.append(str(statement))
            return await real(statement, *a, **k)
        return run

    monkeypatch.setattr(env, "execute", spy(env.execute))
    monkeypatch.setattr(env, "scalar", spy(env.scalar))
    await cm_chain_secrets.put(env, tenant, "discord", VALUE)
    lock = next(i for i, s in enumerate(statements) if "pg_advisory_xact_lock" in s)
    count = next(i for i, s in enumerate(statements) if "count(" in s.lower())
    assert lock < count
