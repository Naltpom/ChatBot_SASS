"""Publication depuis l'adresse d'un fichier par POST /posts (`media_url`) : vidéo, image et story téléchargées puis
programmées ; adresses refusées sans connexion ; refus au téléchargement (adresse privée à la résolution,
redirection, page HTML, fichier trop gros, fichier refusé par une plateforme) qui annulent la publication avec la
raison ; arrêt de la tâche (redémarrage) annulé en `download_failed:timeout` par le ménage ; ménage de Chain sans
effet sur un import direct ; adresse jamais journalisée. Vraie base jetable ; résolution DNS et serveur simulés
(getaddrinfo et httpx.MockTransport), aucun réseau réel."""
import asyncio
import io
import logging
import os
import socket
import struct
from datetime import timedelta

import httpx
import pytest
import pytest_asyncio
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import POST_CANCELLED, POST_READY, T_DRAFT, T_FAILED, T_SCHEDULED, CmPost, CmTarget, InstagramAccount
from src.models.cm_post_download import CmPostDownload
from src.models.user import User
from src.services import cm_jobs
from src.services import cm_post_receive as receive
from src.services import cm_service as cm
from src.services import instagram_service as ig
from src.services.crypto import encrypt_secret

HOST = "media.example.test"
URL = f"https://{HOST}/dossier/clip.mp4?jeton=secret-du-lien"
PUBLIC_IP = "93.184.216.34"
_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _mp4(duration_ms: int = 20_000) -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_ms) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 80), (200, 30, 90)).save(buf, "JPEG")
    return buf.getvalue()


class Server:
    """Serveur simulé : la même réponse (statut, en-têtes, corps) à chaque requête vers HOST, résolu en `ips`."""

    def __init__(self, monkeypatch, reply, ips=(PUBLIC_IP,)):
        self.reply, self.ips, self.requests = reply, ips, []
        monkeypatch.setattr(httpx, "AsyncClient",
                            lambda *a, **k: _REAL_ASYNC_CLIENT(*a, transport=httpx.MockTransport(self.handle), **k))
        loop = asyncio.get_running_loop()
        real = loop.getaddrinfo

        async def getaddrinfo(host, port, *a, **k):
            if host != HOST:
                return await real(host, port, *a, **k)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in self.ips]
        monkeypatch.setattr(loop, "getaddrinfo", getaddrinfo)

    async def handle(self, request):
        self.requests.append(request)
        status, headers, body = self.reply

        async def stream():
            yield body
        return httpx.Response(status, headers={"content-length": str(len(body)), **headers}, content=stream())


class Transfers:
    """Départs notés par POST /posts, joués à la demande par le vrai `cm_post_receive.run_direct`."""

    def __init__(self, monkeypatch, factory):
        self.calls, self.factory = [], factory
        monkeypatch.setattr(receive, "start_direct", lambda *call: self.calls.append(call))

    async def play(self):
        async def no_pause(seconds):
            return None
        calls, self.calls = self.calls, []
        for post_id, url, kind in calls:
            await receive.run_direct(post_id, url, kind, session_factory=self.factory, sleep=no_pause)


