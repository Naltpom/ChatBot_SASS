"""Playlists et premier commentaire d'une vidéo YouTube de cm, sur une vraie base jetable (`real_db`) : playlist
trouvée par son titre (toutes les pages) ou son id, créée une seule fois si absente, vidéo ajoutée dès l'envoi à
l'avance, retirée ou ajoutée quand la liste change avant comme après la sortie, remise après un remplacement ;
premier commentaire posté à la sortie seulement, une fois, figé ensuite ; chaîne sans youtube.force-ssl ; erreur
passagère retentée après 30 min ; aucun appel quand rien ne change ; `publish_at` du composeur sans effet sur l'heure
de sortie, retiré quand la vidéo devient privée dans Studio. Google simulé par un httpx.MockTransport (aucun appel
réseau)."""
import json
import struct
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models import youtube as yt_models
from src.models.cm import CmTarget
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_jobs, cm_service, youtube_jobs, youtube_playlists
from src.cm.apps.admin.changelog import diffusion as cm_diffusion
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret
from src.cm.platforms import youtube as yt_adapter
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

CONTES = "Contes d'automne — contes en entier"
EXTRAS = ("/youtube/v3/playlists", "/youtube/v3/playlistItems", "/youtube/v3/commentThreads")


def _mp4(duration_sec: int) -> bytes:
    """MP4 minimal (ftyp, moov/mvhd, mdat) dont la durée est lue par l'analyse des vidéos de cm."""
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_sec * 1000) + bytes(80)
    return (box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd))
            + box(b"mdat", b"\x00" * 3000))


@asynccontextmanager
async def _client(session, user: User):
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
    monkeypatch.setattr("src.services.youtube_service.post_limiter", RateLimiter("rl:test-ytplaylists:", 1000, 86400))


@pytest.fixture
def google(monkeypatch):
    """YouTube simulé : envoi « resumable », videos.list / update / delete ; playlists de la chaîne (`playlists` :
    id → titre, lues 2 par page), playlists.insert, playlistItems.insert / delete (`items` : id → (playlist, vidéo)),
    commentThreads.insert (`comments` : (vidéo, texte)). `refuse` : chemin → (HTTP, raison) ; `calls` : appels de
    playlists et commentaires (méthode, chemin, params, corps)."""
    g = SimpleNamespace(videos={}, playlists={"PLautre00000000000001": "Concerts", "PLautre00000000000002": "Piano",
                                              "PLautre00000000000003": "Guitare"},
                        items={}, comments=[], calls=[], refuse={}, next=0, uploads=0)

    def refused(path: str):
        if path in g.refuse:
            code, reason = g.refuse[path]
            return httpx.Response(code, json={"error": {"errors": [{"reason": reason}]}})
        return None

    def extras(req: httpx.Request, path: str) -> httpx.Response:
        body = json.loads(req.content) if req.content else None
        params = dict(req.url.params)
        g.calls.append((req.method, path, params, body))
        if (r := refused(path)) is not None:
            return r
        g.next += 1
        if path == "/youtube/v3/playlists" and req.method == "GET":
            ids = list(g.playlists)
            start = int(params.get("pageToken") or 0)
            page = {"items": [{"id": i, "snippet": {"title": g.playlists[i]}} for i in ids[start:start + 2]]}
            if start + 2 < len(ids):
                page["nextPageToken"] = str(start + 2)
            return httpx.Response(200, json=page)
        if path == "/youtube/v3/playlists":
            pid = f"PLcreated{g.next:011d}"
            g.playlists[pid] = body["snippet"]["title"]
            return httpx.Response(200, json={"id": pid, **body})
        if path == "/youtube/v3/playlistItems" and req.method == "POST":
            pid = body["snippet"]["playlistId"]
            if pid not in g.playlists:
                return httpx.Response(404, json={"error": {"errors": [{"reason": "playlistNotFound"}]}})
            item = f"item{g.next}"
            g.items[item] = (pid, body["snippet"]["resourceId"]["videoId"])
            return httpx.Response(200, json={"id": item})
        if path == "/youtube/v3/playlistItems":
            if g.items.pop(params["id"], None) is None:
                return httpx.Response(404, json={"error": {"errors": [{"reason": "playlistItemNotFound"}]}})
            return httpx.Response(204)
        snippet = body["snippet"]
        g.comments.append((snippet["videoId"], snippet["topLevelComment"]["snippet"]["textOriginal"]))
        return httpx.Response(200, json={"id": f"Ugcomment{g.next}"})

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path in EXTRAS:
            return extras(req, path)
        if req.url.host == "upload.test":
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[1]})
        if path == "/upload/youtube/v3/videos":
            meta = json.loads(req.content)
            g.uploads += 1
            vid = f"vid{g.uploads}"
            g.videos[vid] = {**meta, "id": vid, "status": {**meta["status"], "uploadStatus": "processed"},
                             "contentDetails": {"contentRating": {}}}
            return httpx.Response(200, headers={"location": f"https://upload.test/session/{vid}"})
        body = json.loads(req.content) if req.content else None
        ids = [i for i in (req.url.params.get("id") or "").split(",") if i]
        if req.method == "GET":
            return httpx.Response(200, json={"items": [g.videos[i] for i in ids if i in g.videos]})
        vid = body["id"] if req.method == "PUT" else ids[0]
        if vid not in g.videos:
            return httpx.Response(404, json={"error": {"errors": [{"reason": "videoNotFound"}]}})
        if req.method == "DELETE":
            del g.videos[vid]
            g.items = {k: v for k, v in g.items.items() if v[1] != vid}
            return httpx.Response(204)
        g.videos[vid].update({k: v for k, v in body.items() if k != "id"})
        return httpx.Response(200, json=body)
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(handler))
    return g


