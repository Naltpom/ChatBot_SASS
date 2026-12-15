"""MCP utilisateur de cm : adresses de retour OAuth des assistants connus (Claude, ChatGPT, Perplexity, Mistral,
VS Code, Cursor) avec les réglages par défaut, hôte exact (ni sous-domaine ni faux hôte), schéma privé de la liste
exacte seulement, inscription de toutes les adresses de VS Code et de Cursor d'un coup, flux complet avec
`cursor://`, `iss` dans chaque retour (RFC 9207) ; emails garde ses règles.

Règles pures sans base ; flux en vraie base jetable (real_db)."""
from urllib.parse import parse_qs, urlparse

import pytest

from src.core.config import Settings, settings
from src.services import cm_ai_connections
from src.services import emails_oauth as eo

from helpers.cm_user_mcp_oauth import env  # noqa: F401  (fixture)
from helpers.cm_user_mcp_oauth import (ALL_SCOPES, BASE, CLAUDE, P, _authorize, _back, _consent, _pkce, _register,
                                    _user, as_, http)

CURSOR_APP = "cursor://anysphere.cursor-mcp/oauth/callback"
CHATGPT = ("https://chatgpt.com/connector_platform_oauth_redirect", "https://chatgpt.com/connector/oauth/abc123")
PERPLEXITY = ("https://www.perplexity.ai/rest/connections/oauth_callback",
              "https://enterprise.perplexity.ai/rest/connections/oauth_callback")
MISTRAL = ("https://callback.mistral.ai/v1/integrations_auth/oauth2_callback",)
VSCODE = ("https://insiders.vscode.dev/redirect", "https://vscode.dev/redirect", "http://127.0.0.1/",
          "http://127.0.0.1:33418/")
CURSOR = (CURSOR_APP, "https://www.cursor.com/agents/mcp/oauth/callback", "http://localhost:8787/callback")
APP = cm_ai_connections.APP


@pytest.fixture(autouse=True)
def default_redirects(monkeypatch):
    """Réglages par défaut du code, quel que soit l'environnement de la machine."""
    for name in ("CM_USER_MCP_REDIRECT_HOSTS", "CM_USER_MCP_REDIRECT_URIS", "EMAILS_OAUTH_REDIRECT_HOSTS"):
        monkeypatch.setattr(settings, name, Settings.model_fields[name].default)


def test_known_assistants_are_accepted():
    for uri in (CLAUDE, *CHATGPT, *PERPLEXITY, *MISTRAL, *VSCODE, *CURSOR):
        assert APP.redirect_uri_ok(uri), uri


def test_fake_hosts_and_unknown_schemes_are_refused():
    for uri in ("https://chatgpt.com.evil.fr/connector_platform_oauth_redirect", "https://evilchatgpt.com/cb",
                "https://sub.chatgpt.com/cb", "https://perplexity.ai/rest/connections/oauth_callback",
                "https://mistral.ai/cb", "https://cursor.com/agents/mcp/oauth/callback", "http://chatgpt.com/cb",
                "https://chatgpt.com@evil.fr/cb", "https://evil.fr\\@chatgpt.com/cb", "https://chatgpt.com/cb#f",
                "cursor://anysphere.cursor-mcp/oauth/autre", f"{CURSOR_APP}?x=1", f"{CURSOR_APP}#f",
                "CURSOR://anysphere.cursor-mcp/oauth/callback", "cursor://evil/oauth/callback",
                "vscode://vscode.github-authentication/did-authenticate", "javascript:alert(1)"):
        assert not APP.redirect_uri_ok(uri), uri


def test_exact_list_never_allows_unsafe_schemes(monkeypatch):
    monkeypatch.setattr(settings, "CM_USER_MCP_REDIRECT_URIS",
                        f"{CURSOR_APP}, javascript:alert(1),data:text/html,x,http://evil.example/cb")
    assert APP.redirect_uri_ok(CURSOR_APP)
    for uri in ("javascript:alert(1)", "data:text/html", "http://evil.example/cb"):
        assert not APP.redirect_uri_ok(uri), uri
    monkeypatch.setattr(settings, "CM_USER_MCP_REDIRECT_URIS", "")
    assert not APP.redirect_uri_ok(CURSOR_APP)


