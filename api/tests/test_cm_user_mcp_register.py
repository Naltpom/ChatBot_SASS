"""MCP utilisateur de cm : découverte OAuth, 401 et WWW-Authenticate, interrupteur global coupé (refus, découverte et
connexions IA servies), inscription filtrée (boucle locale à port libre), clients jamais utilisés supprimés par le
ménage horaire.

Vraie base jetable (real_db)."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from src.core.config import settings
from src.core.time import utcnow
from src.models.emails import McpOAuthClient, McpOAuthCode
from src.services import cm_ai_connections, cm_jobs

from helpers.cm_user_mcp_oauth import env  # noqa: F401  (fixture)
from helpers.cm_user_mcp_oauth import ALL_SCOPES, BASE, CLAUDE, P, _authorize, _pkce, _register, _user, as_, http


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_discovery_and_401(env):
    async with http() as c:
        r = await c.post(P, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r.status_code == 401
        assert r.headers["www-authenticate"] == f'Bearer resource_metadata="{BASE}/.well-known/oauth-protected-resource"'
        r = await c.post(P, json={}, headers={"Authorization": "Bearer ccm_at_faux"})
        assert r.status_code == 401 and 'error="invalid_token"' in r.headers["www-authenticate"]
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            prm = (await c.get(P + path)).json()
            assert prm["resource"] == f"{BASE}/mcp" and prm["authorization_servers"] == [BASE]
        asm = (await c.get(f"{P}/.well-known/oauth-authorization-server")).json()
        assert asm["issuer"] == BASE and asm["code_challenge_methods_supported"] == ["S256"]
        assert {asm[f"{k}_endpoint"] for k in ("authorization", "token", "registration", "revocation")} == {
            f"{BASE}/oauth/authorize", f"{BASE}/oauth/token", f"{BASE}/oauth/register", f"{BASE}/oauth/revoke"}
        assert asm["scopes_supported"] == ALL_SCOPES.split()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_switch_off_refuses_but_serves_discovery_and_connections(env):
    u = await _user(env, "a@t.dev")
    async with http() as c:
        client = (await _register(c, [CLAUDE])).json()
        await cm_ai_connections.set_global(env, False, None, None)
        r = await c.post(P, json={})
        assert r.status_code == 503 and r.json()["error"]["message"] == cm_ai_connections.GLOBAL_OFF_MESSAGE
        for path in ("/.well-known/oauth-authorization-server", "/.well-known/oauth-protected-resource",
                     "/.well-known/oauth-protected-resource/mcp"):
            assert (await c.get(P + path)).status_code == 200, path
        r = await _register(c, [CLAUDE])
        assert r.status_code == 503 and r.json()["error"] == "temporarily_unavailable"
        assert (await c.post(f"{P}/oauth/token", data={})).status_code == 503
        as_(c, u)
        _, challenge = _pkce()
        page = await _authorize(c, client["client_id"], challenge)
        assert page.status_code == 503 and "temporairement coupé" in page.text and 'name="req"' not in page.text
        assert (await c.post(f"{P}/oauth/consent", data={"req": "x", "decision": "allow"},
                             headers={"Origin": BASE})).status_code == 503
        assert (await env.execute(select(func.count(McpOAuthCode.id)))).scalar_one() == 0
        r = await c.get("/api/cm/ai-connections")
        assert r.status_code == 200 and r.json()["mcp_global_enabled"] is False
        assert (await c.get("/api/cm/ai-connections/journal")).status_code == 200
        assert (await c.delete("/api/cm/ai-connections")).json() == {"revoked": 0}

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_register_redirects_and_loopback_port(env, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    async with http() as c:
        for uri in (CLAUDE, "http://localhost:33418/callback", "http://127.0.0.1:5173/cb"):
            assert (await _register(c, [uri])).status_code == 201, uri
        for uri in ("https://evil.example/cb", "http://evil.example/cb"):
            r = await _register(c, [uri])
            assert r.status_code == 400 and r.json()["error"] == "invalid_redirect_uri"
        u = await _user(env, "a@t.dev")
        client = (await _register(c, ["http://localhost:33418/callback"], name="Claude Code")).json()
        _, challenge = _pkce()
        as_(c, u)
        page = await _authorize(c, client["client_id"], challenge, redirect="http://localhost:40001/callback")
        assert page.status_code == 200 and "localhost:40001" in page.text
        bad = await _authorize(c, client["client_id"], challenge, redirect="http://localhost:40001/autre")
        assert bad.status_code == 400 and 'name="req"' not in bad.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_housekeeping_purges_unused_clients(env, monkeypatch):
    async with http() as c:
        stale = (await _register(c, [CLAUDE], name="Ancien")).json()["client_id"]
        fresh = (await _register(c, [CLAUDE], name="Récent")).json()["client_id"]
    await env.execute(update(McpOAuthClient).where(McpOAuthClient.client_id == stale)
                      .values(created_at=utcnow() - timedelta(hours=25)))
    await env.commit()
    monkeypatch.setattr(cm_jobs, "_housekeeping_at", 0.0)
    await cm_jobs.housekeeping(env)
    left = (await env.execute(select(McpOAuthClient.client_id).where(McpOAuthClient.app == "cm"))).scalars().all()
    assert left == [fresh]