async def _owner(db, scopes: str = yt.SCOPE_FORCE_SSL) -> tuple[User, YouTubeAccount]:
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    acc = YouTubeAccount(owner_user_id=u.id, connected_by_user_id=u.id, channel_id="UC123", title="Contes",
                         scopes=scopes, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50))
    db.add(acc)
    await db.commit()
    return u, acc


async def _post(db, u: User, acc: YouTubeAccount, options: dict | None = None) -> int:
    """Vidéo de 10 min publique dans 3 h, programmée (pas encore envoyée) ; rend l'id de sa cible."""
    data = _mp4(600)
    async with _client(db, u) as h:
        r = await h.post("/api/cm/posts", json={
            "title": "Hänsel et Gretel", "caption": "Conte de Grimm", "file_name": "conte.mp4",
            "video_size": len(data),
            "targets": [{"platform": "youtube", "account_id": acc.id,
                         "scheduled_at": (utcnow() + timedelta(hours=3)).isoformat() + "Z",
                         "options": {"privacy_status": "public", "made_for_kids": False, **(options or {})}}]})
        assert r.status_code == 200, r.text
        post_id = r.json()["post_id"]
        for i in range(0, len(data), 1024):
            assert (await h.put(f"/api/cm/posts/{post_id}/parts/{i // 1024}",
                                content=data[i:i + 1024])).status_code == 200
        assert (await h.post(f"/api/cm/posts/{post_id}/submit")).status_code == 200
    return (await db.execute(select(CmTarget.id).where(CmTarget.post_id == post_id))).scalar_one()


async def _send_ahead(db) -> None:
    """Envoi à l'avance des cibles éligibles, fichiers reçus et traités par YouTube, puis un passage."""
    await cm_jobs.upload_ahead(db)
    for yp in (await db.execute(select(YouTubePost).where(
            YouTubePost.status == yt_models.POST_QUEUED))).scalars().all():
        await youtube_jobs.process_post(db, yp)
        await youtube_jobs.poll_post(db, yp)
    await cm_jobs.upload_ahead(db)


async def _target(db, target_id: int) -> CmTarget:
    t = await db.get(CmTarget, target_id)
    await db.refresh(t)
    return t


async def _yp(db, t: CmTarget) -> YouTubePost:
    yp = await db.get(YouTubePost, t.youtube_post_id)
    await db.refresh(yp)
    return yp


async def _ahead(db, google, options: dict) -> tuple[User, CmTarget]:
    u, acc = await _owner(db)
    target_id = await _post(db, u, acc, options)
    await _send_ahead(db)
    return u, await _target(db, target_id)


async def _release(db, u: User, t: CmTarget) -> CmTarget:
    async with _client(db, u) as h:
        assert (await h.post(f"/api/cm/targets/{t.id}/publish-now")).status_code == 200
    await cm_jobs.dispatch_due(db)
    t = await _target(db, t.id)
    assert t.status == "PUBLISHED"
    return t


async def _patch(db, u: User, t: CmTarget, options: dict) -> httpx.Response:
    async with _client(db, u) as h:
        return await h.patch(f"/api/cm/targets/{t.id}", json={"options": options})


