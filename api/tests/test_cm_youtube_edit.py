"""Vidéo YouTube envoyée par cm, modifiée après sa sortie, remplacée avant, relue dans YouTube Studio, sur une vraie
base jetable (`real_db`) : textes et visibilité reportés par videos.update des seuls champs changés (réglages de
Studio gardés), date et « Prévenir les abonnés » figés, couverture reposée en miniature, remplacement (vidéo
supprimée puis renvoyée avec la même date, refusé après la sortie), relecture de Studio par lots toutes les 30 min
(champ repris, cm l'emporte en cas de conflit, vidéo supprimée), chaîne sans youtube.force-ssl, Instagram publiée
toujours figée. Google simulé par un httpx.MockTransport (aucun appel réseau)."""
import json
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
from src.models import youtube as yt_models
from src.models.cm import IG_MODE_API, CmPost, CmTarget, InstagramAccount
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.routers import youtube as youtube_router
from src.services import cm_jobs, cm_service, youtube_jobs, youtube_sync
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret
from src.services.platforms import youtube as yt_adapter
from src.services.platforms import youtube_options as yt_options
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

STUDIO_STATUS = {"embeddable": False, "license": "creativeCommon", "publicStatsViewable": False}
LIST_PARTS = "snippet,status,recordingDetails,paidProductPlacementDetails,contentDetails"


def _mp4(duration_sec: int) -> bytes:
    """MP4 minimal (ftyp, moov/mvhd, mdat) dont la durée est lue par l'analyse des vidéos de cm."""
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_sec * 1000) + bytes(80)
    return (box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd))
            + box(b"mdat", b"\x00" * 3000))


def _jpeg() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (1280, 720), (200, 120, 40)).save(buf, "JPEG")
    return buf.getvalue()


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
    monkeypatch.setattr(youtube_router, "post_limiter", RateLimiter("rl:test-ytedit:", 1000, 86400))


@pytest.fixture
def google(monkeypatch):
    """YouTube simulé : envoi « resumable » (une vidéo `vid<n>` par envoi), videos.list (plusieurs ids),
    videos.update (partie envoyée remplacée), videos.delete, thumbnails.set. `calls` : appels à l'API de données
    (méthode, partie, ids, corps) ; `inserted` : métadonnées des envois ; `thumbs` : miniatures posées."""
    g = SimpleNamespace(videos={}, calls=[], inserted=[], thumbs=[])

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "upload.test":
            return httpx.Response(200, json={"id": req.url.path.rsplit("/", 1)[1]})
        if req.url.path.endswith("/thumbnails/set"):
            g.thumbs.append(req.url.params["videoId"])
            return httpx.Response(200, json={})
        if req.url.path.startswith("/upload/"):
            meta = json.loads(req.content)
            g.inserted.append(meta)
            vid = f"vid{len(g.inserted)}"
            g.videos[vid] = {"id": vid, "snippet": {**meta["snippet"], "channelId": "UC123"},
                             "status": {**meta["status"], "uploadStatus": "processed", **STUDIO_STATUS},
                             "contentDetails": {"contentRating": {}}}
            return httpx.Response(200, headers={"location": f"https://upload.test/session/{vid}"})
        body = json.loads(req.content) if req.content else None
        ids = [i for i in (req.url.params.get("id") or "").split(",") if i]
        g.calls.append((req.method, req.url.params.get("part"), ids, body))
        if req.method == "GET":
            return httpx.Response(200, json={"items": [g.videos[i] for i in ids if i in g.videos]})
        vid = body["id"] if req.method == "PUT" else ids[0]
        if vid not in g.videos:
            return httpx.Response(404, json={"error": {"errors": [{"reason": "videoNotFound"}]}})
        if req.method == "DELETE":
            del g.videos[vid]
            return httpx.Response(204)
        g.videos[vid].update({k: v for k, v in body.items() if k != "id"})
        return httpx.Response(200, json=body)
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(handler))
    return g


async def _owner(db) -> tuple[User, YouTubeAccount]:
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    acc = YouTubeAccount(owner_user_id=u.id, connected_by_user_id=u.id, channel_id="UC123", title="Ghost Hands",
                         scopes=yt.SCOPE_FORCE_SSL, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50))
    db.add(acc)
    await db.commit()
    return u, acc


async def _target(db) -> CmTarget:
    t = (await db.execute(select(CmTarget))).scalars().one()
    await db.refresh(t)
    return t


