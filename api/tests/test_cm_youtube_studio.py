"""Options de YouTube Studio et sous-titres d'une vidéo YouTube de cm, sur une vraie base jetable (`real_db`) :
réglages envoyés à videos.insert (« Prévenir les abonnés » en paramètre de l'envoi), reportés avant et après la sortie
par videos.update, relus dans Studio (sauf le contenu synthétique, que YouTube ne renvoie pas) ; sous-titres .srt et
.vtt gardés par cm, envoyés une fois l'id de la vidéo connu, remplacés, retirés, renvoyés après un remplacement de la
vidéo. Google simulé par un httpx.MockTransport (aucun appel réseau)."""
import json
import struct
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select, update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmPost, CmTarget
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubeCaption, YouTubePost
from src.services import cm_jobs, cm_service, youtube_captions, youtube_jobs
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

SRT = b"1\r\n00:00:01,000 --> 00:00:03,500\r\nIl \xc3\xa9tait une fois\r\n"
VTT = b"\xef\xbb\xbfWEBVTT\n\n00:01.000 --> 00:03.500\nOnce upon a time\n"
STUDIO = {"license": "creativeCommon", "embeddable": False, "public_stats_viewable": False,
          "recording_date": "2026-11-30", "paid_product_placement": True, "default_audio_language": "en"}


def _mp4(duration_sec: int) -> bytes:
    """MP4 minimal (ftyp, moov/mvhd, mdat) dont la durée est lue par l'analyse des vidéos de cm."""
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_sec * 1000) + bytes(80)
    return (box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd))
            + box(b"mdat", b"\x00" * 3000))


@asynccontextmanager
async def _client(session, user: User):
    """Client de l'application sur la base de test, connecté par la session de `user` (cookie)."""
    async def _get_db():
        yield session
    app.dependency_overrides[get_db] = _get_db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        http.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
        try:
            yield http
        finally:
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
    monkeypatch.setattr("src.services.youtube_service.post_limiter", RateLimiter("rl:test-ytstudio:", 1000, 86400))


def _multipart(req: httpx.Request) -> tuple[dict, bytes]:
    boundary = req.headers["content-type"].split("boundary=")[1].encode()
    _, meta, media, _ = req.content.split(b"--" + boundary)
    return json.loads(meta.split(b"\r\n\r\n", 1)[1]), media.split(b"\r\n\r\n", 1)[1][:-2]


@pytest.fixture
def google(monkeypatch):
    """YouTube simulé : envoi « resumable » (`inserted` : paramètres et ressource de chaque envoi), videos.list,
    videos.update (partie envoyée remplacée), videos.delete ; containsSyntheticMedia n'est jamais renvoyé.
    Sous-titres : captions.insert, captions.update (`tracks` : pistes par id), captions.delete ; `caption_calls` :
    (méthode, ressource, fichier) ; `refuse_captions` : code d'erreur de YouTube. `calls` : appels à l'API de données
    (méthode, chemin, partie, ids, corps)."""
    g = SimpleNamespace(videos={}, inserted=[], calls=[], tracks={}, caption_calls=[], refuse_captions=None,
                        next_track=0)

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.url.host == "upload.test":
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[1]})
        if path == "/upload/youtube/v3/videos":
            meta = json.loads(req.content)
            g.inserted.append((dict(req.url.params), meta))
            vid = f"vid{len(g.inserted)}"
            status = {k: v for k, v in meta["status"].items() if k != "containsSyntheticMedia"}
            g.videos[vid] = {**meta, "id": vid, "status": {**status, "uploadStatus": "processed"},
                             "contentDetails": {"contentRating": {}}}
            return httpx.Response(200, headers={"location": f"https://upload.test/session/{vid}"})
        if path == "/upload/youtube/v3/captions":
            meta, data = _multipart(req)
            g.caption_calls.append((req.method, meta, data))
            if g.refuse_captions:
                code, reason = g.refuse_captions
                return httpx.Response(code, json={"error": {"errors": [{"reason": reason}]}})
            if req.method == "POST":
                g.next_track += 1
                tid = f"cap{g.next_track}"
                g.tracks[tid] = {**meta["snippet"], "data": data}
                return httpx.Response(200, json={"id": tid})
            if meta["id"] not in g.tracks:
                return httpx.Response(404, json={"error": {"errors": [{"reason": "captionNotFound"}]}})
            g.tracks[meta["id"]]["data"] = data
            return httpx.Response(200, json={"id": meta["id"]})
        body = json.loads(req.content) if req.content else None
        ids = [i for i in (req.url.params.get("id") or "").split(",") if i]
        g.calls.append((req.method, path, req.url.params.get("part"), ids, body))
        if path == "/youtube/v3/captions":
            if g.tracks.pop(ids[0], None) is None:
                return httpx.Response(404, json={"error": {"errors": [{"reason": "captionNotFound"}]}})
            return httpx.Response(204)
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


