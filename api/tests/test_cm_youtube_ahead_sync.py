"""Vidéo longue YouTube envoyée à l'avance : ce qui change dans cm avant la sortie est reporté chez YouTube, sur une
vraie base jetable (`real_db`). Annulation, pause, publication à la main, échec ou post annulé → vidéo supprimée ;
nouvelle heure → publishAt ; « Publier maintenant » → publique tout de suite ; textes → seuls les champs changés,
ceux modifiés dans YouTube Studio gardés ; visibilité non publique → publishAt retiré ; chaîne sans force-ssl →
notice ; aucun appel quand rien ne change ; vidéo déjà sortie jamais supprimée ; nouvel essai d'une cible en échec :
vidéo programmée supprimée avant le nouvel envoi, ou nouvel essai refusé ; refus de YouTube retenté plus tard.
Google simulé par un httpx.MockTransport (aucun appel réseau)."""
import json
import struct
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select, update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models import youtube as yt_models
from src.models.cm import CmPost, CmTarget
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.routers import youtube as youtube_router
from src.services import cm_jobs, cm_service, youtube_ahead, youtube_jobs
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

STUDIO_STATUS = {"embeddable": False, "license": "creativeCommon", "publicStatsViewable": False}


def _mp4(duration_sec: int) -> bytes:
    """MP4 minimal (ftyp, moov/mvhd, mdat) dont la durée est lue par l'analyse des vidéos de cm."""
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_sec * 1000) + bytes(80)
    return (box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd))
            + box(b"mdat", b"\x00" * 3000))


class _Client:
    """Client de l'application sur la base de test, connecté par la session de `user` (cookie)."""

    def __init__(self, session, user: User):
        self._session = session
        self._user = user

    async def __aenter__(self):
        async def _get_db():
            yield self._session
        app.dependency_overrides[get_db] = _get_db
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.http.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(self._user.id))
        return self.http

    async def __aexit__(self, *exc):
        await self.http.aclose()
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def cmyt(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "YOUTUBE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "YOUTUBE_CLIENT_SECRET", "GOCSPX-test")
    monkeypatch.setattr(settings, "YOUTUBE_TMP_DIR", str(tmp_path / "yt"))
    monkeypatch.setattr(cm_service, "PART_SIZE", 1024)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(youtube_jobs, "launch", lambda post_id: None)
    monkeypatch.setattr(youtube_router, "post_limiter", RateLimiter("rl:test-ytsync:", 1000, 86400))


@pytest.fixture
def google(monkeypatch):
    """YouTube simulé : envoi « resumable », videos.list, videos.update (partie envoyée remplacée), videos.delete.
    `calls` : appels à l'API de données (méthode, partie, corps), l'envoi du fichier exclu ; `uploads` : envois ;
    `refuse_put` : videos.update refusé."""
    g = SimpleNamespace(calls=[], uploads=0, video=None, refuse_put=False)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "upload.test":
            return httpx.Response(200, json={"id": "vid42", "status": {"privacyStatus": "private"}})
        if req.url.path.startswith("/upload/"):
            g.uploads += 1
            g.video = {"id": "vid42", "snippet": {"title": "Clair de lune", "description": "Debussy au piano",
                                                  "categoryId": "22", "channelId": "UC123"},
                       "status": {"uploadStatus": "processed", "privacyStatus": "private", **STUDIO_STATUS,
                                  "publishAt": json.loads(req.content)["status"]["publishAt"]}}
            return httpx.Response(200, headers={"location": "https://upload.test/session/1"})
        body = json.loads(req.content) if req.content else None
        g.calls.append((req.method, req.url.params.get("part"), body))
        if req.method == "PUT" and g.refuse_put:
            return httpx.Response(400, json={"error": {"errors": [{"reason": "invalidVideoMetadata"}]}})
        if g.video is None:
            return httpx.Response(404, json={"error": {"errors": [{"reason": "videoNotFound"}]}}) \
                if req.method != "GET" else httpx.Response(200, json={"items": []})
        if req.method == "PUT":
            g.video.update({k: v for k, v in body.items() if k != "id"})
        if req.method == "DELETE":
            g.video = None
            return httpx.Response(204)
        return httpx.Response(200, json={"items": [g.video]} if req.method == "GET" else body)
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(handler))
    return g


