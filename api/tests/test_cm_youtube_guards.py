"""Garde-fous des vidéos YouTube envoyées par cm, sur une vraie base jetable (`real_db`) : vidéo envoyée à l'avance
retirée quand la publication s'arrêterait à son heure (Diffusion manuelle, droit retiré, compte provisoire), jamais à
moins de 2 min de sa sortie ; nouvel essai qui retire une vidéo notée en échec ; absence confirmée avant de conclure
à une suppression dans Studio ; modification commitée pendant un appel à YouTube gardée ; Short relu dans Studio ;
vidéo sortie depuis plus de 30 jours relue puis modifiée seulement quand cm a un changement à reporter ; envois
anticipés limités par passage, vidéo lue sans copie par la tâche d'envoi et rouverte si elle est remplacée pendant
l'ouverture ; départ arrêté trop tard pour retirer la vidéo : la cible suit sa sortie ; chaîne déconnectée (route et
effacement RGPD compris) ; avancement tenu par cm ; visibilité baissée juste avant l'heure ; historique gardé tant que
la cible n'est pas terminée. Google simulé par un httpx.MockTransport (aucun appel réseau)."""
from datetime import timedelta

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.time import utcnow
from src.models import youtube as yt_models
from src.models.cm import CmPost, CmTarget
from src.models.user import User
from src.models.youtube import YouTubePost
from src.services import cm_jobs, cm_media_direct, cm_platform_access, cm_provisional, cm_service, youtube_ahead, youtube_jobs
from src.cm.core import account_data as cm_account_data
from src.cm.apps.admin.changelog import diffusion as cm_diffusion
from src.cm.core import oauth as cm_oauth
from src.cm import platforms
from src.services import youtube_service as yt
from src.cm.platforms import youtube as youtube_adapter
from helpers.cm_youtube_guards import (  # noqa: F401  (fixture)
    FULL,
    _ahead,
    _client,
    _due_in,
    _methods,
    _mp4,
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

ADAPTER = platforms.get("youtube")


# --------------------------------------------------------------------------- départ arrêté après l'envoi anticipé


@pytest.mark.parametrize("why", ["diffusion", "owner_right", "provisional"])
async def test_departure_stopped_after_ahead_upload_deletes_the_video(pg_session, cmyt, google, monkeypatch, why):
    u, acc, t, yp = await _ahead(pg_session, google)
    if why == "diffusion":
        monkeypatch.setattr(cm_diffusion, "is_scheduled", _not_scheduled)
    elif why == "owner_right":
        monkeypatch.setattr(cm_platform_access, "departure_refusal", lambda db, t, post: _refuse(db))
    else:
        monkeypatch.setattr(cm_provisional, "publish_refusal", lambda db, ids, post_id=None: _refuse(db))
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    await pg_session.refresh(yp)
    assert _methods(google) == ["GET", "DELETE"] and google.videos == {}
    assert t.status == "SCHEDULED" and t.youtube_post_id is None and "youtube_upload" not in t.options
    assert yp.fail_reason == "withdrawn"
    await cm_jobs.upload_ahead(pg_session)
    assert google.inserted == 1 and len(await _uploads(pg_session)) == 1
    if why == "diffusion":
        await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id)
                                 .values(scheduled_at=utcnow() - timedelta(minutes=1)))
        await pg_session.commit()
        await cm_jobs.dispatch_due(pg_session)
        assert (await _target(pg_session)).status == "MANUAL" and google.inserted == 1


@pytest.mark.parametrize("why", ["diffusion", "owner_right", "provisional"])
async def test_departure_stopped_too_late_follows_the_youtube_release(pg_session, cmyt, google, monkeypatch, why):
    u, acc, t, yp = await _ahead(pg_session, google)
    google.refuse_delete = True
    if why == "diffusion":
        monkeypatch.setattr(cm_diffusion, "is_scheduled", _not_scheduled)
    elif why == "owner_right":
        monkeypatch.setattr(cm_platform_access, "departure_refusal", lambda db, t, post: _refuse(db))
    else:
        monkeypatch.setattr(cm_provisional, "publish_refusal", lambda db, ids, post_id=None: _refuse(db))
    await cm_jobs.upload_ahead(pg_session)
    assert "vid1" in google.videos and (await _target(pg_session)).youtube_post_id == yp.id
    await _due_in(pg_session, t, yp, -timedelta(minutes=1))
    google.videos["vid1"]["status"]["privacyStatus"] = "public"
    await cm_jobs.dispatch_due(pg_session)
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and t.url == "https://www.youtube.com/watch?v=vid1"
    assert t.notice == youtube_adapter.RELEASED_DESPITE_STOP and google.inserted == 1


