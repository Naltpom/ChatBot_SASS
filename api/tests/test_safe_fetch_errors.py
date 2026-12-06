"""Classes des erreurs de services/safe_fetch : chaque refus garde son message et reste une FetchError, sa classe
dit la cause (HostNotFound, NotPublic, FetchTimeout, Unreachable). Aucun réseau réel."""
import asyncio
import socket
from contextlib import asynccontextmanager

import httpx
import pytest

from src.services import safe_fetch

PUBLIC_IP = "93.184.216.34"


def _addrinfo(monkeypatch, result):
    async def fake(host, port, *a, **k):
        if isinstance(result, Exception):
            raise result
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in result]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake)


def test_every_cause_is_a_fetch_error():
    for cls in (safe_fetch.HostNotFound, safe_fetch.NotPublic, safe_fetch.FetchTimeout, safe_fetch.Unreachable):
        assert issubclass(cls, safe_fetch.FetchError)


@pytest.mark.asyncio
@pytest.mark.parametrize("result, cls, message", [
    (OSError("nxdomain"), safe_fetch.HostNotFound, "Hôte introuvable"),
    ([], safe_fetch.HostNotFound, "Hôte introuvable"),
    (["10.0.0.5"], safe_fetch.NotPublic, "Adresse non publique (refusée)"),
    (["pas-une-ip"], safe_fetch.NotPublic, "Adresse non publique (refusée)"),
])
async def test_resolution_refusals_have_their_class(monkeypatch, result, cls, message):
    _addrinfo(monkeypatch, result)
    with pytest.raises(cls) as e:
        await safe_fetch.resolve_public_ip("https://partner.example.test/")
    assert str(e.value) == message


@pytest.mark.asyncio
async def test_signed_post_to_a_private_ip_is_not_public():
    with pytest.raises(safe_fetch.NotPublic) as e:
        await safe_fetch.signed_post("https://partner.example.test/", b"{}", None, ip="10.0.0.1")
    assert str(e.value) == "Adresse non publique (refusée)"


def _client(post):
    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        @asynccontextmanager
        async def stream(self, *a, **k):
            await post()
            yield None

        async def post(self, *a, **k):
            return await post()

    return _Client


@pytest.mark.asyncio
async def test_signed_post_unreachable_and_timeout(monkeypatch):
    async def refused():
        raise httpx.ConnectError("refusé")

    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient", _client(refused))
    with pytest.raises(safe_fetch.Unreachable) as e:
        await safe_fetch.signed_post("https://partner.example.test/", b"{}", None, ip=PUBLIC_IP)
    assert str(e.value) == "hôte injoignable (ConnectError)"

    async def slow():
        await asyncio.sleep(1)

    monkeypatch.setattr(safe_fetch.signed, "_SIGNED_POST_TOTAL_S", 0.01)
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient", _client(slow))
    with pytest.raises(safe_fetch.FetchTimeout) as e:
        await safe_fetch.signed_post("https://partner.example.test/", b"{}", None, ip=PUBLIC_IP)
    assert str(e.value) == "délai dépassé"


@pytest.mark.asyncio
async def test_pinned_stream_error_is_unreachable(monkeypatch):
    async def refused():
        raise httpx.ConnectError("refusé")

    async def resolve(url):
        return PUBLIC_IP

    monkeypatch.setattr(safe_fetch.fetch, "resolve_public_ip", resolve)
    monkeypatch.setattr(safe_fetch.fetch.httpx, "AsyncClient", _client(refused))
    with pytest.raises(safe_fetch.Unreachable) as e:
        await safe_fetch.safe_get("https://partner.example.test/", 100)
    assert str(e.value) == "hôte injoignable"