async def _ahead(db, google) -> tuple[User, CmTarget, YouTubePost]:
    """Chaîne force-ssl, vidéo de 10 min publique dans 3 h : envoyée à l'avance et traitée par YouTube."""
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    acc = YouTubeAccount(owner_user_id=u.id, connected_by_user_id=u.id, channel_id="UC123", title="Ghost Hands",
                         scopes=yt.SCOPE_FORCE_SSL, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50))
    db.add(acc)
    await db.commit()
    data = _mp4(600)
    async with _Client(db, u) as h:
        r = await h.post("/api/cm/posts", json={
            "title": "Clair de lune", "caption": "Debussy au piano", "file_name": "clip.mp4", "video_size": len(data),
            "targets": [{"platform": "youtube", "account_id": acc.id,
                         "scheduled_at": (utcnow() + timedelta(hours=3)).isoformat() + "Z",
                         "options": {"privacy_status": "public", "made_for_kids": False}}]})
        assert r.status_code == 200, r.text
        post_id = r.json()["post_id"]
        for i in range(0, len(data), 1024):
            part = await h.put(f"/api/cm/posts/{post_id}/parts/{i // 1024}", content=data[i:i + 1024])
            assert part.status_code == 200, part.text
        assert (await h.post(f"/api/cm/posts/{post_id}/submit")).status_code == 200
    await cm_jobs.upload_ahead(db)
    yp = (await db.execute(select(YouTubePost))).scalars().one()
    await youtube_jobs.process_post(db, yp)
    await youtube_jobs.poll_post(db, yp)
    await cm_jobs.upload_ahead(db)
    google.calls.clear()
    t = await _target(db)
    assert yp.status == yt_models.POST_PUBLISHED and t.options["youtube_upload"]["state"] == "processed"
    return u, t, yp


async def _target(db) -> CmTarget:
    t = (await db.execute(select(CmTarget))).scalars().one()
    await db.refresh(t)
    return t


async def _patch(db, u, t, body: dict) -> dict:
    async with _Client(db, u) as h:
        r = await h.patch(f"/api/cm/targets/{t.id}", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def test_nothing_changed_means_no_call(pg_session, cmyt, google):
    await _ahead(pg_session, google)
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls == []


@pytest.mark.parametrize("how", ["cancel", "PAUSED", "MANUAL", "FAILED", "post_cancelled"])
async def test_target_that_will_not_be_released_deletes_the_video(pg_session, cmyt, google, how):
    u, t, yp = await _ahead(pg_session, google)
    if how == "cancel":
        async with _Client(pg_session, u) as h:
            assert (await h.post(f"/api/cm/targets/{t.id}/cancel")).status_code == 200
    elif how == "post_cancelled":
        await pg_session.execute(update(CmPost).where(CmPost.id == t.post_id).values(status="CANCELLED"))
    else:
        await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id).values(status=how))
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    assert [c[0] for c in google.calls] == ["GET", "DELETE"] and google.video is None
    t = await _target(pg_session)
    await pg_session.refresh(yp)
    assert t.youtube_post_id is None and "youtube_upload" not in t.options
    assert yp.status == yt_models.POST_FAILED and yp.error_message == youtube_ahead.WITHDRAWN
    assert t.status == ("CANCELLED" if how == "cancel" else "SCHEDULED" if how == "post_cancelled" else how)
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 2


