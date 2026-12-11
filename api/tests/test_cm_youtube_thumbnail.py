"""Miniature personnalisée d'une vidéo YouTube longue de cm : image ramenée sous 2 Mo, puis, sur une vraie base jetable
(`real_db`), couverture du post posée par thumbnails.set une fois l'id de la vidéo connu (envoi à l'avance comme à
l'heure), une seule fois, reposée si la couverture est remplacée avant la sortie ; refus de YouTube → notice, la
vidéo sort quand même ; jamais pour un Short ni sans couverture. Option `format` : « long » sous 3 min traité en vidéo
longue (envoi anticipé, miniature, lien watch?v=), figé une fois la vidéo envoyée ; « short » refusé (400) pour une
vidéo de plus de 3 min au submit, au PATCH, à l'ajout d'une cible et au remplacement de la vidéo. Google simulé par un
httpx.MockTransport (aucun appel réseau)."""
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
from src.models.cm import CmPost, CmTarget
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.routers import youtube as youtube_router
from src.services import cm_jobs, cm_service, youtube_jobs, youtube_thumbnail
from src.services import youtube_service as yt
from src.services.platforms import youtube_options as yt_options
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


async def _post(db, duration: int, cover: bytes | None, ahead: bool, fmt: str | None = None) -> tuple[User, CmTarget]:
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
        post_id = await _received(h, acc.id, data, timedelta(hours=3 if ahead else 1), fmt)
        if cover is not None:
            assert (await h.put(f"/api/cm/posts/{post_id}/cover", content=cover)).status_code == 200
        assert (await h.post(f"/api/cm/posts/{post_id}/submit")).status_code == 200
    return u, await _target(db)


def _spec(acc_id: int, ahead: timedelta, fmt: str | None) -> dict:
    return {"platform": "youtube", "account_id": acc_id, "scheduled_at": (utcnow() + ahead).isoformat() + "Z",
            "options": {"privacy_status": "public", "made_for_kids": False, "format": fmt}}


async def _received(h, acc_id: int, data: bytes, ahead: timedelta, fmt: str | None) -> int:
    """Post d'une vidéo dont le fichier est reçu, pas encore validé ; rend son id."""
    r = await h.post("/api/cm/posts", json={"title": "Clair de lune", "caption": "Debussy au piano",
                                            "file_name": "clip.mp4", "video_size": len(data),
                                            "targets": [_spec(acc_id, ahead, fmt)]})
    assert r.status_code == 200, r.text
    post_id = r.json()["post_id"]
    for i in range(0, len(data), 1024):
        part = await h.put(f"/api/cm/posts/{post_id}/parts/{i // 1024}", content=data[i:i + 1024])
        assert part.status_code == 200, part.text
    return post_id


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


# --------------------------------------------------------------------------- format choisi

WATCH, SHORT = "https://www.youtube.com/watch?v=vid42", "https://youtube.com/shorts/vid42"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_long_format_under_three_minutes_sent_ahead_like_a_long_video(pg_session, cmyt, google):
    u, t = await _post(pg_session, 120, _image("JPEG"), ahead=True, fmt="long")
    await cm_jobs.upload_ahead(pg_session)
    yp = await _uploaded(pg_session)
    assert yp.publish_at == t.scheduled_at and yp.duration_sec == 120
    await youtube_jobs.poll_post(pg_session, yp)
    await cm_jobs.upload_ahead(pg_session)
    assert [vid for vid, _, _ in google.thumbs] == ["vid42"]
    t = await _release(pg_session, google, t, yp)
    assert t.status == "PUBLISHED" and t.url == WATCH and len(google.thumbs) == 1


