"""Vidéos longues YouTube dans cm : contrôle de la durée selon `long_uploads` de la chaîne, lien public (Short ou page
de lecture), relevé de `status.longUploadsStatus` ; puis, sur une vraie base jetable (`real_db`) : vidéo de plus de
3 min acceptée au submit, refus au-delà de 15 min sur une chaîne non vérifiée, Short et vidéo longue envoyés puis
suivis jusqu'à leur lien, GET /config et GET /accounts, envoi anticipé d'une vidéo longue publique (privée avec
publishAt, cible programmée, sortie à l'heure sans second envoi, refus de YouTube puis nouvel essai) et cas envoyés à
l'heure. Google simulé par un httpx.MockTransport (aucun appel réseau)."""
import json
import struct
from datetime import timedelta
from types import SimpleNamespace
from typing import Optional

import httpx
import pytest
from sqlalchemy import select, update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.i18n import tr
from src.main import app
from src.models import youtube as yt_models
from src.models.cm import CmTarget, T_PUBLISHING
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.routers import youtube as youtube_router
from src.services import cm_jobs, cm_service, platforms, youtube_ahead, youtube_jobs, youtube_target
from src.services import youtube_service as yt
from src.services.platforms import youtube_options as yt_options
from src.services.crypto import encrypt_secret
from src.services.rate_limit import RateLimiter

ADAPTER = platforms.get("youtube")
UNVERIFIED = "YouTube : chaîne non vérifiée, 15 min au plus."


# --------------------------------------------------------------------------- contrôle de la durée

@pytest.mark.parametrize("long_uploads, duration, error", [
    (None, 120, None),
    (None, 600, None),
    ("eligible", 600, None),
    ("eligible", 900, None),
    ("eligible", 1000, UNVERIFIED),
    ("disallowed", 1000, UNVERIFIED),
    ("allowed", 1000, None),
    (None, 1000, None),
    ("allowed", 43200, None),
    ("allowed", 43201, "YouTube : vidéo trop longue (43201 s pour 12 h maximum)."),
])
def test_check_video_duration(long_uploads, duration, error):
    acc = SimpleNamespace(long_uploads=long_uploads)
    assert ADAPTER.check_video(acc, "video/mp4", duration, 1000) == error


@pytest.mark.parametrize("duration, long_uploads, english", [
    (1000, "eligible", "YouTube: unverified channel, 15 min max."),
    (43201, "allowed", "YouTube: video too long (43201 s, 12 h max)."),
])
def test_refusals_are_translated(duration, long_uploads, english):
    message = ADAPTER.check_video(SimpleNamespace(long_uploads=long_uploads), "video/mp4", duration, 1000)
    assert tr(message, "en") == english


def test_check_video_without_account_skips_the_unverified_limit():
    assert ADAPTER.check_video(None, "video/mp4", 1000, 1000) is None


def test_short_limit_of_the_youtube_module_is_unchanged():
    assert yt.MAX_DURATION_SEC == 180 and yt.LONG_MAX_DURATION_SEC == 43200 and yt.UNVERIFIED_MAX_SEC == 900


@pytest.mark.parametrize("duration, fmt, url", [
    (120, None, "https://youtube.com/shorts/abc123"),
    (180, None, "https://youtube.com/shorts/abc123"),
    (None, None, "https://youtube.com/shorts/abc123"),
    (180.5, None, "https://www.youtube.com/watch?v=abc123"),
    (600, None, "https://www.youtube.com/watch?v=abc123"),
    (120, "long", "https://www.youtube.com/watch?v=abc123"),
    (600, "short", "https://www.youtube.com/watch?v=abc123"),
])
def test_video_url_by_duration_and_format(duration, fmt, url):
    assert yt.video_url("abc123", yt_options.is_long({"format": fmt}, duration)) == url


# --------------------------------------------------------------------------- relevé de la chaîne

def _channels_handler(status: Optional[dict], seen: list):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        item = {"snippet": {"title": "Ghost Hands", "customUrl": "@ghosthands"},
                "statistics": {"viewCount": "10", "subscriberCount": "5", "videoCount": "2"},
                "contentDetails": {"relatedPlaylists": {"uploads": "UU123"}}}
        if status is not None:
            item["status"] = status
        return httpx.Response(200, json={"items": [item]})
    return handler


