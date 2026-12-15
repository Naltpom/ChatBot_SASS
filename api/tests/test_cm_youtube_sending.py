"""Vidéo longue YouTube pendant son envoi anticipé, sur une vraie base jetable (`real_db`) : règle de départ apparue
pendant l'envoi (la cible suit l'envoi à son heure, jamais « à publier à la main » ni en pause), annulation ou règle
de départ pendant l'envoi (vidéo supprimée dès sa réception, sauf sortie déjà passée), fichier du post retiré après
l'envoi (la cible suit la sortie), report après la sortie qui voit un changement commité juste avant, cible
verrouillée avant toute écriture du `YouTubePost`, envoi interrompu par un redémarrage relancé, tâche reprise par la
relance alors qu'elle envoyait encore (une seule vidéo reste chez YouTube), vidéo gardée quand la base a accepté le
commit qui la note malgré l'erreur qui l'a suivi, jeton déjà rafraîchi par un autre processus pris sans verrou ni
commit de la session de la tâche. Google simulé par un httpx.MockTransport (aucun appel réseau)."""
import asyncio
import os
from datetime import timedelta

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.time import utcnow
from src.models import youtube as yt_models
from src.models.cm import CmPost, CmTarget
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_jobs, cm_platform_access, cm_provisional, youtube_ahead, youtube_jobs
from src.cm.apps.admin.changelog import diffusion as cm_diffusion
from src.services import youtube_service as yt
from src.services import youtube_sync
from src.services.crypto import encrypt_secret
from src.cm.platforms import youtube as youtube_adapter
from helpers.cm_youtube_guards import (  # noqa: F401 — fixtures cmyt et google
    _ahead,
    _client,
    _due_in,
    _methods,
    _not_scheduled,
    _owner,
    _post,
    _refuse,
    _target,
    _uploads,
    cmyt,
    google,
)

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


def _sessions(pg_engine):
    return async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)


def _rule(monkeypatch, why: str) -> None:
    if why == "diffusion":
        monkeypatch.setattr(cm_diffusion, "is_scheduled", _not_scheduled)
    elif why == "owner_right":
        monkeypatch.setattr(cm_platform_access, "departure_refusal", lambda db, t, post: _refuse(db))
    else:
        monkeypatch.setattr(cm_provisional, "publish_refusal", lambda db, ids, post_id=None: _refuse(db))


async def _queued(db) -> tuple:
    """Vidéo de 10 min publique dans 3 h dont l'envoi anticipé est lancé, pas encore fait."""
    u, acc = await _owner(db)
    await _post(db, u, acc)
    await cm_jobs.upload_ahead(db)
    yp, = await _uploads(db)
    return u, acc, await _target(db), yp


def _during_upload(monkeypatch, step) -> None:
    """`step()` lancée pendant l'envoi du fichier à YouTube, après les contrôles du début de la tâche."""
    real = yt.upload_file

    async def upload_file(*args, **kwargs):
        await step()
        return await real(*args, **kwargs)
    monkeypatch.setattr(yt, "upload_file", upload_file)


async def _release(db, google, yp: YouTubePost) -> CmTarget:
    """YouTube a traité la vidéo et l'a rendue publique ; suivi de la cible par cm."""
    await youtube_jobs.poll_post(db, yp)
    google.videos["vid1"]["status"]["privacyStatus"] = "public"
    await cm_jobs.follow_pending(db)
    return await _target(db)


# --------------------------------------------------------------------------- règle de départ pendant l'envoi

@pytest.mark.parametrize("why", ["diffusion", "owner_right", "provisional"])
async def test_rule_during_upload_at_release_time_follows_the_upload(pg_session, pg_engine, cmyt, google,
                                                                     monkeypatch, why):
    u, acc, t, yp = await _queued(pg_session)
    await _due_in(pg_session, t, yp, -timedelta(minutes=1))
    await pg_session.refresh(yp)
    other = _sessions(pg_engine)

    async def due_with_rule():
        _rule(monkeypatch, why)
        async with other() as s:
            await cm_jobs.dispatch_due(s)
        async with other() as s:
            row = await s.get(CmTarget, t.id)
            assert row.status == "PUBLISHING" and row.notice == youtube_adapter.RELEASED_DESPITE_STOP
    _during_upload(monkeypatch, due_with_rule)
    await youtube_jobs.process_post(pg_session, yp)
    assert yp.video_id == "vid1" and "DELETE" not in _methods(google)
    t = await _release(pg_session, google, yp)
    assert t.status == "PUBLISHED" and t.notice == youtube_adapter.RELEASED_DESPITE_STOP
    assert google.inserted == 1 and "vid1" in google.videos


