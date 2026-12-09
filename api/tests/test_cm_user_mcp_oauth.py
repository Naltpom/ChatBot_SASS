"""MCP utilisateur de cm : découverte OAuth, 401 et WWW-Authenticate, inscription filtrée (boucle locale à port libre),
flux complet avec la page de consentement (apps, niveau, refus), sans session, « MCP disponible » éteint, drapeau
éteint, contrôles à chaque appel (inactif, âge, liste d'attente, maintenance, MCP éteint puis rallumé), liste des
outils filtrée, `my_access`, requêtes sans état, limite par connexion, canal app des contrôles du propriétaire.

Vraie base jetable (real_db)."""
import asyncio
import base64
import hashlib
import html
import json
import re
import secrets
from datetime import date
from typing import Optional
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.i18n import EN
from src.main import app
from src.models.cm import CmProfile
from src.models.cm_mobile import CmUserIdentity
from src.models.emails import McpAuditLog, McpOAuthCode
from src.models.user import User
from src.services import cm_features, cm_platform_access, cm_user_mcp, cm_user_mcp_bridge, rate_limit
from src.services.rate_limit import RateLimiter

BASE = "https://cm.chapote.fr"
P = "/api/cm/user-mcp"
CLAUDE = "https://claude.ai/api/mcp/auth_callback"
ALL_SCOPES = "content:read content:write community:read community:write"
LIMITERS = ("cm_user_mcp_register_limiter", "cm_user_mcp_authorize_limiter", "cm_user_mcp_token_limiter",
            "cm_user_mcp_limiter", "cm_user_mcp_anon_limiter")


@pytest_asyncio.fixture
async def env(pg_engine, pg_session, monkeypatch):
    monkeypatch.setattr(settings, "CM_USER_MCP_ENABLED", True)
    monkeypatch.setattr(settings, "CM_URL", BASE)
    monkeypatch.setattr(cm_user_mcp, "SessionFactory",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    # Limiteurs en mémoire partagés par toute la suite : neutralisés (un test dédié vérifie la limite par connexion).
    for name in LIMITERS:
        async def ok(key, _name=name):
            return True
        monkeypatch.setattr(getattr(rate_limit, name), "check", ok)

    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    # Le gestionnaire MCP ouvre un groupe de tâches anyio : il naît et finit dans la même tâche.
    started, stop = asyncio.Event(), asyncio.Event()

    async def serve():
        async with cm_user_mcp.running():
            started.set()
            await stop.wait()
    task = asyncio.create_task(serve())
    await started.wait()
    try:
        yield pg_session
    finally:
        stop.set()
        await task
        app.dependency_overrides.pop(get_db, None)


def http() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)


async def _user(db, email: str, mcp: bool = True, **kw) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, email_verified=True, **kw)
    db.add(u)
    await db.commit()
    if mcp:
        await cm_features.set_mcp_access(db, u.id, True, None)
    return u


def as_(c: httpx.AsyncClient, user: Optional[User]) -> httpx.AsyncClient:
    c.cookies.clear()
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


async def _register(c, uris: list[str], name: str = "Claude") -> httpx.Response:
    return await c.post(f"{P}/oauth/register", json={"client_name": name, "redirect_uris": uris,
                                                      "token_endpoint_auth_method": "none"})


async def _authorize(c, client_id: str, challenge: str, redirect: str = CLAUDE, scope: str = ALL_SCOPES,
                     **extra) -> httpx.Response:
    return await c.get(f"{P}/oauth/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect, "code_challenge": challenge,
        "code_challenge_method": "S256", "state": "etat-1", "scope": scope, "resource": f"{BASE}/mcp", **extra})


def _req(page: str) -> str:
    return html.unescape(re.search(r'name="req" value="([^"]+)"', page).group(1))


async def _consent(c, page: str, decision: str = "allow", apps=("content", "community"), level: str = "write",
                   origin: Optional[str] = BASE) -> httpx.Response:
    headers = {"Origin": origin} if origin else {}
    return await c.post(f"{P}/oauth/consent", data={"req": _req(page), "decision": decision, "apps": list(apps),
                                                     "level": level}, headers=headers)