def test_emails_rules_unchanged(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    assert eo.redirect_uri_ok(CLAUDE) and eo.redirect_uri_ok("https://sub.claude.ai/cb")
    for uri in (*CHATGPT, *PERPLEXITY, *MISTRAL, CURSOR_APP, "https://vscode.dev/redirect", "http://127.0.0.1/"):
        assert not eo.redirect_uri_ok(uri), uri
    assert eo.APP.max_redirect_uris == 5


def test_authorization_response_carries_iss(monkeypatch):
    monkeypatch.setattr(settings, "CM_URL", BASE + "/")
    url = APP.authorization_response(CURSOR_APP, {"code": "abc", "state": None})
    assert url == f"{CURSOR_APP}?code=abc&iss=https%3A%2F%2Fcm.chapote.fr"
    url = APP.authorization_response("https://chatgpt.com/cb?x=1", {"error": "access_denied", "state": "s"})
    assert parse_qs(urlparse(url).query) == {"x": ["1"], "error": ["access_denied"], "state": ["s"], "iss": [BASE]}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_register_all_uris_of_each_assistant(env):
    async with http() as c:
        for name, uris in (("Visual Studio Code", VSCODE), ("Cursor", CURSOR), ("ChatGPT", CHATGPT),
                           ("Perplexity", PERPLEXITY), ("Le Chat", MISTRAL)):
            r = await _register(c, list(uris), name=name)
            assert r.status_code == 201, (name, r.text)
            assert r.json()["redirect_uris"] == list(uris)
        r = await _register(c, [*VSCODE, *CURSOR])
        assert r.status_code == 201, r.text
        for uris in ([*CURSOR, "cursor://anysphere.cursor-mcp/oauth/autre"],
                     [*VSCODE, "https://chatgpt.com.evil.fr/cb"], [CLAUDE] * 11):
            r = await _register(c, uris)
            assert r.status_code == 400 and r.json()["error"] == "invalid_redirect_uri", uris
        asm = (await c.get(f"{P}/.well-known/oauth-authorization-server")).json()
        assert asm["authorization_response_iss_parameter_supported"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_full_flow_with_private_scheme(env):
    u = await _user(env, "toto@t.dev")
    async with http() as c:
        client = (await _register(c, list(CURSOR), name="Cursor")).json()
        verifier, challenge = _pkce()
        as_(c, u)
        bad = await _authorize(c, client["client_id"], challenge, redirect="cursor://anysphere.cursor-mcp/oauth/autre")
        assert bad.status_code == 400 and 'name="req"' not in bad.text
        page = await _authorize(c, client["client_id"], challenge, redirect=CURSOR_APP)
        assert page.status_code == 200 and "cursor://anysphere.cursor-mcp" in page.text, page.text
        back = _back((await _consent(c, page.text)).text)
        assert back["base"] == CURSOR_APP and back["state"] == "etat-1" and back["iss"] == BASE
        as_(c, None)
        r = await c.post(f"{P}/oauth/token", data={"grant_type": "authorization_code", "code": back["code"],
                                                   "redirect_uri": CURSOR_APP, "client_id": client["client_id"],
                                                   "code_verifier": verifier, "resource": f"{BASE}/mcp"})
        assert r.status_code == 200 and r.json()["scope"] == ALL_SCOPES, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_iss_on_every_return_and_vscode_loopback_port(env):
    u = await _user(env, "toto@t.dev")
    async with http() as c:
        client = (await _register(c, list(VSCODE), name="Visual Studio Code")).json()
        _, challenge = _pkce()
        as_(c, u)
        page = await _authorize(c, client["client_id"], challenge, redirect="http://127.0.0.1:53124/")
        assert page.status_code == 200 and 'name="req"' in page.text
        deny = _back((await _consent(c, page.text, decision="deny")).text)
        assert deny == {"base": "http://127.0.0.1:53124/", "error": "access_denied", "state": "etat-1", "iss": BASE}
        r = await _authorize(c, client["client_id"], challenge, redirect="https://vscode.dev/redirect", scope="emails")
        assert r.status_code == 302
        q = parse_qs(urlparse(r.headers["location"]).query)
        assert q == {"error": ["invalid_scope"], "state": ["etat-1"], "iss": [BASE]}
