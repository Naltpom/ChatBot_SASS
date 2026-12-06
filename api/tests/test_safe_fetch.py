"""Tests de la défense anti-SSRF (services/safe_fetch) — exerce RÉELLEMENT
`resolve_public_ip` (angle mort de l'audit : garde jusqu'ici entièrement mockée).

On vérifie les invariants de sécurité sans réseau : les IP littérales privées /
loopback / link-local sont résolues localement par getaddrinfo (aucun DNS), et la
résolution DNS d'un hostname est mockée pour couvrir la préférence IPv4 et le
rejet « rebinding » (une seule IP non publique parmi plusieurs suffit à refuser).

On verrouille aussi le correctif PR-01 : `fetch_page_text` (génération d'arbre par
URL) ne fait plus de fetch laxiste et rejette http:// + IP internes via FetchError.

Lancement : pytest tests/test_safe_fetch.py -q  (depuis api/).
"""
import asyncio
import hashlib
import hmac
import json
import socket

import httpx
import pytest

from src.services import safe_fetch
from src.services.safe_fetch import (
    FetchError, RedirectRefused, _read_bounded, pin_url, resolve_public_ip, signed_post,
)
from src.services.tree_generator import TreeGenerationError, fetch_page_text


def _ai_v4(ip: str):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))


def _ai_v6(ip: str):
    return (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip, 0, 0, 0))


# --- resolve_public_ip : schéma + IP littérales (aucun mock, aucun réseau) ----

@pytest.mark.asyncio
async def test_resolve_rejects_non_https():
    with pytest.raises(FetchError):
        await resolve_public_ip("http://example.com/")


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "https://127.0.0.1/",            # loopback v4
    "https://169.254.169.254/meta",  # link-local (métadonnées cloud)
    "https://10.0.0.1/",             # privé RFC1918
    "https://192.168.1.1/",          # privé RFC1918
    "https://[::1]/",                # loopback v6
])
async def test_resolve_rejects_internal_literal_ip(url):
    # getaddrinfo résout une IP littérale localement -> pas de DNS, déterministe.
    with pytest.raises(FetchError):
        await resolve_public_ip(url)


@pytest.mark.asyncio
@pytest.mark.parametrize("ipv6_literal", [
    "https://[64:ff9b::a9fe:a9fe]/",   # NAT64 -> 169.254.169.254 (passe is_global !)
    "https://[2002:a9fe:a9fe::]/",     # 6to4 -> 169.254.169.254
    "https://[::ffff:7f00:1]/",        # IPv4-mapped -> 127.0.0.1
    "https://[::ffff:a00:1]/",         # IPv4-mapped -> 10.0.0.1
])
async def test_resolve_rejects_ipv6_transition_to_internal(ipv6_literal):
    # Adresses IPv6 encapsulant une IPv4 interne : l'IPv4 embarquée est re-validée.
    with pytest.raises(FetchError):
        await resolve_public_ip(ipv6_literal)


@pytest.mark.asyncio
async def test_resolve_accepts_genuine_public_ipv6(monkeypatch):
    async def fake_getaddrinfo(host, port, *a, **k):
        return [_ai_v6("2606:2800:220:1:248:1893:25c8:1946")]

    import asyncio
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo)
    ip = await resolve_public_ip("https://ipv6.example/")
    assert ip == "2606:2800:220:1:248:1893:25c8:1946"


# --- resolve_public_ip : résolution DNS mockée (public / rebinding) -----------

@pytest.mark.asyncio
async def test_resolve_accepts_public_and_prefers_ipv4(monkeypatch):
    async def fake_getaddrinfo(host, port, *a, **k):
        return [_ai_v6("2606:2800:220:1:248:1893:25c8:1946"),
                _ai_v4("93.184.216.34")]

    import asyncio
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo)
    ip = await resolve_public_ip("https://example.com/aide")
    assert ip == "93.184.216.34"  # IPv4 publique préférée


@pytest.mark.asyncio
async def test_resolve_rejects_rebinding_mixed_record(monkeypatch):
    # Un enregistrement public ET un privé : TOUTES les IP doivent être publiques
    # (anti DNS-rebinding) -> rejet global.
    async def fake_getaddrinfo(host, port, *a, **k):
        return [_ai_v4("93.184.216.34"), _ai_v4("10.0.0.5")]

    import asyncio
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(FetchError):
        await resolve_public_ip("https://rebind.example/")


