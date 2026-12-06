"""services/safe_fetch : download, fichier distant écrit en flux sur le disque. Résolution DNS et serveur simulés
(getaddrinfo et httpx.MockTransport), aucun réseau réel."""
import asyncio
import contextlib
import errno
import gzip
import os
import socket

import httpx
import pytest

from src.services import safe_fetch

PUBLIC_IP = "93.184.216.34"
URL = "https://media.example.test/clip.mp4"
ACCEPT = ("video/", "image/")
_REAL_ASYNC_CLIENT = httpx.AsyncClient


class Server:
    """Serveur simulé : compte les résolutions DNS, les requêtes et les morceaux de corps servis."""

    def __init__(self, monkeypatch, status=200, headers=None, chunks=(b"abc",), ips=(PUBLIC_IP,), delay=0.0,
                 dns_error=None):
        self.status, self.chunks, self.ips, self.delay, self.dns_error = status, chunks, ips, delay, dns_error
        self.headers = {"content-type": "video/mp4"} if headers is None else headers
        self.lookups, self.requests, self.served = [], [], 0
        monkeypatch.setattr(safe_fetch.fetch.httpx, "AsyncClient",
                            lambda *a, **k: _REAL_ASYNC_CLIENT(*a, transport=httpx.MockTransport(self.handle), **k))
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", self.getaddrinfo)

    async def getaddrinfo(self, host, port, *a, **k):
        self.lookups.append(host)
        if self.dns_error is not None:
            raise self.dns_error
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in self.ips]

    async def body(self):
        for chunk in self.chunks:
            self.served += 1
            if self.delay:
                await asyncio.sleep(self.delay)
            yield chunk

    async def handle(self, request):
        self.requests.append(request)
        return httpx.Response(self.status, headers=self.headers, content=self.body())


def _files(folder):
    return sorted(os.listdir(folder))


async def _refused(tmp_path, url, cls, reason, **kw):
    with pytest.raises(cls) as e:
        await safe_fetch.download(url, tmp_path / "clip.mp4", 1000, ACCEPT, **kw)
    assert e.value.reason == reason
    assert _files(tmp_path) == []
    return e.value


@pytest.mark.asyncio
async def test_success_writes_whole_file_atomically_and_returns_size_and_type(monkeypatch, tmp_path):
    server = Server(monkeypatch, headers={"content-type": "Video/MP4; codecs=avc1"}, chunks=(b"a" * 400, b"b" * 600))
    renames = []
    real_replace = os.replace

    def spy_replace(src, dst):
        renames.append((os.path.dirname(src), os.path.basename(src), str(dst), os.path.getsize(src)))
        return real_replace(src, dst)

    monkeypatch.setattr(safe_fetch.files.os, "replace", spy_replace)
    out = await safe_fetch.download(URL, tmp_path / "clip.mp4", 1000, ACCEPT)
    assert out == safe_fetch.Downloaded(size=1000, content_type="video/mp4")
    assert (tmp_path / "clip.mp4").read_bytes() == b"a" * 400 + b"b" * 600
    assert _files(tmp_path) == ["clip.mp4"]
    assert len(renames) == 1
    folder, name, dst, size = renames[0]
    assert folder == str(tmp_path) and name.endswith(".part") and dst == str(tmp_path / "clip.mp4") and size == 1000
    request = server.requests[0]
    assert request.url.host == PUBLIC_IP and request.headers["host"] == "media.example.test"
    assert request.extensions["sni_hostname"] == "media.example.test"
    assert server.lookups == ["media.example.test"]


@pytest.mark.asyncio
async def test_exact_type_in_accept_is_matched_whole(monkeypatch, tmp_path):
    Server(monkeypatch, headers={"content-type": "application/pdf"})
    out = await safe_fetch.download(URL, tmp_path / "doc.pdf", 1000, ("application/pdf",))
    assert out.content_type == "application/pdf"
    Server(monkeypatch, headers={"content-type": "application/pdfx"})
    with pytest.raises(safe_fetch.ResponseRefused) as e:
        await safe_fetch.download(URL, tmp_path / "doc2.pdf", 1000, ("application/pdf",))
    assert e.value.reason == "content_type"


@pytest.mark.asyncio
async def test_existing_dest_is_replaced_only_on_success(monkeypatch, tmp_path):
    (tmp_path / "clip.mp4").write_bytes(b"old")
    Server(monkeypatch, status=503)
    with pytest.raises(safe_fetch.HttpError):
        await safe_fetch.download(URL, tmp_path / "clip.mp4", 1000, ACCEPT)
    assert (tmp_path / "clip.mp4").read_bytes() == b"old" and _files(tmp_path) == ["clip.mp4"]
    Server(monkeypatch, chunks=(b"new",))
    await safe_fetch.download(URL, tmp_path / "clip.mp4", 1000, ACCEPT)
    assert (tmp_path / "clip.mp4").read_bytes() == b"new" and _files(tmp_path) == ["clip.mp4"]


