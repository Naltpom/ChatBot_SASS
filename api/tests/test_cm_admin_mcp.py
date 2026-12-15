"""Administration → canal mcp des fonctionnalités, « MCP disponible » et interrupteur global du MCP utilisateur
(cm/apps/admin/admin/router.py, cm/apps/admin/admin/users.py, services/cm_ai_connections.py) : accès réservé aux admins de cm,
réglages mcp sans effet sur l'app ni pause des publications, forme des réponses, cache et écritures simultanées de
l'interrupteur global ;
migrations 5b8e1f0c3a72 et 04299ed8924a montées, descendues et remontées sur une base jetable. Vraie base jetable."""
import asyncio
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app_admins import make_admin
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmPost, CmTarget, InstagramAccount
from src.models.user import User, UserApp
from src.services import cm_ai_connections, cm_platform_access
from src.cm.core import features as cm_features
from src.services import instagram_service as ig
from src.services.crypto import encrypt_secret

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

API_DIR = Path(__file__).resolve().parents[1]
MIG_DB = os.getenv("TEST_MIGRATION_DB_NAME", "chatbot_saas_mig_mcp")
BEFORE, AFTER = "74d26f8dcf28", "5b8e1f0c3a72"
BEFORE_SWITCH, AFTER_SWITCH = "c9d2a4e6f813", "04299ed8924a"
MCP_TABLES = {"cm_feature_defaults_mcp", "cm_user_features_mcp", "cm_mcp_access"}


@pytest.fixture
def db_app(pg_session):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def feature_changes(monkeypatch):
    calls: list[tuple] = []
    real = cm_platform_access.on_feature_changed

    async def spy(db, key, user_ids=None):
        calls.append((key, user_ids))
        return await real(db, key, user_ids)
    monkeypatch.setattr(cm_platform_access, "on_feature_changed", spy)
    return calls


async def _user(db, email: str, *, admin: bool = False) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        await make_admin(db, u)
    await db.commit()
    return u


def _client(user: User) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


def _feature(profile: dict, key: str) -> dict:
    for a in profile["apps"]:
        for f in [a["access"], *a["features"]]:
            if f["key"] == key:
                return f
    raise KeyError(key)


async def _story_target(db, owner: User) -> CmTarget:
    acc = InstagramAccount(owner_user_id=owner.id, mode="api", ig_user_id="17841400000000001",
                           username="anna.studio", scopes=ig.SCOPES,
                           access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.flush()
    post = CmPost(owner_user_id=owner.id, title="Story", video_size=1, kind="story")
    db.add(post)
    await db.flush()
    t = CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, scheduled_at=utcnow() + timedelta(days=1),
                 status="SCHEDULED", options={})
    db.add(t)
    await db.commit()
    return t


async def test_mcp_routes_are_for_cm_admins(db_app):
    db = db_app
    member = await _user(db, "member@t.dev")
    async with _client(member) as c:
        for method, path, body in [("PUT", f"/api/cm/admin/users/{member.id}/mcp", {"enabled": True}),
                                   ("PUT", "/api/cm/admin/features/flags?channel=mcp", {"default": True}),
                                   ("PUT", f"/api/cm/admin/users/{member.id}/features/flags?channel=mcp",
                                    {"enabled": True})]:
            assert (await c.request(method, path, json=body)).status_code == 403, path
    assert await cm_features.mcp_enabled(db, member) is False