def _view(t: CmTarget) -> dict:
    return (t.options or {}).get("youtube_upload") or {}


def _sent(google, method: str, path: str) -> list:
    return [c for c in google.calls if c[0] == method and c[1] == path]


async def test_playlist_found_by_title_on_any_page_video_added_when_sent_ahead(pg_session, cmyt, google):
    google.playlists["PLcontes000000000001"] = CONTES
    u, t = await _ahead(pg_session, google, {"playlists": [{"title": CONTES}]})
    assert t.status == "SCHEDULED"
    assert len(_sent(google, "GET", "/youtube/v3/playlists")) == 2
    (_, _, params, body), = _sent(google, "POST", "/youtube/v3/playlistItems")
    assert params["part"] == "snippet" and body["snippet"] == {
        "playlistId": "PLcontes000000000001", "resourceId": {"kind": "youtube#video", "videoId": "vid1"}}
    assert not _sent(google, "POST", "/youtube/v3/playlists")
    yp = await _yp(pg_session, t)
    (item,) = google.items
    assert yp.playlist_items == {"PLcontes000000000001": item}
    assert _view(t)["playlists"] == [{"title": CONTES, "id": "PLcontes000000000001", "state": "added"}]
    google.calls.clear()
    await cm_jobs.upload_ahead(pg_session)
    await _release(pg_session, u, t)
    await cm_jobs.upload_ahead(pg_session)
    assert google.calls == []


async def test_playlist_by_id_without_reading_the_channel(pg_session, cmyt, google):
    _, t = await _ahead(pg_session, google, {"playlists": [{"id": "PLautre00000000000002"}]})
    assert [c[:2] for c in google.calls] == [("POST", "/youtube/v3/playlistItems")]
    assert _view(t)["playlists"] == [{"id": "PLautre00000000000002", "state": "added"}]


async def test_absent_playlist_created_once_for_two_videos(pg_session, cmyt, google):
    u, acc = await _owner(pg_session)
    first = await _post(pg_session, u, acc, {"playlists": [{"title": CONTES}]})
    second = await _post(pg_session, u, acc, {"playlists": [{"title": CONTES.upper()}]})
    await _send_ahead(pg_session)
    (_, _, params, body), = _sent(google, "POST", "/youtube/v3/playlists")
    assert params["part"] == "snippet,status"
    assert body["status"] == {"privacyStatus": "public"} and body["snippet"]["title"].casefold() == CONTES.casefold()
    created = next(pid for pid, title in google.playlists.items() if title == body["snippet"]["title"])
    assert sorted(google.items.values()) == [(created, "vid1"), (created, "vid2")]
    for target_id in (first, second):
        assert _view(await _target(pg_session, target_id))["playlists"][0]["id"] == created


async def test_list_changed_before_and_after_release(pg_session, cmyt, google):
    u, t = await _ahead(pg_session, google, {"playlists": [{"id": "PLautre00000000000001"}]})
    (first_item,) = google.items
    assert (await _patch(pg_session, u, t, {"playlists": [{"id": "PLautre00000000000002"}]})).status_code == 200
    google.calls.clear()
    await cm_jobs.upload_ahead(pg_session)
    assert [(c[0], c[2].get("id")) for c in google.calls] == [("DELETE", first_item), ("POST", None)]
    assert list(google.items.values()) == [("PLautre00000000000002", "vid1")]
    t = await _release(pg_session, u, t)
    r = await _patch(pg_session, u, t, {"playlists": [{"id": "PLautre00000000000002"}, {"title": "Guitare"}]})
    assert r.status_code == 200, r.text
    google.calls.clear()
    await cm_jobs.upload_ahead(pg_session)
    assert [c[:2] for c in google.calls] == [("GET", "/youtube/v3/playlists"), ("GET", "/youtube/v3/playlists"),
                                             ("POST", "/youtube/v3/playlistItems")]
    assert sorted(google.items.values()) == [("PLautre00000000000002", "vid1"), ("PLautre00000000000003", "vid1")]
    same = [{"id": "PLautre00000000000002"}, {"title": "Guitare"}, {"title": "Piano"}]
    assert (await _patch(pg_session, u, t, {"playlists": same})).status_code == 200
    google.calls.clear()
    await cm_jobs.upload_ahead(pg_session)
    assert [c[:2] for c in google.calls] == [("GET", "/youtube/v3/playlists"), ("GET", "/youtube/v3/playlists")]
    assert len(google.items) == 2
    assert (await _patch(pg_session, u, t, {"playlists": []})).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session, t.id)
    assert google.items == {} and (await _yp(pg_session, t)).playlist_items is None
    assert "playlists" not in _view(t) and t.status == "PUBLISHED"


