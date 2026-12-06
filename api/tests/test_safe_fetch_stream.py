"""services/safe_fetch : réponse de signed_post lue en flux et bornée (`max_bytes`), en-tête Host d'une adresse
IPv6 épinglée. Destinataire simulé par httpx.MockTransport, aucun réseau réel."""
import httpx
import pytest

from src.services import safe_fetch

PUBLIC_IP = "93.184.216.34"


def _recipient(monkeypatch, handler):
    real_client = httpx.AsyncClient
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        lambda *a, **k: real_client(*a, transport=httpx.MockTransport(handler), **k))


@pytest.mark.asyncio
async def test_bounded_read_stops_early_and_parses_only_what_was_read(monkeypatch):
    served, requests = [], []

    async def body():
        for _ in range(160):
            served.append(1)
            yield b"x" * 65536

    async def handler(request):
        requests.append(request)
        return httpx.Response(200, content=body())

    _recipient(monkeypatch, handler)
    out = await safe_fetch.signed_post("https://partner.example.test/in", b"{}", None, ip=PUBLIC_IP,
                                       max_chars=2048, max_bytes=8192)
    assert out.status == 200 and out.text == "x" * 2048 and not out.is_json
    assert len(served) <= 2
    assert requests[0].extensions["sni_hostname"] == "partner.example.test"
    assert requests[0].headers["host"] == "partner.example.test" and requests[0].url.host == PUBLIC_IP


@pytest.mark.asyncio
async def test_bounded_read_keeps_json_and_a_cut_character_is_left_out(monkeypatch):
    answers = [httpx.Response(200, json={"ok": True}), httpx.Response(200, content="é".encode() * 10)]

    async def handler(request):
        return answers.pop(0)

    _recipient(monkeypatch, handler)
    out = await safe_fetch.signed_post("https://partner.example.test/in", b"{}", None, ip=PUBLIC_IP,
                                       max_bytes=1000)
    assert out.is_json and out.data == {"ok": True}
    out = await safe_fetch.signed_post("https://partner.example.test/in", b"{}", None, ip=PUBLIC_IP, max_bytes=5)
    assert out.text == "éé"


@pytest.mark.asyncio
async def test_bounded_read_refuses_redirect(monkeypatch):
    async def handler(request):
        return httpx.Response(302, headers={"location": "https://10.0.0.1/"})

    _recipient(monkeypatch, handler)
    with pytest.raises(safe_fetch.RedirectRefused):
        await safe_fetch.signed_post("https://partner.example.test/in", b"{}", None, ip=PUBLIC_IP, max_bytes=100)


@pytest.mark.parametrize("url, host", [
    ("https://[2001:db8::1]/x", "[2001:db8::1]"),
    ("https://[2001:db8::1]:8443/x", "[2001:db8::1]:8443"),
    ("https://hooks.example.com:8443/x", "hooks.example.com:8443"),
    ("https://hooks.example.com/x", "hooks.example.com"),
])
def test_pinned_host_header_keeps_ipv6_brackets(url, host):
    pinned, host_header, hostname = safe_fetch.pin_url(url, "2606:2800:220:1::1")
    assert host_header == host and pinned.startswith("https://[2606:2800:220:1::1]")