async def test_departure_stopped_close_to_release_keeps_the_video(pg_session, cmyt, google, monkeypatch):
    u, acc, t, yp = await _ahead(pg_session, google)
    await _due_in(pg_session, t, yp, timedelta(minutes=1))
    monkeypatch.setattr(cm_diffusion, "is_scheduled", _not_scheduled)
    await cm_jobs.upload_ahead(pg_session)
    assert "DELETE" not in _methods(google) and "vid1" in google.videos


# --------------------------------------------------------------------------- annulation tout près de l'heure

async def test_cancel_within_two_minutes_never_deletes(pg_session, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    await _due_in(pg_session, t, yp, youtube_ahead.SYNC_MIN_LEAD - timedelta(seconds=30))
    async with _client(pg_session, u) as h:
        assert (await h.post(f"/api/cm/targets/{t.id}/cancel")).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert "DELETE" not in _methods(google) and "vid1" in google.videos


# --------------------------------------------------------------------------- nouvel essai d'une vidéo notée en échec

@pytest.mark.parametrize("present", [True, False])
async def test_retry_deletes_a_video_noted_failed(pg_session, cmyt, google, present):
    u, acc, t, yp = await _ahead(pg_session, google)
    await pg_session.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(
        status=yt_models.POST_FAILED, fail_reason="timeout"))
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    assert (await _target(pg_session)).status == "FAILED"
    if not present:
        google.videos.clear()
    async with _client(pg_session, u) as h:
        r = await h.post(f"/api/cm/targets/{t.id}/retry", json={})
    assert r.status_code == 200, r.text
    assert google.videos == {} and _methods(google)[-1] == ("DELETE" if present else "GET")
    await pg_session.refresh(yp)
    assert yp.upload_status == youtube_ahead.DELETED
    await cm_jobs.dispatch_due(pg_session)
    first, second = await _uploads(pg_session)
    assert (await _target(pg_session)).youtube_post_id == second.id


async def test_empty_list_is_confirmed_before_failing(pg_session, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    await pg_session.execute(update(YouTubePost).values(remote_read_at=utcnow() - timedelta(hours=1)))
    await pg_session.commit()
    google.hide_list = True
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert t.status == "SCHEDULED" and t.youtube_post_id == yp.id
    assert [(m, p) for m, p, _, _ in google.calls][:2] == [("GET", FULL), ("GET", "status,processingDetails")]


# --------------------------------------------------------------------------- modification pendant un appel

async def test_patch_committed_during_a_youtube_call_is_kept(pg_session, pg_engine, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    when = (utcnow() + timedelta(hours=5)).replace(microsecond=0)
    async with _client(pg_session, u) as h:
        r = await h.patch(f"/api/cm/targets/{t.id}", json={"scheduled_at": when.isoformat() + "Z"})
    assert r.status_code == 200, r.text
    other = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    async def patch_meanwhile():
        async with other() as s:
            await s.execute(text("SET LOCAL lock_timeout = '3s'"))
            row = await s.get(CmTarget, t.id)
            row.options = {**row.options, "description": "Changée pendant l'appel"}
            await s.commit()
    google.on_put = patch_meanwhile
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert t.options["description"] == "Changée pendant l'appel"
    assert t.options["youtube_upload"]["publish_at"] == when.isoformat() + "Z"
    google.on_put = None
    await cm_jobs.upload_ahead(pg_session)
    assert google.videos["vid1"]["snippet"]["description"] == "Changée pendant l'appel"


# --------------------------------------------------------------------------- relecture de Studio

async def test_short_sent_on_time_is_reread_in_studio(pg_session, cmyt, google):
    u, acc = await _owner(pg_session)
    await _post(pg_session, u, acc, duration=120, ahead=timedelta(minutes=30))
    t = await _target(pg_session)
    await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id)
                             .values(scheduled_at=utcnow() - timedelta(minutes=1)))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    yp, = await _uploads(pg_session)
    await youtube_jobs.process_post(pg_session, yp)
    await youtube_jobs.poll_post(pg_session, yp)
    await cm_jobs.follow_pending(pg_session)
    assert (await _target(pg_session)).status == "PUBLISHED"
    google.videos["vid1"]["snippet"]["title"] = "Titre de Studio"
    await pg_session.execute(update(YouTubePost).values(created_at=utcnow() - timedelta(hours=1)))
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert t.options["title"] == "Titre de Studio" and "PUT" not in _methods(google)


