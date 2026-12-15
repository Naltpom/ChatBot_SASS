"""« MCP disponible » allumé à l'activation d'un compte cm (services/memberships.py, cm/core/features.py
`enable_mcp_on_activation`) : accès donné depuis /admin/beta, adhésion réglée dans Administration → Utilisateurs ou
dans la console des comptes, parcours, connexion d'une personne invitée ; un interrupteur éteint par un admin le reste
après une réactivation ; la liste d'attente ne l'allume pas. Migration 714c5358d7eb (comptes déjà actifs, ni fermés
ni désactivés) montée, descendue et remontée sur une base jetable. Vraie base jetable."""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest
from sqlalchemy import select

from app_admins import make_admin
from src.core.config import settings
from src.models.cm import CmGroup, CmGroupShare
from src.models.cm_admin import CmMcpAccess
from src.models.user import UserApp
from src.services import cm_journeys, memberships
from helpers.cm_launch import beta  # noqa: F401
from helpers.tiktok import Client, _user

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

API_DIR = Path(__file__).resolve().parents[1]
MIG_DB = os.getenv("TEST_MIGRATION_DB_NAME", "chatbot_saas_mig_mcp_on")
BEFORE, AFTER = "872c7fbc5cab", "714c5358d7eb"


async def _mcp(db, user_id: int):
    return (await db.execute(select(CmMcpAccess).where(CmMcpAccess.user_id == user_id)
                             .execution_options(populate_existing=True))).scalar_one_or_none()


async def _status(db, user_id: int):
    return (await db.execute(select(UserApp.status).where(UserApp.user_id == user_id, UserApp.app == "cm"))).scalar()


async def test_beta_access_given_by_an_admin_turns_mcp_on(pg_session, beta):
    admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        await c.as_(a).get("/api/cm/launch/me")
        assert await _status(pg_session, a.id) == "waitlist" and await _mcp(pg_session, a.id) is None
        r = await c.as_(admin).post(f"/api/cm/launch/admin/{a.id}/access", json={"access": "beta", "email": False})
        assert r.status_code == 200
    row = await _mcp(pg_session, a.id)
    assert row.enabled is True and row.set_by_id == admin.id and row.updated_at is not None


async def test_mcp_switched_off_by_an_admin_stays_off_after_reactivation(pg_session, beta):
    admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(admin)
        assert (await h.post(f"/api/cm/launch/admin/{a.id}/access", json={"access": "beta", "email": False})).status_code == 200
        assert (await h.put(f"/api/cm/admin/users/{a.id}/mcp", json={"enabled": False})).status_code == 200
        off = await _mcp(pg_session, a.id)
        off_at = off.updated_at
        assert off.enabled is False and off.set_by_id == admin.id

        await h.post(f"/api/cm/launch/admin/{a.id}/access", json={"access": None, "email": False})
        assert await _status(pg_session, a.id) == "waitlist"
        await h.post(f"/api/cm/launch/admin/{a.id}/access", json={"access": "actif", "email": False})
        assert await _status(pg_session, a.id) == "active"
        r = await h.put(f"/api/cm/admin/users/{a.id}/membership", json={"status": "blocked"})
        assert r.status_code == 200
        r = await h.put(f"/api/cm/admin/users/{a.id}/membership", json={"status": "active"})
        assert r.status_code == 200 and r.json()["mcp_enabled"] is False
    row = await _mcp(pg_session, a.id)
    assert (row.enabled, row.set_by_id, row.updated_at) == (False, admin.id, off_at)


async def test_membership_set_active_in_the_admin_turns_mcp_on(pg_session, beta):
    admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(admin)
        r = await h.put(f"/api/cm/admin/users/{a.id}/membership", json={"status": "waitlist"})
        assert r.status_code == 200 and r.json()["mcp_enabled"] is False and await _mcp(pg_session, a.id) is None
        r = await h.put(f"/api/cm/admin/users/{a.id}/membership", json={"status": "active"})
        assert r.status_code == 200 and r.json()["mcp_enabled"] is True
        r = await h.put(f"/api/cm/admin/users/{b.id}/membership", json={"role": "admin"})
        assert r.status_code == 200 and r.json()["mcp_enabled"] is True
    for u in (a, b):
        row = await _mcp(pg_session, u.id)
        assert row.enabled is True and row.set_by_id == admin.id


