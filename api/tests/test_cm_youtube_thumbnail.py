"""Miniature personnalisée d'une vidéo YouTube longue de cm : image ramenée sous 2 Mo, puis, sur une vraie base jetable
(`real_db`), couverture du post posée par thumbnails.set une fois l'id de la vidéo connu (envoi à l'avance comme à
l'heure), une seule fois, reposée si la couverture est remplacée avant la sortie ; refus de YouTube → notice, la
vidéo sort quand même ; jamais pour un Short ni sans couverture. Google simulé par un httpx.MockTransport (aucun appel
réseau)."""
import os
import struct
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image
from sqlalchemy import select, update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmTarget
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.routers import youtube as youtube_router
from src.services import cm_jobs, cm_service, youtube_jobs, youtube_thumbnail
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret
from src.services.rate_limit import RateLimiter


def _image(fmt: str, size=(1280, 720), noise: bool = False) -> bytes:
    img = (Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3)) if noise
           else Image.new("RGB", size, (200, 120, 40)))
    buf = BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def test_small_image_is_sent_as_is():
    data = _image("PNG")
    assert yt.thumbnail_image(data) == (data, "image/png")


def test_image_over_two_megabytes_is_reencoded_as_jpeg():
    data = _image("PNG", (1920, 1080), noise=True)
    assert len(data) > 3 * 1024 * 1024
    body, mime = yt.thumbnail_image(data)
    assert mime == "image/jpeg" and len(body) <= yt.THUMBNAIL_MAX_BYTES
    assert Image.open(BytesIO(body)).size == (1280, 720)


# --------------------------------------------------------------------------- vraie base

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
    monkeypatch.setattr(youtube_router, "post_limiter", RateLimiter("rl:test-ytthumb:", 1000, 86400))


@pytest.fixture
def google(monkeypatch):
    """YouTube simulé : envoi « resumable », videos.list, thumbnails.set (`thumbs` : (videoId, taille, type) ;
    `thumb_status` : réponse de thumbnails.set)."""
    g = SimpleNamespace(thumbs=[], thumb_status=200, privacy="private")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "upload.test":
            return httpx.Response(200, json={"id": "vid42", "status": {"privacyStatus": "private"}})
        if req.url.path == "/upload/youtube/v3/thumbnails/set":
            g.thumbs.append((req.url.params["videoId"], len(req.content), req.headers["content-type"]))
            if g.thumb_status != 200:
                return httpx.Response(g.thumb_status, json={"error": {"errors": [{"reason": "forbidden"}]}})
            return httpx.Response(200, json={"items": [{"default": {"url": "https://i.ytimg.com/x.jpg"}}]})
        if req.url.path == "/upload/youtube/v3/videos":
            return httpx.Response(200, headers={"location": "https://upload.test/session/1"})
        return httpx.Response(200, json={"items": [{"id": "vid42", "status": {
            "uploadStatus": "processed", "privacyStatus": g.privacy}}]})
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(handler))
    return g


async def _post(db, duration: int, cover: bytes | None, ahead: bool) -> tuple[User, CmTarget]:
    """Vidéo publique programmée : dans 3 h sur une chaîne force-ssl (`ahead`), sinon dans 1 h sans force-ssl."""
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    acc = YouTubeAccount(owner_user_id=u.id, connected_by_user_id=u.id, channel_id="UC123", title="Ghost Hands",
                         scopes=yt.SCOPE_FORCE_SSL if ahead else yt.SCOPES, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50))
    db.add(acc)
    await db.commit()
    data = _mp4(duration)
    async with _Client(db, u) as h:
        r = await h.post("/api/cm/posts", json={
            "title": "Clair de lune", "caption": "Debussy au piano", "file_name": "clip.mp4", "video_size": len(data),
            "targets": [{"platform": "youtube", "account_id": acc.id,
                         "scheduled_at": (utcnow() + timedelta(hours=3 if ahead else 1)).isoformat() + "Z",
                         "options": {"privacy_status": "public", "made_for_kids": False}}]})
        assert r.status_code == 200, r.text
        post_id = r.json()["post_id"]
        for i in range(0, len(data), 1024):
            part = await h.put(f"/api/cm/posts/{post_id}/parts/{i // 1024}", content=data[i:i + 1024])
            assert part.status_code == 200, part.text
        if cover is not None:
            assert (await h.put(f"/api/cm/posts/{post_id}/cover", content=cover)).status_code == 200
        assert (await h.post(f"/api/cm/posts/{post_id}/submit")).status_code == 200
    return u, await _target(db)


