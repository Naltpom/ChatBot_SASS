"""Téléchargement en tâche de fond du fichier d'une publication créée depuis une URL (cm/apps/content/posts/download.py) :
essais de démarrage, raisons d'échec, aucun fichier laissé, publication annulée pendant le transfert, signe de vie.
Vraie base jetable ; résolution DNS et serveur simulés (getaddrinfo et httpx.MockTransport), aucun réseau réel."""
import asyncio
import logging
import os
import socket
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmPost
from src.models.cm_post_download import CmPostDownload
from src.models.user import User
from src.services import cm_post_download as dl
from src.services import cm_post_receive as receive
from src.services import cm_service as cm
from src.services.safe_fetch import FetchError, FetchTimeout, HostNotFound, HttpError, ResponseRefused, Unreachable

HOST = "media.example.test"
URL = f"https://{HOST}/clip.mp4"
PUBLIC_IP = "93.184.216.34"
ACCEPT = dl.accept_for("video")
DATA = b"\x00\x00\x00\x18ftypisom" + bytes(500)
_REAL_ASYNC_CLIENT = httpx.AsyncClient


class Clock:
    """Horloge factice : n'avance que par les pauses entre deux essais (ou à la main)."""

    def __init__(self):
        self.now, self.pauses = 1000.0, []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.now += seconds