async def test_more_than_five_playlists_refused(pg_session, cmyt, google):
    u, t = await _ahead(pg_session, google, {})
    r = await _patch(pg_session, u, t, {"playlists": [{"title": f"Liste {i}"} for i in range(6)]})
    assert r.status_code == 400 and r.json()["detail"] == "YouTube : 5 playlists au plus."


async def test_first_comment_posted_at_release_only_once(pg_session, cmyt, google):
    u, t = await _ahead(pg_session, google, {"first_comment": "La version courte est en Reels."})
    await cm_jobs.upload_ahead(pg_session)
    assert google.comments == [] and _view(await _target(pg_session, t.id))["first_comment"] == {"state": "pending"}
    t = await _release(pg_session, u, t)
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    assert google.comments == [("vid1", "La version courte est en Reels.")]
    t = await _target(pg_session, t.id)
    assert _view(t)["first_comment"] == {"state": "posted", "notice": youtube_playlists.PIN}
    assert _view(t)["first_comment_id"] == (await _yp(pg_session, t)).first_comment_id
    assert t.notice == "Épinglez-le dans YouTube Studio : l'API ne permet pas d'épingler."


async def test_comments_disabled_keeps_the_target_published(pg_session, cmyt, google):
    u, t = await _ahead(pg_session, google, {"first_comment": "Bonne écoute"})
    google.refuse["/youtube/v3/commentThreads"] = (403, "commentsDisabled")
    t = await _release(pg_session, u, t)
    await cm_jobs.upload_ahead(pg_session)
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session, t.id)
    assert len(_sent(google, "POST", "/youtube/v3/commentThreads")) == 1
    assert t.status == "PUBLISHED" and t.notice == youtube_playlists.COMMENTS_OFF
    assert _view(t)["first_comment"] == {"state": "refused", "notice": youtube_playlists.COMMENTS_OFF}


async def test_first_comment_frozen_after_release(pg_session, cmyt, google):
    u, t = await _ahead(pg_session, google, {"first_comment": "Bonne écoute"})
    assert (await _patch(pg_session, u, t, {"first_comment": "Bonne écoute à tous"})).status_code == 200
    t = await _release(pg_session, u, t)
    for value in ("Autre texte", None):
        r = await _patch(pg_session, u, t, {"first_comment": value})
        assert r.status_code == 409 and r.json()["detail"] == yt_adapter.FIRST_COMMENT_FROZEN
    assert (await _patch(pg_session, u, t, {"title": "Hänsel et Gretel (conte)"})).status_code == 200
    await cm_jobs.upload_ahead(pg_session)
    assert google.comments == [("vid1", "Bonne écoute à tous")]


async def test_nothing_sent_without_force_ssl(pg_session, cmyt, google):
    u, t = await _ahead(pg_session, google, {})
    t = await _release(pg_session, u, t)
    acc = await pg_session.get(YouTubeAccount, t.account_id)
    acc.scopes = yt.SCOPES
    await pg_session.commit()
    r = await _patch(pg_session, u, t, {"playlists": [{"title": CONTES}]})
    assert r.status_code == 409 and r.json()["detail"] == youtube_playlists.RECONNECT
    assert (await _patch(pg_session, u, t, {"first_comment": "Merci"})).status_code == 409
    t.options = {**t.options, "playlists": [{"title": CONTES}], "first_comment": "Merci"}
    await pg_session.commit()
    google.calls.clear()
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session, t.id)
    assert google.calls == [] and google.items == {}
    assert _view(t)["playlists"] == [{"title": CONTES, "state": "pending", "error": youtube_playlists.RECONNECT}]
    assert _view(t)["first_comment"] == {"state": "pending", "error": youtube_playlists.RECONNECT}