@pytest.mark.parametrize("how, privacy, status", [
    ("MANUAL", "public", "PUBLISHED"),
    ("cancel", "public", "CANCELLED"),
    ("MANUAL", "private", "MANUAL"),
])
async def test_video_past_its_release_is_never_deleted(pg_session, cmyt, google, how, privacy, status):
    u, t, yp = await _ahead(pg_session, google)
    if how == "cancel":
        async with _Client(pg_session, u) as h:
            assert (await h.post(f"/api/cm/targets/{t.id}/cancel")).status_code == 200
    due = utcnow() - timedelta(minutes=5)
    await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id).values(
        scheduled_at=due, **({} if how == "cancel" else {"status": how})))
    await pg_session.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(publish_at=due))
    await pg_session.commit()
    google.video["status"]["privacyStatus"] = privacy
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert "DELETE" not in [c[0] for c in google.calls] and google.video is not None and t.status == status
    if status == "PUBLISHED":
        assert t.url == "https://www.youtube.com/watch?v=vid42" and t.published_at == due
    if how == "cancel":
        assert t.notice == youtube_ahead.LATE_NOTICE and t.youtube_post_id is None


async def _fail_lost(db, t) -> None:
    await db.execute(update(CmTarget).where(CmTarget.id == t.id).values(
        status="FAILED", fail_reason="lost", error_message="Publication YouTube introuvable."))
    await db.commit()


async def test_retry_deletes_the_scheduled_video_before_sending_again(pg_session, cmyt, google):
    u, t, yp = await _ahead(pg_session, google)
    await _fail_lost(pg_session, t)
    async with _Client(pg_session, u) as h:
        r = await h.post(f"/api/cm/targets/{t.id}/retry",
                         json={"scheduled_at": (utcnow() + timedelta(hours=3)).isoformat() + "Z"})
    assert r.status_code == 200, r.text
    assert [c[0] for c in google.calls] == ["GET", "DELETE"] and google.video is None
    await cm_jobs.upload_ahead(pg_session)
    first, second = (await pg_session.execute(select(YouTubePost).order_by(YouTubePost.id))).scalars().all()
    await pg_session.refresh(first)
    t = await _target(pg_session)
    assert first.error_message == youtube_ahead.WITHDRAWN and t.youtube_post_id == second.id
    assert second.publish_at == t.scheduled_at and google.uploads == 1
    await youtube_jobs.process_post(pg_session, second)
    assert google.uploads == 2 and google.video["status"]["publishAt"] == yt.rfc3339(t.scheduled_at)


@pytest.mark.parametrize("problem, message", [
    ("no_force_ssl", youtube_ahead.RETRY_REFUSED),
    ("released", youtube_ahead.RETRY_RELEASED),
])
async def test_retry_refused_rather_than_posting_twice(pg_session, cmyt, google, problem, message):
    u, t, yp = await _ahead(pg_session, google)
    await _fail_lost(pg_session, t)
    if problem == "no_force_ssl":
        await pg_session.execute(update(YouTubeAccount).values(scopes=yt.SCOPES))
        await pg_session.commit()
    else:
        google.video["status"]["privacyStatus"] = "public"
    async with _Client(pg_session, u) as h:
        r = await h.post(f"/api/cm/targets/{t.id}/retry", json={})
    assert r.status_code == 409 and r.json()["detail"] == message
    t = await _target(pg_session)
    assert t.status == "FAILED" and t.youtube_post_id == yp.id and google.video is not None
    assert "DELETE" not in [c[0] for c in google.calls]


async def test_youtube_refusal_is_retried_later_only(pg_session, cmyt, google):
    u, t, yp = await _ahead(pg_session, google)
    google.refuse_put = True
    await _patch(pg_session, u, t, {"options": {"description": "Nouvelle description"}})
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert len(google.calls) == 2 and t.notice == yt.ERROR_MESSAGES["invalidVideoMetadata"]
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 2
    google.refuse_put = False
    upload = {**t.options["youtube_upload"], "retry_at": (utcnow() - timedelta(minutes=1)).isoformat() + "Z"}
    await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id)
                             .values(options={**t.options, "youtube_upload": upload}))
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert len(google.calls) == 4 and t.notice is None and "retry_at" not in t.options["youtube_upload"]