async def _released_long_ago(db, google, days: int = 40) -> tuple[User, CmTarget, YouTubePost]:
    u, acc, t, yp = await _ahead(db, google)
    async with _client(db, u) as h:
        assert (await h.post(f"/api/cm/targets/{t.id}/publish-now")).status_code == 200
    await cm_jobs.dispatch_due(db)
    long_ago = utcnow() - timedelta(days=days)
    await db.execute(update(CmTarget).where(CmTarget.id == t.id).values(published_at=long_ago))
    await db.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(
        remote_read_at=long_ago, created_at=long_ago))
    await db.commit()
    google.calls.clear()
    return u, await _target(db), yp


async def test_old_video_is_left_alone_until_cm_changes_it(pg_session, cmyt, google):
    u, t, yp = await _released_long_ago(pg_session, google)
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls == []
    google.videos["vid1"]["snippet"]["title"] = "Titre de Studio"
    async with _client(pg_session, u) as h:
        r = await h.patch(f"/api/cm/targets/{t.id}", json={"options": {"description": "Nouvelle description"}})
    assert r.status_code == 200, r.text
    await pg_session.refresh(yp)
    assert yp.push_due_at is not None
    await cm_jobs.upload_ahead(pg_session)
    assert [(m, p) for m, p, _, _ in google.calls] == [("GET", FULL), ("GET", "snippet"), ("PUT", "snippet")]
    assert google.videos["vid1"]["snippet"]["title"] == "Titre de Studio"
    assert google.videos["vid1"]["snippet"]["description"] == "Nouvelle description"
    t = await _target(pg_session)
    await pg_session.refresh(yp)
    assert t.options["title"] == "Titre de Studio" and yp.push_due_at is None
    google.calls.clear()
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls == []


# --------------------------------------------------------------------------- envoi anticipé : lots et lecture

async def test_ahead_uploads_are_limited_and_read_by_the_upload_task(pg_session, cmyt, google):
    u, acc = await _owner(pg_session)
    for hours in (3, 4, 5):
        await _post(pg_session, u, acc, ahead=timedelta(hours=hours))
    await cm_jobs.upload_ahead(pg_session)
    sent = await _uploads(pg_session)
    assert len(sent) == youtube_ahead.AHEAD_BATCH == 2 and all(yp.tmp_path is None for yp in sent)
    await cm_jobs.upload_ahead(pg_session)
    assert len(await _uploads(pg_session)) == 2                       # deux envois encore en cours
    await youtube_jobs.process_post(pg_session, sent[0])
    assert sent[0].tmp_path is None and len(google.uploads) == 1 and sent[0].video_id == "vid1"
    await cm_jobs.upload_ahead(pg_session)
    assert len(await _uploads(pg_session)) == 3


async def test_video_replaced_while_opening_is_opened_again(pg_session, pg_engine, cmyt, google, monkeypatch):
    u, acc = await _owner(pg_session)
    post_id = await _post(pg_session, u, acc)
    await cm_jobs.upload_ahead(pg_session)
    yp, = await _uploads(pg_session)
    new = cm_service.media_dir() / "nouvelle.mp4"
    new.write_bytes(_mp4(600, pad=4000))
    opened: list[str] = []
    real_open, real_source = cm_media_direct.open_media, youtube_jobs._source
    other = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    def open_media(path):
        opened.append(path)
        return real_open(path)

    async def source(db, post):
        if len(opened) == 1 and len(sources) == 1:      # remplacement commité pendant la première ouverture
            async with other() as s:
                await s.execute(update(CmPost).where(CmPost.id == post_id).values(media_path=str(new)))
                await s.commit()
        sources.append(1)
        return await real_source(db, post)
    sources: list[int] = []
    monkeypatch.setattr(cm_media_direct, "open_media", open_media)
    monkeypatch.setattr(youtube_jobs, "_source", source)
    await youtube_jobs.process_post(pg_session, yp)
    assert len(opened) == 2 and opened[1] == str(new) and opened[0] != str(new)
    assert google.uploads == [new.read_bytes()]
    assert list(youtube_jobs.tmp_dir().iterdir()) == []


# --------------------------------------------------------------------------- déconnexion de la chaîne