@pytest.mark.parametrize("status, expected", [
    ({"longUploadsStatus": "allowed"}, "allowed"),
    ({"longUploadsStatus": "eligible"}, "eligible"),
    ({"longUploadsStatus": "disallowed"}, "disallowed"),
    ({"longUploadsStatus": "longUploadsUnspecified"}, None),
    (None, None),
])
@pytest.mark.asyncio
async def test_channel_stats_reads_long_uploads_status(monkeypatch, status, expected):
    seen: list = []
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(_channels_handler(status, seen)))
    ch = await yt.channel_stats("ya29.token")
    assert ch["long_uploads"] == expected
    assert "status" in seen[0].url.params["part"].split(",")


class _CommitOnly:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


@pytest.mark.asyncio
async def test_sync_stats_records_long_uploads(monkeypatch):
    async def token(db, acc):
        return "ya29.token"

    async def channel(access_token):
        return {"views": 10, "subscribers": 5, "videos": 2, "uploads_playlist": "UU123", "title": "Ghost Hands",
                "handle": "@ghosthands", "thumbnail_url": None, "long_uploads": "eligible"}

    async def videos(access_token, playlist):
        return []

    async def snapshot(db, platform, account_id, **values):
        return values

    monkeypatch.setattr(yt, "valid_access_token", token)
    monkeypatch.setattr(yt, "channel_stats", channel)
    monkeypatch.setattr(yt, "recent_videos", videos)
    monkeypatch.setattr(cm_service, "save_snapshot", snapshot)
    acc = SimpleNamespace(id=7, title=None, handle=None, thumbnail_url=None, long_uploads="allowed")
    db = _CommitOnly()
    await ADAPTER.sync_stats(db, acc)
    assert acc.long_uploads == "eligible" and db.commits == 1


def test_account_view_carries_long_uploads():
    acc = YouTubeAccount(channel_id="UC123", title="Ghost Hands", handle="@ghosthands", scopes=yt.SCOPES,
                         public_domain_only=False, long_uploads="disallowed")
    assert ADAPTER.view_extras(acc)["long_uploads"] == "disallowed"


# --------------------------------------------------------------------------- suivi : lien publié

class _GetOnly:
    def __init__(self, row):
        self.row = row

    async def get(self, model, row_id):
        return self.row


@pytest.mark.parametrize("duration, url", [
    (120, "https://youtube.com/shorts/vid42"),
    (600, "https://www.youtube.com/watch?v=vid42"),
])
@pytest.mark.asyncio
async def test_follow_sets_url_by_duration(monkeypatch, duration, url):
    async def record(db, t, post):
        t.recorded = True

    async def keep(db, t, keys=()):
        return None
    monkeypatch.setattr(cm_jobs, "_record_published", record)
    monkeypatch.setattr(youtube_target, "keep_options", keep)
    yp = SimpleNamespace(status=yt_models.POST_PUBLISHED, video_id="vid42", duration_sec=duration, fail_reason=None,
                         publish_at=None)
    t = SimpleNamespace(youtube_post_id=3, external_id=None, url=None, notice=None, options=None)
    await ADAPTER.follow(_GetOnly(yp), t, None, utcnow())
    assert t.external_id == "vid42" and t.url == url and t.recorded


# --------------------------------------------------------------------------- API (vraie base)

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
    launched: list[int] = []
    monkeypatch.setattr(youtube_jobs, "launch", lambda post_id: launched.append(post_id))
    monkeypatch.setattr(youtube_router, "post_limiter", RateLimiter("rl:test-ytlong:", 1000, 86400))
    return launched


async def _owner_with_channel(db, long_uploads: Optional[str] = None,
                              scopes: str = yt.SCOPES) -> tuple[User, YouTubeAccount]:
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    acc = YouTubeAccount(owner_user_id=u.id, connected_by_user_id=u.id, channel_id="UC123", title="Ghost Hands",
                         scopes=scopes, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50), long_uploads=long_uploads)
    db.add(acc)
    await db.commit()
    return u, acc


