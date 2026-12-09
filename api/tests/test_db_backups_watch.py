"""Surveillance des copies de la base (services/db_backups.py) : alertes aux admins de chapote, une seule fois par
ligne, ligne `missing` sans copie réussie dans le délai, passage `running` abandonné, copie restée sans résultat de
contrôle de restauration."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from purge_helpers import make_user
from src.core.config import settings
from src.core.time import utcnow
from src.models.db_backup import DbBackupRun
from src.services import cm_jobs, db_backups


@pytest.fixture
def mails(monkeypatch):
    sent: list[dict] = []

    async def send(to, subject, body, **kw):
        sent.append({"to": to, "subject": subject, "body": body})
        return True

    monkeypatch.setattr(db_backups.email_service, "send_email", send)
    return sent


@pytest.fixture
def watched(monkeypatch):
    monkeypatch.setattr(settings, "DB_BACKUP_MAX_AGE_HOURS", 26)


async def _admins(db):
    await make_user(db, "root@test.dev", is_superadmin=True)
    await make_user(db, "ops@test.dev", is_superadmin=True)
    await make_user(db, "someone@test.dev")


def _run(status, started_at, **kw):
    return DbBackupRun(status=status, started_at=started_at, **kw)


async def _rows(db):
    db.expire_all()
    return (await db.execute(select(DbBackupRun).order_by(DbBackupRun.id))).scalars().all()


@pytest.mark.asyncio
async def test_zero_hours_means_no_watch(monkeypatch, mails):
    monkeypatch.setattr(settings, "DB_BACKUP_MAX_AGE_HOURS", 0)
    assert await db_backups.watch(None) == 0
    assert mails == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_run_alerted_once_per_admin(pg_session, mails, watched):
    db = pg_session
    now = utcnow()
    await _admins(db)
    db.add(_run("ok", now - timedelta(hours=2), finished_at=now - timedelta(hours=2), restore_ok=True))
    db.add(_run("failed", now - timedelta(hours=1), finished_at=now - timedelta(hours=1), error_code="pg_dump_too_old",
                error="pg_dump 15 plus ancien que le serveur 16"))
    await db.commit()

    assert await db_backups.watch(db, now) == 1
    assert sorted(m["to"][0] for m in mails) == ["ops@test.dev", "root@test.dev"]
    assert all("copie en échec" in m["subject"] and "pg_dump_too_old" in m["body"] for m in mails)
    failed = [r for r in await _rows(db) if r.status == "failed"]
    assert failed[0].alerted_at == now

    assert await db_backups.watch(db, now + timedelta(hours=1)) == 0
    assert len(mails) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_restore_check_alerted(pg_session, mails, watched):
    db = pg_session
    now = utcnow()
    await _admins(db)
    db.add(_run("ok", now - timedelta(hours=3), finished_at=now - timedelta(hours=3), restore_ok=None))
    db.add(_run("ok", now - timedelta(hours=1), finished_at=now - timedelta(hours=1), restore_ok=False,
                error_code="restore_check", object_key="postgres/2027/02/chapote-x.dump"))
    await db.commit()

    assert await db_backups.watch(db, now) == 1
    assert len(mails) == 2
    assert all("contrôle de restauration" in m["subject"] for m in mails)
    assert [r.alerted_at is not None for r in await _rows(db)] == [False, True]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_missing_after_max_age_at_most_once_a_day(pg_session, mails, watched):
    db = pg_session
    now = utcnow()
    await _admins(db)
    db.add(_run("installed", now - timedelta(hours=25), finished_at=now - timedelta(hours=25)))
    await db.commit()

    assert await db_backups.watch(db, now) == 0
    assert mails == []

    later = now + timedelta(hours=2)
    assert await db_backups.watch(db, later) == 1
    missing = [r for r in await _rows(db) if r.status == "missing"]
    assert len(missing) == 1 and missing[0].error_code == "no_recent_backup"
    assert len(mails) == 2 and all("aucune copie récente" in m["subject"] for m in mails)

    assert await db_backups.watch(db, later + timedelta(hours=23)) == 0
    assert await db_backups.watch(db, later + timedelta(hours=25)) == 1
    assert len([r for r in await _rows(db) if r.status == "missing"]) == 2
    assert len(mails) == 4


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_recent_running_run_holds_the_missing_alert(pg_session, mails, watched):
    db = pg_session
    now = utcnow()
    await _admins(db)
    db.add(_run("ok", now - timedelta(hours=30), finished_at=now - timedelta(hours=30), restore_ok=True))
    db.add(_run("running", now - timedelta(hours=1)))
    await db.commit()

    assert await db_backups.watch(db, now) == 0
    assert [r.status for r in await _rows(db)] == ["ok", "running"]
    assert mails == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_running_over_three_hours_becomes_interrupted_and_alerted(pg_session, mails, watched):
    db = pg_session
    now = utcnow()
    await _admins(db)
    db.add(_run("ok", now - timedelta(hours=5), finished_at=now - timedelta(hours=5), restore_ok=True))
    db.add(_run("running", now - timedelta(hours=3, minutes=1)))
    await db.commit()

    assert await db_backups.watch(db, now) == 1
    run = (await _rows(db))[1]
    assert (run.status, run.error_code, run.finished_at, run.alerted_at) == ("failed", "interrupted", now, now)
    assert len(mails) == 2 and all("copie en échec" in m["subject"] for m in mails)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_housekeeping_runs_the_watch(pg_session, mails, watched, monkeypatch):
    db = pg_session
    await _admins(db)
    db.add(_run("ok", utcnow() - timedelta(hours=20), finished_at=utcnow() - timedelta(hours=20), restore_ok=True))
    db.add(_run("failed", utcnow() - timedelta(minutes=10), error_code="upload_failed"))
    await db.commit()
    monkeypatch.setattr(cm_jobs, "_housekeeping_at", 0.0)
    await cm_jobs.housekeeping(db)
    assert len(mails) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ok_copy_without_restore_result_after_three_hours_is_alerted(pg_session, mails, watched):
    db = pg_session
    now = utcnow()
    await _admins(db)
    db.add(_run("ok", now - timedelta(hours=4), finished_at=now - timedelta(hours=3, minutes=1), restore_ok=None))
    db.add(_run("ok", now - timedelta(hours=2), finished_at=now - timedelta(hours=2), restore_ok=None))
    await db.commit()

    assert await db_backups.watch(db, now) == 1
    assert len(mails) == 2 and all("contrôle de restauration sans résultat" in m["subject"] for m in mails)
    assert [r.alerted_at is not None for r in await _rows(db)] == [True, False]
    assert await db_backups.watch(db, now + timedelta(hours=2)) == 1
    assert await db_backups.watch(db, now + timedelta(hours=3)) == 0