@pytest_asyncio.fixture
async def env(pg_session, pg_engine, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_ID", "990001")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", "ig-secret")
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)

    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    try:
        yield Transfers(monkeypatch, async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    finally:
        app.dependency_overrides.pop(get_db, None)


async def _owner(db) -> tuple[User, InstagramAccount]:
    u = User(email="a@t.dev", name="a", hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    acc = InstagramAccount(owner_user_id=u.id, mode="api", ig_user_id="17841400000000001", username="ghosthands",
                           scopes=ig.SCOPES, access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.commit()
    return u, acc


def _http(user: User) -> httpx.AsyncClient:
    c = _REAL_ASYNC_CLIENT(transport=httpx.ASGITransport(app=app), base_url="http://test")
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


def _body(acc_id: int, url: str = URL, kind: str = "video", when: str | None = None, **kw) -> dict:
    return {"title": "Clair de lune", "caption": "Debussy", "kind": kind, "media_url": url,
            "targets": [{"platform": "instagram", "account_id": acc_id, "scheduled_at": when,
                         "options": {"caption": "Légende Instagram #piano"}}], **kw}


async def _create(h, body: dict) -> int:
    r = await h.post("/api/cm/posts", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["download"] == {"state": "running", "reason_code": None}
    return r.json()["post_id"]


async def _post(db, pid: int) -> CmPost:
    return await db.get(CmPost, pid, populate_existing=True)


async def _targets(db, pid: int) -> list[CmTarget]:
    return list((await db.execute(select(CmTarget).where(CmTarget.post_id == pid)
                                  .execution_options(populate_existing=True))).scalars())


def _media_files() -> list[str]:
    folder = settings.CM_MEDIA_DIR
    return sorted(f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))) \
        if os.path.isdir(folder) else []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("kind, reply", [
    ("video", (200, {"content-type": "video/mp4"}, _mp4())),
    ("image", (200, {"content-type": "image/jpeg"}, _jpeg())),
    ("story", (200, {"content-type": "application/octet-stream"}, _mp4(10_000))),
])
async def test_file_from_an_address_is_downloaded_then_scheduled(pg_session, env, monkeypatch, caplog, kind, reply):
    caplog.set_level(logging.DEBUG)
    u, acc = await _owner(pg_session)
    server = Server(monkeypatch, reply)
    when = (utcnow() + timedelta(days=1)).replace(microsecond=0).isoformat() + "Z"
    async with _http(u) as h:
        pid = await _create(h, _body(acc.id, kind=kind, when=when, ref="agent/clip-1"))
        r = await h.get(f"/api/cm/posts/{pid}")
        assert r.json()["status"] == "RECEIVING" and r.json()["download"]["state"] == "running"
        assert [t["status"] for t in r.json()["targets"]] == [T_DRAFT]
        assert server.requests == []
        await env.play()
        r = await h.get(f"/api/cm/posts/{pid}")
    out = r.json()
    assert out["status"] == POST_READY and out["kind"] == kind and out["ref"] == "agent/clip-1"
    assert out["download"] == {"state": "done", "reason_code": None}
    [t] = out["targets"]
    assert t["status"] == T_SCHEDULED and t["scheduled_at"].startswith(when[:16])
    assert t["options"]["caption"] == "Légende Instagram #piano"
    assert len(server.requests) == 1
    assert "secret-du-lien" not in caplog.text and HOST not in caplog.text


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("url, reason", [
    (f"http://{HOST}/clip.mp4", "url_refused:scheme"),
    ("https://10.0.0.1/clip.mp4", "url_refused:not_public"),
    ("https://127.0.0.1/clip.mp4", "url_refused:not_public"),
    ("https://169.254.169.254/latest/meta-data", "url_refused:not_public"),
    (f"https://user:pw@{HOST}/clip.mp4", "url_refused:credentials"),
])
async def test_refused_address_is_refused_at_once_without_any_connection(pg_session, env, monkeypatch, url, reason):
    u, acc = await _owner(pg_session)
    server = Server(monkeypatch, (200, {"content-type": "video/mp4"}, _mp4()))
    async with _http(u) as h:
        r = await h.post("/api/cm/posts", json=_body(acc.id, url=url))
    assert r.status_code == 400 and r.json()["detail"]["code"] == reason
    assert server.requests == [] and env.calls == []
    assert (await pg_session.execute(select(CmPost.id))).first() is None


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("reply, ips, reason", [
    ((200, {"content-type": "video/mp4"}, _mp4()), ("10.0.0.7",), "url_refused:not_public"),
    ((302, {"location": "https://www.dropbox.com/s/clip.mp4"}, b""), (PUBLIC_IP,), "url_refused:redirect"),
    ((200, {"content-type": "text/html; charset=utf-8"}, b"<html>page</html>"), (PUBLIC_IP,),
     "url_refused:content_type"),
    ((200, {"content-type": "video/mp4"}, bytes(1024 * 1024 + 1)), (PUBLIC_IP,), "download_failed:too_large"),
    ((404, {}, b""), (PUBLIC_IP,), "download_failed:http_404"),
])
async def test_download_failure_cancels_the_post_with_its_reason(pg_session, env, monkeypatch, reply, ips, reason):
    monkeypatch.setattr(settings, "CM_MAX_UPLOAD_MB", 1)
    u, acc = await _owner(pg_session)
    Server(monkeypatch, reply, ips=ips)
    async with _http(u) as h:
        pid = await _create(h, _body(acc.id))
        await env.play()
        out = (await h.get(f"/api/cm/posts/{pid}")).json()
    assert out["status"] == POST_CANCELLED and out["download"] == {"state": "failed", "reason_code": reason}
    [t] = out["targets"]
    assert t["status"] == T_FAILED and t["fail_reason"] == reason and reason in t["error_message"]
    post = await _post(pg_session, pid)
    assert post.media_path is None and _media_files() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_file_refused_by_the_platform_cancels_the_post(pg_session, env, monkeypatch):
    u, acc = await _owner(pg_session)
    Server(monkeypatch, (200, {"content-type": "application/octet-stream"}, b"pas une video" * 100))
    async with _http(u) as h:
        pid = await _create(h, _body(acc.id))
        await env.play()
        out = (await h.get(f"/api/cm/posts/{pid}")).json()
    assert out["status"] == POST_CANCELLED
    [t] = out["targets"]
    assert t["status"] == T_FAILED and t["error_message"]
    assert _media_files() == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [{"video_size": 1000}, {"asset_id": 1}, {"variant_of": 1},
                                   {"items": [{"file_name": "a.jpg", "size": 10}]}, {"kind": "carousel"},
                                   {"kind": "text"}, {"kind": "audio"}])
async def test_media_url_is_the_only_source_of_a_single_file(pg_session, env, monkeypatch, extra):
    u, acc = await _owner(pg_session)
    server = Server(monkeypatch, (200, {"content-type": "video/mp4"}, _mp4()))
    async with _http(u) as h:
        r = await h.post("/api/cm/posts", json={**_body(acc.id), **extra})
    assert r.status_code == 400, r.text
    assert server.requests == [] and env.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_concurrent_imports_share_the_receiving_limit(pg_session, env, monkeypatch):
    u, acc = await _owner(pg_session)
    Server(monkeypatch, (200, {"content-type": "video/mp4"}, _mp4()))
    async with _http(u) as h:
        for _ in range(receive.MAX_RECEIVING):
            await _create(h, _body(acc.id))
        r = await h.post("/api/cm/posts", json=_body(acc.id))
    assert r.status_code == 429 and len(env.calls) == receive.MAX_RECEIVING


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_lost_task_is_cancelled_as_timeout_and_chain_cleanup_leaves_it(pg_session, env, monkeypatch):
    u, acc = await _owner(pg_session)
    async with _http(u) as h:
        lost, alive, long_run = [await _create(h, _body(acc.id)) for _ in range(3)]
    env.calls.clear()
    now = utcnow()
    await pg_session.execute(update(CmPostDownload).where(CmPostDownload.post_id == lost).values(
        heartbeat_at=now - timedelta(minutes=3)))
    await pg_session.execute(update(CmPostDownload).where(CmPostDownload.post_id == long_run).values(
        started_at=now - timedelta(minutes=18), heartbeat_at=now - timedelta(seconds=10)))
    await pg_session.commit()

    assert await receive.drop_orphans(pg_session, now + timedelta(hours=1)) == 0
    assert {p.status for p in [await _post(pg_session, pid) for pid in (lost, alive, long_run)]} == {"RECEIVING"}

    await cm_jobs.direct_downloads(pg_session)
    for pid in (lost, long_run):
        post = await _post(pg_session, pid)
        assert post.status == POST_CANCELLED and post.media_path is None
        [t] = await _targets(pg_session, pid)
        assert (t.status, t.fail_reason) == (T_FAILED, "download_failed:timeout")
        row = await pg_session.get(CmPostDownload, pid, populate_existing=True)
        assert (row.state, row.reason_code) == ("failed", "download_failed:timeout")
    assert (await _post(pg_session, alive)).status == "RECEIVING"
    assert [t.status for t in await _targets(pg_session, alive)] == [T_DRAFT]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_download_finished_but_not_scheduled_is_scheduled_by_the_cleanup(pg_session, env):
    u, acc = await _owner(pg_session)
    async with _http(u) as h:
        pid = await _create(h, _body(acc.id))
    post = await _post(pg_session, pid)
    with open(post.media_path, "wb") as f:
        f.write(_mp4())
    await pg_session.execute(update(CmPostDownload).where(CmPostDownload.post_id == pid).values(
        state="done", heartbeat_at=utcnow() - timedelta(minutes=3)))
    await pg_session.commit()
    await cm_jobs.direct_downloads(pg_session)
    assert (await _post(pg_session, pid)).status == POST_READY
    assert [t.status for t in await _targets(pg_session, pid)] == [T_SCHEDULED]
    assert cm.has_file((await _post(pg_session, pid)).media_path)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_whose_end_raises_does_not_block_the_cleanup_and_is_cancelled_in_the_end(
        pg_session, env, monkeypatch, caplog):
    u, acc = await _owner(pg_session)
    tenant = receive.Tenant(None, u.id, None)
    async with _http(u) as h:
        broken, lost = [await _create(h, _body(acc.id)) for _ in range(2)]
    env.calls.clear()
    with open((await _post(pg_session, broken)).media_path, "wb") as f:
        f.write(_mp4())
    now = utcnow()
    await pg_session.execute(update(CmPostDownload).where(CmPostDownload.post_id == broken).values(
        state="done", started_at=now - timedelta(minutes=5), heartbeat_at=now - timedelta(minutes=3)))
    await pg_session.execute(update(CmPostDownload).where(CmPostDownload.post_id == lost).values(
        heartbeat_at=now - timedelta(minutes=3)))
    await pg_session.commit()

    async def store_down(*a, **k):
        raise RuntimeError("magasin injoignable")
    monkeypatch.setattr(receive.cm_post_store, "store_post_files", store_down)
    caplog.set_level(logging.ERROR)

    await cm_jobs.direct_downloads(pg_session)
    assert (await _post(pg_session, broken)).status == "RECEIVING"
    assert cm.has_file((await _post(pg_session, broken)).media_path)
    lost_post = await _post(pg_session, lost)
    assert lost_post.status == POST_CANCELLED
    assert [t.fail_reason for t in await _targets(pg_session, lost)] == ["download_failed:timeout"]
    assert "RuntimeError" in caplog.text and HOST not in caplog.text and "magasin injoignable" not in caplog.text

    await receive.settle_direct(pg_session, now + receive.SETTLE_MAX)
    post = await _post(pg_session, broken)
    assert post.status == POST_CANCELLED and post.media_path is None
    [t] = await _targets(pg_session, broken)
    assert (t.status, t.fail_reason) == (T_FAILED, receive.UNKNOWN_FAILURE)
    row = await pg_session.get(CmPostDownload, broken, populate_existing=True)
    assert (row.state, row.reason_code) == ("failed", receive.UNKNOWN_FAILURE)
    assert await receive.receiving_count(pg_session, tenant) == 0