async def _submit(h, acc_id: int, data: bytes, ahead: timedelta = timedelta(hours=1),
                  privacy: str = "public") -> tuple[int, httpx.Response]:
    when = (utcnow() + ahead).isoformat() + "Z"
    r = await h.post("/api/cm/posts", json={
        "title": "Clair de lune", "caption": "Debussy au piano", "file_name": "clip.mp4", "video_size": len(data),
        "targets": [{"platform": "youtube", "account_id": acc_id, "scheduled_at": when,
                     "options": {"privacy_status": privacy, "made_for_kids": False}}]})
    assert r.status_code == 200, r.text
    post_id = r.json()["post_id"]
    for i in range(0, len(data), 1024):
        part = await h.put(f"/api/cm/posts/{post_id}/parts/{i // 1024}", content=data[i:i + 1024])
        assert part.status_code == 200, part.text
    return post_id, await h.post(f"/api/cm/posts/{post_id}/submit")


@pytest.mark.real_db
@pytest.mark.parametrize("duration, long_uploads", [
    (600, None),
    (600, "eligible"),
    (1000, None),
    (1000, "allowed"),
])
@pytest.mark.asyncio
async def test_long_video_accepted_and_scheduled(pg_session, cmyt, duration, long_uploads):
    u, acc = await _owner_with_channel(pg_session, long_uploads)
    async with _Client(pg_session, u) as h:
        _, r = await _submit(h, acc.id, _mp4(duration))
    assert r.status_code == 200, r.text
    t = (await pg_session.execute(select(CmTarget))).scalars().one()
    await pg_session.refresh(t)
    assert t.status == "SCHEDULED"


@pytest.mark.real_db
@pytest.mark.parametrize("long_uploads", ["eligible", "disallowed"])
@pytest.mark.asyncio
async def test_over_fifteen_minutes_refused_on_unverified_channel(pg_session, cmyt, long_uploads):
    u, acc = await _owner_with_channel(pg_session, long_uploads)
    async with _Client(pg_session, u) as h:
        _, r = await _submit(h, acc.id, _mp4(1000))
    assert r.status_code == 400
    assert r.json()["detail"] == UNVERIFIED


@pytest.mark.real_db
@pytest.mark.parametrize("duration, url", [
    (120, "https://youtube.com/shorts/vid42"),
    (600, "https://www.youtube.com/watch?v=vid42"),
])
@pytest.mark.asyncio
async def test_sent_on_time_then_followed_to_its_url(pg_session, cmyt, duration, url):
    u, acc = await _owner_with_channel(pg_session)
    async with _Client(pg_session, u) as h:
        _, r = await _submit(h, acc.id, _mp4(duration))
    assert r.status_code == 200, r.text
    target_id = (await pg_session.execute(select(CmTarget.id))).scalars().one()
    await pg_session.execute(update(CmTarget).where(CmTarget.id == target_id)
                             .values(scheduled_at=utcnow() - timedelta(minutes=1)))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    yp = (await pg_session.execute(select(YouTubePost))).scalars().one()
    assert cmyt == [yp.id] and yp.publish_at is None and yp.duration_sec == duration
    yp.status, yp.video_id = yt_models.POST_PUBLISHED, "vid42"
    await pg_session.commit()
    await cm_jobs.follow_pending(pg_session)
    t = await pg_session.get(CmTarget, target_id)
    await pg_session.refresh(t)
    assert t.status == "PUBLISHED" and t.external_id == "vid42" and t.url == url


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_announces_long_videos(pg_session, cmyt):
    u, _ = await _owner_with_channel(pg_session)
    async with _Client(pg_session, u) as h:
        r = await h.get("/api/cm/config")
    assert r.status_code == 200, r.text
    cfg = r.json()
    assert cfg["youtube_max_duration_sec"] == 180 and cfg["youtube_long_max_duration_sec"] == 43200
    assert cfg["features"]["youtube_long"] is True and cfg["features"]["youtube_format"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_accounts_show_long_uploads(pg_session, cmyt):
    u, acc = await _owner_with_channel(pg_session, "eligible")
    async with _Client(pg_session, u) as h:
        r = await h.get("/api/cm/accounts")
    assert r.status_code == 200, r.text
    channel, = [a for a in r.json() if a["platform"] == "youtube" and a["id"] == acc.id]
    assert channel["long_uploads"] == "eligible"


# --------------------------------------------------------------------------- envoi anticipé (vraie base)

@pytest.fixture
def google(monkeypatch):
    """YouTube simulé : session d'envoi « resumable » (POST puis PUT) et videos.list."""
    g = SimpleNamespace(privacy="private", insert_error=None, inserts=[])

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            g.inserts.append(json.loads(req.content))
            if g.insert_error:
                return httpx.Response(400, json={"error": {"errors": [{"reason": g.insert_error}]}})
            return httpx.Response(200, headers={"location": "https://upload.test/session/1"})
        if req.method == "PUT":
            return httpx.Response(200, json={"id": "vid42", "status": {"privacyStatus": "private"}})
        return httpx.Response(200, json={"items": [{"id": "vid42", "status": {
            "uploadStatus": "processed", "privacyStatus": g.privacy}}]})
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(handler))
    return g