async def test_mcp_switch_on_profile_and_rows(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", admin=True)
    anna = await _user(db, "anna@t.dev")
    zoe = await _user(db, "zoe@t.dev")
    async with _client(boss) as c:
        prof = (await c.get(f"/api/cm/admin/users/{zoe.id}")).json()
        assert prof["mcp"] == {"enabled": False, "set_by_id": None, "updated_at": None}
        assert prof["mcp_enabled"] is False

        r = await c.put(f"/api/cm/admin/users/{anna.id}/mcp", json={"enabled": True})
        assert r.status_code == 200, r.text
        assert r.json()["mcp"]["enabled"] is True and r.json()["mcp"]["set_by_id"] == boss.id
        prof = (await c.get(f"/api/cm/admin/users/{anna.id}")).json()
        assert prof["mcp"]["enabled"] is True and prof["mcp"]["updated_at"].endswith("Z")
        assert prof["mcp_enabled"] is True
        rows = {u["email"]: u for u in (await c.get("/api/cm/admin/users", params={"q": "t.dev"})).json()["items"]}
        assert rows["anna@t.dev"]["mcp_enabled"] is True and rows["zoe@t.dev"]["mcp_enabled"] is False

        r = await c.put(f"/api/cm/admin/users/{anna.id}/mcp", json={"enabled": False})
        assert r.status_code == 200 and r.json()["mcp"]["enabled"] is False
        assert (await c.put("/api/cm/admin/users/999999/mcp", json={"enabled": True})).status_code == 404
        assert (await c.put(f"/api/cm/admin/users/{anna.id}/mcp", json={})).status_code == 422


async def test_user_mcp_exception_leaves_app_and_targets_untouched(db_app, feature_changes):
    db = db_app
    boss = await _user(db, "boss@t.dev", admin=True)
    anna = await _user(db, "anna@t.dev")
    target = await _story_target(db, anna)
    tid = target.id
    async with _client(boss) as c:
        before = _feature((await c.get(f"/api/cm/admin/users/{anna.id}")).json(), "kind_story")
        assert before["mcp"] == {"on": True, "source": "app", "override": None, "note": None, "default": None}

        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/kind_story?channel=mcp",
                        json={"enabled": False, "note": "pas par une IA"})
        assert r.status_code == 200, r.text
        assert r.json()["features"]["kind_story"] == {"on": True, "source": "auto", "override": None, "note": None}
        story = _feature((await c.get(f"/api/cm/admin/users/{anna.id}")).json(), "kind_story")
        assert (story["on"], story["source"], story["override"]) == (True, "auto", None)
        assert story["mcp"] == {"on": False, "source": "user", "override": False, "note": "pas par une IA",
                                "default": None}
        assert feature_changes == []
        assert await cm_features.has(db, anna, "kind_story") is True
        assert await cm_features.has(db, anna, "kind_story", channel=cm_features.MCP) is False
        await db.refresh(target)
        assert target.status == "SCHEDULED"

        plats = {p["platform"]: p for p in (await c.get(f"/api/cm/admin/users/{anna.id}/platforms")).json()}
        assert plats["instagram"]["mcp_kinds"]["story"]["on"] is False
        assert plats["instagram"]["mcp_kinds"]["video"] is None
        assert plats["instagram"]["mcp"] == {"on": True, "source": "app", "override": None, "note": None,
                                             "default": None}

        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/kind_story", json={"enabled": False})
        assert r.status_code == 200
        assert feature_changes == [("kind_story", [anna.id])]
        refreshed = await db.get(CmTarget, tid, populate_existing=True)
        assert refreshed.status == "PAUSED"