async def _owner(db, scopes: str = yt.SCOPE_FORCE_SSL) -> tuple[User, YouTubeAccount]:
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    acc = YouTubeAccount(owner_user_id=u.id, connected_by_user_id=u.id, channel_id="UC123", title="Ghost Hands",
                         scopes=scopes, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50))
    db.add(acc)
    await db.commit()
    return u, acc


async def _post(db, u: User, acc: YouTubeAccount, options: dict | None = None) -> CmTarget:
    """Vidéo de 10 min publique dans 3 h, programmée (pas encore envoyée)."""
    data = _mp4(600)
    async with _client(db, u) as h:
        r = await h.post("/api/cm/posts", json={
            "title": "Clair de lune", "caption": "Debussy au piano", "file_name": "clip.mp4", "video_size": len(data),
            "targets": [{"platform": "youtube", "account_id": acc.id,
                         "scheduled_at": (utcnow() + timedelta(hours=3)).isoformat() + "Z",
                         "options": {"privacy_status": "public", "made_for_kids": False, **(options or {})}}]})
        assert r.status_code == 200, r.text
        post_id = r.json()["post_id"]
        for i in range(0, len(data), 1024):
            part = await h.put(f"/api/cm/posts/{post_id}/parts/{i // 1024}", content=data[i:i + 1024])
            assert part.status_code == 200, part.text
        assert (await h.post(f"/api/cm/posts/{post_id}/submit")).status_code == 200
    return await _target(db)


async def _send_ahead(db) -> YouTubePost:
    """Envoi à l'avance, puis fichier reçu et traité par YouTube."""
    await cm_jobs.upload_ahead(db)
    yp = (await db.execute(select(YouTubePost).order_by(YouTubePost.id.desc()))).scalars().first()
    await youtube_jobs.process_post(db, yp)
    await youtube_jobs.poll_post(db, yp)
    await cm_jobs.upload_ahead(db)
    return yp


async def _ahead(db, google, options: dict | None = None) -> tuple[User, CmTarget, YouTubePost]:
    u, acc = await _owner(db)
    await _post(db, u, acc, options)
    yp = await _send_ahead(db)
    google.calls.clear()
    return u, await _target(db), yp


async def _released(db, google) -> tuple[User, CmTarget, YouTubePost]:
    u, t, yp = await _ahead(db, google)
    async with _client(db, u) as h:
        assert (await h.post(f"/api/cm/targets/{t.id}/publish-now")).status_code == 200
    await cm_jobs.dispatch_due(db)
    t = await _target(db)
    assert t.status == "PUBLISHED"
    google.calls.clear()
    return u, t, yp


async def _target(db) -> CmTarget:
    t = (await db.execute(select(CmTarget))).scalars().one()
    await db.refresh(t)
    return t


async def _patch(db, u, t, options: dict) -> httpx.Response:
    async with _client(db, u) as h:
        return await h.patch(f"/api/cm/targets/{t.id}", json={"options": options})


async def _put_caption(db, u, t, language: str, name: str, data: bytes) -> httpx.Response:
    async with _client(db, u) as h:
        return await h.put(f"/api/cm/targets/{t.id}/captions", params={"language": language, "name": name},
                           content=data, headers={"Content-Type": "application/octet-stream"})


async def _delete_caption(db, u, t, language: str) -> httpx.Response:
    async with _client(db, u) as h:
        return await h.delete(f"/api/cm/targets/{t.id}/captions/{language}")


def _captions(options: dict) -> list:
    return (options.get("youtube_upload") or {}).get("captions")


async def _shown(db) -> list:
    return _captions((await _target(db)).options)