FORCE_SSL = yt.SCOPE_FORCE_SSL


async def _target(db) -> CmTarget:
    t = (await db.execute(select(CmTarget))).scalars().one()
    await db.refresh(t)
    return t


async def _uploads(db) -> list[YouTubePost]:
    rows = (await db.execute(select(YouTubePost).order_by(YouTubePost.id))).scalars().all()
    for yp in rows:
        await db.refresh(yp)
    return list(rows)


async def _sent_ahead(db) -> tuple[User, CmTarget, YouTubePost]:
    u, acc = await _owner_with_channel(db, scopes=FORCE_SSL)
    async with _Client(db, u) as h:
        _, r = await _submit(h, acc.id, _mp4(600), ahead=timedelta(hours=3))
    assert r.status_code == 200, r.text
    await cm_jobs.upload_ahead(db)
    yp, = await _uploads(db)
    return u, await _target(db), yp


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_public_long_video_sent_ahead_privately(pg_session, cmyt, google):
    _, t, yp = await _sent_ahead(pg_session)
    assert cmyt == [yp.id] and yp.publish_at == t.scheduled_at and t.status == "SCHEDULED"
    publish_at = t.scheduled_at.isoformat() + "Z"
    assert t.options["youtube_upload"] == {"state": "uploading", "video_id": None, "publish_at": publish_at,
                                           "studio_url": None}
    await youtube_jobs.process_post(pg_session, yp)
    insert, = google.inserts
    assert insert["status"]["privacyStatus"] == "private"
    assert insert["status"]["publishAt"] == t.scheduled_at.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert t.status == "SCHEDULED" and t.options["youtube_upload"] == {
        "state": "sent", "video_id": "vid42", "publish_at": publish_at,
        "studio_url": "https://studio.youtube.com/video/vid42/edit"}
    await youtube_jobs.poll_post(pg_session, yp)
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert t.status == "SCHEDULED" and t.options["youtube_upload"]["state"] == "processed"
    assert cmyt == [yp.id] and len(await _uploads(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.parametrize("kept_private", [False, True])
@pytest.mark.asyncio
async def test_sent_ahead_video_released_at_its_time_without_second_upload(pg_session, cmyt, google, kept_private):
    _, t, yp = await _sent_ahead(pg_session)
    await youtube_jobs.process_post(pg_session, yp)
    await youtube_jobs.poll_post(pg_session, yp)
    due = utcnow() - (youtube_ahead.RELEASE_GRACE if kept_private else timedelta(0)) - timedelta(minutes=2)
    await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id).values(scheduled_at=due))
    await pg_session.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(publish_at=due))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    assert (await _target(pg_session)).status == ("PUBLISHED" if kept_private else T_PUBLISHING)
    if not kept_private:
        await cm_jobs.follow_pending(pg_session)
        assert (await _target(pg_session)).status == T_PUBLISHING      # YouTube ne l'a pas encore rendue publique
        google.privacy = "public"
    await cm_jobs.follow_pending(pg_session)
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and t.external_id == "vid42" and t.url == "https://www.youtube.com/watch?v=vid42"
    assert t.published_at == due and t.notice == (yt.ERROR_MESSAGES["locked_private"] if kept_private else None)
    assert len(google.inserts) == 1 and len(await _uploads(pg_session)) == 1 and cmyt == [yp.id]