@pytest.mark.parametrize("refused", [False, True])
async def test_disconnect_withdraws_ahead_videos_before_clearing_tokens(pg_session, cmyt, google, refused):
    u, acc, t, yp = await _ahead(pg_session, google)
    google.refuse_delete = refused
    warning = await cm_oauth.revoke_local(pg_session, ADAPTER, acc)
    t = await _target(pg_session)
    await pg_session.refresh(acc)
    assert acc.access_token_enc is None and t.status == "CANCELLED"
    if refused:
        assert warning == youtube_ahead.DISCONNECT_WARNING and t.notice == youtube_ahead.DISCONNECT_NOTICE
        assert "vid1" in google.videos and t.youtube_post_id == yp.id
    else:
        assert warning is None and google.videos == {} and t.youtube_post_id is None


async def test_disconnect_route_returns_the_warning(pg_session, cmyt, google, monkeypatch):
    u, acc, t, yp = await _ahead(pg_session, google)
    google.refuse_delete = True

    async def revoke(token):
        return None
    monkeypatch.setattr(yt, "revoke", revoke)
    async with _client(pg_session, u) as h:
        r = await h.delete(f"/api/youtube/accounts/{acc.id}")
    assert r.status_code == 200, r.text
    assert r.json()["warning"] == youtube_ahead.DISCONNECT_WARNING
    assert (await _target(pg_session)).notice == youtube_ahead.DISCONNECT_NOTICE


async def test_rgpd_erase_withdraws_the_ahead_video(pg_session, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    await cm_account_data.rgpd_erase_account(pg_session, "youtube", acc, u.id)
    assert google.videos == {} and _methods(google) == ["GET", "DELETE"]


async def test_revoking_at_google_withdraws_first(pg_session, cmyt, google, monkeypatch):
    u, acc, t, yp = await _ahead(pg_session, google)
    order: list[str] = []

    async def revoke(token):
        order.append("revoke")
    monkeypatch.setattr(yt, "revoke", revoke)
    assert await ADAPTER.revoke_remote(pg_session, acc) is True
    assert google.videos == {} and order == ["revoke"] and _methods(google) == ["GET", "DELETE"]


# --------------------------------------------------------------------------- avancement tenu par cm

async def test_client_upload_state_is_dropped_by_normalize_options():
    out = ADAPTER.normalize_options(None, {"made_for_kids": False, "youtube_upload": {"state": "processed"}},
                                    "Titre", "")
    assert "youtube_upload" not in out


async def test_patch_keeps_the_upload_state_of_the_target(pg_session, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    before = t.options["youtube_upload"]
    async with _client(pg_session, u) as h:
        r = await h.patch(f"/api/cm/targets/{t.id}", json={"options": {
            "title": "Autre titre", "youtube_upload": {"state": "uploading", "video_id": "forgé"}}})
    assert r.status_code == 200, r.text
    assert r.json()["options"]["youtube_upload"] == before
    assert (await _target(pg_session)).options["youtube_upload"] == before


# --------------------------------------------------------------------------- visibilité baissée juste avant l'heure

async def test_unlisted_just_before_release_removes_publish_at(pg_session, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    await _due_in(pg_session, t, yp, timedelta(minutes=1))
    async with _client(pg_session, u) as h:
        r = await h.patch(f"/api/cm/targets/{t.id}", json={"options": {"privacy_status": "unlisted"}})
    assert r.status_code == 200, r.text
    await cm_jobs.upload_ahead(pg_session)
    puts = [body for method, _, _, body in google.calls if method == "PUT"]
    assert len(puts) == 1 and puts[0]["status"]["privacyStatus"] == "private"
    assert "publishAt" not in google.videos["vid1"]["status"]


# --------------------------------------------------------------------------- historique

async def test_history_purge_keeps_uploads_of_unfinished_targets(pg_session, cmyt, google):
    u, acc, t, yp = await _ahead(pg_session, google)
    old = utcnow() - youtube_jobs.HISTORY_RETENTION - timedelta(days=1)
    await pg_session.execute(update(YouTubePost).values(created_at=old))
    await pg_session.commit()
    await youtube_jobs.purge_history(pg_session)
    assert len(await _uploads(pg_session)) == 1
    await pg_session.execute(update(CmTarget).values(status="PUBLISHED"))
    await pg_session.commit()
    await youtube_jobs.purge_history(pg_session)
    assert (await pg_session.execute(select(YouTubePost.id))).scalars().all() == []