@pytest.mark.asyncio
async def test_http_is_refused_before_any_connection(monkeypatch, tmp_path):
    server = Server(monkeypatch)
    error = await _refused(tmp_path, "http://media.example.test/clip.mp4", safe_fetch.UrlRefused, "scheme")
    assert not error.retryable
    assert server.lookups == [] and server.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://localhost/clip.mp4", "https://LOCALHOST./clip.mp4",
                                 "https://api.localhost/clip.mp4", "https://127.0.0.1/clip.mp4",
                                 "https://[::1]/clip.mp4"])
async def test_localhost_is_refused_before_any_connection(monkeypatch, tmp_path, url):
    server = Server(monkeypatch)
    await _refused(tmp_path, url, safe_fetch.NotPublic, "not_public")
    assert server.lookups == [] and server.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://10.0.0.5/clip.mp4", "https://192.168.1.20:8443/clip.mp4",
                                 "https://172.16.0.1/clip.mp4", "https://[fe80::1]/clip.mp4"])
async def test_private_ip_is_refused_before_any_connection(monkeypatch, tmp_path, url):
    server = Server(monkeypatch)
    error = await _refused(tmp_path, url, safe_fetch.UrlRefused, "not_public")
    assert isinstance(error, safe_fetch.NotPublic) and not error.retryable
    assert server.lookups == [] and server.requests == []


@pytest.mark.asyncio
async def test_metadata_address_is_refused_before_any_connection(monkeypatch, tmp_path):
    server = Server(monkeypatch)
    await _refused(tmp_path, "https://169.254.169.254/latest/meta-data/", safe_fetch.NotPublic, "not_public")
    await _refused(tmp_path, "https://[64:ff9b::a9fe:a9fe]/latest/", safe_fetch.NotPublic, "not_public")
    assert server.lookups == [] and server.requests == []


@pytest.mark.asyncio
async def test_name_resolving_to_a_private_ip_is_refused_before_connecting(monkeypatch, tmp_path):
    server = Server(monkeypatch, ips=(PUBLIC_IP, "10.0.0.5"))
    await _refused(tmp_path, URL, safe_fetch.NotPublic, "not_public")
    assert server.lookups == ["media.example.test"] and server.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://user:pass@media.example.test/clip.mp4",
                                 "https://user@media.example.test/clip.mp4",
                                 "https://:secret@media.example.test/clip.mp4"])
async def test_credentials_in_url_are_refused_before_any_connection(monkeypatch, tmp_path, url):
    server = Server(monkeypatch)
    await _refused(tmp_path, url, safe_fetch.UrlRefused, "credentials")
    assert server.lookups == [] and server.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https:///clip.mp4", "https://media.example.test:99999/clip.mp4",
                                 "https://media.example.test:0/clip.mp4", "https://a..b/clip.mp4",
                                 "https://.a/clip.mp4", f"https://{'a' * 64}.test/clip.mp4",
                                 f"https://{'a.' * 126}test/clip.mp4", "https://media.example.test/\x01",
                                 "https://media.example.test/\x7f",
                                 pytest.param(f"https://media.example.test/{'a' * 65536}", id="trop-longue")])
async def test_malformed_url_is_refused(monkeypatch, tmp_path, url):
    server = Server(monkeypatch)
    await _refused(tmp_path, url, safe_fetch.UrlRefused, "url")
    assert server.lookups == [] and server.requests == []


@pytest.mark.asyncio
async def test_port_other_than_443_and_0_is_allowed(monkeypatch, tmp_path):
    server = Server(monkeypatch)
    await safe_fetch.download("https://media.example.test:8443/clip.mp4", tmp_path / "clip.mp4", 1000, ACCEPT)
    assert server.requests[0].url.port == 8443 and server.requests[0].headers["host"] == "media.example.test:8443"


@pytest.mark.asyncio
async def test_redirect_is_refused_without_reading_the_body(monkeypatch, tmp_path):
    server = Server(monkeypatch, status=301, headers={"location": "https://10.0.0.5/", "content-type": "video/mp4"})
    error = await _refused(tmp_path, URL, safe_fetch.RedirectRefused, "redirect")
    assert not error.retryable
    assert len(server.requests) == 1 and server.served == 0


@pytest.mark.asyncio
async def test_content_length_over_the_limit_is_refused_before_the_body(monkeypatch, tmp_path):
    server = Server(monkeypatch, headers={"content-type": "video/mp4", "content-length": "1001"},
                    chunks=(b"x" * 1001,))
    error = await _refused(tmp_path, URL, safe_fetch.ResponseRefused, "too_large")
    assert not error.retryable and server.served == 0