async def _target(db) -> CmTarget:
    t = (await db.execute(select(CmTarget))).scalars().one()
    await db.refresh(t)
    return t


async def _uploaded(db) -> YouTubePost:
    yp = (await db.execute(select(YouTubePost))).scalars().one()
    await db.refresh(yp)
    await youtube_jobs.process_post(db, yp)
    return yp


async def _release(db, google, t, yp) -> CmTarget:
    """L'heure est passée et YouTube a rendu la vidéo publique : envoi à l'heure ou sortie, puis suivi."""
    due = utcnow() - timedelta(minutes=1)
    await db.execute(update(CmTarget).where(CmTarget.id == t.id).values(scheduled_at=due))
    if yp is not None:
        await db.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(publish_at=due))
    await db.commit()
    google.privacy = "public"
    await cm_jobs.dispatch_due(db)
    await cm_jobs.follow_pending(db)
    return await _target(db)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cover_set_once_after_the_video_id_when_sent_ahead(pg_session, cmyt, google):
    u, t = await _post(pg_session, 600, _image("JPEG"), ahead=True)
    await cm_jobs.upload_ahead(pg_session)
    assert google.thumbs == []
    yp = await _uploaded(pg_session)
    await youtube_jobs.poll_post(pg_session, yp)
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert [(vid, mime) for vid, _, mime in google.thumbs] == [("vid42", "image/jpeg")]
    await pg_session.refresh(yp)
    assert yp.thumbnail_status == "set" and yp.thumbnail_set_at is not None
    t = await _release(pg_session, google, t, yp)
    assert t.status == "PUBLISHED" and len(google.thumbs) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_large_cover_sent_under_two_megabytes(pg_session, cmyt, google):
    u, t = await _post(pg_session, 600, _image("PNG", (1920, 1080), noise=True), ahead=True)
    await cm_jobs.upload_ahead(pg_session)
    await _uploaded(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    (_, size, mime), = google.thumbs
    assert mime == "image/jpeg" and size <= yt.THUMBNAIL_MAX_BYTES


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cover_replaced_before_release_is_set_again(pg_session, cmyt, google):
    u, t = await _post(pg_session, 600, _image("JPEG"), ahead=True)
    await cm_jobs.upload_ahead(pg_session)
    await _uploaded(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    async with _Client(pg_session, u) as h:
        assert (await h.put(f"/api/cm/posts/{t.post_id}/cover", content=_image("PNG"))).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert [mime for _, _, mime in google.thumbs] == ["image/jpeg", "image/png"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_thumbnail_leaves_a_notice_and_the_video_goes_out(pg_session, cmyt, google):
    google.thumb_status = 403
    u, t = await _post(pg_session, 600, _image("JPEG"), ahead=True)
    await cm_jobs.upload_ahead(pg_session)
    yp = await _uploaded(pg_session)
    await youtube_jobs.poll_post(pg_session, yp)
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert t.status == "SCHEDULED" and t.notice == youtube_thumbnail.THUMB_REFUSED and len(google.thumbs) == 1
    await pg_session.refresh(yp)
    assert yp.thumbnail_status == "refused"
    t = await _release(pg_session, google, t, yp)
    assert t.status == "PUBLISHED" and t.notice == youtube_thumbnail.THUMB_REFUSED and len(google.thumbs) == 1


@pytest.mark.real_db
@pytest.mark.parametrize("duration, cover, thumbs", [
    (600, True, 1),
    (120, True, 0),
    (600, False, 0),
])
@pytest.mark.asyncio
async def test_thumbnail_on_time_only_for_long_videos_with_a_cover(pg_session, cmyt, google, duration, cover, thumbs):
    u, t = await _post(pg_session, duration, _image("JPEG") if cover else None, ahead=False)
    await cm_jobs.upload_ahead(pg_session)
    assert (await pg_session.execute(select(YouTubePost))).scalars().all() == []
    await _release(pg_session, google, t, None)
    yp = await _uploaded(pg_session)
    await cm_jobs.follow_pending(pg_session)
    assert len(google.thumbs) == thumbs
    await youtube_jobs.poll_post(pg_session, yp)
    await cm_jobs.follow_pending(pg_session)
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and len(google.thumbs) == thumbs and t.notice is None
