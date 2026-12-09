"""Socle OAuth des serveurs MCP (services/mcp_oauth.py) : règles de redirection par app (boucle locale RFC 8252 à port
libre), scopes, isolation entre apps (client, code et jeton d'une app refusés par une autre), rejeu d'un code ou d'un
rafraîchissement, PKCE faux, plafond de connexions par personne, purge des clients sans jeton, personne refusée au
rafraîchissement avec ou sans révocation ; migration c9d2a4e6f813 montée, descendue et remontée. Vraie base jetable."""
import base64
import hashlib
import os
import secrets
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest
from sqlalchemy import select

from app_admins import make_admin
from src.core.config import settings
from src.core.time import utcnow
from src.models.emails import McpAuditLog, McpOAuthClient
from src.models.user import User
from src.services import emails_oauth as eo
from src.services.mcp_oauth import OAuthApp, OAuthError

SCOPES = ("content:read", "content:write", "community:read", "community:write")
CLAUDE = "https://claude.ai/api/mcp/auth_callback"
LOCAL = "http://127.0.0.1:5173/cb"


def cm_app(prefix: str = "ccm", denied: set | None = None, **kw) -> OAuthApp:
    async def allowed(db, user_id):
        return user_id not in (denied or set())
    return OAuthApp(app="cm", issuer=lambda: "https://cm.chapote.fr", resource=lambda: "https://cm.chapote.fr/mcp",
                    scopes=SCOPES, token_prefix=prefix, redirect_hosts=lambda: "claude.ai,claude.com",
                    user_allowed=allowed, loopback_redirects=True, **kw)


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


async def _user(db, email: str, emails_admin: bool = False) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True)
    db.add(u)
    await db.flush()
    if emails_admin:
        await make_admin(db, u, ("emails",))
    await db.commit()
    return u


async def _client(db, app: OAuthApp, uris=(CLAUDE,)) -> McpOAuthClient:
    client, _ = await app.register_client(db, {"client_name": "Claude", "redirect_uris": list(uris)}, "1.2.3.4")
    await db.commit()
    return client


async def _code(db, app: OAuthApp, client, user, redirect: str | None = None, scope: str | None = None):
    verifier, challenge = _pkce()
    code = await app.create_code(db, client, user.id, redirect or client.redirect_uris[0], challenge,
                                 app.parse_scope(scope), None)
    await db.commit()
    return code, verifier


async def _tokens(db, app: OAuthApp, client, user, redirect: str | None = None, scope: str | None = None):
    code, verifier = await _code(db, app, client, user, redirect, scope)
    tokens = await app.exchange_code(db, client, code, redirect or client.redirect_uris[0], verifier, None)
    return code, tokens


@pytest.fixture
def emails_url(monkeypatch):
    monkeypatch.setattr(settings, "EMAILS_URL", "https://emails.chapote.fr")