@pytest.mark.asyncio
async def test_stream_over_the_limit_stops_and_removes_the_partial_file(monkeypatch, tmp_path):
    seen = []
    real_unlink = os.unlink

    def spy_unlink(path):
        seen.append(os.path.getsize(path))
        return real_unlink(path)

    monkeypatch.setattr(safe_fetch.files.os, "unlink", spy_unlink)
    server = Server(monkeypatch, chunks=[b"x" * 400] * 10)
    await _refused(tmp_path, URL, safe_fetch.ResponseRefused, "too_large")
    assert server.served == 3
    assert seen == [800]


@pytest.mark.asyncio
@pytest.mark.parametrize("content_type", ["text/html; charset=utf-8", "application/octet-stream", ""])
async def test_refused_content_type_writes_nothing(monkeypatch, tmp_path, content_type):
    created = []
    real_mkstemp = safe_fetch.files.tempfile.mkstemp

    def spy_mkstemp(*a, **k):
        created.append(k)
        return real_mkstemp(*a, **k)

    monkeypatch.setattr(safe_fetch.files.tempfile, "mkstemp", spy_mkstemp)
    server = Server(monkeypatch, headers={"content-type": content_type} if content_type else {})
    await _refused(tmp_path, URL, safe_fetch.ResponseRefused, "content_type")
    assert created == [] and server.served == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("status, retryable", [(404, False), (410, False), (503, True), (500, True), (429, True)])
async def test_http_error_status_says_if_it_can_be_retried(monkeypatch, tmp_path, status, retryable):
    server = Server(monkeypatch, status=status)
    error = await _refused(tmp_path, URL, safe_fetch.HttpError, f"http_{status}")
    assert error.status == status and error.retryable is retryable
    assert server.served == 0


def _failing_client(monkeypatch, error):
    async def handler(request):
        raise error

    monkeypatch.setattr(safe_fetch.fetch.httpx, "AsyncClient",
                        lambda *a, **k: _REAL_ASYNC_CLIENT(*a, transport=httpx.MockTransport(handler), **k))


@pytest.mark.asyncio
async def test_connection_error_is_retryable(monkeypatch, tmp_path):
    Server(monkeypatch)
    _failing_client(monkeypatch, httpx.ConnectError("refusé"))
    error = await _refused(tmp_path, URL, safe_fetch.Unreachable, "unreachable")
    assert error.retryable


@pytest.mark.asyncio
async def test_total_delay_stops_the_download_and_removes_the_partial_file(monkeypatch, tmp_path):
    server = Server(monkeypatch, chunks=[b"x" * 10] * 50, delay=0.02)
    error = await _refused(tmp_path, URL, safe_fetch.FetchTimeout, "timeout", timeout=0.1)
    assert error.retryable and 0 < server.served < 50


@pytest.mark.asyncio
async def test_read_delay_is_a_timeout(monkeypatch, tmp_path):
    Server(monkeypatch)
    _failing_client(monkeypatch, httpx.ReadTimeout("lent"))
    error = await _refused(tmp_path, URL, safe_fetch.FetchTimeout, "timeout")
    assert error.retryable


def test_existing_errors_keep_their_classes_and_messages():
    assert issubclass(safe_fetch.NotPublic, safe_fetch.FetchError)
    assert str(safe_fetch.FetchError("réponse HTTP 500")) == "réponse HTTP 500"
    assert safe_fetch.FetchError("x").reason == "error" and not safe_fetch.FetchError("x").retryable
    assert safe_fetch.HostNotFound("Hôte introuvable").reason == "unresolvable"


def _spy_mkstemp(monkeypatch):
    created = []
    real_mkstemp = safe_fetch.files.tempfile.mkstemp

    def spy(*a, **k):
        created.append(k)
        return real_mkstemp(*a, **k)

    monkeypatch.setattr(safe_fetch.files.tempfile, "mkstemp", spy)
    return created


@pytest.mark.asyncio
async def test_gzip_encoding_is_refused_before_any_write(monkeypatch, tmp_path):
    created = _spy_mkstemp(monkeypatch)
    server = Server(monkeypatch, headers={"content-type": "video/mp4", "content-encoding": "gzip"},
                    chunks=(gzip.compress(b"\0" * 100_000),))
    error = await _refused(tmp_path, URL, safe_fetch.ResponseRefused, "content_encoding")
    assert not error.retryable and created == [] and server.served == 0


@pytest.mark.asyncio
async def test_chained_encoding_is_refused_without_running_a_decoder(monkeypatch, tmp_path):
    created = _spy_mkstemp(monkeypatch)
    server = Server(monkeypatch, headers={"content-type": "video/mp4", "content-encoding": "gzip, gzip"},
                    chunks=(b"pas du gzip",))
    await _refused(tmp_path, URL, safe_fetch.ResponseRefused, "content_encoding")
    assert created == [] and server.served == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("encoding", ["identity", " Identity ", None])