# --- pin_url : épinglage sur l'IP, Host/SNI = hostname d'origine --------------

def test_pin_url_pins_ip_keeps_host_header():
    pinned, host_header, hostname = pin_url("https://example.com/aide?x=1", "93.184.216.34")
    assert pinned == "https://93.184.216.34/aide?x=1"
    assert host_header == "example.com"
    assert hostname == "example.com"


def test_pin_url_ipv6_bracketed_and_keeps_port():
    pinned, host_header, hostname = pin_url("https://example.com:8443/p", "2606:2800::1")
    assert pinned == "https://[2606:2800::1]:8443/p"
    assert host_header == "example.com:8443"


# --- _read_bounded : lecture coupée à la borne --------------------------------

class _FakeResp:
    def __init__(self, chunks):
        self._chunks = chunks

    async def aiter_bytes(self):
        for c in self._chunks:
            yield c


@pytest.mark.asyncio
async def test_read_bounded_truncates_to_max():
    resp = _FakeResp([b"a" * 100, b"b" * 100, b"c" * 100])
    out = await _read_bounded(resp, 150)
    assert len(out) == 150
    assert out == b"a" * 100 + b"b" * 50


# --- safe_get_follow : redirections re-validées + troncature bout-en-bout -----
# On simule la couche réseau (httpx.AsyncClient) SANS toucher resolve_public_ip :
# l'URL de départ est une IP littérale PUBLIQUE (résolue localement, sans DNS),
# pour exercer pour de vrai la résolution + l'épinglage + la boucle de redirection.

def _fake_httpx_client(responses):
    """Fabrique une classe httpx.AsyncClient bidon : chaque appel .stream() rend
    la réponse suivante de `responses` (objets avec status_code/headers/aiter_bytes)."""
    seq = iter(responses)

    class _Ctx:
        async def __aenter__(self):
            return next(seq)

        async def __aexit__(self, *a):
            return False

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, *a, **k):
            return _Ctx()

    return _Client


class _Resp:
    def __init__(self, status_code, *, headers=None, body=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body

    async def aiter_bytes(self):
        if self._body:
            yield self._body


@pytest.mark.asyncio
async def test_safe_get_follow_rejects_redirect_to_internal_http(monkeypatch):
    # 1er saut (IP publique) -> 302 vers http://10.0.0.1/ : le saut suivant repasse
    # par resolve_public_ip qui refuse (non https + IP privée) -> FetchError.
    from src.services import safe_fetch
    monkeypatch.setattr(
        safe_fetch.fetch.httpx, "AsyncClient",
        _fake_httpx_client([_Resp(302, headers={"location": "http://10.0.0.1/"})]),
    )
    with pytest.raises(FetchError):
        await safe_fetch.safe_get_follow("https://93.184.216.34/", 1000)


@pytest.mark.asyncio
async def test_safe_get_follow_truncates_public_response(monkeypatch):
    # URL publique légitime -> 200 dont le corps dépasse la borne : tronqué à max_bytes.
    from src.services import safe_fetch
    monkeypatch.setattr(
        safe_fetch.fetch.httpx, "AsyncClient",
        _fake_httpx_client([_Resp(200, body=b"x" * 500 + b"y" * 500)]),
    )
    text, final = await safe_fetch.safe_get_follow("https://93.184.216.34/", 600)
    assert len(text) == 600
    assert final == "https://93.184.216.34/"


# --- fetch_page_text : le correctif PR-01 (plus de fetch laxiste) -------------

@pytest.mark.asyncio
async def test_fetch_page_text_rejects_http_scheme():
    # http:// supprimé : resolve_public_ip refuse avant toute connexion.
    with pytest.raises(TreeGenerationError):
        await fetch_page_text("http://interne.local/")


@pytest.mark.asyncio
async def test_fetch_page_text_rejects_internal_ip():
    with pytest.raises(TreeGenerationError):
        await fetch_page_text("https://169.254.169.254/latest/meta-data/")


def test_no_laxist_httpx_client_in_tree_generator():
    """Garde anti-régression : `fetch_page_text` ne doit JAMAIS reconstruire un
    client httpx suivant les redirections — tout fetch d'URL utilisateur passe
    par safe_fetch (via kb_service.fetch_user_url)."""
    import inspect

    from src.services import tree_generator, tree_jobs
    src = inspect.getsource(tree_generator.fetch_page_text)
    assert "httpx" not in src
    assert "follow_redirects" not in src
    assert "fetch_user_url" in src

    # Le pipeline multi-sources (wizard + démo via build_demo_source) passe lui
    # aussi par la porte unique : aucun client httpx, fetch d'URL via fetch_user_url.
    jobs_src = inspect.getsource(tree_jobs.build_source_text)
    assert "httpx" not in jobs_src
    assert "fetch_user_url" in jobs_src


# --- signed_post : envoi signé épinglé, sans redirection ---------------------

class _PostResp:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text)