def test_redirect_rules_per_app(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    cm = cm_app()
    for ok in (CLAUDE, "https://claude.com/cb", "http://localhost:33418/callback", LOCAL, "http://[::1]:8080/cb",
               "http://localhost/callback"):
        assert cm.redirect_uri_ok(ok), ok
    for bad in ("https://evil.example/cb", "http://evil.example/cb", "http://claude.ai/cb", "https://claude.ai/cb#x",
                "https://u:p@claude.ai/cb", "http://127.0.0.1:99999/cb", "https://claude.ai.evil.example/cb",
                "ftp://localhost/cb"):
        assert not cm.redirect_uri_ok(bad), bad
    assert eo.redirect_uri_ok(CLAUDE)
    assert not eo.redirect_uri_ok("http://localhost:33418/callback")
    assert not eo.redirect_uri_ok("https://evil.example/cb")
    monkeypatch.setattr(settings, "ENV", "dev")
    assert eo.redirect_uri_ok("http://localhost:3004/cb") and not eo.redirect_uri_ok("http://[::1]:3004/cb")


def test_parse_scope():
    cm = cm_app()
    assert cm.parse_scope(None) == " ".join(SCOPES)
    assert cm.parse_scope("community:read content:read") == "content:read community:read"
    with pytest.raises(OAuthError) as e:
        cm.parse_scope("content:read emails")
    assert e.value.error == "invalid_scope"
    assert eo.APP.parse_scope("") == "emails"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_loopback_port_is_free_at_authorization(pg_session, emails_url, monkeypatch):
    db = pg_session
    cm = cm_app()
    user = await _user(db, "toto@t.dev")
    client = await _client(db, cm, uris=[LOCAL, CLAUDE])
    assert client.app == "cm" and client.client_id.startswith("ccm_")
    assert cm.client_redirect_ok(client, "http://127.0.0.1:61234/cb")
    assert cm.client_redirect_ok(client, "http://127.0.0.1/cb")
    assert cm.client_redirect_ok(client, CLAUDE)
    for bad in ("http://127.0.0.1:61234/autre", "http://localhost:61234/cb", "http://127.0.0.1:61234/cb?x=1",
                "https://claude.ai:8443/api/mcp/auth_callback", "http://127.0.0.1:61234/cb#f"):
        assert not cm.client_redirect_ok(client, bad), bad

    _, tokens = await _tokens(db, cm, client, user, redirect="http://127.0.0.1:61234/cb", scope="content:read")
    assert tokens["access_token"].startswith("ccm_at_") and tokens["refresh_token"].startswith("ccm_rt_")
    assert tokens["scope"] == "content:read" and tokens["expires_in"] == 3600
    info = await cm.verify_access(db, tokens["access_token"])
    assert info.app == "cm" and info.scope == "content:read" and info.user_id == user.id

    code, verifier = await _code(db, cm, client, user, redirect="http://127.0.0.1:61234/cb")
    with pytest.raises(OAuthError) as e:
        await cm.exchange_code(db, client, code, LOCAL, verifier, None)
    assert e.value.error == "invalid_grant"

    # Emails n'a pas de boucle locale à port libre : égalité exacte seulement.
    monkeypatch.setattr(settings, "ENV", "dev")
    em_client = await _client(db, eo.APP, uris=["http://localhost:3004/cb"])
    assert eo.APP.client_redirect_ok(em_client, "http://localhost:3004/cb")
    assert not eo.APP.client_redirect_ok(em_client, "http://localhost:3005/cb")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apps_are_isolated(pg_session, emails_url):
    db = pg_session
    cm = cm_app()
    admin = await _user(db, "boss@t.dev", emails_admin=True)
    em_client = await _client(db, eo.APP)
    cm_client = await _client(db, cm)
    _, em_tokens = await _tokens(db, eo.APP, em_client, admin)
    _, cm_tokens = await _tokens(db, cm, cm_client, admin)

    assert await eo.verify_access(db, cm_tokens["access_token"]) is None
    assert await cm.verify_access(db, em_tokens["access_token"]) is None
    assert (await eo.verify_access(db, em_tokens["access_token"])).app == "emails"
    assert (await cm.verify_access(db, cm_tokens["access_token"])).app == "cm"
    # Même préfixe de jetons : c'est l'app du client qui tranche.
    assert await cm_app(prefix="cem").verify_access(db, em_tokens["access_token"]) is None

    assert await eo.active_client(db, cm_client.client_id) is None
    assert await cm.active_client(db, em_client.client_id) is None

    with pytest.raises(OAuthError) as e:
        await cm.refresh_tokens(db, cm_client, em_tokens["refresh_token"])
    assert e.value.error == "invalid_grant"
    await cm.revoke_token(db, None, em_tokens["access_token"])
    assert await eo.verify_access(db, em_tokens["access_token"]) is not None

    # Un code cm présenté à emails n'est ni accepté ni consommé.
    code, verifier = await _code(db, cm, cm_client, admin)
    with pytest.raises(OAuthError) as e:
        await eo.exchange_code(db, em_client, code, CLAUDE, verifier, None)
    assert e.value.error == "invalid_grant"
    assert (await cm.exchange_code(db, cm_client, code, CLAUDE, verifier, None))["access_token"]
    with pytest.raises(OAuthError):
        await eo.create_code(db, cm_client, admin.id, CLAUDE, "a" * 43, "emails", None)

    apps = {(a.app, a.tool) for a in (await db.execute(select(McpAuditLog))).scalars().all()}
    assert ("cm", "oauth.token") in apps and ("emails", "oauth.token") in apps


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_code_replay_revokes_family(pg_session):
    db = pg_session
    cm = cm_app()
    user = await _user(db, "toto@t.dev")
    client = await _client(db, cm)
    code, verifier = await _code(db, cm, client, user)
    tokens = await cm.exchange_code(db, client, code, CLAUDE, verifier, None)
    assert await cm.verify_access(db, tokens["access_token"]) is not None
    with pytest.raises(OAuthError) as e:
        await cm.exchange_code(db, client, code, CLAUDE, verifier, None)
    assert e.value.error == "invalid_grant"
    assert await cm.verify_access(db, tokens["access_token"]) is None
    with pytest.raises(OAuthError):
        await cm.refresh_tokens(db, client, tokens["refresh_token"])
    replay = (await db.execute(select(McpAuditLog).where(McpAuditLog.tool == "oauth.code_replay"))).scalars().all()
    assert [(r.app, r.status) for r in replay] == [("cm", "denied")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refresh_replay_revokes_family(pg_session):
    db = pg_session
    cm = cm_app()
    user = await _user(db, "toto@t.dev")
    client = await _client(db, cm)
    _, tokens = await _tokens(db, cm, client, user)
    fresh = await cm.refresh_tokens(db, client, tokens["refresh_token"])
    assert fresh["refresh_token"] != tokens["refresh_token"]
    assert await cm.verify_access(db, tokens["access_token"]) is None
    assert await cm.verify_access(db, fresh["access_token"]) is not None
    with pytest.raises(OAuthError) as e:
        await cm.refresh_tokens(db, client, tokens["refresh_token"])
    assert e.value.error == "invalid_grant"
    assert await cm.verify_access(db, fresh["access_token"]) is None
    with pytest.raises(OAuthError):
        await cm.refresh_tokens(db, client, fresh["refresh_token"])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_wrong_pkce_is_invalid_grant(pg_session):
    db = pg_session
    cm = cm_app()
    user = await _user(db, "toto@t.dev")
    client = await _client(db, cm)
    code, verifier = await _code(db, cm, client, user)
    with pytest.raises(OAuthError) as e:
        await cm.exchange_code(db, client, code, CLAUDE, verifier + "x", None)
    assert e.value.error == "invalid_grant"
    assert await cm.active_connections(db, user.id) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_connections_cap_and_unused_client_purge(pg_session, emails_url):
    db = pg_session
    cm = cm_app(max_connections_per_user=2, unused_client_ttl=timedelta(hours=24))
    user = await _user(db, "toto@t.dev")
    client = await _client(db, cm)
    _, first = await _tokens(db, cm, client, user)
    await _tokens(db, cm, client, user)
    assert await cm.active_connections(db, user.id) == 2
    with pytest.raises(OAuthError) as e:
        await _code(db, cm, client, user)
    assert e.value.error == "access_denied" and e.value.status_code == 403
    await cm.revoke_token(db, client, first["refresh_token"])
    assert await cm.active_connections(db, user.id) == 1
    await _tokens(db, cm, client, user)

    stale, fresh = await _client(db, cm), await _client(db, cm)
    em_stale = await _client(db, eo.APP)
    for c in (stale, em_stale, client):
        c.created_at = utcnow() - timedelta(hours=25)
    await db.commit()
    assert await cm.purge_unused_clients(db) == 1
    await db.commit()
    left = set((await db.execute(select(McpOAuthClient.id))).scalars().all())
    assert stale.id not in left and {fresh.id, em_stale.id, client.id} <= left


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_denied_person_refresh_with_and_without_revocation(pg_session):
    db = pg_session
    denied: set[int] = set()
    keep = cm_app(denied=denied, verify_user=False, revoke_when_denied=False)
    user = await _user(db, "toto@t.dev")
    client = await _client(db, keep)
    _, tokens = await _tokens(db, keep, client, user)
    denied.add(user.id)
    with pytest.raises(OAuthError) as e:
        await keep.refresh_tokens(db, client, tokens["refresh_token"])
    assert e.value.error == "access_denied"
    assert await keep.verify_access(db, tokens["access_token"]) is not None
    denied.clear()
    # Le refus annule la transaction (rotation comprise) : les objets chargés sont à relire.
    await db.refresh(client)
    await db.refresh(user)
    assert (await keep.refresh_tokens(db, client, tokens["refresh_token"]))["access_token"]

    strict = cm_app(denied=denied)
    _, tokens = await _tokens(db, strict, client, user)
    denied.add(user.id)
    assert await strict.verify_access(db, tokens["access_token"]) is None
    with pytest.raises(OAuthError):
        await strict.refresh_tokens(db, client, tokens["refresh_token"])
    denied.clear()
    assert await strict.verify_access(db, tokens["access_token"]) is None


# Migration c9d2a4e6f813 sur une base jetable : lignes emails gardées, lignes des autres apps supprimées à la descente.

API_DIR = Path(__file__).resolve().parents[1]
MIG_DB = os.getenv("TEST_MIGRATION_DB_NAME", "chatbot_saas_mig_mcp_oauth")
BEFORE, AFTER = "5b8e1f0c3a72", "c9d2a4e6f813"


def _dsn(dbname: str) -> str:
    parts = urlsplit(settings.DATABASE_URL)
    return urlunsplit(parts._replace(scheme=parts.scheme.split("+", 1)[0], path=f"/{dbname}"))


def _alembic(*args: str) -> None:
    url = urlunsplit(urlsplit(settings.DATABASE_URL)._replace(path=f"/{MIG_DB}"))
    res = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=API_DIR, capture_output=True, text=True,
                         env={**os.environ, "DATABASE_URL": url})
    assert res.returncode == 0, res.stderr[-3000:]


async def _recreate(drop_only: bool = False) -> None:
    try:
        conn = await asyncpg.connect(_dsn(urlsplit(settings.DATABASE_URL).path.lstrip("/")))
    except (OSError, asyncpg.exceptions.PostgresError) as e:
        if os.getenv("REQUIRE_REAL_DB", "").strip().lower() in ("1", "true", "yes", "on"):
            pytest.fail(f"REQUIRE_REAL_DB=1 mais Postgres injoignable ({type(e).__name__})")
        pytest.skip(f"Postgres injoignable ({type(e).__name__})")
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{MIG_DB}" WITH (FORCE)')
        if not drop_only:
            await conn.execute(f'CREATE DATABASE "{MIG_DB}"')
    finally:
        await conn.close()


async def _columns(conn) -> dict:
    rows = await conn.fetch(
        "SELECT table_name, column_name, character_maximum_length FROM information_schema.columns "
        "WHERE table_name = ANY($1::text[]) AND column_name IN ('app', 'object_ref', 'scope')",
        ["mcp_oauth_clients", "mcp_oauth_codes", "mcp_oauth_tokens", "mcp_audit_log"])
    return {(r["table_name"], r["column_name"]): r["character_maximum_length"] for r in rows}


async def _emails_rows(conn) -> list:
    return [
        [tuple(r) for r in await conn.fetch("SELECT id, client_id FROM mcp_oauth_clients ORDER BY id")],
        [tuple(r) for r in await conn.fetch("SELECT id, client_pk, scope FROM mcp_oauth_codes ORDER BY id")],
        [tuple(r) for r in await conn.fetch("SELECT id, client_pk, code_id, scope FROM mcp_oauth_tokens ORDER BY id")],
        [tuple(r) for r in await conn.fetch("SELECT id, client_pk, tool FROM mcp_audit_log ORDER BY id")],
    ]


async def _seed_emails(conn) -> int:
    at = datetime(2027, 2, 13, 9, 30)
    uid = await conn.fetchval(
        "INSERT INTO users (email, hashed_password, name, auth_source, is_superadmin, is_active, created_at) "
        "VALUES ('boss@t.dev', 'x', 'Boss', 'local', true, true, $1) RETURNING id", at)
    cid = await conn.fetchval(
        "INSERT INTO mcp_oauth_clients (client_id, redirect_uris, token_endpoint_auth_method, created_at) "
        "VALUES ('cem_x', '[]', 'none', $1) RETURNING id", at)
    code = await conn.fetchval(
        "INSERT INTO mcp_oauth_codes (code_hash, client_pk, user_id, redirect_uri, code_challenge, scope, created_at, "
        "expires_at) VALUES ($1, $2, $3, 'https://claude.ai/cb', 'c', 'emails', $4, $4) RETURNING id",
        "e" * 64, cid, uid, at)
    await conn.execute(
        "INSERT INTO mcp_oauth_tokens (client_pk, user_id, family_id, code_id, access_hash, access_expires_at, "
        "scope, created_at) VALUES ($1, $2, 'fam-e', $3, $4, $5, 'emails', $5)", cid, uid, code, "a" * 64, at)
    await conn.execute("INSERT INTO mcp_audit_log (created_at, client_pk, user_id, tool, status) "
                       "VALUES ($1, $2, $3, 'oauth.token', 'ok')", at, cid, uid)
    return uid


async def _seed_cm(conn, uid: int) -> None:
    at = datetime(2027, 2, 14, 9, 30)
    scope = " ".join(SCOPES) + " " + "x" * 120
    cid = await conn.fetchval(
        "INSERT INTO mcp_oauth_clients (app, client_id, redirect_uris, token_endpoint_auth_method, created_at) "
        "VALUES ('cm', 'ccm_x', '[]', 'none', $1) RETURNING id", at)
    code = await conn.fetchval(
        "INSERT INTO mcp_oauth_codes (code_hash, client_pk, user_id, redirect_uri, code_challenge, scope, created_at, "
        "expires_at) VALUES ($1, $2, $3, 'http://127.0.0.1:5173/cb', 'c', $4, $5, $5) RETURNING id",
        "c" * 64, cid, uid, scope, at)
    await conn.execute(
        "INSERT INTO mcp_oauth_tokens (client_pk, user_id, family_id, code_id, access_hash, access_expires_at, "
        "scope, created_at) VALUES ($1, $2, 'fam-c', $3, $4, $5, $6, $5)", cid, uid, code, "b" * 64, at, scope)
    await conn.execute("INSERT INTO mcp_audit_log (app, created_at, client_pk, user_id, tool, status, object_ref) "
                       "VALUES ('cm', $1, $2, $3, 'content_create_post', 'ok', 'post:12')", at, cid, uid)
    await conn.execute("INSERT INTO mcp_audit_log (app, created_at, user_id, tool, status) "
                       "VALUES ('cm', $1, $2, 'oauth.consent', 'ok')", at, uid)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_migration_oauth_apps_up_down_up():
    await _recreate()
    try:
        _alembic("upgrade", BEFORE)
        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            uid = await _seed_emails(conn)
            before = await _emails_rows(conn)
            assert ("mcp_oauth_clients", "app") not in await _columns(conn)
        finally:
            await conn.close()

        _alembic("upgrade", AFTER)
        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            cols = await _columns(conn)
            assert cols[("mcp_oauth_clients", "app")] == 20 and cols[("mcp_audit_log", "app")] == 20
            assert cols[("mcp_audit_log", "object_ref")] == 60
            assert cols[("mcp_oauth_codes", "scope")] == 300 and cols[("mcp_oauth_tokens", "scope")] == 300
            assert {r["app"] for r in await conn.fetch("SELECT app FROM mcp_oauth_clients")} == {"emails"}
            assert {r["app"] for r in await conn.fetch("SELECT app FROM mcp_audit_log")} == {"emails"}
            assert await _emails_rows(conn) == before
            await _seed_cm(conn, uid)
        finally:
            await conn.close()

        _alembic("downgrade", "-1")
        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            cols = await _columns(conn)
            assert ("mcp_oauth_clients", "app") not in cols and ("mcp_audit_log", "object_ref") not in cols
            assert cols[("mcp_oauth_codes", "scope")] == 100 and cols[("mcp_oauth_tokens", "scope")] == 100
            assert await _emails_rows(conn) == before
        finally:
            await conn.close()

        _alembic("upgrade", "head")
        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            assert (await _columns(conn))[("mcp_oauth_clients", "app")] == 20
            assert await _emails_rows(conn) == before
        finally:
            await conn.close()
    finally:
        await _recreate(drop_only=True)