async def test_transient_error_retried_after_30_minutes(pg_session, cmyt, google):
    google.refuse["/youtube/v3/playlistItems"] = (403, "quotaExceeded")
    _, t = await _ahead(pg_session, google, {"playlists": [{"id": "PLautre00000000000001"}]})
    await cm_jobs.upload_ahead(pg_session)
    assert len(_sent(google, "POST", "/youtube/v3/playlistItems")) == 1
    t = await _target(pg_session, t.id)
    assert _view(t)["playlists"] == [{"id": "PLautre00000000000001", "state": "pending",
                                      "error": yt.ERROR_MESSAGES["quotaExceeded"]}]
    del google.refuse["/youtube/v3/playlistItems"]
    upload = {**_view(t), "playlists_retry_at": cm_diffusion.iso(utcnow() - timedelta(minutes=1))}
    t.options = {**t.options, "youtube_upload": upload}
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session, t.id)
    assert list(google.items.values()) == [("PLautre00000000000001", "vid1")]
    assert _view(t)["playlists"] == [{"id": "PLautre00000000000001", "state": "added"}]
    assert "playlists_retry_at" not in _view(t)


async def test_refused_playlist_not_retried(pg_session, cmyt, google):
    _, t = await _ahead(pg_session, google, {"playlists": [{"id": "PLsupprimee000000001"}]})
    await cm_jobs.upload_ahead(pg_session)
    assert len(_sent(google, "POST", "/youtube/v3/playlistItems")) == 1
    (entry,) = _view(await _target(pg_session, t.id))["playlists"]
    assert entry["state"] == "failed" and entry["error"]


async def _replace(db, u, post_id: int, data: bytes) -> httpx.Response:
    async with _client(db, u) as h:
        r = await h.put(f"/api/cm/posts/{post_id}/video", json={"video_size": len(data), "replace": True})
        assert r.status_code == 200, r.text
        for i in range(0, len(data), 1024):
            assert (await h.put(f"/api/cm/posts/{post_id}/video/parts/{i // 1024}",
                                content=data[i:i + 1024])).status_code == 200
        return await h.post(f"/api/cm/posts/{post_id}/video/complete")


async def test_playlists_set_again_after_the_video_is_replaced(pg_session, cmyt, google):
    u, t = await _ahead(pg_session, google, {"playlists": [{"title": CONTES}]})
    created = next(pid for pid, title in google.playlists.items() if title == CONTES)
    assert (await _replace(pg_session, u, t.post_id, _mp4(700))).status_code == 200
    assert "vid1" not in google.videos and google.items == {}
    await _send_ahead(pg_session)
    t = await _target(pg_session, t.id)
    assert list(google.items.values()) == [(created, "vid2")]
    assert len(_sent(google, "POST", "/youtube/v3/playlists")) == 1
    assert (await _yp(pg_session, t)).playlist_items == {created: next(iter(google.items))}
    assert _view(t)["playlists"] == [{"title": CONTES, "id": created, "state": "added"}]


async def test_publish_at_from_the_composer_never_moves_the_release(pg_session, cmyt, google):
    later = (utcnow() + timedelta(hours=9)).replace(microsecond=0)
    u, t = await _ahead(pg_session, google, {"publish_at": later.isoformat() + "Z"})
    assert t.options["publish_at"] == later.isoformat() + "Z"
    assert google.videos["vid1"]["status"]["publishAt"] == yt.rfc3339(t.scheduled_at)
    scheduled_at = t.scheduled_at
    other = (later + timedelta(days=1)).isoformat() + "Z"
    assert (await _patch(pg_session, u, t, {"publish_at": other})).status_code == 200
    google.calls.clear()
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session, t.id)
    assert google.calls == [] and t.scheduled_at == scheduled_at
    assert google.videos["vid1"]["status"]["publishAt"] == yt.rfc3339(scheduled_at)
    assert (await _yp(pg_session, t)).publish_at == scheduled_at
    t = await _release(pg_session, u, t)
    r = await _patch(pg_session, u, t, {"publish_at": later.isoformat() + "Z"})
    assert r.status_code == 409 and r.json()["detail"] == yt_adapter.DATE_FROZEN
    assert (await _patch(pg_session, u, t, {"privacy_status": "unlisted"})).status_code == 200
    assert "publish_at" not in (await _target(pg_session, t.id)).options


async def test_scheduled_choice_dropped_when_made_private_in_studio(pg_session, cmyt, google):
    u, t = await _ahead(pg_session, google, {"publish_at": (utcnow() + timedelta(hours=3)).isoformat() + "Z"})
    t = await _release(pg_session, u, t)
    google.videos["vid1"]["status"]["privacyStatus"] = "private"
    yp = await _yp(pg_session, t)
    yp.remote_read_at = utcnow() - timedelta(minutes=31)
    await pg_session.commit()
    await cm_jobs.upload_ahead(pg_session)
    t = await _target(pg_session, t.id)
    assert t.options["privacy_status"] == "private" and "publish_at" not in t.options
