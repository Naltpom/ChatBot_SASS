import shutil
import subprocess
from pathlib import Path
import httpx
import pytest
from sqlalchemy import select
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.cm_podcast import CmPodcastEpisode
from src.models.user import User, UserApp
from src.services import cm_jobs
from src.services import cm_podcast as pod
from src.services import cm_service as cm


SERVICE = "svc-podcast-episodes-token"


SHOW = {"title": "Contes d'automne", "description": "Les contes de Grimm, lus en entier.", "author": "Chapote",
        "owner_email": "podcast@chapote.test", "categories": [["Kids & Family", "Stories for Kids"]]}


SLUG = "podcast:@contes-d-automne"


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "owner@t.dev")
    monkeypatch.setattr(cm, "PART_SIZE", 256 * 1024)
    started: list[int] = []
    monkeypatch.setattr(pod, "start_processing", lambda eid: started.append(eid))
    monkeypatch.setattr(cm_jobs, "launch", lambda tid: None)
    yield pg_session, started
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email) -> int:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    uid = u.id
    db.add(UserApp(user_id=uid, app="cm"))
    await db.commit()
    return uid


def _client(user: int | None = None, *, token: str | None = None, ua: str | None = None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": "cm"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if ua:
        headers["User-Agent"] = ua
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user))
    return c


def _media(tmp: Path, name: str, *, seconds=3, video=False) -> bytes:
    """Son de test : sinusoïde (et image noire pour une vidéo), généré par ffmpeg ; AAC pour un nom en .m4a."""
    out = tmp / name
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    if video:
        cmd += ["-f", "lavfi", "-i", f"color=c=black:s=320x240:d={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest"]
    elif name.endswith(".m4a"):
        cmd += ["-c:a", "aac", "-b:a", "128k"]
    else:
        cmd += ["-c:a", "libmp3lame", "-b:a", "128k"]
    subprocess.run(cmd + [str(out)], check=True)
    return out.read_bytes()


async def _submitted(c: httpx.AsyncClient, data: bytes, name: str, targets: list, *, kind="audio") -> dict:
    """Publication envoyée par morceaux puis validée (comme le site) ; rend la publication."""
    r = await c.post("/api/cm/posts", json={"title": "Le roi grenouille", "caption": "Un conte.", "kind": kind,
                                            "file_name": name, "video_size": len(data), "targets": targets})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    for i in range(r.json()["part_count"]):
        assert (await c.put(f"/api/cm/posts/{pid}/parts/{i}",
                            content=data[i * cm.PART_SIZE:(i + 1) * cm.PART_SIZE])).status_code == 200
    r = await c.post(f"/api/cm/posts/{pid}/submit")
    assert r.status_code == 200, r.text
    return r.json()


async def _publish(db, c: httpx.AsyncClient, data: bytes, name: str) -> dict:
    """Publication d'un son avec l'émission pour seule cible, envoyée à son heure : rend l'épisode (son en préparation)."""
    out = await _submitted(c, data, name, [{"platform": "podcast", "account": SLUG}])
    tid = out["targets"][0]["id"]
    await cm_jobs.dispatch_target(db, tid)
    eid = (await db.execute(select(CmPodcastEpisode.id).where(CmPodcastEpisode.target_id == tid))).scalar_one()
    return (await c.get(f"/api/cm/podcasts/episodes/{eid}")).json()


async def _episodes(db) -> list[CmPodcastEpisode]:
    rows = list((await db.execute(select(CmPodcastEpisode).order_by(CmPodcastEpisode.id))).scalars().all())
    for ep in rows:
        await db.refresh(ep)
    return rows