async def test_every_studio_option_goes_to_the_insert(pg_session, cmyt, google):
    await _ahead(pg_session, google, {**STUDIO, "default_language": "fr", "category_id": "27",
                                      "synthetic_media": True, "notify_subscribers": False})
    (params, meta), = google.inserted
    assert params["notifySubscribers"] == "false"
    assert set(params["part"].split(",")) == {"snippet", "status", "recordingDetails", "paidProductPlacementDetails"}
    assert {k: meta["snippet"][k] for k in ("defaultLanguage", "defaultAudioLanguage", "categoryId")} == {
        "defaultLanguage": "fr", "defaultAudioLanguage": "en", "categoryId": "27"}
    assert {k: meta["status"][k] for k in ("license", "embeddable", "publicStatsViewable", "containsSyntheticMedia",
                                           "selfDeclaredMadeForKids")} == {
        "license": "creativeCommon", "embeddable": False, "publicStatsViewable": False,
        "containsSyntheticMedia": True, "selfDeclaredMadeForKids": False}
    assert meta["recordingDetails"] == {"recordingDate": "2026-11-30T00:00:00.000Z"}
    assert meta["paidProductPlacementDetails"] == {"hasPaidProductPlacement": True}


async def test_defaults_at_the_insert(pg_session, cmyt, google):
    await _ahead(pg_session, google, {"notify_subscribers": None, "default_language": "fr"})
    (params, meta), = google.inserted
    assert params["notifySubscribers"] == "true" and set(params["part"].split(",")) == {"snippet", "status"}
    assert meta["snippet"]["defaultAudioLanguage"] == "fr" and meta["status"]["embeddable"] is True
    assert not {"license", "publicStatsViewable"} & set(meta["status"])


async def test_client_nulls_accepted_by_patch(pg_session, cmyt, google):
    u, t, _ = await _ahead(pg_session, google)
    r = await _patch(pg_session, u, t, {"title": None, "description": None, "default_language": None,
                                        "default_audio_language": None, "recording_date": None, "license": "youtube",
                                        "embeddable": True, "public_stats_viewable": True, "made_for_kids": False,
                                        "synthetic_media": False, "paid_product_placement": False,
                                        "notify_subscribers": True, "category_id": "22", "privacy_status": "public",
                                        "publish_at": None, "first_comment": None, "playlists": []})
    assert r.status_code == 200, r.text
    options = r.json()["options"]
    assert options["title"] == "Clair de lune" and options["description"] == "Debussy au piano"
    assert options["recording_date"] is None and options["license"] == "youtube"
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls == []


async def test_studio_options_changed_before_release_are_sent(pg_session, cmyt, google):
    u, t, _ = await _ahead(pg_session, google, {"default_language": "fr"})
    assert (await _patch(pg_session, u, t, STUDIO)).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    (_, _, part, _, _), = [c for c in google.calls if c[0] == "PUT"]
    assert set(part.split(",")) == {"snippet", "status", "recordingDetails", "paidProductPlacementDetails"}
    video = google.videos["vid1"]
    assert {k: video["snippet"][k] for k in ("title", "defaultLanguage", "defaultAudioLanguage")} == {
        "title": "Clair de lune", "defaultLanguage": "fr", "defaultAudioLanguage": "en"}
    assert {k: video["status"][k] for k in ("license", "embeddable", "publicStatsViewable", "publishAt")} == {
        "license": "creativeCommon", "embeddable": False, "publicStatsViewable": False,
        "publishAt": yt.rfc3339(t.scheduled_at)}
    assert video["recordingDetails"] == {"recordingDate": "2026-11-30T00:00:00.000Z"}
    assert video["paidProductPlacementDetails"] == {"hasPaidProductPlacement": True}
    google.calls.clear()
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls == []
    assert (await _patch(pg_session, u, t, {"default_language": "de"})).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert google.videos["vid1"]["snippet"]["defaultLanguage"] == "de"
    assert google.videos["vid1"]["snippet"]["defaultAudioLanguage"] == "en"
    assert (await _patch(pg_session, u, t, {"recording_date": None})).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert google.videos["vid1"]["recordingDetails"] == {}