async def test_new_time_moves_publish_at_and_keeps_studio_settings(pg_session, cmyt, google):
    u, t, yp = await _ahead(pg_session, google)
    when = (utcnow() + timedelta(hours=5)).replace(microsecond=0)
    out = await _patch(pg_session, u, t, {"scheduled_at": when.isoformat() + "Z"})
    assert out["options"]["youtube_upload"]["state"] == "processed"
    await cm_jobs.upload_ahead(pg_session)
    (_, part, _), (method, part_put, body) = google.calls
    assert part == part_put == "status" and method == "PUT" and "snippet" not in body
    assert body["status"] == {"privacyStatus": "private", "publishAt": yt.rfc3339(when), **STUDIO_STATUS}
    await pg_session.refresh(yp)
    t = await _target(pg_session)
    assert yp.publish_at == when and t.options["youtube_upload"]["publish_at"] == when.isoformat() + "Z"
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 2


async def test_publish_now_makes_the_video_public_at_once(pg_session, cmyt, google):
    u, t, yp = await _ahead(pg_session, google)
    async with _Client(pg_session, u) as h:
        assert (await h.post(f"/api/cm/targets/{t.id}/publish-now")).status_code == 200
    await cm_jobs.dispatch_due(pg_session)
    (_, _, _), (method, part, body) = google.calls
    assert method == "PUT" and part == "status"
    assert body["status"] == {"privacyStatus": "public", **STUDIO_STATUS}
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and t.url == "https://www.youtube.com/watch?v=vid42"
    assert t.published_at == t.scheduled_at < yp.publish_at


async def test_changed_description_only_is_sent_and_studio_title_kept(pg_session, cmyt, google):
    u, t, yp = await _ahead(pg_session, google)
    google.video["snippet"]["title"] = "Titre changé dans Studio"
    before = t.options["youtube_upload"]
    out = await _patch(pg_session, u, t, {"options": {"description": "Nouvelle description"}})
    assert out["options"]["youtube_upload"] == before
    await cm_jobs.upload_ahead(pg_session)
    (_, part, _), (method, part_put, body) = google.calls
    assert part == part_put == "snippet" and method == "PUT" and "status" not in body
    assert body["snippet"] == {"title": "Titre changé dans Studio", "description": "Nouvelle description",
                               "categoryId": "22"}
    await pg_session.refresh(yp)
    assert yp.description == "Nouvelle description" and yp.title == "Clair de lune"
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 2


async def test_unlisted_before_release_removes_publish_at_then_sets_it_at_its_time(pg_session, cmyt, google):
    u, t, yp = await _ahead(pg_session, google)
    await _patch(pg_session, u, t, {"options": {"privacy_status": "unlisted"}})
    await cm_jobs.upload_ahead(pg_session)
    (_, _, _), (_, part, body) = google.calls
    assert part == "status" and body["status"] == {"privacyStatus": "private", **STUDIO_STATUS}
    await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id)
                             .values(scheduled_at=utcnow() - timedelta(minutes=1)))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    (_, _, body) = google.calls[-1]
    assert body["status"] == {"privacyStatus": "unlisted", **STUDIO_STATUS}
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and t.url == "https://www.youtube.com/watch?v=vid42"


async def test_channel_without_force_ssl_gets_a_notice_then_catches_up(pg_session, cmyt, google):
    u, t, yp = await _ahead(pg_session, google)
    await pg_session.execute(update(YouTubeAccount).values(scopes=yt.SCOPES))
    await pg_session.commit()
    await _patch(pg_session, u, t, {"options": {"title": "Clair de lune (version longue)"}})
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert google.calls == [] and t.notice == youtube_ahead.RECONNECT_NOTICE
    await pg_session.execute(update(YouTubeAccount).values(scopes=yt.SCOPE_FORCE_SSL))
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert google.calls[-1][2]["snippet"]["title"] == "Clair de lune (version longue)"
    assert t.notice is None and "notice" not in t.options["youtube_upload"]
