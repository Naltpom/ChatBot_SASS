"""Migration c1a0de5e5544 (l'émission devient un compte, l'épisode se lie à une cible) sur une base jetable dédiée :
émissions, épisodes, guid, adresses du flux et des fichiers, chemins et écoutes restent identiques à la montée comme à
la descente."""
import os
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from src.core.config import settings
from src.models.cm_podcast import CmPodcastEpisode, CmPodcastShow
from src.services import cm_podcast as pod

API_DIR = Path(__file__).resolve().parents[1]
MIG_DB = os.getenv("TEST_MIGRATION_DB_NAME", "chatbot_saas_mig_podcast")
BEFORE, AFTER = "c1a0de5e5542", "c1a0de5e5544"
NEW_COLUMNS = {("cm_podcast_shows", "revoked_at"), ("cm_podcast_shows", "needs_reconnect"),
               ("cm_podcast_episodes", "target_id"), ("cm_mobile_devices", "platforms")}

SHOWS = ("SELECT id, slug, guid, title, owner_user_id, image_path, image_mime, image_at, listings "
         "FROM cm_podcast_shows ORDER BY id")
EPISODES = ("SELECT id, show_id, guid, ref, title, publish_at, audio_state, audio_path, audio_mime, audio_size, "
            "image_path, transcript_path, deleted_at FROM cm_podcast_episodes ORDER BY id")
DOWNLOADS = "SELECT id, episode_id, show_id, at, day, visitor, client FROM cm_podcast_downloads ORDER BY id"


def _dsn(dbname: str) -> str:
    parts = urlsplit(settings.DATABASE_URL)
    return urlunsplit(parts._replace(scheme=parts.scheme.split("+", 1)[0], path=f"/{dbname}"))


def _alembic(*args: str) -> None:
    url = urlunsplit(urlsplit(settings.DATABASE_URL)._replace(path=f"/{MIG_DB}"))
    res = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=API_DIR, capture_output=True, text=True,
                         env={**os.environ, "DATABASE_URL": url})
    assert res.returncode == 0, res.stderr[-3000:]


async def _fresh_database() -> None:
    try:
        conn = await asyncpg.connect(_dsn(urlsplit(settings.DATABASE_URL).path.lstrip("/")))
    except (OSError, asyncpg.exceptions.PostgresError) as e:
        if os.getenv("REQUIRE_REAL_DB", "").strip().lower() in ("1", "true", "yes", "on"):
            pytest.fail(f"REQUIRE_REAL_DB=1 mais Postgres injoignable ({type(e).__name__})")
        pytest.skip(f"Postgres injoignable ({type(e).__name__})")
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{MIG_DB}" WITH (FORCE)')
        await conn.execute(f'CREATE DATABASE "{MIG_DB}"')
    finally:
        await conn.close()


async def _drop_database() -> None:
    conn = await asyncpg.connect(_dsn(urlsplit(settings.DATABASE_URL).path.lstrip("/")))
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{MIG_DB}" WITH (FORCE)')
    finally:
        await conn.close()


