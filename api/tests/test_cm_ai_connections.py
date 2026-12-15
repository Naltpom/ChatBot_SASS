"""Connexions IA de la personne (routers/cm_ai_connections.py) : liste de mes connexions vivantes, révocation (la
mienne, celle d'une autre personne → 404, toutes), journal sans contenu paginé par curseur, session cm seulement,
servies même quand l'interrupteur global du MCP est coupé.

Vraie base jetable (real_db)."""
import base64
import hashlib
import secrets

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.emails import McpAuditLog
from src.models.user import User
from src.services import cm_ai_connections, cm_user_mcp
from src.cm.core import features as cm_features
from src.services.cm_ai_connections import APP
from src.services.mcp_oauth import OAuthError

BASE = "https://cm.chapote.fr"
CLAUDE = "https://claude.ai/api/mcp/auth_callback"


@pytest_asyncio.fixture
async def env(pg_engine, pg_session, monkeypatch):
    await cm_ai_connections.set_global(pg_session, True, None, None)
    monkeypatch.setattr(settings, "CM_URL", BASE)
    monkeypatch.setattr(cm_user_mcp, "SessionFactory",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))

    async def ok(key):
        return True
    monkeypatch.setattr(cm_user_mcp.cm_user_mcp_anon_limiter, "check", ok)

    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    try:
        yield pg_session
    finally:
        app.dependency_overrides.pop(get_db, None)
        cm_ai_connections.clear_global_cache()


def http(user: User | None = None) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _user(db, email: str) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, email_verified=True)
    db.add(u)
    await db.commit()
    await cm_features.set_mcp_access(db, u.id, True, None)
    return u


async def _connect(db, user: User, name: str = "Claude", scope: str = "content:read content:write") -> tuple:
    """Connexion ouverte par le socle OAuth, comme après un consentement : (client, jetons)."""
    client, _ = await APP.register_client(db, {"client_name": name, "redirect_uris": [CLAUDE]}, None)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    code = await APP.create_code(db, client, user.id, CLAUDE, challenge, scope, None)
    await db.commit()
    return client, await APP.exchange_code(db, client, code, CLAUDE, verifier, None)


async def _mcp_status(token: str) -> int:
    async with http() as c:
        r = await c.post("/api/cm/user-mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                         headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"})
    return r.status_code


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_list_and_revoke(env):
    me, other = await _user(env, "me@t.dev"), await _user(env, "other@t.dev")
    c1, t1 = await _connect(env, me, "Claude")
    c2, t2 = await _connect(env, me, "Claude Code", scope="community:read")
    _, t3 = await _connect(env, other, "Claude")
    async with http(other) as c:
        others = (await c.get("/api/cm/ai-connections")).json()["connections"]
    async with http(me) as c:
        data = (await c.get("/api/cm/ai-connections")).json()
        assert data["mcp_enabled"] is True and data["mcp_global_enabled"] is True
        assert [(x["client_name"], x["apps"]) for x in data["connections"]] == [
            ("Claude Code", {"community": "read"}), ("Claude", {"content": "write"})]
        first = data["connections"][1]
        assert first["redirect_host"] == "claude.ai" and first["expires_at"] and first["created_at"]
        # L'identifiant d'une connexion ne change pas au rafraîchissement.
        t1 = await APP.refresh_tokens(env, c1, t1["refresh_token"])
        again = (await c.get("/api/cm/ai-connections")).json()["connections"]
        assert [x["id"] for x in again] == [x["id"] for x in data["connections"]]

        assert (await c.delete(f"/api/cm/ai-connections/{others[0]['id']}")).status_code == 404
        assert await _mcp_status(t3["access_token"]) != 401

        assert (await c.delete(f"/api/cm/ai-connections/{first['id']}")).json() == {"ok": True}
        assert await _mcp_status(t1["access_token"]) == 401
        with pytest.raises(OAuthError) as e:
            await APP.refresh_tokens(env, c1, t1["refresh_token"])
        assert e.value.error == "invalid_grant"
        assert [x["client_name"] for x in (await c.get("/api/cm/ai-connections")).json()["connections"]] == [
            "Claude Code"]

        assert (await c.delete("/api/cm/ai-connections")).json() == {"revoked": 1}
        assert await _mcp_status(t2["access_token"]) == 401
        assert (await c.get("/api/cm/ai-connections")).json()["connections"] == []
    async with http(other) as c:
        assert len((await c.get("/api/cm/ai-connections")).json()["connections"]) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_journal_without_content_and_cursor(env):
    me, other = await _user(env, "me@t.dev"), await _user(env, "other@t.dev")
    client, _ = await _connect(env, me)
    for i in range(3):
        env.add(McpAuditLog(app="cm", client_pk=client.id, user_id=me.id, tool=f"content_tool_{i}", status="ok",
                            duration_ms=12, items=i, object_ref=f"post:{i}"))
    env.add(McpAuditLog(app="cm", user_id=other.id, tool="autre", status="ok"))
    env.add(McpAuditLog(app="emails", user_id=me.id, tool="list_accounts", status="ok"))
    await env.commit()
    async with http(me) as c:
        r = await c.get("/api/cm/ai-connections/journal", params={"limit": 2})
        page = r.json()
        assert [x["tool"] for x in page] == ["content_tool_2", "content_tool_1"]
        assert set(page[0]) == {"id", "at", "client", "tool", "status", "error_code", "duration_ms", "items", "object"}
        assert page[0]["client"] == "Claude" and page[0]["object"] == "post:2"
        nxt = r.headers["x-next-cursor"]
        r = await c.get("/api/cm/ai-connections/journal", params={"limit": 2, "cursor": nxt})
        tools = [x["tool"] for x in r.json()]
        assert tools[0] == "content_tool_0" and "autre" not in tools and "list_accounts" not in tools
        assert "x-next-cursor" not in r.headers


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_session_only(env):
    me = await _user(env, "me@t.dev")
    async with http(me) as c:
        r = await c.get("/api/cm/ai-connections", headers={"Authorization": "Bearer ccm_at_x"})
        assert r.status_code == 403
    async with http() as anon:
        assert (await anon.get("/api/cm/ai-connections")).status_code == 401
    await cm_ai_connections.set_global(env, False, None, None)
    async with http(me) as c:
        r = await c.get("/api/cm/ai-connections")
        assert r.status_code == 200 and r.json()["mcp_global_enabled"] is False
        assert (await c.delete("/api/cm/ai-connections")).status_code == 200