def _back(page: str) -> dict:
    url = html.unescape(re.search(r'http-equiv="refresh" content="0;url=([^"]+)"', page).group(1))
    p = urlparse(url)
    return {"base": f"{p.scheme}://{p.netloc}{p.path}", **{k: v[0] for k, v in parse_qs(p.query).items()}}


async def _flow(c, user: User, apps=("content", "community"), level: str = "write", scope: str = ALL_SCOPES,
                redirect: str = CLAUDE) -> tuple[dict, dict]:
    client = (await _register(c, [redirect])).json()
    verifier, challenge = _pkce()
    as_(c, user)
    page = await _authorize(c, client["client_id"], challenge, redirect=redirect, scope=scope)
    assert page.status_code == 200 and 'name="req"' in page.text, page.text
    back = _back((await _consent(c, page.text, apps=apps, level=level)).text)
    as_(c, None)
    r = await c.post(f"{P}/oauth/token", data={"grant_type": "authorization_code", "code": back["code"],
                                               "redirect_uri": redirect, "client_id": client["client_id"],
                                               "code_verifier": verifier, "resource": f"{BASE}/mcp"})
    assert r.status_code == 200, r.text
    return client, r.json()


async def rpc(c, token: str, method: str, params: Optional[dict] = None) -> httpx.Response:
    return await c.post(P, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
                                 "Content-Type": "application/json"})


async def tool(c, token: str, name: str, **args) -> tuple[bool, object]:
    r = await rpc(c, token, "tools/call", {"name": name, "arguments": args})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    text = result["content"][0]["text"]
    return (False, text) if result.get("isError") else (True, json.loads(text))