async def test_mcp_exception_never_opens_a_feature_closed_in_the_app(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", admin=True)
    anna = await _user(db, "anna@t.dev")
    async with _client(boss) as c:
        await c.put(f"/api/cm/admin/users/{anna.id}/features/kind_image", json={"enabled": False})
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/kind_image?channel=mcp", json={"enabled": True})
        assert r.status_code == 200
        image = _feature((await c.get(f"/api/cm/admin/users/{anna.id}")).json(), "kind_image")
        assert (image["on"], image["source"]) == (False, "user")
        assert image["mcp"] == {"on": False, "source": "app", "override": True, "note": None, "default": None}
        clip = _feature((await c.get(f"/api/cm/admin/users/{anna.id}")).json(), "app_clip")
        assert clip["on"] is False and clip["mcp"]["on"] is False and clip["mcp"]["source"] == "app"


async def test_global_mcp_default_and_features_list(db_app, feature_changes):
    db = db_app
    boss = await _user(db, "boss@t.dev", admin=True)
    anna = await _user(db, "anna@t.dev")
    brick = next(f.key for f in cm_features.dynamic())
    async with _client(boss) as c:
        body = (await c.get("/api/cm/admin/features")).json()
        assert set(body["mcp_default"]) == {f["key"] for f in [*body["features"], *body["bricks"]]}
        assert all(v is None for v in body["mcp_default"].values())

        r = await c.put("/api/cm/admin/features/kind_story?channel=mcp", json={"default": False})
        assert r.status_code == 200, r.text
        assert (r.json()["key"], r.json()["default"], r.json()["users_on"], r.json()["users_off"]) == (
            "kind_story", False, 0, 0)
        r = await c.put(f"/api/cm/admin/features/{brick}?channel=mcp", json={"default": False})
        assert r.status_code == 200 and r.json()["default"] is False
        assert feature_changes == []

        body = (await c.get("/api/cm/admin/features")).json()
        assert body["mcp_default"]["kind_story"] is False and body["mcp_default"][brick] is False
        assert next(f for f in body["features"] if f["key"] == "kind_story")["default"] is None
        story = _feature((await c.get(f"/api/cm/admin/users/{anna.id}")).json(), "kind_story")
        assert story["on"] is True and story["mcp"] == {"on": False, "source": "default", "override": None,
                                                        "note": None, "default": False}

        assert (await c.put("/api/cm/admin/features/inconnue?channel=mcp", json={"default": False})).status_code == 404
        assert (await c.put(f"/api/cm/admin/users/{anna.id}/features/inconnue?channel=mcp",
                            json={"enabled": False})).status_code == 404
        r = await c.put("/api/cm/admin/features/kind_story?channel=web", json={"default": False})
        assert r.status_code == 422

        r = await c.put("/api/cm/admin/features/kind_story?channel=mcp", json={"default": None})
        assert r.json()["default"] is None
        r = await c.put("/api/cm/admin/features/kind_story?channel=app", json={"default": True})
        assert r.status_code == 200 and "mcp_default" not in r.json()
        assert feature_changes == [("kind_story", None)]


@pytest.fixture
def fresh_switch():
    cm_ai_connections.clear_global_cache()
    yield
    cm_ai_connections.clear_global_cache()


async def test_global_mcp_switch_routes(db_app, fresh_switch):
    db = db_app
    boss = await _user(db, "boss@t.dev", admin=True)
    member = await _user(db, "member@t.dev")
    async with _client(member) as c:
        assert (await c.get("/api/cm/admin/mcp")).status_code == 403
        assert (await c.put("/api/cm/admin/mcp", json={"enabled": True})).status_code == 403
    assert await cm_ai_connections.global_enabled(db) is False
    async with _client(boss) as c:
        r = await c.get("/api/cm/admin/mcp")
        assert r.status_code == 200
        assert r.json() == {"enabled": False, "note": None, "set_by_id": None, "updated_at": None}

        r = await c.put("/api/cm/admin/mcp", json={"enabled": True, "note": "  ouverture bêta  "})
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == {"enabled", "note", "set_by_id", "updated_at"}
        assert (body["enabled"], body["note"], body["set_by_id"]) == (True, "ouverture bêta", boss.id)
        assert body["updated_at"].endswith("Z")
        assert (await c.get("/api/cm/admin/mcp")).json() == body
        assert await cm_ai_connections.global_enabled(db) is True

        r = await c.put("/api/cm/admin/mcp", json={"enabled": False})
        assert r.status_code == 200 and (r.json()["enabled"], r.json()["note"]) == (False, None)
        assert await cm_ai_connections.global_enabled(db) is False

        assert (await c.put("/api/cm/admin/mcp", json={})).status_code == 422
        assert (await c.put("/api/cm/admin/mcp", json={"enabled": True, "note": "x" * 301})).status_code == 422
        assert (await c.get("/api/cm/admin/mcp")).json()["enabled"] is False


async def test_global_mcp_switch_needs_https_in_production(db_app, fresh_switch, monkeypatch):
    db = db_app
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "CM_URL", "http://cm.chapote.fr")
    with pytest.raises(cm_ai_connections.GlobalSwitchError):
        await cm_ai_connections.set_global(db, True, None, None)
    assert (await cm_ai_connections.global_settings(db))["enabled"] is False
    assert (await cm_ai_connections.set_global(db, False, "coupé", None))["enabled"] is False
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.fr")
    assert (await cm_ai_connections.set_global(db, True, None, None))["enabled"] is True