async def test_studio_options_changed_after_release_are_sent(pg_session, cmyt, google):
    u, t, _ = await _released(pg_session, google)
    r = await _patch(pg_session, u, t, {"embeddable": False, "public_stats_viewable": False,
                                        "license": "creativeCommon", "synthetic_media": True,
                                        "paid_product_placement": True, "default_audio_language": "en"})
    assert r.status_code == 200, r.text
    await cm_jobs.upload_ahead(pg_session)
    (get, _, get_part, _, _), (put, _, put_part, _, body) = google.calls
    assert (get, put) == ("GET", "PUT") and get_part == put_part
    assert set(put_part.split(",")) == {"snippet", "status", "paidProductPlacementDetails"}
    assert body["status"]["privacyStatus"] == "public" and body["status"]["containsSyntheticMedia"] is True
    assert {k: body["status"][k] for k in ("license", "embeddable", "publicStatsViewable")} == {
        "license": "creativeCommon", "embeddable": False, "publicStatsViewable": False}
    assert body["snippet"]["defaultAudioLanguage"] == "en" and body["snippet"]["title"] == "Clair de lune"
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 2


async def test_synthetic_declaration_kept_by_every_status_write(pg_session, cmyt, google):
    u, t, _ = await _ahead(pg_session, google, {"synthetic_media": True})
    for options in ({"title": "Clair de lune (conte)"}, {"privacy_status": "unlisted"}):
        assert (await _patch(pg_session, u, t, options)).status_code == 200
        await cm_jobs.upload_ahead(pg_session)
    async with _client(pg_session, u) as h:
        assert (await h.post(f"/api/cm/targets/{t.id}/publish-now")).status_code == 200
    await cm_jobs.dispatch_due(pg_session)
    assert (await _target(pg_session)).status == "PUBLISHED"
    for options in ({"privacy_status": "public", "title": "Clair de lune"}, {"privacy_status": "private"}):
        assert (await _patch(pg_session, u, t, options)).status_code == 200
        await cm_jobs.upload_ahead(pg_session)
    writes = [body["status"] for method, _, _, _, body in google.calls if method == "PUT" and "status" in body]
    assert len(writes) == 4 and all(w["containsSyntheticMedia"] is True for w in writes)
    assert [w["privacyStatus"] for w in writes] == ["private", "unlisted", "public", "private"]


async def test_reread_takes_studio_settings_but_never_synthetic(pg_session, cmyt, google):
    u, t, _ = await _released(pg_session, google)
    assert (await _patch(pg_session, u, t, {"synthetic_media": True})).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    video = google.videos["vid1"]
    video["status"].pop("containsSyntheticMedia", None)
    video["status"].update(license="creativeCommon", embeddable=False, publicStatsViewable=False)
    video["snippet"]["defaultAudioLanguage"] = "de"
    video["recordingDetails"] = {"recordingDate": "2025-05-01T00:00:00Z"}
    video["paidProductPlacementDetails"] = {"hasPaidProductPlacement": True}
    video["contentDetails"]["contentRating"] = {"ytRating": "ytAgeRestricted"}
    google.calls.clear()
    await pg_session.execute(update(YouTubePost).values(remote_read_at=utcnow() - timedelta(minutes=31)))
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    assert [c[:3] for c in google.calls] == [
        ("GET", "/youtube/v3/videos", "snippet,status,recordingDetails,paidProductPlacementDetails,contentDetails")]
    t = await _target(pg_session)
    assert {k: t.options[k] for k in ("license", "embeddable", "public_stats_viewable", "recording_date",
                                      "default_audio_language", "paid_product_placement", "synthetic_media")} == {
        "license": "creativeCommon", "embeddable": False, "public_stats_viewable": False,
        "recording_date": "2025-05-01", "default_audio_language": "de", "paid_product_placement": True,
        "synthetic_media": True}
    upload = t.options["youtube_upload"]
    assert upload["age_restricted"] is True and upload["studio_url"] == "https://studio.youtube.com/video/vid1/edit"
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.calls) == 1


async def test_caption_sent_once_the_video_id_is_known(pg_session, cmyt, google):
    u, acc = await _owner(pg_session)
    t = await _post(pg_session, u, acc)
    r = await _put_caption(pg_session, u, t, "fr", "conte.srt", SRT)
    assert r.status_code == 200, r.text
    assert _captions(r.json()["options"]) == [
        {"language": "fr", "name": "conte.srt", "state": "pending"}]
    await cm_jobs.upload_ahead(pg_session)
    assert google.caption_calls == []
    yp = (await pg_session.execute(select(YouTubePost))).scalars().one()
    await youtube_jobs.process_post(pg_session, yp)
    await cm_jobs.upload_ahead(pg_session)
    (method, meta, data), = google.caption_calls
    assert method == "POST" and data == SRT
    assert (await pg_session.execute(select(YouTubeCaption.path))).scalar_one().endswith(".srt")
    assert meta["snippet"] == {"videoId": "vid1", "language": "fr", "name": "conte.srt", "isDraft": False}
    t = await _target(pg_session)
    assert _captions(t.options) == [{"language": "fr", "name": "conte.srt", "state": "sent"}]
    assert t.options["youtube_upload"]["video_id"] == "vid1"
    t.options = {k: v for k, v in t.options.items() if k != "youtube_upload"}
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.caption_calls) == 1
    assert await _shown(pg_session) == [{"language": "fr", "name": "conte.srt", "state": "sent"}]


