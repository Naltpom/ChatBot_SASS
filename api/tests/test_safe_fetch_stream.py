"""services/safe_fetch : réponse de signed_post lue en flux et bornée (`max_bytes`), en-tête Host d'une adresse
IPv6 épinglée ou d'un nom internationalisé, URL refusée par httpx ou l'IDNA, en-tête invalide, erreur levée par
l'appelant dans le flux, réponse compressée d'un webhook d'action.
Destinataire simulé par httpx.MockTransport, résolution DNS remplacée, aucun réseau réel."""
import gzip
from types import SimpleNamespace

import httpx
import pytest

from src.services import safe_fetch
from src.services.action_executor import ActionError, execute_action

PUBLIC_IP = "93.184.216.34"


async def _once(data: bytes):
    yield data


def _streamed(resp: httpx.Response) -> httpx.Response:
    """Réponse servie en flux comme sur le réseau : `aiter_raw` refuse un corps donné en mémoire, déjà lu. Ce corps
    est déjà décodé : ni son codage ni sa longueur ne le suivent."""
    if not resp.is_stream_consumed:
        return resp
    headers = [(k, v) for k, v in resp.headers.raw if k.lower() not in (b"content-encoding", b"content-length")]
    return httpx.Response(resp.status_code, headers=headers, content=_once(resp.content))


def _recipient(monkeypatch, handler):
    real_client = httpx.AsyncClient

    async def streamed(request):
        return _streamed(await handler(request))

    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        lambda *a, **k: real_client(*a, transport=httpx.MockTransport(streamed), **k))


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


async def _resolve(url):
    return PUBLIC_IP


@pytest.mark.asyncio
async def test_idn_host_goes_out_in_idna_in_host_and_sni(monkeypatch):
    seen = []

    async def handler(request):
        seen.append(request)
        return httpx.Response(200, text="ok")

    _recipient(monkeypatch, handler)
    monkeypatch.setattr(safe_fetch.fetch, "resolve_public_ip", _resolve)
    assert await safe_fetch.safe_get("https://exémple.fr/x", 100) == "ok"
    out = await safe_fetch.signed_post("https://exémple.fr:8443/x", b"{}", None, ip=PUBLIC_IP)
    assert out.status == 200 and out.text == "ok"
    assert [(r.headers["host"], r.extensions["sni_hostname"], r.url.host) for r in seen] == [
        ("xn--exmple-cva.fr", "xn--exmple-cva.fr", PUBLIC_IP),
        ("xn--exmple-cva.fr:8443", "xn--exmple-cva.fr", PUBLIC_IP),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://a.example:8443/\x7f", "https://" + "a" * 70 + ".example.test/x"])
async def test_url_refused_by_httpx_or_idna_is_url_refused_before_sending(monkeypatch, url):
    seen = []

    async def handler(request):
        seen.append(request)
        return httpx.Response(200)

    _recipient(monkeypatch, handler)
    monkeypatch.setattr(safe_fetch.fetch, "resolve_public_ip", _resolve)
    calls = [safe_fetch.safe_get(url, 100), safe_fetch.safe_get_follow(url, 100), safe_fetch.safe_probe(url),
             safe_fetch.safe_post_json_read(url, {}), safe_fetch.safe_post_json(url, {}),
             safe_fetch.signed_post(url, b"{}", None, ip=PUBLIC_IP)]
    for call in calls:
        with pytest.raises(safe_fetch.UrlRefused) as e:
            await call
        assert e.value.reason == "url"
    assert seen == []


@pytest.mark.asyncio
@pytest.mark.parametrize("headers", [{"Authorization": "Bearer é"}, {"X-Note": "a\nb"}, {"X Note": "1"}])
async def test_invalid_header_of_the_mcp_client_is_a_header_error_not_a_refused_url(monkeypatch, headers):
    seen = []

    async def handler(request):
        seen.append(request)
        return httpx.Response(200)

    _recipient(monkeypatch, handler)
    monkeypatch.setattr(safe_fetch.fetch, "resolve_public_ip", _resolve)
    url = f"https://{PUBLIC_IP}/mcp"
    for call in (safe_fetch.safe_post_json_read(url, {}, headers=headers),
                 safe_fetch.signed_post(url, b"{}", None, ip=PUBLIC_IP, headers=headers)):
        with pytest.raises(safe_fetch.FetchError) as e:
            await call
        assert not isinstance(e.value, safe_fetch.UrlRefused) and str(e.value) == "En-tête invalide"
    assert seen == []


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [UnicodeDecodeError("utf-8", b"\xff", 0, 1, "octet invalide"), httpx.InvalidURL("x")])
async def test_error_raised_by_the_caller_inside_the_stream_comes_back_unchanged(monkeypatch, error):
    async def handler(request):
        return httpx.Response(200, text="ok")

    _recipient(monkeypatch, handler)
    monkeypatch.setattr(safe_fetch.fetch, "resolve_public_ip", _resolve)
    with pytest.raises(type(error)) as e:
        async with safe_fetch.fetch._pinned_stream("GET", f"https://{PUBLIC_IP}/x"):
            raise error
    assert e.value is error


def _gzip_answers(*answers):
    async def handler(request):
        status, body = answers[min(len(seen), len(answers) - 1)]
        seen.append(request)
        return httpx.Response(status, headers={"content-type": "application/json", "content-encoding": "gzip"},
                              content=_once(body))
    seen = []
    return handler


ACTION = {"type": "webhook", "name": "h", "url": f"https://{PUBLIC_IP}/hook"}
BOT = SimpleNamespace(id=1, name="Bot test")


@pytest.mark.asyncio
async def test_action_webhook_gzip_json_answer_comes_back_as_json(monkeypatch):
    _recipient(monkeypatch, _gzip_answers((200, gzip.compress(b'{"ok": true, "n": 2}'))))
    assert await execute_action(ACTION, {}, BOT) == {"ok": True, "n": 2}


@pytest.mark.asyncio
async def test_action_webhook_keeps_the_status_of_an_unreadable_answer(monkeypatch):
    _recipient(monkeypatch, _gzip_answers((503, b"ceci n'est pas du gzip"), (200, b"ceci n'est pas du gzip")))
    with pytest.raises(ActionError) as e:
        await execute_action(ACTION, {}, BOT)
    assert "erreur 503" in str(e.value)
    assert await execute_action(ACTION, {}, BOT) == {"status": 200, "body": ""}
