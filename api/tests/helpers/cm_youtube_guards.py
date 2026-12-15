import json
import struct
from contextlib import asynccontextmanager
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
from src.models.cm import CmTarget
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.routers import youtube as youtube_router
from src.services import (
    cm_jobs,
    cm_service,
    youtube_jobs,
)
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret
from src.services.rate_limit import RateLimiter


FULL = "snippet,status,recordingDetails,paidProductPlacementDetails,contentDetails"


def _mp4(duration_sec: int, pad: int = 3000) -> bytes:
    """MP4 minimal (ftyp, moov/mvhd, mdat) dont la durée est lue par l'analyse des vidéos de cm."""
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_sec * 1000) + bytes(80)
    return (box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd))
            + box(b"mdat", b"\x00" * pad))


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
    monkeypatch.setattr(youtube_router, "post_limiter", RateLimiter("rl:test-ytguards:", 1000, 86400))


@pytest.fixture
def google(monkeypatch):
    """YouTube simulé : envoi « resumable » (`uploads` : corps reçus), videos.list (`hide_list` : liste vide une
    fois), videos.update, videos.delete (`refuse_delete` : 500). `calls` : (méthode, partie, ids, corps) de l'API de
    données ; `on_put` : coroutine appelée pendant un videos.update."""
    g = SimpleNamespace(videos={}, inserted=0, uploads=[], calls=[], hide_list=False, refuse_delete=False,
                        on_put=None)

    async def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.url.host == "upload.test":
            g.uploads.append(req.content)
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[1]})
        if path == "/upload/youtube/v3/videos":
            meta = json.loads(req.content)
            g.inserted += 1
            vid = f"vid{g.inserted}"
            g.videos[vid] = {**meta, "id": vid, "status": {**meta["status"], "uploadStatus": "processed"},
                             "contentDetails": {"contentRating": {}}}
            return httpx.Response(200, headers={"location": f"https://upload.test/session/{vid}"})
        body = json.loads(req.content) if req.content else None
        ids = [i for i in (req.url.params.get("id") or "").split(",") if i]
        g.calls.append((req.method, req.url.params.get("part"), ids, body))
        if req.method == "GET":
            if g.hide_list and req.url.params.get("part") == FULL:
                g.hide_list = False
                return httpx.Response(200, json={"items": []})
            return httpx.Response(200, json={"items": [g.videos[i] for i in ids if i in g.videos]})
        vid = body["id"] if req.method == "PUT" else ids[0]
        if req.method == "DELETE" and g.refuse_delete:
            return httpx.Response(500, json={"error": {"errors": [{"reason": "backendError"}]}})
        if vid not in g.videos:
            return httpx.Response(404, json={"error": {"errors": [{"reason": "videoNotFound"}]}})
        if req.method == "DELETE":
            del g.videos[vid]
            return httpx.Response(204)
        if g.on_put is not None:
            await g.on_put()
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


async def _post(db, u: User, acc: YouTubeAccount, duration: int = 600, privacy: str = "public",
                ahead: timedelta = timedelta(hours=3)) -> int:
    """Post d'une vidéo programmée sur la chaîne ; rend son id."""
    data = _mp4(duration)
    async with _client(db, u) as h:
        r = await h.post("/api/cm/posts", json={
            "title": "Clair de lune", "caption": "Debussy au piano", "file_name": "clip.mp4", "video_size": len(data),
            "targets": [{"platform": "youtube", "account_id": acc.id,
                         "scheduled_at": (utcnow() + ahead).isoformat() + "Z",
                         "options": {"privacy_status": privacy, "made_for_kids": False}}]})
        assert r.status_code == 200, r.text
        post_id = r.json()["post_id"]
        for i in range(0, len(data), 1024):
            part = await h.put(f"/api/cm/posts/{post_id}/parts/{i // 1024}", content=data[i:i + 1024])
            assert part.status_code == 200, part.text
        assert (await h.post(f"/api/cm/posts/{post_id}/submit")).status_code == 200
    return post_id


async def _target(db, post_id: int | None = None) -> CmTarget:
    q = select(CmTarget) if post_id is None else select(CmTarget).where(CmTarget.post_id == post_id)
    t = (await db.execute(q)).scalars().one()
    await db.refresh(t)
    return t


async def _uploads(db) -> list[YouTubePost]:
    rows = list((await db.execute(select(YouTubePost).order_by(YouTubePost.id))).scalars().all())
    for yp in rows:
        await db.refresh(yp)
    return rows


async def _ahead(db, google) -> tuple[User, YouTubeAccount, CmTarget, YouTubePost]:
    """Vidéo de 10 min publique dans 3 h, envoyée à l'avance et traitée par YouTube."""
    u, acc = await _owner(db)
    await _post(db, u, acc)
    await cm_jobs.upload_ahead(db)
    yp, = await _uploads(db)
    await youtube_jobs.process_post(db, yp)
    await youtube_jobs.poll_post(db, yp)
    await cm_jobs.upload_ahead(db)
    google.calls.clear()
    return u, acc, await _target(db), yp


async def _due_in(db, t: CmTarget, yp: YouTubePost, delta: timedelta) -> None:
    when = utcnow() + delta
    await db.execute(update(CmTarget).where(CmTarget.id == t.id).values(scheduled_at=when))
    await db.execute(update(YouTubePost).where(YouTubePost.id == yp.id).values(publish_at=when))
    await db.commit()


def _methods(google) -> list[str]:
    return [c[0] for c in google.calls]


async def _refuse(db) -> str:
    return "Droit retiré."


async def _not_scheduled(db, platform: str) -> bool:
    return platform != "youtube"