@pytest.mark.real_db
@pytest.mark.parametrize("privacy, ahead, scopes, duration, url", [
    ("unlisted", timedelta(hours=3), FORCE_SSL, 600, "https://www.youtube.com/watch?v=vid42"),
    ("private", timedelta(hours=3), FORCE_SSL, 600, "https://www.youtube.com/watch?v=vid42"),
    ("public", timedelta(minutes=30), FORCE_SSL, 600, "https://www.youtube.com/watch?v=vid42"),
    ("public", timedelta(hours=3), yt.SCOPES, 600, "https://www.youtube.com/watch?v=vid42"),
    ("public", timedelta(hours=3), FORCE_SSL, 120, "https://youtube.com/shorts/vid42"),
])
@pytest.mark.asyncio
async def test_sent_on_time_otherwise(pg_session, cmyt, google, privacy, ahead, scopes, duration, url):
    u, acc = await _owner_with_channel(pg_session, scopes=scopes)
    async with _Client(pg_session, u) as h:
        _, r = await _submit(h, acc.id, _mp4(duration), ahead=ahead, privacy=privacy)
    assert r.status_code == 200, r.text
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert await _uploads(pg_session) == [] and cmyt == [] and "youtube_upload" not in t.options
    await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id)
                             .values(scheduled_at=utcnow() - timedelta(minutes=1)))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    yp, = await _uploads(pg_session)
    assert cmyt == [yp.id] and yp.publish_at is None
    await youtube_jobs.process_post(pg_session, yp)
    assert "publishAt" not in google.inserts[0]["status"]
    yp.status = yt_models.POST_PUBLISHED
    await pg_session.commit()
    await cm_jobs.follow_pending(pg_session)
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and t.url == url


@pytest.mark.real_db
@pytest.mark.parametrize("seen", ["at_its_time", "retry_now", "retry_later"])
@pytest.mark.asyncio
async def test_refused_ahead_upload_is_sent_again(pg_session, cmyt, google, seen):
    google.insert_error = "invalidPublishAt"
    u, t, yp = await _sent_ahead(pg_session)
    await youtube_jobs.process_post(pg_session, yp)
    google.insert_error = None
    if seen == "at_its_time":                     # refus pas encore relevé quand l'heure arrive : envoi à l'heure
        await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id)
                                 .values(scheduled_at=utcnow() - timedelta(minutes=1)))
        await pg_session.commit()
        await cm_jobs.dispatch_due(pg_session)
    else:
        await cm_jobs.upload_ahead(pg_session)
        t = await _target(pg_session)
        assert t.status == "FAILED" and t.scheduled_at > utcnow() and "youtube_upload" not in t.options
        assert t.error_message == yt.ERROR_MESSAGES["invalidPublishAt"]
        body = {} if seen == "retry_now" else {"scheduled_at": (utcnow() + timedelta(hours=3)).isoformat() + "Z"}
        async with _Client(pg_session, u) as h:
            r = await h.post(f"/api/cm/targets/{t.id}/retry", json=body)
        assert r.status_code == 200, r.text
        await (cm_jobs.upload_ahead if seen == "retry_later" else cm_jobs.dispatch_due)(pg_session)
    first, second = await _uploads(pg_session)
    t = await _target(pg_session)
    assert cmyt == [first.id, second.id] and t.youtube_post_id == second.id
    assert (second.publish_at is not None) == ("youtube_upload" in t.options) == (seen == "retry_later")
    await youtube_jobs.process_post(pg_session, second)
    assert len(google.inserts) == 2 and second.video_id == "vid42"


def test_only_youtube_uploads_ahead():
    base = platforms.base.PlatformAdapter.upload_ahead
    assert [a.name for a in platforms.ALL if type(a).upload_ahead is not base] == ["youtube"]
    assert youtube_ahead.AHEAD_MIN_LEAD == timedelta(hours=1)