async def tool_names(c, token: str) -> set[str]:
    r = await rpc(c, token, "tools/list")
    assert r.status_code == 200, r.text
    return {t["name"] for t in r.json()["result"]["tools"]}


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
async def test_disabled_flag_is_404(env, monkeypatch):
    monkeypatch.setattr(settings, "CM_USER_MCP_ENABLED", False)
    u = await _user(env, "a@t.dev")
    async with http() as c:
        assert (await c.post(P, json={})).status_code == 404
        assert (await c.get(f"{P}/.well-known/oauth-authorization-server")).status_code == 404
        assert (await c.get(f"{P}/.well-known/oauth-protected-resource")).status_code == 404
        assert (await _register(c, [CLAUDE])).status_code == 404
        assert (await c.get(f"{P}/oauth/authorize")).status_code == 404
        assert (await c.post(f"{P}/oauth/token", data={})).status_code == 404
        as_(c, u)
        assert (await c.get("/api/cm/ai-connections")).status_code == 404
        assert (await c.get("/api/cm/ai-connections/journal")).status_code == 404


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
async def test_full_flow_with_consent_page(env):
    u = await _user(env, "toto@t.dev")
    async with http() as c:
        client = (await _register(c, [CLAUDE], name="Claude <b>")).json()
        verifier, challenge = _pkce()
        as_(c, u)
        page = await _authorize(c, client["client_id"], challenge)
        assert page.status_code == 200
        assert "Claude &lt;b&gt;" in page.text and "claude.ai" in page.text and "toto@t.dev" in page.text
        assert 'value="content"' in page.text and 'value="community"' in page.text and 'value="write"' in page.text
        assert "form-action 'self'" in page.headers["content-security-policy"]
        # Content seul, lecture seule : le scope du jeton reflète le choix.
        r = await _consent(c, page.text, apps=("content",), level="read")
        assert r.status_code == 200
        back = _back(r.text)
        assert back["base"] == CLAUDE and back["state"] == "etat-1"
        as_(c, None)
        r = await c.post(f"{P}/oauth/token", data={"grant_type": "authorization_code", "code": back["code"],
                                                   "redirect_uri": CLAUDE, "client_id": client["client_id"],
                                                   "code_verifier": verifier})
        tokens = r.json()
        assert r.status_code == 200 and tokens["scope"] == "content:read"
        assert tokens["expires_in"] == 3600 and tokens["refresh_token"].startswith("ccm_rt_")
        ok, data = await tool(c, tokens["access_token"], "my_access")
        assert ok and data["apps"] == {"content": "read"}

        # Refus : retour avec access_denied, aucun code.
        as_(c, u)
        page = await _authorize(c, client["client_id"], challenge)
        back = _back((await _consent(c, page.text, decision="deny")).text)
        assert back["error"] == "access_denied" and "code" not in back
        # Formulaire venu d'ailleurs : refusé.
        page = await _authorize(c, client["client_id"], challenge)
        assert (await _consent(c, page.text, origin="https://evil.example")).status_code == 403
        assert (await _consent(c, page.text, origin=None)).status_code == 403
        # Aucune app cochée : rien n'est émis.
        assert (await _consent(c, page.text, apps=())).status_code == 400


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_without_session_and_mcp_off(env):
    u = await _user(env, "a@t.dev", mcp=False)
    async with http() as c:
        client = (await _register(c, [CLAUDE])).json()
        _, challenge = _pkce()
        page = await _authorize(c, client["client_id"], challenge)
        assert page.status_code == 200 and 'name="req"' not in page.text
        login = html.unescape(re.search(r'href="(/connexion\?suite=[^"]+)"', page.text).group(1))
        suite = parse_qs(urlparse(login).query)["suite"][0]
        assert suite.startswith("/oauth/authorize?") and "client_id=" in suite
        assert f'href="{html.escape(suite)}"' in page.text            # « Continuer »
        as_(c, u)
        refused = await _authorize(c, client["client_id"], challenge)
        assert refused.status_code == 403 and "MCP" in refused.text and 'name="req"' not in refused.text
        assert (await env.execute(select(func.count(McpOAuthCode.id)))).scalar_one() == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_consent_offers_only_apps_open_to_mcp(env):
    u = await _user(env, "a@t.dev")
    await cm_features.set_user(env, u.id, "app_community", False, channel=cm_features.MCP)
    async with http() as c:
        client = (await _register(c, [CLAUDE])).json()
        _, challenge = _pkce()
        as_(c, u)
        page = await _authorize(c, client["client_id"], challenge, scope="content:read community:read")
        assert 'value="content"' in page.text and 'value="community"' not in page.text
        assert 'value="write"' not in page.text
        back = _back((await _consent(c, page.text, apps=("content", "community"), level="write")).text)
        code = (await env.execute(select(McpOAuthCode))).scalar_one()
        assert back["code"] and code.scope == "content:read"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_my_access(env):
    u = await _user(env, "toto@t.dev")
    await cm_features.set_user(env, u.id, "kind_story", False, channel=cm_features.MCP)
    await cm_features.set_user(env, u.id, "kind_image", False)
    async with http() as c:
        _, tokens = await _flow(c, u, apps=("content", "community"), level="write")
        ok, data = await tool(c, tokens["access_token"], "my_access")
    assert ok and data["user"] == {"name": "toto"}
    assert data["apps"] == {"content": "write", "community": "write"}
    closed = {f["key"]: f["closed_in"] for f in data["closed_features"]}
    assert closed["kind_story"] == "mcp" and closed["kind_image"] == "app"
    logged = (await env.execute(select(McpAuditLog).where(McpAuditLog.tool == "my_access"))).scalar_one()
    assert logged.app == "cm" and logged.status == "ok" and logged.user_id == u.id


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_per_call_controls(env, monkeypatch):
    u = await _user(env, "a@t.dev")
    uid = u.id                     # le refus du rafraîchissement annule la transaction : `u` est à relire
    async with http() as c:
        client, tokens = await _flow(c, u)
        at = tokens["access_token"]
        assert (await tool(c, at, "my_access"))[0]

        # « MCP disponible » éteint : message clair, rafraîchissement refusé, connexion gardée.
        await cm_features.set_mcp_access(env, uid, False, None)
        ok, text = await tool(c, at, "my_access")
        assert not ok and "n'est pas ouvert pour votre compte" in text
        r = await c.post(f"{P}/oauth/token", data={"grant_type": "refresh_token", "client_id": client["client_id"],
                                                   "refresh_token": tokens["refresh_token"]})
        assert r.status_code == 403 and r.json()["error"] == "access_denied"
        await cm_features.set_mcp_access(env, uid, True, None)
        assert (await tool(c, at, "my_access"))[0]
        r = await c.post(f"{P}/oauth/token", data={"grant_type": "refresh_token", "client_id": client["client_id"],
                                                   "refresh_token": tokens["refresh_token"]})
        assert r.status_code == 200, r.text
        at = r.json()["access_token"]

        monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", True)
        ok, text = await tool(c, at, "my_access")
        assert not ok and "maintenance" in text
        monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)

        monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
        monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
        ok, text = await tool(c, at, "my_access")
        assert not ok and "liste d'attente" in text
        monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)

        today = date.today()
        env.add(CmUserIdentity(user_id=uid, first_name="A", last_name="B",
                               birth_date=date(today.year - settings.CM_MIN_AGE + 1, 1, 1),
                               terms_version=settings.CM_TERMS_VERSION, terms_accepted_at=utcnow()))
        await env.commit()
        ok, text = await tool(c, at, "my_access")
        assert not ok and "âge" in text
        await env.delete(await env.get(CmUserIdentity, uid))
        (await env.get(User, uid)).is_active = False
        await env.commit()
        ok, text = await tool(c, at, "my_access")
        assert not ok and "désactivé" in text
    denied = (await env.execute(select(McpAuditLog.error_code).where(McpAuditLog.status == "denied"))).scalars().all()
    assert set(denied) >= {"mcp_off", "maintenance", "waitlist", "age_blocked", "inactive"}