async def test_owner_console_activation_turns_mcp_on(pg_session, beta):
    owner = await _user(pg_session, "owner@t.dev", is_platform_owner=True)
    await make_admin(pg_session, owner)
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(owner).put(f"/api/admin/users/{a.id}/apps/cm", json={"status": "active"})
        assert r.status_code == 200
    row = await _mcp(pg_session, a.id)
    assert row.enabled is True and row.set_by_id == owner.id


async def test_activation_without_an_admin_turns_mcp_on_with_no_author(pg_session, beta):
    owner = await _user(pg_session, "owner@t.dev")
    waiting = await _user(pg_session, "waiting@t.dev")
    guest = await _user(pg_session, "guest@t.dev")
    journey = await _user(pg_session, "journey@t.dev")
    for u in (waiting, guest):
        await memberships.touch(pg_session, u, "cm")
    await pg_session.commit()
    assert await _status(pg_session, guest.id) == "waitlist" and await _mcp(pg_session, guest.id) is None

    group = CmGroup(owner_user_id=owner.id, name="Studio")
    pg_session.add(group)
    await pg_session.flush()
    pg_session.add(CmGroupShare(group_id=group.id, email=guest.email, invited_by_user_id=owner.id))
    await pg_session.commit()
    for u in (waiting, guest):
        await memberships.touch(pg_session, u, "cm")
    await cm_journeys.grant_beta(pg_session, journey, cm_journeys.CLASSIQUE)
    await pg_session.commit()

    assert await _status(pg_session, waiting.id) == "waitlist" and await _mcp(pg_session, waiting.id) is None
    for u in (guest, journey):
        assert await _status(pg_session, u.id) == "active"
        row = await _mcp(pg_session, u.id)
        assert row.enabled is True and row.set_by_id is None


async def test_open_cm_first_visit_turns_mcp_on_once(pg_session, monkeypatch):
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)
    a = await _user(pg_session, "a@t.dev")
    await memberships.touch(pg_session, a, "cm")
    await pg_session.commit()
    first = await _mcp(pg_session, a.id)
    assert first.enabled is True and first.set_by_id is None
    first_at = first.updated_at
    await memberships.touch(pg_session, a, "cm")
    await pg_session.commit()
    assert (await _mcp(pg_session, a.id)).updated_at == first_at


# --------------------------------------------------------------------------
# Migration des comptes déjà actifs
# --------------------------------------------------------------------------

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


SEED = (  # adresse, accès cm (users.cm_access), adhésions {app: état}, « MCP disponible » déjà réglé (allumé ?)
    ("member@t.dev", None, {"cm": "active"}, None),
    ("legacy@t.dev", "actif", {}, None),
    ("off@t.dev", "beta", {"cm": "active"}, False),
    ("on@t.dev", None, {"cm": "active"}, True),
    ("waiting@t.dev", None, {"cm": "waitlist"}, None),
    ("blocked@t.dev", None, {"cm": "blocked"}, None),
    ("chapote@t.dev", None, {"chapote": "active"}, None),
)
SET_AT = datetime(2027, 2, 10, 9, 30)
# Comptes qui ont accès à cm, fermés ou désactivés : adresse, users.is_active, users.deletion_requested_at.
CLOSED = (
    ("closed@t.dev", False, SET_AT),
    ("inactive@t.dev", False, None),
    ("closing@t.dev", True, SET_AT),
)
APP_ROW_AT = datetime(2027, 3, 2, 8, 0, 0, 123456)