class Server:
    """Serveur simulé : une réponse (statut, en-têtes, corps) ou une exception httpx par requête, dans l'ordre ; la
    dernière sert ensuite à chaque requête."""

    def __init__(self, monkeypatch, *replies, ips=(PUBLIC_IP,)):
        self.replies, self.ips, self.requests = list(replies), ips, []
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
        reply = self.replies[min(len(self.requests), len(self.replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        status, headers, body = reply

        async def stream():
            yield body
        return httpx.Response(status, headers={"content-length": str(len(body)), **headers}, content=stream())


def _ok(body=DATA, content_type="video/mp4"):
    return 200, {"content-type": content_type}, body


@pytest.fixture
def media(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    return cm.media_dir()


@pytest.fixture
def factory(pg_engine):
    return async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)


async def _post(factory, media, path=None) -> tuple[int, str]:
    async with factory() as db:
        u = User(email="a@t.dev", name="a", hashed_password="x", is_active=True, email_verified=True)
        db.add(u)
        await db.flush()
        path = path or str(media / "abc123.part")
        post = CmPost(owner_user_id=u.id, user_id=u.id, title="Clair de lune", kind="video", video_size=0,
                      received_bytes=0, media_path=path, status="RECEIVING")
        db.add(post)
        await db.flush()
        old = utcnow() - timedelta(minutes=10)
        db.add(CmPostDownload(post_id=post.id, state="running", started_at=old, heartbeat_at=old, attempts=1))
        await db.commit()
        return post.id, path


async def _state(factory, post_id) -> CmPostDownload:
    async with factory() as db:
        return await db.get(CmPostDownload, post_id)


async def _run(factory, post_id, clock, url=URL, accept=ACCEPT, attempt=1):
    await dl.run(post_id, url, accept, attempt, session_factory=factory, sleep=clock.sleep, clock=clock)


def test_accept_for_each_kind():
    octet = ("application/octet-stream", "binary/octet-stream")
    assert dl.accept_for("video") == ("video/",) + octet
    assert dl.accept_for("image") == ("image/",) + octet
    assert dl.accept_for("story") == ("video/", "image/") + octet
    with pytest.raises(ValueError):
        dl.accept_for("text")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_two_503_then_200_is_done_in_three_attempts_under_30_s(monkeypatch, media, factory):
    post_id, path = await _post(factory, media)
    server = Server(monkeypatch, (503, {}, b""), (503, {}, b""), _ok())
    clock = Clock()
    await _run(factory, post_id, clock)
    row = await _state(factory, post_id)
    assert row.state == "done" and row.reason_code is None
    assert len(server.requests) == 3 and clock.pauses == [1, 2] and clock.now - 1000.0 < 30
    with open(path, "rb") as f:
        assert f.read() == DATA
    assert os.listdir(media) == [os.path.basename(path)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_permanent_connection_failure_is_unreachable(monkeypatch, media, factory):
    post_id, _ = await _post(factory, media)
    server = Server(monkeypatch, httpx.ConnectError("refused"))
    clock = Clock()
    await _run(factory, post_id, clock)
    row = await _state(factory, post_id)
    assert row.state == "failed" and row.reason_code == "download_failed:unreachable"
    assert len(server.requests) == 3 and os.listdir(media) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_timeout_leaves_no_file(monkeypatch, media, factory):
    post_id, _ = await _post(factory, media)
    Server(monkeypatch, httpx.ReadTimeout("slow"))
    await _run(factory, post_id, Clock())
    row = await _state(factory, post_id)
    assert row.state == "failed" and row.reason_code == "download_failed:timeout" and os.listdir(media) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_transfer_is_bounded_by_the_remaining_budget_and_late_errors_are_not_retried(monkeypatch, media,
                                                                                            factory):
    post_id, path = await _post(factory, media)
    clock = Clock()
    calls = []

    async def slow_download(url, dest, *, max_bytes, accept, timeout, connect_timeout):
        calls.append((url, dest, max_bytes, tuple(accept), timeout, connect_timeout))
        clock.now += 40
        raise FetchTimeout("délai dépassé")
    monkeypatch.setattr(dl, "download", slow_download)
    await _run(factory, post_id, clock)
    assert calls == [(URL, path, cm.max_upload_bytes(), ACCEPT, dl.DOWNLOAD_MAX_MIN * 60, dl.CONNECT_TIMEOUT_S)]
    assert (await _state(factory, post_id)).reason_code == "download_failed:timeout" and clock.pauses == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_second_start_is_bounded_by_the_budget_it_is_given(monkeypatch, media, factory):
    post_id, _ = await _post(factory, media)
    clock = Clock()
    timeouts = []

    async def slow_download(url, dest, *, max_bytes, accept, timeout, connect_timeout):
        timeouts.append(timeout)
        raise FetchTimeout("délai dépassé")
    monkeypatch.setattr(dl, "download", slow_download)
    await dl.run(post_id, URL, ACCEPT, 1, budget_s=270, session_factory=factory, sleep=clock.sleep, clock=clock)
    assert timeouts == [270, 269, 267] and (await _state(factory, post_id)).reason_code == "download_failed:timeout"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retries_stop_when_the_30_s_budget_is_spent(monkeypatch, media, factory):
    post_id, _ = await _post(factory, media)
    clock = Clock()
    timeouts = []

    async def stalled(url, dest, *, max_bytes, accept, timeout, connect_timeout):
        timeouts.append(timeout)
        clock.now += 15
        raise Unreachable("hôte injoignable")
    monkeypatch.setattr(dl, "download", stalled)
    await _run(factory, post_id, clock)
    assert timeouts == [900, 884] and clock.pauses == [1]
    assert (await _state(factory, post_id)).reason_code == "download_failed:unreachable"


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("reply, reason", [
    ((200, {"content-type": "video/mp4"}, bytes(1024 * 1024 + 1)), "download_failed:too_large"),
    (_ok(b"<html>YouTube</html>", "text/html; charset=utf-8"), "url_refused:content_type"),
    ((302, {"location": "https://www.dropbox.com/s/clip.mp4"}, b""), "url_refused:redirect"),
    ((404, {}, b""), "download_failed:http_404"),
    ((200, {"content-type": "video/mp4", "content-encoding": "gzip"}, DATA), "url_refused:content_encoding"),
])
async def test_refused_responses_give_their_reason_and_leave_no_file(monkeypatch, media, factory, reply, reason):
    monkeypatch.setattr(settings, "CM_MAX_UPLOAD_MB", 1)
    post_id, _ = await _post(factory, media)
    server = Server(monkeypatch, reply)
    await _run(factory, post_id, Clock())
    row = await _state(factory, post_id)
    assert row.state == "failed" and row.reason_code == reason
    assert len(server.requests) == 1 and os.listdir(media) == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("url, ips, reason", [
    ("https://127.0.0.1/clip.mp4", (PUBLIC_IP,), "url_refused:not_public"),
    (URL, ("10.0.0.7",), "url_refused:not_public"),
    (f"http://{HOST}/clip.mp4", (PUBLIC_IP,), "url_refused:scheme"),
    (f"https://user:pw@{HOST}/clip.mp4", (PUBLIC_IP,), "url_refused:credentials"),
])
async def test_refused_urls_never_connect(monkeypatch, media, factory, url, ips, reason):
    post_id, _ = await _post(factory, media)
    server = Server(monkeypatch, _ok(), ips=ips)
    await _run(factory, post_id, Clock(), url=url)
    assert (await _state(factory, post_id)).reason_code == reason
    assert server.requests == [] and os.listdir(media) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_cancelled_during_the_transfer_loses_its_file(monkeypatch, media, factory):
    post_id, path = await _post(factory, media)

    async def cancelled_meanwhile(url, dest, **kw):
        with open(dest, "wb") as f:
            f.write(DATA)
        async with factory() as db:
            await db.execute(update(CmPost).where(CmPost.id == post_id).values(status="CANCELLED"))
            await db.commit()
    monkeypatch.setattr(dl, "download", cancelled_meanwhile)
    await _run(factory, post_id, Clock())
    row = await _state(factory, post_id)
    assert row.state == "running" and row.reason_code is None and os.listdir(media) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_gone_before_the_start_downloads_nothing(monkeypatch, media, factory):
    post_id, _ = await _post(factory, media)
    async with factory() as db:
        await db.execute(update(CmPost).where(CmPost.id == post_id).values(status="CANCELLED"))
        await db.commit()
    server = Server(monkeypatch, _ok())
    await _run(factory, post_id, Clock())
    assert server.requests == [] and os.listdir(media) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_heartbeat_moves_during_the_transfer(monkeypatch, media, factory):
    monkeypatch.setattr(dl, "HEARTBEAT_S", 0.05)
    post_id, _ = await _post(factory, media)
    before = (await _state(factory, post_id)).heartbeat_at
    seen = []

    async def long_transfer(url, dest, **kw):
        await asyncio.sleep(0.4)
        seen.append((await _state(factory, post_id)).heartbeat_at)
        with open(dest, "wb") as f:
            f.write(DATA)
    monkeypatch.setattr(dl, "download", long_transfer)
    await _run(factory, post_id, Clock())
    assert seen[0] > before + timedelta(minutes=9)
    assert (await _state(factory, post_id)).state == "done"


def test_reason_codes_follow_the_download_errors():
    assert dl.reason_code(HostNotFound("Hôte introuvable")) == "url_refused:unresolvable"
    assert dl.reason_code(ResponseRefused("x", reason="content_encoding")) == "url_refused:content_encoding"
    assert dl.reason_code(ResponseRefused("x", reason="too_large")) == "download_failed:too_large"
    assert dl.reason_code(HttpError(503)) == "download_failed:http_503"
    assert dl.reason_code(FetchError("x", reason="disk")) == "download_failed:disk"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unexpected_error_fails_without_file_and_logs_only_the_post(monkeypatch, media, factory, caplog):
    post_id, _ = await _post(factory, media)

    async def broken(url, dest, **kw):
        with open(dest, "wb") as f:
            f.write(DATA)
        raise RuntimeError(url)
    monkeypatch.setattr(dl, "download", broken)
    with caplog.at_level(logging.ERROR, logger=dl.logger.name):
        await _run(factory, post_id, Clock())
    row = await _state(factory, post_id)
    assert row.state == "failed" and row.reason_code == "download_failed:unreachable" and os.listdir(media) == []
    records = [r for r in caplog.records if r.name == dl.logger.name]
    assert len(records) == 1 and str(post_id) in records[0].getMessage() and "RuntimeError" in records[0].getMessage()
    assert records[0].exc_info is None and HOST not in caplog.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_heartbeat_of_a_previous_attempt_does_not_move_the_next_one(monkeypatch, media, factory):
    monkeypatch.setattr(dl, "HEARTBEAT_S", 0.01)
    post_id, _ = await _post(factory, media)
    before = await _state(factory, post_id)
    async with factory() as db:
        await db.execute(update(CmPostDownload).where(CmPostDownload.post_id == post_id).values(attempts=2))
        await db.commit()

    async def beat_for(attempt: int) -> None:
        beat = asyncio.create_task(dl._heartbeat(post_id, attempt, factory))
        await asyncio.sleep(0.2)
        beat.cancel()
        with pytest.raises(asyncio.CancelledError):
            await beat
    await beat_for(1)
    assert (await _state(factory, post_id)).heartbeat_at == before.heartbeat_at
    await beat_for(2)
    assert (await _state(factory, post_id)).heartbeat_at > before.heartbeat_at


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_late_transfer_of_a_previous_attempt_writes_nothing(monkeypatch, media, factory):
    post_id, path = await _post(factory, media)
    before = await _state(factory, post_id)

    async def overtaken(url, dest, **kw):
        async with factory() as db:
            await db.execute(update(CmPostDownload).where(CmPostDownload.post_id == post_id).values(attempts=2))
            await db.commit()
        with open(dest, "wb") as f:
            f.write(DATA)
    monkeypatch.setattr(dl, "download", overtaken)
    await _run(factory, post_id, Clock(), attempt=1)
    row = await _state(factory, post_id)
    assert row.attempts == 2 and row.state == "running" and row.reason_code is None
    assert row.heartbeat_at == before.heartbeat_at and os.listdir(media) == [os.path.basename(path)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_dropped_during_the_transfer_loses_its_file(monkeypatch, media, factory):
    post_id, _ = await _post(factory, media)

    async def dropped_meanwhile(url, dest, **kw):
        async with factory() as db:
            await receive.drop(db, await db.get(CmPost, post_id))
            await db.commit()
        with open(dest, "wb") as f:
            f.write(DATA)
    monkeypatch.setattr(dl, "download", dropped_meanwhile)
    await _run(factory, post_id, Clock())
    assert os.listdir(media) == [] and await _state(factory, post_id) is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unwritable_folder_is_a_disk_failure_and_leaves_nothing(monkeypatch, media, factory, tmp_path):
    missing = tmp_path / "absent"
    post_id, _ = await _post(factory, media, path=str(missing / "abc123.part"))
    server = Server(monkeypatch, _ok())
    await _run(factory, post_id, Clock())
    row = await _state(factory, post_id)
    assert row.state == "failed" and row.reason_code == "download_failed:disk"
    assert len(server.requests) == 1 and not missing.exists() and os.listdir(media) == []