async def test_global_mcp_switch_route_refuses_http_in_production(db_app, fresh_switch, monkeypatch):
    db = db_app
    boss = await _user(db, "boss@t.dev", admin=True)
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "TWOFA_ENFORCE_ADMIN", False)
    monkeypatch.setattr(settings, "CM_URL", "http://cm.chapote.fr")
    message = "CM_URL doit être en https:// en production pour allumer le MCP."
    async with _client(boss) as c:
        r = await c.put("/api/cm/admin/mcp", json={"enabled": True, "note": "bêta"})
        assert r.status_code == 409, r.text
        assert r.json() == {"detail": message, "code": "conflict", "message": message}
        r = await c.put("/api/cm/admin/mcp", json={"enabled": True}, headers={"X-Chapote-Lang": "en"})
        assert r.status_code == 409
        assert r.json()["detail"] == "CM_URL must use https:// in production to switch the MCP on."
    assert await db.scalar(text("SELECT count(*) FROM cm_mcp_settings")) == 0
    assert await cm_ai_connections.global_enabled(db) is False


async def test_global_mcp_switch_upserts_the_single_row(db_app, fresh_switch, pg_engine):
    db = db_app
    boss = await _user(db, "boss@t.dev", admin=True)
    first = await cm_ai_connections.set_global(db, True, "bêta", boss.id)
    assert (first["enabled"], first["note"], first["set_by_id"]) == (True, "bêta", boss.id)
    second = await cm_ai_connections.set_global(db, False, None, None)
    assert (second["enabled"], second["note"], second["set_by_id"]) == (False, None, None)
    assert await db.scalar(text("SELECT count(*) FROM cm_mcp_settings")) == 1

    await db.execute(text("DELETE FROM cm_mcp_settings"))
    await db.commit()
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as a, factory() as b:
        # Connexions ouvertes d'avance : sinon la première écriture finit avant que la seconde ait sa connexion.
        await a.execute(text("SELECT 1"))
        await b.execute(text("SELECT 1"))
        outs = await asyncio.gather(cm_ai_connections.set_global(a, True, "a", None),
                                    cm_ai_connections.set_global(b, True, "b", None))
    assert all(o["enabled"] is True for o in outs)
    assert await db.scalar(text("SELECT count(*) FROM cm_mcp_settings")) == 1
    assert (await cm_ai_connections.global_settings(db))["note"] in ("a", "b")


async def test_global_mcp_switch_cache(db_app, fresh_switch, monkeypatch):
    db = db_app
    now = [1000.0]
    monkeypatch.setattr(cm_ai_connections, "_clock", lambda: now[0])
    await cm_ai_connections.set_global(db, True, None, None)
    assert await cm_ai_connections.global_enabled(db) is True
    # Écrit par un autre worker : vu au plus tard à l'expiration du cache.
    await db.execute(text("UPDATE cm_mcp_settings SET enabled = false"))
    await db.commit()
    now[0] += cm_ai_connections.GLOBAL_CACHE_SECONDS - 0.5
    assert await cm_ai_connections.global_enabled(db) is True
    now[0] += 1
    assert await cm_ai_connections.global_enabled(db) is False
    # Le worker qui écrit vide son cache : effet immédiat.
    await cm_ai_connections.set_global(db, True, None, None)
    assert await cm_ai_connections.global_enabled(db) is True


# --------------------------------------------------------------------------
# Migration
# --------------------------------------------------------------------------

def _dsn(dbname: str) -> str:
    parts = urlsplit(settings.DATABASE_URL)
    return urlunsplit(parts._replace(scheme=parts.scheme.split("+", 1)[0], path=f"/{dbname}"))


def _alembic(*args: str) -> None:
    url = urlunsplit(urlsplit(settings.DATABASE_URL)._replace(path=f"/{MIG_DB}"))
    res = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=API_DIR, capture_output=True, text=True,
                         env={**os.environ, "DATABASE_URL": url})
    assert res.returncode == 0, res.stderr[-3000:]


async def _admin_conn() -> asyncpg.Connection:
    try:
        return await asyncpg.connect(_dsn(urlsplit(settings.DATABASE_URL).path.lstrip("/")))
    except (OSError, asyncpg.exceptions.PostgresError) as e:
        if os.getenv("REQUIRE_REAL_DB", "").strip().lower() in ("1", "true", "yes", "on"):
            pytest.fail(f"REQUIRE_REAL_DB=1 mais Postgres injoignable ({type(e).__name__})")
        pytest.skip(f"Postgres injoignable ({type(e).__name__})")