async def test_new_file_for_the_same_language_updates_the_track(pg_session, cmyt, google):
    u, t, _ = await _ahead(pg_session, google)
    assert (await _put_caption(pg_session, u, t, "fr", "a.srt", SRT)).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    first = (await pg_session.execute(select(YouTubeCaption))).scalars().one().path
    r = await _put_caption(pg_session, u, t, "fr", "b.vtt", VTT)
    assert r.status_code == 200, r.text
    assert not Path(first).exists()
    await cm_jobs.upload_ahead(pg_session)
    assert [(m, meta) for m, meta, _ in google.caption_calls] == [
        ("POST", {"snippet": {"videoId": "vid1", "language": "fr", "name": "a.srt", "isDraft": False}}),
        ("PUT", {"id": "cap1"})]
    assert google.tracks["cap1"]["data"] == VTT
    row = (await pg_session.execute(select(YouTubeCaption))).scalars().one()
    await pg_session.refresh(row)
    assert row.path.endswith(".vtt") and Path(row.path).read_bytes() == VTT and row.status == "sent"
    assert await _shown(pg_session) == [{"language": "fr", "name": "b.vtt", "state": "sent"}]
    google.tracks.clear()
    assert (await _put_caption(pg_session, u, t, "fr", "b.vtt", VTT)).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert [m for m, _, _ in google.caption_calls] == ["POST", "PUT", "PUT", "POST"] and list(google.tracks) == ["cap2"]


async def test_delete_sent_caption_then_unsent_one(pg_session, cmyt, google):
    u, t, _ = await _ahead(pg_session, google)
    assert (await _put_caption(pg_session, u, t, "fr", "a.srt", SRT)).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    path = (await pg_session.execute(select(YouTubeCaption))).scalars().one().path
    google.calls.clear()
    r = await _delete_caption(pg_session, u, t, "fr")
    assert r.status_code == 200, r.text
    assert google.calls == [("DELETE", "/youtube/v3/captions", None, ["cap1"], None)] and google.tracks == {}
    assert "youtube_upload" in r.json()["options"] and _captions(r.json()["options"]) is None
    assert not Path(path).exists() and (await pg_session.execute(select(YouTubeCaption))).first() is None
    assert (await _put_caption(pg_session, u, t, "en", "b.vtt", VTT)).status_code == 200
    google.calls.clear()
    assert (await _delete_caption(pg_session, u, t, "en")).status_code == 200
    assert google.calls == [] and google.caption_calls[1:] == []
    assert (await _delete_caption(pg_session, u, t, "en")).status_code == 404


@pytest.mark.parametrize("scopes,language,data,code,message", [
    (yt.SCOPE_FORCE_SSL, "fr", b"Bonjour\nSans horodatage\n", 400, youtube_captions.NO_TIMING),
    (yt.SCOPE_FORCE_SSL, "fr", SRT + b"x" * yt.CAPTION_MAX_BYTES, 400, youtube_captions.TOO_HEAVY),
    (yt.SCOPE_FORCE_SSL, "français", SRT, 400, youtube_captions.BAD_LANGUAGE),
    (yt.SCOPES, "fr", SRT, 409, youtube_captions.RECONNECT),
])
async def test_caption_refused(pg_session, cmyt, google, scopes, language, data, code, message):
    u, acc = await _owner(pg_session, scopes)
    t = await _post(pg_session, u, acc)
    r = await _put_caption(pg_session, u, t, language, "a.srt", data)
    assert r.status_code == code and r.json()["detail"] == message
    assert (await pg_session.execute(select(YouTubeCaption))).first() is None


@pytest.mark.parametrize("error,state,sent", [((400, "invalidMetadata"), "failed", 1),
                                              ((403, "quotaExceeded"), "pending", 2)])
