"""Copie puis restauration réelles (pg_dump, pg_restore) de la base de test dans une base jetable, avec le stockage
« dossier local » qui a la même interface que S3."""
import asyncio
import os
import shutil
import uuid

import asyncpg
import pytest
from sqlalchemy import text

import real_db
from purge_helpers import make_user
from scripts.db_backup import __main__ as cli
from scripts.db_backup.config import Settings, parse_database_url
from scripts.db_backup.dump import Pg
from scripts.db_backup.storage import LocalStorage

REVISION = "e2b4824cc7a0"
EXTENSIONS = {"vector", "pg_trgm", "unaccent"}


def _bin_dir() -> str:
    bin_dir = os.getenv("PG_BIN_DIR", "")
    missing = [n for n in ("pg_dump", "pg_restore", "psql") if not shutil.which(os.path.join(bin_dir, n))]
    if missing:
        message = f"binaires Postgres introuvables ({', '.join(missing)}) : PG_BIN_DIR ou PATH"
        if real_db._real_db_required():
            pytest.fail(message)
        pytest.skip(message)
    return bin_dir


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
async def test_backup_then_restore_gives_the_same_database(pg_session, tmp_path):
    bin_dir = _bin_dir()
    db = pg_session
    url = real_db.test_database_url()
    source_dsn = real_db._asyncpg_dsn(url)
    target_name = f"chatbot_saas_restore_{uuid.uuid4().hex[:8]}"
    target_url = real_db._swap_db(url, target_name)
    had_trgm = (await db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'"))).scalar()
    await db.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    await db.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num varchar(32) PRIMARY KEY)"))
    await db.execute(text("INSERT INTO alembic_version VALUES (:v)"), {"v": REVISION})
    await make_user(db, "a@test.dev")
    await make_user(db, "b@test.dev")
    await db.commit()
    admin = await asyncpg.connect(source_dsn)
    try:
        storage = LocalStorage(str(tmp_path / "copies"))
        settings = Settings(url, "", "", "", "", "")
        key = await asyncio.to_thread(cli.run_backup, settings, storage, Pg(parse_database_url(url), bin_dir))
        assert [i.key for i in storage.list("postgres/")] == [key]
        assert await admin.fetchval("SELECT status || ' ' || object_key FROM db_backup_runs") == f"ok {key}"

        await admin.execute(f'CREATE DATABASE "{target_name}"')
        await asyncio.to_thread(cli.restore, storage, Pg(parse_database_url(target_url), bin_dir), key, target_url)

        source = await _snapshot(source_dsn)
        restored = await _snapshot(real_db._asyncpg_dsn(target_url))
        assert restored["counts"] == source["counts"]
        assert source["counts"]["users"] == 2 and source["counts"]["db_backup_runs"] == 1
        assert EXTENSIONS <= restored["extensions"]
        assert restored["version"] == source["version"] == REVISION
    finally:
        await admin.execute(f'DROP DATABASE IF EXISTS "{target_name}" WITH (FORCE)')
        await admin.close()
        await db.rollback()
        await db.execute(text("DROP TABLE IF EXISTS alembic_version"))
        if not had_trgm:
            await db.execute(text("DROP EXTENSION IF EXISTS pg_trgm"))
        await db.commit()