@pytest_asyncio.fixture
async def demo_tools(env):
    """Deux outils de démonstration : lecture Content par le pont, écriture Community."""
    seen: dict = {}

    @cm_user_mcp.tool(app="content", level="read", description="Démo : comptes.")
    async def demo_content_accounts() -> dict:
        r = await cm_user_mcp.bridge("GET", "/api/cm/accounts", allow=[("GET", "/api/cm/accounts")])
        cm_user_mcp.note("account:0")
        seen["lang"] = cm_user_mcp.caller().lang
        return {"accounts": r.data}

    @cm_user_mcp.tool(app="community", level="write", description="Démo : écriture.", destructive=True)
    async def demo_community_write() -> dict:
        return {"ok": True}

    try:
        yield seen
    finally:
        for name in ("demo_content_accounts", "demo_community_write"):
            cm_user_mcp.mcp.remove_tool(name)
            cm_user_mcp.TOOLS.pop(name, None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tools_list_filtered_by_consent_and_mcp_channel(env, demo_tools):
    u = await _user(env, "a@t.dev")
    async with http() as c:
        _, tokens = await _flow(c, u, apps=("content",), level="read")
        at = tokens["access_token"]
        names = await tool_names(c, at)
        assert {"my_access", "demo_content_accounts"} <= names
        assert not {n for n in names if n.startswith("community_") or n == "demo_community_write"}
        ok, data = await tool(c, at, "demo_content_accounts")
        assert ok and data == {"accounts": (await as_(c, u).get("/api/cm/accounts")).json()}
        as_(c, None)
        ok, text = await tool(c, at, "demo_community_write")
        assert not ok and "pas été confiée" in text

        _, tokens = await _flow(c, u, apps=("content", "community"), level="write")
        at = tokens["access_token"]
        r = await rpc(c, at, "tools/list")
        listed = {t["name"]: t for t in r.json()["result"]["tools"]}
        assert {"my_access", "demo_content_accounts", "demo_community_write"} <= set(listed)
        assert listed["demo_content_accounts"]["annotations"]["readOnlyHint"] is True
        assert listed["demo_community_write"]["annotations"]["destructiveHint"] is True
        assert listed["demo_community_write"]["annotations"]["readOnlyHint"] is False

        _, tokens = await _flow(c, u, apps=("content", "community"), level="read")
        ok, text = await tool(c, tokens["access_token"], "demo_community_write")
        assert not ok and "lecture seule" in text

        await cm_features.set_user(env, u.id, "app_content", False, channel=cm_features.MCP)
        assert "demo_content_accounts" not in await tool_names(c, at)
        ok, text = await tool(c, at, "demo_content_accounts")
        assert not ok and "pas ouverte aux assistants IA" in text
        # Langue du profil : messages en anglais.
        env.add(CmProfile(user_id=u.id, language="en"))
        await env.commit()
        ok, text = await tool(c, at, "demo_content_accounts")
        assert not ok and "not open to AI assistants" in text
    rows = (await env.execute(select(McpAuditLog).where(McpAuditLog.tool == "demo_content_accounts")
                              .order_by(McpAuditLog.id))).scalars().all()
    assert [(r.status, r.object_ref) for r in rows][:1] == [("ok", "account:0")]
    assert rows[-1].status == "denied" and rows[-1].error_code == "app_off"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_stateless_requests_and_rate_limit_per_connection(env, monkeypatch):
    u = await _user(env, "a@t.dev")
    async with http() as c:
        _, tokens = await _flow(c, u)
        at = tokens["access_token"]
        init = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
        for _ in range(2):
            r = await rpc(c, at, "initialize", init)
            assert r.status_code == 200 and r.json()["result"]["serverInfo"]["name"] == "Chapote CM"
            assert "mcp-session-id" not in r.headers
            assert (await tool(c, at, "my_access"))[0]
        monkeypatch.setattr(cm_user_mcp, "cm_user_mcp_limiter", RateLimiter("rl:test-cmum:", 2, 60))
        assert (await rpc(c, at, "tools/list")).status_code == 200
        assert (await rpc(c, at, "tools/list")).status_code == 200
        assert (await rpc(c, at, "tools/list")).status_code == 429


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_owner_checks_stay_on_app_channel(env):
    titi = await _user(env, "titi@t.dev", mcp=False)
    toto = await _user(env, "toto@t.dev")
    await cm_features.set_user(env, titi.id, "platform_threads", False, channel=cm_features.MCP)
    await cm_features.set_user(env, titi.id, "kind_text", False, channel=cm_features.MCP)
    await cm_features.set_user(env, toto.id, "platform_threads", False, channel=cm_features.MCP)
    token = cm_features.CHANNEL.set(cm_features.MCP)
    try:
        assert await cm_platform_access.owner_allowed(env, titi.id, "threads", {})
        assert await cm_platform_access.owner_refusal(env, titi.id, "threads", "text", {}) is None
        assert not await cm_platform_access.allowed(env, toto, "threads", {})
    finally:
        cm_features.CHANNEL.reset(token)
    await cm_features.set_user(env, titi.id, "platform_threads", False)
    assert await cm_platform_access.owner_refusal(env, titi.id, "threads", "text") == cm_platform_access.PLATFORM_OFF


@pytest.mark.asyncio
async def test_bridge_sends_language(monkeypatch):
    seen: dict = {}
    probe = FastAPI()

    @probe.get("/api/cm/lang")
    async def lang(request: Request):
        seen["lang"] = request.headers.get("x-chapote-lang")
        return {}

    monkeypatch.setattr(cm_user_mcp_bridge, "_app", probe)
    allow = [("GET", "/api/cm/lang")]
    who = cm_user_mcp.Person(id=1, name="a")
    await cm_user_mcp_bridge.call(who, "GET", "/api/cm/lang", allow=allow, lang="en")
    assert seen["lang"] == "en"
    await cm_user_mcp_bridge.call(who, "GET", "/api/cm/lang", allow=allow, lang="fr")
    assert seen["lang"] is None


def test_new_strings_are_translated():
    from src.services import cm_ai_connections, cm_user_mcp_consent
    texts = [*cm_ai_connections.PROBLEM_MESSAGES.values(), *cm_user_mcp_consent.APP_LABELS.values(),
             "Action non accordée : cette connexion est en lecture seule pour cette app.",
             "Cette app n'a pas été confiée à cette connexion.",
             "Cette app n'est pas ouverte aux assistants IA pour votre compte.",
             "« {} » demande l'accès à votre compte Chapote CM.", "Connexion introuvable."]
    assert [t for t in texts if t not in EN] == []