async def test_identity_encoding_is_accepted_and_read_raw(monkeypatch, tmp_path, encoding):
    def no_decoding(self, *a, **k):
        raise AssertionError("corps décodé")

    monkeypatch.setattr(httpx.Response, "aiter_bytes", no_decoding)
    headers = {"content-type": "video/mp4"} | ({"content-encoding": encoding} if encoding else {})
    Server(monkeypatch, headers=headers, chunks=(b"\x1f\x8b raw",))
    out = await safe_fetch.download(URL, tmp_path / "clip.mp4", 1000, ACCEPT)
    assert out.size == 6 and (tmp_path / "clip.mp4").read_bytes() == b"\x1f\x8b raw"


@pytest.mark.asyncio
async def test_final_file_is_private_and_synced_before_rename(monkeypatch, tmp_path):
    Server(monkeypatch)
    calls = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(safe_fetch.files.os, "fsync", lambda fd: (calls.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(safe_fetch.files.os, "replace", lambda a, b: (calls.append("replace"), real_replace(a, b))[1])
    await safe_fetch.download(URL, tmp_path / "clip.mp4", 1000, ACCEPT)
    assert calls == ["fsync", "replace"]
    assert os.stat(tmp_path / "clip.mp4").st_mode & 0o777 == 0o600


@pytest.mark.asyncio
async def test_missing_destination_folder_is_a_disk_error(monkeypatch, tmp_path):
    Server(monkeypatch)
    with pytest.raises(safe_fetch.FetchError) as e:
        await safe_fetch.download(URL, tmp_path / "absent" / "clip.mp4", 1000, ACCEPT)
    assert e.value.reason == "disk" and not e.value.retryable
    assert _files(tmp_path) == []


@pytest.mark.asyncio
async def test_full_disk_is_a_retryable_disk_error_and_removes_the_partial_file(monkeypatch, tmp_path):
    Server(monkeypatch)

    def full(fd):
        raise OSError(errno.ENOSPC, "plus de place")

    monkeypatch.setattr(safe_fetch.files.os, "fsync", full)
    error = await _refused(tmp_path, URL, safe_fetch.FetchError, "disk")
    assert error.retryable


@pytest.mark.asyncio
async def test_failed_rename_is_a_disk_error_and_removes_the_partial_file(monkeypatch, tmp_path):
    Server(monkeypatch)

    def refuse(src, dst):
        raise PermissionError(errno.EACCES, "refusé")

    monkeypatch.setattr(safe_fetch.files.os, "replace", refuse)
    error = await _refused(tmp_path, URL, safe_fetch.FetchError, "disk")
    assert not error.retryable


@pytest.mark.asyncio
async def test_accept_given_as_a_string_is_a_type_error(monkeypatch, tmp_path):
    server = Server(monkeypatch)
    with pytest.raises(TypeError):
        await safe_fetch.download(URL, tmp_path / "clip.mp4", 1000, "video/")
    assert server.lookups == [] and _files(tmp_path) == []


@pytest.mark.asyncio
async def test_external_cancel_propagates_and_removes_the_partial_file(monkeypatch, tmp_path):
    server = Server(monkeypatch, chunks=[b"x" * 10] * 50, delay=0.02)
    task = asyncio.create_task(safe_fetch.download(URL, tmp_path / "clip.mp4", 1000, ACCEPT))
    try:
        async with asyncio.timeout(5):
            while server.served < 3:
                await asyncio.sleep(0.01)
    except TimeoutError:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        pytest.fail(f"{server.served} morceaux servis en 5 s, 3 attendus avant l'annulation")
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert _files(tmp_path) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("dns_error, retryable", [
    (OSError("nxdomain"), False),
    (socket.gaierror(socket.EAI_NONAME, "inconnu"), False),
    (socket.gaierror(socket.EAI_AGAIN, "réessayer"), True),
])
async def test_resolution_failure_is_host_not_found(monkeypatch, tmp_path, dns_error, retryable):
    server = Server(monkeypatch, dns_error=dns_error)
    error = await _refused(tmp_path, URL, safe_fetch.HostNotFound, "unresolvable")
    assert error.retryable is retryable and server.requests == []


@pytest.mark.asyncio
async def test_encoded_at_sign_never_connects_to_the_embedded_address(monkeypatch, tmp_path):
    server = Server(monkeypatch)
    await safe_fetch.download("https://a.test%40169.254.169.254/clip.mp4", tmp_path / "clip.mp4", 1000, ACCEPT)
    assert server.lookups == ["a.test%40169.254.169.254"]
    assert [r.url.host for r in server.requests] == [PUBLIC_IP]