# --------------------------------------------------------------------------- retrait dès la réception

@pytest.mark.parametrize("why", ["cancel", "diffusion", "cancel_late"])
async def test_stop_during_upload_deletes_the_video_once_received(pg_session, pg_engine, cmyt, google, monkeypatch,
                                                                  why):
    u, acc, t, yp = await _queued(pg_session)
    if why == "cancel_late":
        await _due_in(pg_session, t, yp, -timedelta(minutes=1))
        await pg_session.refresh(yp)
    other = _sessions(pg_engine)

    async def stop():
        if why == "diffusion":
            _rule(monkeypatch, why)
            return
        async with other() as s:
            await s.execute(update(CmTarget).where(CmTarget.id == t.id).values(status="CANCELLED"))
            await s.commit()
    _during_upload(monkeypatch, stop)
    await youtube_jobs.process_post(pg_session, yp)
    assert google.inserted == 1 and google.videos == {} and _methods(google) == ["DELETE"]
    assert yp.status == yt_models.POST_FAILED and yp.fail_reason == "withdrawn"
    t = await _target(pg_session)
    assert t.youtube_post_id is None and "youtube_upload" not in t.options
    if why == "diffusion":
        await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id)
                                 .values(scheduled_at=utcnow() - timedelta(minutes=1)))
        await pg_session.commit()
        await cm_jobs.dispatch_due(pg_session)
        assert (await _target(pg_session)).status == "MANUAL" and google.inserted == 1


async def test_upload_finished_after_release_time_follows_the_release(pg_session, cmyt, google, monkeypatch):
    u, acc, t, yp = await _queued(pg_session)
    await _due_in(pg_session, t, yp, -timedelta(minutes=1))
    await pg_session.refresh(yp)

    async def late():
        _rule(monkeypatch, "diffusion")
    _during_upload(monkeypatch, late)
    await youtube_jobs.process_post(pg_session, yp)
    assert "DELETE" not in _methods(google) and yp.status == yt_models.POST_PROCESSING
    await cm_jobs.dispatch_due(pg_session)
    t = await _target(pg_session)
    assert t.status == "PUBLISHING" and t.notice == youtube_adapter.RELEASED_DESPITE_STOP
    t = await _release(pg_session, google, yp)
    assert t.status == "PUBLISHED" and google.inserted == 1


# --------------------------------------------------------------------------- fichier retiré après l'envoi

async def test_file_removed_after_the_ahead_upload_still_follows_the_release(pg_session, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    post = await pg_session.get(CmPost, t.post_id)
    os.unlink(post.media_path)
    await _due_in(pg_session, t, yp, -timedelta(minutes=1))
    google.videos["vid1"]["status"]["privacyStatus"] = "public"
    await cm_jobs.dispatch_due(pg_session)
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and t.url == "https://www.youtube.com/watch?v=vid1" and google.inserted == 1


# --------------------------------------------------------------------------- report après la sortie

async def _published(db, google, u, t) -> CmTarget:
    async with _client(db, u) as h:
        assert (await h.post(f"/api/cm/targets/{t.id}/publish-now")).status_code == 200
    await cm_jobs.dispatch_due(db)
    google.calls.clear()
    return await _target(db)


async def test_push_sees_a_change_committed_after_the_target_was_loaded(pg_session, pg_engine, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    t = await _published(pg_session, google, u, t)
    assert t.status == "PUBLISHED"
    async with _sessions(pg_engine)() as s:
        row = await s.get(CmTarget, t.id)
        row.options = {**row.options, "description": "Changée ailleurs"}
        await s.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(push_due_at=utcnow()))
        await s.commit()
    await youtube_sync._push(pg_session, utcnow())
    assert google.videos["vid1"]["snippet"]["description"] == "Changée ailleurs"
    await pg_session.refresh(yp)
    assert yp.push_due_at is None


async def test_reread_locks_the_target_before_writing_its_upload(pg_session, pg_engine, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    await _published(pg_session, google, u, t)
    await pg_session.execute(update(YouTubePost).values(remote_read_at=utcnow() - timedelta(hours=1)))
    await pg_session.commit()
    seen: list[str] = []

    def record(conn, cursor, statement, params, context, executemany):
        sql = " ".join(statement.split()).upper()
        if sql.startswith("UPDATE YOUTUBE_POSTS"):
            seen.append("youtube_posts")
        elif "FROM CM_TARGETS" in sql and "FOR UPDATE" in sql:
            seen.append("cm_targets")
    event.listen(pg_engine.sync_engine, "before_cursor_execute", record)
    try:
        async with _sessions(pg_engine)() as s:
            await youtube_sync._reread(s, utcnow())
    finally:
        event.remove(pg_engine.sync_engine, "before_cursor_execute", record)
    assert seen and seen[0] == "cm_targets"


# --------------------------------------------------------------------------- envoi interrompu par un redémarrage

async def _stale(db, yp: YouTubePost, status: str, created_ago: timedelta = timedelta(minutes=30)) -> None:
    now = utcnow()
    await db.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(
        status=status, updated_at=now - youtube_jobs.STALE_AFTER - timedelta(minutes=1), created_at=now - created_ago))
    await db.commit()


@pytest.mark.parametrize("status", [yt_models.POST_QUEUED, yt_models.POST_UPLOADING])
async def test_upload_stopped_by_a_restart_is_launched_again(pg_session, cmyt, google, monkeypatch, status, tmp_path):
    u, acc, t, yp = await _queued(pg_session)
    left = tmp_path / "yt" / "copie.part"
    left.parent.mkdir(parents=True, exist_ok=True)
    left.write_bytes(b"x")
    await pg_session.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(tmp_path=str(left)))
    await _stale(pg_session, yp, status)
    launched: list[int] = []
    monkeypatch.setattr(youtube_jobs, "launch", launched.append)
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    await pg_session.refresh(yp)
    assert launched == [yp.id] and yp.status == yt_models.POST_QUEUED and yp.tmp_path is None and not left.exists()
    await youtube_jobs.process_post(pg_session, yp)
    assert yp.video_id == "vid1" and google.inserted == 1