async def test_refusal_kept_quota_retried_after_30_minutes(pg_session, cmyt, google, error, state, sent):
    u, t, _ = await _ahead(pg_session, google)
    google.refuse_captions = error
    assert (await _put_caption(pg_session, u, t, "fr", "a.srt", SRT)).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.caption_calls) == 1
    (caption,) = await _shown(pg_session)
    assert caption == {"language": "fr", "name": "a.srt", "state": state,
                       "error": yt.YouTubeError(error[1], "", error[0]).describe()}
    google.refuse_captions = None
    await pg_session.execute(update(YouTubeCaption).values(updated_at=utcnow() - timedelta(minutes=31)))
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.caption_calls) == 1
    yt._quota_spent._memory._seen.clear()
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.caption_calls) == sent


async def test_exhausted_quota_stops_every_caption_until_the_next_quota_day(pg_session, cmyt, google):
    u, t, _ = await _ahead(pg_session, google)
    google.refuse_captions = (403, "quotaExceeded")
    for language in ("fr", "en", "de"):
        assert (await _put_caption(pg_session, u, t, language, f"{language}.srt", SRT)).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.caption_calls) == 1 and await yt.quota_exhausted()
    assert {c["state"] for c in await _shown(pg_session)} == {"pending"}
    google.refuse_captions = None
    yt._quota_spent._memory._seen.clear()
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.caption_calls) == 3
    await pg_session.execute(update(YouTubeCaption).values(updated_at=utcnow() - timedelta(minutes=31)))
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.caption_calls) == 4
    assert {c["state"] for c in await _shown(pg_session)} == {"sent"}


async def test_captions_sent_per_quota_day_are_capped(pg_session, cmyt, google, monkeypatch):
    monkeypatch.setattr(youtube_captions, "_daily_sends", RateLimiter("rl:test-ytcaptions:", 2, 26 * 3600))
    u, t, _ = await _ahead(pg_session, google)
    for language in ("fr", "en", "de"):
        assert (await _put_caption(pg_session, u, t, language, f"{language}.srt", SRT)).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert len(google.caption_calls) == 2
    assert sorted(c["state"] for c in await _shown(pg_session)) == ["pending", "sent", "sent"]



async def _replace(db, u, post_id: int, data: bytes) -> httpx.Response:
    async with _client(db, u) as h:
        r = await h.put(f"/api/cm/posts/{post_id}/video", json={"video_size": len(data), "replace": True})
        assert r.status_code == 200, r.text
        for i in range(0, len(data), 1024):
            assert (await h.put(f"/api/cm/posts/{post_id}/video/parts/{i // 1024}",
                                content=data[i:i + 1024])).status_code == 200
        return await h.post(f"/api/cm/posts/{post_id}/video/complete")


async def test_captions_sent_again_after_the_video_is_replaced(pg_session, cmyt, google):
    u, t, _ = await _ahead(pg_session, google)
    assert (await _put_caption(pg_session, u, t, "fr", "a.srt", SRT)).status_code == 200
    assert (await _put_caption(pg_session, u, t, "en", "b.vtt", VTT)).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert {v["videoId"] for v in google.tracks.values()} == {"vid1"}
    r = await _replace(pg_session, u, t.post_id, _mp4(700))
    assert r.status_code == 200, r.text
    assert "vid1" not in google.videos
    await _send_ahead(pg_session)
    inserts = [meta["snippet"] for m, meta, _ in google.caption_calls if m == "POST"]
    assert sorted((s["videoId"], s["language"]) for s in inserts) == [
        ("vid1", "en"), ("vid1", "fr"), ("vid2", "en"), ("vid2", "fr")]
    assert await _shown(pg_session) == [{"language": "en", "name": "b.vtt", "state": "sent"},
                                                     {"language": "fr", "name": "a.srt", "state": "sent"}]


async def test_caption_files_kept_with_the_post_media(pg_session, cmyt, google):
    u, t, _ = await _released(pg_session, google)
    assert (await _put_caption(pg_session, u, t, "fr", "a.srt", SRT)).status_code == 200
    path = (await pg_session.execute(select(YouTubeCaption))).scalars().one().path
    await pg_session.execute(update(CmPost).values(media_path=None))
    await pg_session.commit()
    assert await youtube_captions.live_paths(pg_session) == {path}
    await cm_jobs.upload_ahead(pg_session)
    assert await youtube_captions.live_paths(pg_session) == set()