async def _recreate(drop_only: bool = False) -> None:
    conn = await _admin_conn()
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{MIG_DB}" WITH (FORCE)')
        if not drop_only:
            await conn.execute(f'CREATE DATABASE "{MIG_DB}"')
    finally:
        await conn.close()


async def _state() -> dict:
    conn = await asyncpg.connect(_dsn(MIG_DB))
    try:
        tables = {r["tablename"] for r in await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY($1::text[])",
            list(MCP_TABLES))}
        app = {"defaults": [tuple(r) for r in await conn.fetch(
                   "SELECT key, enabled, set_by_id, updated_at FROM cm_feature_defaults ORDER BY key")],
               "users": [tuple(r) for r in await conn.fetch(
                   "SELECT user_id, key, enabled, note, set_by_id, updated_at FROM cm_user_features "
                   "ORDER BY user_id, key")]}
        mcp_defaults = [tuple(r) for r in await conn.fetch(
            "SELECT key, enabled FROM cm_feature_defaults_mcp ORDER BY key")] if "cm_feature_defaults_mcp" in tables \
            else None
    finally:
        await conn.close()
    return {"tables": tables, "app": app, "mcp_defaults": mcp_defaults}


async def _seed() -> None:
    conn = await asyncpg.connect(_dsn(MIG_DB))
    at = datetime(2027, 2, 10, 9, 30)
    try:
        uid = await conn.fetchval(
            "INSERT INTO users (email, hashed_password, name, auth_source, is_superadmin, is_active, created_at) "
            "VALUES ('anna@t.dev', 'x', 'Anna', 'local', false, true, $1) RETURNING id", at)
        await conn.execute("INSERT INTO cm_feature_defaults (key, enabled, set_by_id, updated_at) "
                           "VALUES ('platform_tiktok', true, $1, $2), ('kind_story', false, NULL, $2)", uid, at)
        await conn.execute("INSERT INTO cm_user_features (user_id, key, enabled, note, set_by_id, updated_at) "
                           "VALUES ($1, 'flags', true, 'testeuse', $1, $2)", uid, at)
    finally:
        await conn.close()


async def test_migration_mcp_channel_up_down_up_keeps_app_settings():
    await _recreate()
    try:
        _alembic("upgrade", BEFORE)
        await _seed()
        before = await _state()
        assert before["tables"] == set()

        _alembic("upgrade", AFTER)
        after = await _state()
        assert after["tables"] == MCP_TABLES
        assert after["app"] == before["app"]
        assert after["mcp_defaults"] == [("platform_tiktok", False)]

        _alembic("downgrade", "-1")
        down = await _state()
        assert down["tables"] == set() and down["app"] == before["app"]

        _alembic("upgrade", "head")
        again = await _state()
        assert again["tables"] == MCP_TABLES and again["app"] == before["app"]
        assert again["mcp_defaults"] == [("platform_tiktok", False)]
    finally:
        await _recreate(drop_only=True)


async def test_migration_mcp_global_switch_up_down_up():
    await _recreate()
    try:
        _alembic("upgrade", BEFORE_SWITCH)
        await _seed()
        _alembic("upgrade", AFTER_SWITCH)
        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            uid = await conn.fetchval("SELECT id FROM users WHERE email = 'anna@t.dev'")
            await conn.execute("INSERT INTO cm_mcp_settings (id, enabled, note, set_by_id, updated_at) "
                               "VALUES (1, true, 'bêta', $1, now())", uid)
            with pytest.raises(asyncpg.exceptions.CheckViolationError):
                await conn.execute("INSERT INTO cm_mcp_settings (id, enabled, updated_at) VALUES (2, true, now())")
        finally:
            await conn.close()

        _alembic("downgrade", "-1")
        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            assert await conn.fetchval("SELECT to_regclass('public.cm_mcp_settings')") is None
            assert await conn.fetchval("SELECT count(*) FROM users") == 1
        finally:
            await conn.close()

        _alembic("upgrade", "head")
        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            assert await conn.fetchval("SELECT count(*) FROM cm_mcp_settings") == 0
        finally:
            await conn.close()
    finally:
        await _recreate(drop_only=True)