async def test_dead_upload_no_longer_takes_a_place(pg_session, cmyt, google, monkeypatch):
    monkeypatch.setattr(youtube_ahead, "AHEAD_RUNNING", 1)
    u, acc, t, yp = await _queued(pg_session)
    await _post(pg_session, u, acc, ahead=timedelta(hours=4))
    await cm_jobs.upload_ahead(pg_session)
    assert len(await _uploads(pg_session)) == 1
    await _stale(pg_session, yp, yt_models.POST_UPLOADING, created_ago=youtube_jobs.UPLOADING_TIMEOUT)
    launched: list[int] = []
    monkeypatch.setattr(youtube_jobs, "launch", launched.append)
    await cm_jobs.upload_ahead(pg_session)
    first, second = await _uploads(pg_session)
    assert first.status == yt_models.POST_UPLOADING and launched == [second.id]


async def test_heartbeat_keeps_a_live_upload_fresh(pg_session, pg_engine, cmyt, google, monkeypatch):
    u, acc, t, yp = await _queued(pg_session)
    await _stale(pg_session, yp, yt_models.POST_UPLOADING)
    monkeypatch.setattr(youtube_jobs, "HEARTBEAT", timedelta(milliseconds=10))
    beat = asyncio.create_task(youtube_jobs._heartbeat(yp.id, yp.upload_run, _sessions(pg_engine)))
    await asyncio.sleep(0.2)
    beat.cancel()
    await pg_session.refresh(yp)
    assert yp.updated_at > utcnow() - youtube_jobs.STALE_AFTER
    launched: list[int] = []
    monkeypatch.setattr(youtube_jobs, "launch", launched.append)
    await youtube_jobs.resume_stale(pg_session)
    assert launched == []


# --------------------------------------------------------------------------- tâche reprise pendant qu'elle envoyait

def _hold_first_put(monkeypatch) -> tuple[asyncio.Event, asyncio.Event]:
    """Le premier morceau envoyé à YouTube attend `gate` (fichier déjà lu) ; `started` : il est arrivé."""
    real, started, gate = yt._put, asyncio.Event(), asyncio.Event()
    seen: list[str] = []

    async def put(url, content, headers):
        seen.append(url)
        if len(seen) == 1:
            started.set()
            await gate.wait()
        return await real(url, content, headers)
    monkeypatch.setattr(yt, "_put", put)
    return started, gate