@pytest.mark.real_db
@pytest.mark.parametrize("fmt, thumbs, url", [(None, 0, SHORT), ("short", 0, SHORT), ("long", 1, WATCH)])
@pytest.mark.asyncio
async def test_format_on_time_under_three_minutes(pg_session, cmyt, google, fmt, thumbs, url):
    u, t = await _post(pg_session, 120, _image("JPEG"), ahead=False, fmt=fmt)
    await _release(pg_session, google, t, None)
    yp = await _uploaded(pg_session)
    assert yp.publish_at is None
    await youtube_jobs.poll_post(pg_session, yp)
    await cm_jobs.follow_pending(pg_session)
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and t.url == url and len(google.thumbs) == thumbs


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_format_changes_until_the_video_is_sent(pg_session, cmyt, google):
    u, t = await _post(pg_session, 120, None, ahead=True)
    await cm_jobs.upload_ahead(pg_session)
    assert (await pg_session.execute(select(YouTubePost))).scalars().all() == []
    async with _Client(pg_session, u) as h:
        r = await h.patch(f"/api/cm/targets/{t.id}", json={"options": {"format": "long"}})
        assert r.status_code == 200, r.text
        await cm_jobs.upload_ahead(pg_session)
        yp = (await pg_session.execute(select(YouTubePost))).scalars().one()
        assert yp.publish_at is not None
        for fmt in ("short", None):
            r = await h.patch(f"/api/cm/targets/{t.id}", json={"options": {"format": fmt}})
            assert r.status_code == 400 and r.json()["detail"] == yt_options.FORMAT_FROZEN
        r = await h.patch(f"/api/cm/targets/{t.id}", json={"options": {"title": "Clair de lune, Debussy"}})
        assert r.status_code == 200, r.text
        r = await h.patch(f"/api/cm/targets/{t.id}", json={"options": {"format": "short"}},
                          headers={"X-Chapote-Lang": "en"})
    assert r.status_code == 400
    assert r.json()["detail"] == "YouTube: the format (Short or video) can no longer change once the video is uploaded."
    assert (await _target(pg_session)).options["format"] == "long"


SHORT_TOO_LONG = "YouTube : un Short dure 3 min au plus."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_short_over_three_minutes_refused_at_submit(pg_session, cmyt, google):
    u, t = await _post(pg_session, 120, None, ahead=False)
    async with _Client(pg_session, u) as h:
        post_id = await _received(h, t.account_id, _mp4(600), timedelta(hours=1), "short")
        r = await h.post(f"/api/cm/posts/{post_id}/submit", headers={"X-Chapote-Lang": "en"})
    assert r.status_code == 400 and r.json()["detail"] == "YouTube: a Short lasts 3 min max."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_short_over_three_minutes_refused_by_patch_and_new_target(pg_session, cmyt, google):
    u, t = await _post(pg_session, 600, None, ahead=False)
    async with _Client(pg_session, u) as h:
        r = await h.patch(f"/api/cm/targets/{t.id}", json={"options": {"format": "short"}})
        assert r.status_code == 400 and r.json()["detail"] == SHORT_TOO_LONG
        assert (await _target(pg_session)).options["format"] is None
        await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id).values(status="CANCELLED"))
        await pg_session.commit()
        r = await h.post(f"/api/cm/posts/{t.post_id}/targets",
                         json={"targets": [_spec(t.account_id, timedelta(hours=1), "short")]})
        assert r.status_code == 400 and r.json()["detail"] == SHORT_TOO_LONG
        r = await h.post(f"/api/cm/posts/{t.post_id}/targets",
                         json={"targets": [_spec(t.account_id, timedelta(hours=1), "long")]})
        assert r.status_code == 200, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_short_replaced_by_a_video_over_three_minutes_refused(pg_session, cmyt, google):
    u, t = await _post(pg_session, 120, None, ahead=False, fmt="short")
    data = _mp4(600)
    async with _Client(pg_session, u) as h:
        r = await h.put(f"/api/cm/posts/{t.post_id}/video", json={"video_size": len(data), "replace": True})
        assert r.status_code == 200, r.text
        for i in range(0, len(data), 1024):
            assert (await h.put(f"/api/cm/posts/{t.post_id}/video/parts/{i // 1024}",
                                content=data[i:i + 1024])).status_code == 200
        r = await h.post(f"/api/cm/posts/{t.post_id}/video/complete")
    assert r.status_code == 400 and r.json()["detail"] == SHORT_TOO_LONG
    post = await pg_session.get(CmPost, t.post_id)
    await pg_session.refresh(post)
    assert post.duration_sec == 120