async def _seed() -> dict[str, int]:
    conn = await asyncpg.connect(_dsn(MIG_DB))
    ids: dict[str, int] = {}
    try:
        admin = await conn.fetchval(
            "INSERT INTO users (email, hashed_password, name, auth_source, is_superadmin, is_active, created_at) "
            "VALUES ('root@t.dev', 'x', 'Root', 'local', false, true, $1) RETURNING id", SET_AT)
        for email, cm_access, apps, mcp in SEED:
            uid = await conn.fetchval(
                "INSERT INTO users (email, hashed_password, name, auth_source, is_superadmin, is_active, created_at, "
                "cm_access) VALUES ($1, 'x', 'X', 'local', false, true, $2, $3) RETURNING id", email, SET_AT, cm_access)
            ids[email] = uid
            for app, state in apps.items():
                await conn.execute("INSERT INTO user_apps (user_id, app, first_seen_at, last_seen_at, status, role) "
                                   "VALUES ($1, $2, $3, $3, $4, 'member')", uid, app, SET_AT, state)
            if mcp is not None:
                await conn.execute("INSERT INTO cm_mcp_access (user_id, enabled, set_by_id, updated_at) "
                                   "VALUES ($1, $2, $3, $4)", uid, mcp, admin, SET_AT)
        for email, active, deletion in CLOSED:
            uid = await conn.fetchval(
                "INSERT INTO users (email, hashed_password, name, auth_source, is_superadmin, is_active, created_at, "
                "cm_access, deletion_requested_at) VALUES ($1, 'x', 'X', 'local', false, $2, $3, 'beta', $4) "
                "RETURNING id", email, active, SET_AT, deletion)
            ids[email] = uid
            await conn.execute("INSERT INTO user_apps (user_id, app, first_seen_at, last_seen_at, status, role) "
                               "VALUES ($1, 'cm', $2, $2, 'active', 'member')", uid, SET_AT)
        ids["root@t.dev"] = admin
    finally:
        await conn.close()
    return ids


async def _rows() -> dict[int, tuple]:
    conn = await asyncpg.connect(_dsn(MIG_DB))
    try:
        return {r["user_id"]: (r["enabled"], r["set_by_id"], r["updated_at"]) for r in await conn.fetch(
            "SELECT user_id, enabled, set_by_id, updated_at FROM cm_mcp_access ORDER BY user_id")}
    finally:
        await conn.close()


async def test_migration_turns_mcp_on_for_members_without_a_setting_up_down_up():
    await _recreate()
    try:
        _alembic("upgrade", BEFORE)
        ids = await _seed()
        admin = ids["root@t.dev"]
        before = await _rows()
        assert set(before) == {ids["off@t.dev"], ids["on@t.dev"]}

        _alembic("upgrade", AFTER)
        after = await _rows()
        assert {ids[e] for e in ("member@t.dev", "legacy@t.dev", "off@t.dev", "on@t.dev")} == set(after)
        for email in ("member@t.dev", "legacy@t.dev"):
            enabled, by, at = after[ids[email]]
            assert enabled is True and by is None and at.microsecond == 424242
        assert after[ids["off@t.dev"]] == (False, admin, SET_AT)
        assert after[ids["on@t.dev"]] == (True, admin, SET_AT)
        assert not {ids[email] for email, _, _ in CLOSED} & set(after)

        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            await conn.execute("UPDATE cm_mcp_access SET set_by_id = $1, updated_at = $2 WHERE user_id = $3",
                               admin, datetime(2027, 3, 1, 8, 0), ids["legacy@t.dev"])
            later = await conn.fetchval(
                "INSERT INTO users (email, hashed_password, name, auth_source, is_superadmin, is_active, created_at) "
                "VALUES ('later@t.dev', 'x', 'X', 'local', false, true, $1) RETURNING id", APP_ROW_AT)
            await conn.execute("INSERT INTO cm_mcp_access (user_id, enabled, set_by_id, updated_at) "
                               "VALUES ($1, true, NULL, $2)", later, APP_ROW_AT)
        finally:
            await conn.close()

        _alembic("downgrade", BEFORE)
        down = await _rows()
        assert set(down) == {ids["legacy@t.dev"], ids["off@t.dev"], ids["on@t.dev"], later}
        assert down[ids["legacy@t.dev"]] == (True, admin, datetime(2027, 3, 1, 8, 0))
        assert down[later] == (True, None, APP_ROW_AT)
        assert {k: v for k, v in down.items() if k not in (ids["legacy@t.dev"], later)} == before

        _alembic("upgrade", AFTER)
        again = await _rows()
        assert set(again) == set(after) | {later}
        assert again[ids["member@t.dev"]][:2] == (True, None)
    finally:
        await _recreate(drop_only=True)