def _fake_post_client(captures, response):
    class _Client:
        def __init__(self, *a, **k):
            captures.append(("init", k))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, **kw):
            captures.append(("post", url, kw))
            return response

    return _Client


@pytest.mark.asyncio
async def test_signed_post_timestamped_signs_ts_dot_body(monkeypatch):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200, '{"ok": true}')))
    body = b'{"a":1}'
    out = await signed_post("https://93.184.216.34/hook", body, "s3cret", delivery="dlv-1")
    assert out.status == 200 and out.is_json and out.data == {"ok": True}
    assert captures[0] == ("init", {"timeout": 10, "follow_redirects": False})
    _, url, kw = captures[1]
    assert url == "https://93.184.216.34/hook"
    assert kw["content"] == body
    headers = kw["headers"]
    ts = headers["X-Chapote-Timestamp"]
    assert ts.isdigit()
    assert headers["X-Chapote-Delivery"] == "dlv-1"
    expected = hmac.new(b"s3cret", ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    assert headers["X-Chapote-Signature"] == f"sha256={expected}"


@pytest.mark.asyncio
async def test_signed_post_body_only_sends_identical_bytes_and_headers(monkeypatch):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200, "OK")))
    body = b'{"args":{},"ts":1}'
    out = await signed_post("https://hooks.example.com/p", body, "k",
                            timestamped=False, ip="93.184.216.34")
    assert out.status == 200 and not out.is_json and out.text == "OK"
    _, url, kw = captures[1]
    assert url == "https://93.184.216.34/p"
    assert kw["content"] == body
    assert kw["headers"] == {
        "Content-Type": "application/json",
        "Host": "hooks.example.com",
        "X-Chapote-Signature": "sha256=" + hmac.new(b"k", body, hashlib.sha256).hexdigest(),
    }
    assert kw["extensions"] == {"sni_hostname": "hooks.example.com"}


@pytest.mark.asyncio
@pytest.mark.parametrize("url,ip", [
    ("http://example.com/x", None),
    ("http://example.com/x", "93.184.216.34"),
    ("https://10.0.0.1/x", None),
    ("https://169.254.169.254/x", None),
    ("https://hooks.example.com/x", "127.0.0.1"),
])
async def test_signed_post_refuses_before_sending(monkeypatch, url, ip):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200)))
    with pytest.raises(FetchError):
        await signed_post(url, b"{}", "k", ip=ip)
    assert captures == []


@pytest.mark.asyncio
async def test_signed_post_refuses_redirect(monkeypatch):
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client([], _PostResp(302)))
    with pytest.raises(RedirectRefused):
        await signed_post("https://93.184.216.34/hook", b"{}", "k", delivery="d")


@pytest.mark.asyncio
async def test_signed_post_truncates_response(monkeypatch):
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client([], _PostResp(200, "x" * 5000)))
    out = await signed_post("https://93.184.216.34/hook", b"{}", None,
                            delivery="d", max_chars=100)
    assert out.text == "x" * 100
    assert not out.is_json


@pytest.mark.asyncio
async def test_signed_post_timestamped_without_secret_nor_delivery(monkeypatch):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200)))
    await signed_post("https://93.184.216.34/hook", b"{}", None)
    headers = captures[1][2]["headers"]
    assert headers["X-Chapote-Timestamp"].isdigit()
    assert "X-Chapote-Delivery" not in headers
    assert "X-Chapote-Signature" not in headers