async def _snapshot() -> dict:
    conn = await asyncpg.connect(_dsn(MIG_DB))
    try:
        shows = [dict(r) for r in await conn.fetch(SHOWS)]
        episodes = [dict(r) for r in await conn.fetch(EPISODES)]
        downloads = [dict(r) for r in await conn.fetch(DOWNLOADS)]
        cols = {(r["table_name"], r["column_name"]) for r in await conn.fetch(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_name IN ('cm_podcast_shows', 'cm_podcast_episodes', 'cm_mobile_devices')")}
    finally:
        await conn.close()
    by_show = {s["id"]: s for s in shows}
    urls = [pod.feed_url(s["slug"]) for s in shows] + [
        pod.episode_audio_url(CmPodcastShow(slug=by_show[e["show_id"]]["slug"]),
                              CmPodcastEpisode(guid=e["guid"], audio_mime=e["audio_mime"])) for e in episodes]
    return {"shows": shows, "episodes": episodes, "downloads": downloads, "urls": urls, "columns": cols}


async def _seed() -> None:
    conn = await asyncpg.connect(_dsn(MIG_DB))
    at = datetime(2027, 1, 20, 9, 30)
    try:
        uid = await conn.fetchval(
            "INSERT INTO users (email, hashed_password, name, auth_source, is_superadmin, is_active, created_at) "
            "VALUES ('owner@t.dev', 'x', 'Owner', 'local', false, true, $1) RETURNING id", at)
        sid = await conn.fetchval(
            "INSERT INTO cm_podcast_shows (owner_user_id, user_id, slug, guid, title, description, author, owner_email, "
            "language, categories, explicit, show_type, locked, image_path, image_mime, image_size, image_at, listings, "
            "created_at, updated_at) VALUES ($1, $1, 'contes-d-automne', $2, 'Contes d''automne', 'Des contes', 'Chapote', "
            "'podcast@chapote.test', 'fr', '[[\"Fiction\", null]]', false, 'episodic', true, '/m/podcasts/1/cover-a.jpg', "
            "'image/jpeg', 1400, $3, '{\"spotify\": \"https://open.spotify.com/show/x\"}', $3, $3) RETURNING id",
            uid, pod.guid_for("contes-d-automne"), at)
        eps = []
        for i, mime in ((1, "audio/mpeg"), (2, "audio/x-m4a"), (3, "audio/mpeg")):
            eps.append(await conn.fetchval(
                "INSERT INTO cm_podcast_episodes (show_id, guid, ref, title, description, publish_at, episode_type, "
                "audio_state, audio_path, audio_mime, audio_size, received_bytes, transcript_path, deleted_at, created_at, "
                "updated_at) VALUES ($1, $2, $3, $4, 'Un conte', $5, 'full', 'ready', $6, $7, 123456, 0, $8, $9, $5, $5) "
                "RETURNING id", sid, f"0000000{i}-1111-2222-3333-444444444444", f"contes/khm-00{i}", f"Épisode {i}", at,
                f"/m/podcasts/{sid}/0000000{i}.mp3", mime, "/m/t.vtt" if i == 1 else None, at if i == 3 else None))
        for ep, client in ((eps[0], "apple"), (eps[0], "spotify"), (eps[1], "other")):
            await conn.execute("INSERT INTO cm_podcast_downloads (episode_id, show_id, at, day, visitor, client) "
                               "VALUES ($1, $2, $3, $4, $5, $6)", ep, sid, at, date(2027, 1, 20), "f" * 64, client)
        await conn.execute("INSERT INTO cm_podcast_salts (day, salt) VALUES ($1, $2)", date(2027, 1, 20), "a" * 64)
        await conn.execute("INSERT INTO cm_mobile_devices (user_id, token_hash, platform, enabled, created_at) "
                           "VALUES ($1, $2, 'ios', true, $3)", uid, "e" * 64, at)
    finally:
        await conn.close()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_migration_podcast_platform_up_down_keeps_data():
    await _fresh_database()
    try:
        _alembic("upgrade", BEFORE)
        await _seed()
        before = await _snapshot()
        assert not before["columns"] & NEW_COLUMNS
        assert before["urls"][:3] == [f"{pod.base_url()}/podcast/contes-d-automne.xml",
                                      f"{pod.base_url()}/podcast/contes-d-automne/00000001-1111-2222-3333-444444444444.mp3",
                                      f"{pod.base_url()}/podcast/contes-d-automne/00000002-1111-2222-3333-444444444444.m4a"]

        _alembic("upgrade", AFTER)
        after = await _snapshot()
        assert after["columns"] >= NEW_COLUMNS
        for key in ("shows", "episodes", "downloads", "urls"):
            assert after[key] == before[key], key
        conn = await asyncpg.connect(_dsn(MIG_DB))
        try:
            assert await conn.fetchval("SELECT bool_and(NOT needs_reconnect AND revoked_at IS NULL) FROM cm_podcast_shows")
            assert await conn.fetchval("SELECT count(*) FROM cm_podcast_episodes WHERE target_id IS NOT NULL") == 0
            assert await conn.fetchval("SELECT count(*) FROM cm_mobile_devices WHERE platforms IS NULL") == 1
        finally:
            await conn.close()

        _alembic("downgrade", BEFORE)
        down = await _snapshot()
        assert not down["columns"] & NEW_COLUMNS
        for key in ("shows", "episodes", "downloads", "urls"):
            assert down[key] == before[key], key
    finally:
        await _drop_database()
