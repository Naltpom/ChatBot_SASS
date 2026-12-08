"""Copie puis restauration réelles (pg_dump, pg_restore) de la base de test dans une base jetable, et contrôle de
restauration dans un Postgres temporaire, avec le stockage « dossier local » qui a la même interface que S3."""
import asyncio
import glob
import os
import shutil
import uuid

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy import text

import real_db
from purge_helpers import make_user
from scripts.db_backup import __main__ as cli
from scripts.db_backup import restore_check
from scripts.db_backup.config import ConfigError, Settings, parse_database_url
from scripts.db_backup.dump import Pg
from scripts.db_backup.storage import LocalStorage

REVISION = "e2b4824cc7a0"
EXTENSIONS = {"vector", "pg_trgm", "unaccent"}


def _bin_dir(*extra: str) -> str:
    bin_dir = os.getenv("PG_BIN_DIR", "")
    names = ("pg_dump", "pg_restore", "psql") + extra
    missing = [n for n in names if not shutil.which(os.path.join(bin_dir, n))]
    if missing:
        message = f"binaires Postgres introuvables ({', '.join(missing)}) : PG_BIN_DIR ou PATH"
        if real_db._real_db_required():
            pytest.fail(message)
        pytest.skip(message)
    return bin_dir


def _server_bin_dir() -> str:
    """initdb et pg_ctl du Postgres temporaire ; initdb refuse root."""
    bin_dir = _bin_dir("initdb", "pg_ctl")
    if os.geteuid() == 0:
        pytest.skip("initdb refuse de tourner en root : lancer ces tests avec un autre utilisateur")
    return bin_dir


def _temp_dirs() -> set[str]:
    return set(glob.glob("/tmp/db_check-*"))


@pytest_asyncio.fixture
async def seeded(pg_session):
    """Base de test comme une base de production : extensions, alembic_version, deux comptes."""
    db = pg_session
    had_trgm = (await db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'"))).scalar()
    await db.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    await db.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num varchar(32) PRIMARY KEY)"))
    await db.execute(text("INSERT INTO alembic_version VALUES (:v)"), {"v": REVISION})
    await make_user(db, "a@test.dev")
    await make_user(db, "b@test.dev")
    await db.commit()
    url = real_db.test_database_url()
    admin = await asyncpg.connect(real_db._asyncpg_dsn(url))
    try:
        yield url, admin
    finally:
        await admin.close()
        await db.rollback()
        await db.execute(text("DROP TABLE IF EXISTS alembic_version"))
        if not had_trgm:
            await db.execute(text("DROP EXTENSION IF EXISTS pg_trgm"))
        await db.commit()


async def _snapshot(dsn: str) -> dict:
    conn = await asyncpg.connect(dsn)
    try:
        tables = [r["table_name"] for r in await conn.fetch(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
            "AND table_type = 'BASE TABLE' ORDER BY table_name")]
        counts = {t: await conn.fetchval(f'SELECT count(*) FROM "{t}"') for t in tables}
        extensions = {r["extname"] for r in await conn.fetch("SELECT extname FROM pg_extension")}
        version = await conn.fetchval("SELECT version_num FROM alembic_version")
        return {"counts": counts, "extensions": extensions, "version": version}
    finally:
        await conn.close()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_backup_then_restore_gives_the_same_database(seeded, tmp_path):
    bin_dir = _bin_dir()
    url, admin = seeded
    target_name = f"chatbot_saas_restore_{uuid.uuid4().hex[:8]}"
    target = parse_database_url(real_db._swap_db(url, target_name))
    try:
        storage = LocalStorage(str(tmp_path / "copies"))
        settings = Settings(url, "", "", "", "", "")
        key = await asyncio.to_thread(cli.run_backup, settings, storage, Pg(parse_database_url(url), bin_dir))
        assert [i.key for i in storage.list("postgres/")] == [key]
        assert await admin.fetchval("SELECT status || ' ' || object_key FROM db_backup_runs") == f"ok {key}"

        await admin.execute(f'CREATE DATABASE "{target_name}"')
        await asyncio.to_thread(cli.restore, storage, Pg(target, bin_dir), key, target)

        source = await _snapshot(real_db._asyncpg_dsn(url))
        restored = await _snapshot(real_db._asyncpg_dsn(real_db._swap_db(url, target_name)))
        assert restored["counts"] == source["counts"]
        assert source["counts"]["users"] == 2 and source["counts"]["db_backup_runs"] == 1
        assert EXTENSIONS <= restored["extensions"]
        assert restored["version"] == source["version"] == REVISION
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{target_name}" WITH (FORCE)')


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_restore_check_marks_the_copy_restore_ok(seeded, tmp_path, monkeypatch):
    bin_dir = _server_bin_dir()
    url, admin = seeded
    monkeypatch.delenv("DB_BACKUP_CHECK_TABLES", raising=False)
    before = _temp_dirs()
    storage = LocalStorage(str(tmp_path / "copies"))
    settings = Settings(url, "", "", "", "", "", pg_bin_dir=bin_dir)
    key, result = await asyncio.to_thread(cli.run_and_check, settings, storage, Pg(parse_database_url(url), bin_dir))
    assert result.ok, f"{result.code} : {result.message}"
    row = await admin.fetchrow("SELECT status, object_key, restore_ok, error_code FROM db_backup_runs")
    assert tuple(row) == ("ok", key, True, None)
    assert _temp_dirs() == before


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_restore_check_with_an_empty_main_table_marks_restore_ok_false(seeded, tmp_path, monkeypatch):
    bin_dir = _server_bin_dir()
    url, admin = seeded
    monkeypatch.setenv("DB_BACKUP_CHECK_TABLES", "users,signup_signals")
    before = _temp_dirs()
    storage = LocalStorage(str(tmp_path / "copies"))
    settings = Settings(url, "", "", "", "", "", pg_bin_dir=bin_dir)
    key, result = await asyncio.to_thread(cli.run_and_check, settings, storage, Pg(parse_database_url(url), bin_dir))
    assert (result.ok, result.code) == (False, "restore_empty_table") and "signup_signals" in result.message
    row = await admin.fetchrow("SELECT status, restore_ok, error_code FROM db_backup_runs")
    assert tuple(row) == ("ok", False, "restore_empty_table")
    assert _temp_dirs() == before


def test_restore_check_detects_a_corrupted_copy(tmp_path):
    storage = LocalStorage(str(tmp_path / "copies"))
    source = tmp_path / "copie.dump"
    source.write_bytes(b"PGDMP vraie copie")
    storage.upload(str(source), "postgres/x.dump", {"sha256": "0" * 64})
    result = restore_check.check(storage, "postgres/x.dump")
    assert (result.ok, result.code) == (False, "sha256_mismatch")


def test_selftest_starts_a_temporary_server_with_the_extensions():
    restore_check.selftest(_server_bin_dir())


def test_restore_target_refuses_a_password_in_the_url():
    with pytest.raises(ConfigError):
        cli.restore_target("postgresql://u:secret@h:5432/d", "")
    target = cli.restore_target("postgresql://u@h.ovh:20184/d?sslmode=require", "mot-de-passe-env")
    assert (target.host, target.port, target.dbname, target.password, target.sslmode) == \
        ("h.ovh", 20184, "d", "mot-de-passe-env", "require")