@pytest.mark.asyncio
async def test_signed_post_malformed_ip_raises_fetch_error(monkeypatch):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200)))
    with pytest.raises(FetchError):
        await signed_post("https://hooks.example.com/x", b"{}", "k", ip="not-an-ip")
    assert captures == []


def _failing_post_client(post):
    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, **kw):
            return await post()

    return _Client


@pytest.mark.asyncio
async def test_signed_post_http_error_becomes_fetch_error_with_its_type(monkeypatch):
    async def post():
        raise httpx.ConnectError("down")

    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient", _failing_post_client(post))
    with pytest.raises(FetchError, match="ConnectError"):
        await signed_post("https://93.184.216.34/hook", b"{}", "k")


@pytest.mark.asyncio
async def test_signed_post_total_timeout_becomes_fetch_error(monkeypatch):
    async def post():
        await asyncio.sleep(5)

    monkeypatch.setattr(safe_fetch.signed, "_SIGNED_POST_TOTAL_S", 0.05)
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient", _failing_post_client(post))
    with pytest.raises(FetchError, match="délai"):
        await signed_post("https://93.184.216.34/hook", b"{}", "k")


@pytest.mark.asyncio
async def test_signed_post_extra_headers_are_sent(monkeypatch):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200)))
    body = b'{"a":1}'
    await signed_post("https://hooks.example.com/p", body, "k", timestamped=False,
                      ip="93.184.216.34",
                      headers={"X-Chapote-Chain-Depth": "2", "Authorization": "Bearer abc"})
    kw = captures[1][2]
    assert kw["content"] == body
    assert kw["headers"] == {
        "Content-Type": "application/json",
        "Host": "hooks.example.com",
        "X-Chapote-Signature": "sha256=" + hmac.new(b"k", body, hashlib.sha256).hexdigest(),
        "X-Chapote-Chain-Depth": "2",
        "Authorization": "Bearer abc",
    }


@pytest.mark.asyncio
async def test_signed_post_extra_headers_cannot_replace_reserved_ones(monkeypatch):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200)))
    body = b"{}"
    await signed_post("https://hooks.example.com/p", body, "s3cret", ip="93.184.216.34",
                      delivery="dlv-1", headers={
                          "Host": "evil.example.com",
                          "content-type": "text/plain",
                          "X-Chapote-Signature": "sha256=forged",
                          "x-chapote-timestamp": "1",
                          "X-CHAPOTE-DELIVERY": "other",
                          "X-Extra": "ok",
                      })
    headers = captures[1][2]["headers"]
    ts = headers["X-Chapote-Timestamp"]
    expected = hmac.new(b"s3cret", ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    assert headers == {
        "Content-Type": "application/json",
        "Host": "hooks.example.com",
        "X-Chapote-Timestamp": ts,
        "X-Chapote-Delivery": "dlv-1",
        "X-Chapote-Signature": f"sha256={expected}",
        "X-Extra": "ok",
    }
    assert ts != "1"


@pytest.mark.asyncio
async def test_signed_post_reserved_extra_headers_ignored_even_when_not_set(monkeypatch):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200)))
    await signed_post("https://hooks.example.com/p", b"{}", None, timestamped=False,
                      ip="93.184.216.34", headers={
                          "X-Chapote-Signature": "sha256=forged",
                          "X-Chapote-Timestamp": "1",
                          "X-Chapote-Delivery": "d",
                      })
    assert captures[1][2]["headers"] == {
        "Content-Type": "application/json",
        "Host": "hooks.example.com",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [
    {"X-Chapote-Chain-Depth": 2},
    {"X-Note": "café"},
    {"X-Note": "a\r\nX-Injected: 1"},
    {"X-Bad\nName": "v"},
    {"Host": 1},
])
async def test_signed_post_invalid_extra_header_raises_fetch_error_before_sending(monkeypatch, extra):
    captures = []
    monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                        _fake_post_client(captures, _PostResp(200)))
    with pytest.raises(FetchError, match="En-tête invalide"):
        await signed_post("https://hooks.example.com/p", b"{}", "k", ip="93.184.216.34", headers=extra)
    assert captures == []