async def _ahead(db, google) -> tuple[User, CmTarget, YouTubePost]:
    """Vidéo de 10 min publique dans 3 h : envoyée à l'avance et traitée par YouTube."""
    u, acc = await _owner(db)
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
            assert (await h.put(f"/api/cm/posts/{post_id}/parts/{i // 1024}", content=data[i:i + 1024])).status_code == 200
        assert (await h.post(f"/api/cm/posts/{post_id}/submit")).status_code == 200
    await cm_jobs.upload_ahead(db)
    yp = (await db.execute(select(YouTubePost))).scalars().one()
    await youtube_jobs.process_post(db, yp)
    await youtube_jobs.poll_post(db, yp)
    await cm_jobs.upload_ahead(db)
    google.calls.clear()
    return u, await _target(db), yp


async def _released(db, google) -> tuple[User, CmTarget, YouTubePost]:
    """Vidéo envoyée à l'avance puis sortie (« Publier maintenant »)."""
    u, t, yp = await _ahead(db, google)
    async with _Client(db, u) as h:
        assert (await h.post(f"/api/cm/targets/{t.id}/publish-now")).status_code == 200
    await cm_jobs.dispatch_due(db)
    t = await _target(db)
    assert t.status == "PUBLISHED" and google.videos["vid1"]["status"]["privacyStatus"] == "public"
    google.calls.clear()
    return u, t, yp


async def _patch(db, u, t, body: dict) -> httpx.Response:
    async with _Client(db, u) as h:
        return await h.patch(f"/api/cm/targets/{t.id}", json=body)


async def _reread_due(db) -> None:
    await db.execute(update(YouTubePost).values(remote_read_at=utcnow() - timedelta(minutes=31)))
    await db.commit()


async def test_nothing_changed_after_release_means_no_call(pg_session, cmyt, google):
    await _released(pg_session, google)
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls == []


async def test_title_after_release_updates_the_title_only(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    r = await _patch(pg_session, u, t, {"options": {"title": "Clair de lune (version longue)"}})
    assert r.status_code == 200, r.text
    await cm_jobs.upload_ahead(pg_session)
    (method, part, _, _), (method_put, part_put, _, body) = google.calls
    assert (method, part, method_put, part_put) == ("GET", "snippet", "PUT", "snippet") and "status" not in body
    assert body["snippet"] == {"title": "Clair de lune (version longue)", "description": "Debussy au piano",
                               "categoryId": "22"}
    assert {k: google.videos["vid1"]["status"][k] for k in STUDIO_STATUS} == STUDIO_STATUS
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 2


async def test_unpublish_after_release_then_public_again(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    for privacy in ("unlisted", "private", "public"):
        assert (await _patch(pg_session, u, t, {"options": {"privacy_status": privacy}})).status_code == 200
        await cm_jobs.upload_ahead(pg_session)
        sent = google.calls[-1][3]["status"]
        assert sent["privacyStatus"] == privacy and "publishAt" not in sent
        assert {k: sent[k] for k in STUDIO_STATUS} == STUDIO_STATUS
        assert google.videos["vid1"]["status"]["privacyStatus"] == privacy
    t = await _target(pg_session)
    assert t.status == "PUBLISHED" and t.options["privacy_status"] == "public" and len(google.calls) == 6


async def test_video_sent_at_its_hour_takes_title_and_private(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    await pg_session.execute(update(YouTubePost).values(publish_at=None))
    await pg_session.commit()
    r = await _patch(pg_session, u, t, {"options": {"title": "[validé] Clair de lune", "privacy_status": "private"}})
    assert r.status_code == 200, r.text
    await cm_jobs.upload_ahead(pg_session)
    body = google.calls[-1][3]
    assert body["snippet"]["title"] == "[validé] Clair de lune" and body["status"]["privacyStatus"] == "private"
    assert google.videos["vid1"]["status"]["privacyStatus"] == "private"


async def test_date_after_release_is_refused(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    r = await _patch(pg_session, u, t, {"scheduled_at": (utcnow() + timedelta(days=1)).isoformat() + "Z"})
    assert r.status_code == 409 and r.json()["detail"] == yt_adapter.DATE_FROZEN
    same = await _patch(pg_session, u, t, {"scheduled_at": t.scheduled_at.isoformat() + "Z",
                                           "options": {"title": "Nouveau titre"}})
    assert same.status_code == 200, same.text
    assert (await _target(pg_session)).scheduled_at == t.scheduled_at


@pytest.mark.parametrize("released", [False, True])
async def test_notify_subscribers_frozen_once_uploaded(pg_session, cmyt, google, released):
    u, t, yp = await (_released if released else _ahead)(pg_session, google)
    r = await _patch(pg_session, u, t, {"options": {"notify_subscribers": False}})
    assert r.status_code == 400 and r.json()["detail"] == yt_options.NOTIFY_FROZEN
    assert (await _patch(pg_session, u, t, {"options": {"notify_subscribers": True, "title": "T"}})).status_code == 200


async def test_new_cover_after_release_sets_the_thumbnail(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    async with _Client(pg_session, u) as h:
        assert (await h.put(f"/api/cm/posts/{t.post_id}/cover", content=_jpeg())).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert google.thumbs == ["vid1"]


async def _replace(db, u, post_id: int, data: bytes) -> httpx.Response:
    async with _Client(db, u) as h:
        r = await h.put(f"/api/cm/posts/{post_id}/video", json={"video_size": len(data), "replace": True})
        if r.status_code != 200:
            return r
        for i in range(0, len(data), 1024):
            assert (await h.put(f"/api/cm/posts/{post_id}/video/parts/{i // 1024}",
                                content=data[i:i + 1024])).status_code == 200
        return await h.post(f"/api/cm/posts/{post_id}/video/complete")


async def test_replace_before_release_deletes_then_sends_again(pg_session, cmyt, google):
    u, t, first = await _ahead(pg_session, google)
    async with _Client(pg_session, u) as h:
        assert (await h.put(f"/api/cm/posts/{t.post_id}/cover", content=_jpeg())).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert google.thumbs == ["vid1"]
    old_media = (await pg_session.get(CmPost, t.post_id)).media_path
    google.calls.clear()
    r = await _replace(pg_session, u, t.post_id, _mp4(700))
    assert r.status_code == 200, r.text
    assert [c[0] for c in google.calls] == ["GET", "DELETE"] and "vid1" not in google.videos
    t = await _target(pg_session)
    await pg_session.refresh(first)
    assert t.youtube_post_id is None and first.error_message == youtube_sync.REPLACED
    post = await pg_session.get(CmPost, t.post_id)
    await pg_session.refresh(post)
    assert post.duration_sec == 700 and post.media_path != old_media and not cm_service.has_file(old_media)
    await cm_jobs.upload_ahead(pg_session)
    second = await pg_session.get(YouTubePost, (await _target(pg_session)).youtube_post_id)
    await youtube_jobs.process_post(pg_session, second)
    await youtube_jobs.poll_post(pg_session, second)
    await cm_jobs.upload_ahead(pg_session)
    before, after = google.inserted
    assert after["status"]["publishAt"] == before["status"]["publishAt"] == yt.rfc3339(t.scheduled_at)
    assert after["snippet"] == before["snippet"] and second.duration_sec == 700
    assert google.thumbs == ["vid1", "vid2"]


async def test_replace_refused_once_a_target_is_out(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    r = await _replace(pg_session, u, t.post_id, _mp4(700))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_released"
    assert "vid1" in google.videos and google.calls == []


async def test_studio_title_taken_then_description_edit_keeps_it(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    google.videos["vid1"]["snippet"]["title"] = "Titre changé dans Studio"
    google.videos["vid1"]["contentDetails"]["contentRating"] = {"ytRating": "ytAgeRestricted"}
    await _reread_due(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls == [("GET", LIST_PARTS, ["vid1"], None)]
    async with _Client(pg_session, u) as h:
        target, = (await h.get(f"/api/cm/posts/{t.post_id}")).json()["targets"]
    upload = target["options"]["youtube_upload"]
    assert target["options"]["title"] == "Titre changé dans Studio"
    assert upload["age_restricted"] is True and upload["checked_at"]
    assert (await _patch(pg_session, u, t, {"options": {"description": "Nouvelle description"}})).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls[-1][3]["snippet"]["title"] == "Titre changé dans Studio"
    assert google.videos["vid1"]["snippet"]["description"] == "Nouvelle description"
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 3


async def test_changed_in_studio_and_in_cm_cm_wins(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    google.videos["vid1"]["snippet"]["title"] = "Titre de Studio"
    assert (await _patch(pg_session, u, t, {"options": {"title": "Titre de cm"}})).status_code == 200
    await _reread_due(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    assert t.options["title"] == "Titre de cm" and google.videos["vid1"]["snippet"]["title"] == "Titre de cm"


@pytest.mark.parametrize("released", [False, True])
async def test_video_deleted_in_studio(pg_session, cmyt, google, released):
    u, t, yp = await (_released if released else _ahead)(pg_session, google)
    del google.videos["vid1"]
    await _reread_due(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session)
    if released:
        assert t.status == "PUBLISHED" and t.notice == youtube_sync.STUDIO_DELETED
    else:
        assert t.status == "FAILED" and t.error_message == youtube_sync.STUDIO_DELETED
    await _reread_due(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert [c[1] for c in google.calls if c[0] == "GET"] == [    # liste vide, absence confirmée, plus suivie
        "snippet,status,recordingDetails,paidProductPlacementDetails,contentDetails", "status,processingDetails"]


async def test_channel_without_force_ssl_cannot_edit_a_published_video(pg_session, cmyt, google):
    u, t, yp = await _released(pg_session, google)
    await pg_session.execute(update(YouTubeAccount).values(scopes=yt.SCOPES))
    await pg_session.commit()
    r = await _patch(pg_session, u, t, {"options": {"title": "Nouveau titre"}})
    assert r.status_code == 409 and r.json()["detail"] == yt_adapter.RECONNECT_TO_EDIT


async def _many(db, google, acc: YouTubeAccount, n: int, published_ago: timedelta | None = None) -> list[str]:
    """`n` vidéos envoyées à l'avance (programmées, ou sorties depuis `published_ago`), écrites en base."""
    now = utcnow()
    ids = []
    for i in range(n):
        vid = f"bulk{len(google.videos)}"
        at = now - published_ago if published_ago else now + timedelta(hours=5)
        post = CmPost(owner_user_id=acc.owner_user_id, user_id=acc.owner_user_id, title="T", kind="video",
                      status="READY", duration_sec=600, video_size=10, received_bytes=10)
        yp = YouTubePost(owner_user_id=acc.owner_user_id, youtube_account_id=acc.id, title="T", category_id="22",
                         privacy_status="public", publish_at=at, video_size=10, video_id=vid,
                         status=yt_models.POST_PUBLISHED, created_at=now - timedelta(hours=1))
        db.add_all([post, yp])
        await db.flush()
        db.add(CmTarget(post_id=post.id, platform="youtube", account_id=acc.id, scheduled_at=at,
                        status="PUBLISHED" if published_ago else "SCHEDULED", published_at=at if published_ago else None,
                        youtube_post_id=yp.id, options={"title": "T", "privacy_status": "public",
                                                        "made_for_kids": False, "category_id": "22"}))
        google.videos[vid] = {"id": vid, "snippet": {"title": "T", "categoryId": "22"},
                              "status": {"privacyStatus": "public" if published_ago else "private",
                                         "selfDeclaredMadeForKids": False}}
        ids.append(vid)
    await db.commit()
    return ids


async def test_reread_by_batches_every_30_minutes_within_30_days(pg_session, cmyt, google):
    u, acc = await _owner(pg_session)
    scheduled = await _many(pg_session, google, acc, 50)
    recent = await _many(pg_session, google, acc, 1, published_ago=timedelta(days=29))
    old = await _many(pg_session, google, acc, 1, published_ago=timedelta(days=31))
    await cm_jobs.upload_ahead(pg_session)
    lists = [c for c in google.calls if c[0] == "GET"]
    assert [c[1] for c in lists] == [LIST_PARTS, LIST_PARTS] and [len(c[2]) for c in lists] == [50, 1]
    assert sorted(lists[0][2] + lists[1][2]) == sorted(scheduled + recent) and old[0] not in lists[0][2] + lists[1][2]
    assert [c for c in google.calls if c[0] != "GET"] == []
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 2
    await _reread_due(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 4


async def test_published_instagram_post_stays_locked(pg_session, cmyt, google):
    u, _ = await _owner(pg_session)
    ig = InstagramAccount(owner_user_id=u.id, connected_by_user_id=u.id, mode=IG_MODE_API, ig_user_id="17841",
                          username="ada", access_token_enc=encrypt_secret("ig-token"),
                          access_token_expires_at=utcnow() + timedelta(days=50))
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="T", kind="video", status="READY", video_size=10,
                  received_bytes=10)
    pg_session.add_all([ig, post])
    await pg_session.flush()
    t = CmTarget(post_id=post.id, platform="instagram", account_id=ig.id, scheduled_at=utcnow() - timedelta(hours=1),
                 status="PUBLISHED", published_at=utcnow() - timedelta(hours=1), options={"caption": "T"})
    pg_session.add(t)
    await pg_session.commit()
    r = await _patch(pg_session, u, t, {"options": {"caption": "Nouvelle légende"}})
    assert r.status_code == 409
    assert r.json()["detail"] == "Cette publication est déjà partie : elle ne peut plus être modifiée."