async def test_task_taken_over_while_uploading_deletes_its_video(pg_session, pg_engine, cmyt, google, monkeypatch):
    u, acc, t, yp = await _queued(pg_session)
    sessions = _sessions(pg_engine)
    started, gate = _hold_first_put(monkeypatch)
    first = asyncio.create_task(youtube_jobs.run_post(yp.id, sessions))
    await asyncio.wait_for(started.wait(), 10)
    await _stale(pg_session, yp, yt_models.POST_UPLOADING)
    launched: list[int] = []
    monkeypatch.setattr(youtube_jobs, "launch", launched.append)
    await youtube_jobs.resume_stale(pg_session)
    await pg_session.refresh(yp)
    assert launched == [yp.id] and yp.upload_run == 1
    resumed_at = yp.updated_at
    monkeypatch.setattr(youtube_jobs, "HEARTBEAT", timedelta(milliseconds=10))
    old_beat = asyncio.create_task(youtube_jobs._heartbeat(yp.id, 0, sessions))
    await asyncio.sleep(0.1)
    old_beat.cancel()
    await pg_session.refresh(yp)
    assert yp.updated_at == resumed_at
    async with sessions() as s:
        assert await youtube_jobs.process_post(s, await s.get(YouTubePost, yp.id))
    gate.set()
    await asyncio.wait_for(first, 10)
    await pg_session.refresh(yp)
    assert google.inserted == 2 and list(google.videos) == ["vid2"]
    assert [c[2] for c in google.calls if c[0] == "DELETE"] == [["vid1"]]
    assert yp.video_id == "vid2" and yp.status == yt_models.POST_PROCESSING and yp.upload_run == 1
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert t.youtube_post_id == yp.id and t.options["youtube_upload"]["video_id"] == "vid2"


async def test_video_not_recorded_when_the_database_is_lost_is_deleted(pg_session, cmyt, google, monkeypatch):
    u, acc, t, yp = await _queued(pg_session)
    real, checks = youtube_jobs._own, []

    async def own(db, post_id, run):
        checks.append(run)
        if len(checks) >= 2:
            raise ConnectionError("base injoignable")
        return await real(db, post_id, run)
    monkeypatch.setattr(youtube_jobs, "_own", own)
    assert not await youtube_jobs.process_post(pg_session, yp)
    assert google.inserted == 1 and google.videos == {} and _methods(google) == ["DELETE"]
    await pg_session.refresh(yp)
    assert yp.status == yt_models.POST_UPLOADING and yp.video_id is None and yp.upload_run == 0


@pytest.mark.parametrize("error", [ConnectionError("réponse du commit perdue"), asyncio.CancelledError()])
async def test_video_noted_by_a_commit_that_raised_is_kept(pg_session, cmyt, google, monkeypatch, error):
    u, acc, t, yp = await _queued(pg_session)
    real = pg_session.commit

    async def commit():
        await real()
        if yp.video_id:
            raise error
    monkeypatch.setattr(pg_session, "commit", commit)
    if isinstance(error, asyncio.CancelledError):
        with pytest.raises(asyncio.CancelledError):
            await youtube_jobs.process_post(pg_session, yp)
    else:
        assert not await youtube_jobs.process_post(pg_session, yp)
    monkeypatch.setattr(pg_session, "commit", real)
    await pg_session.rollback()
    await pg_session.refresh(yp)
    assert google.inserted == 1 and list(google.videos) == ["vid1"] and "DELETE" not in _methods(google)
    assert yp.video_id == "vid1" and yp.status == yt_models.POST_PROCESSING and yp.upload_run == 0
    await cm_jobs.upload_ahead(pg_session)
    assert (await _target(pg_session)).options["youtube_upload"]["video_id"] == "vid1"


async def test_token_refreshed_elsewhere_is_returned_without_keeping_the_channel_locked(pg_session, pg_engine, cmyt,
                                                                                        google):
    u, acc = await _owner(pg_session)
    sessions = _sessions(pg_engine)
    acc.access_token_expires_at = utcnow() - timedelta(minutes=1)
    await pg_session.commit()
    async with sessions() as other:
        await other.execute(update(YouTubeAccount).where(YouTubeAccount.id == acc.id).values(
            access_token_enc=encrypt_secret("ya29.other"), access_token_expires_at=utcnow() + timedelta(minutes=50)))
        await other.commit()
    t = await _target(pg_session, await _post(pg_session, u, acc))
    t.notice = "écriture en cours de la tâche"
    await pg_session.flush()
    assert await yt.valid_access_token(pg_session, acc) == "ya29.other"
    async with sessions() as other:
        locked = select(YouTubeAccount.id).where(YouTubeAccount.id == acc.id).with_for_update(nowait=True)
        assert (await other.execute(locked)).scalar_one() == acc.id
        assert (await other.get(CmTarget, t.id)).notice is None
    assert pg_session.in_transaction() and t.notice == "écriture en cours de la tâche"
