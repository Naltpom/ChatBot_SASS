"""services/safe_fetch : corps compressés lus en flux et bornés en mémoire (gzip, x-gzip, deflate zlib ou brut),
codages refusés (statut gardé par signed_post), Accept-Encoding imposé, aucun réglage httpx lu dans l'environnement.
Serveur simulé par httpx.MockTransport, corps servis en flux, résolution DNS remplacée : aucun réseau réel."""
import functools
import gzip
import time
import tracemalloc
import zlib
from types import SimpleNamespace

import httpx
import pytest

from src.services import safe_fetch
from src.services.kb_service import MAX_FETCH_BYTES
from src.services.safe_fetch import ResponseRefused, _read_bounded

PUBLIC_IP = "93.184.216.34"
URL = "https://partner.example.test/page"
MIB = 1 << 20
PAGE = "".join(f"<p>Ligne {i} : café, crème brûlée et thé.</p>\n" for i in range(1200))
PAGE_BYTES = PAGE.encode()
_REAL_CLIENT = httpx.AsyncClient


def _raw_deflate(data: bytes) -> bytes:
    c = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    return c.compress(data) + c.flush()


ENCODINGS = {
    "gzip": ("gzip", gzip.compress),
    "x-gzip": ("x-gzip", gzip.compress),
    "deflate-zlib": ("deflate", zlib.compress),
    "deflate-brut": ("deflate", _raw_deflate),
}


@functools.lru_cache(maxsize=None)
def _compressed_zeros(total: int, wbits: int) -> bytes:
    """`total` octets nuls compressés bloc par bloc : la bombe n'existe jamais décompressée en mémoire."""
    c = zlib.compressobj(9, zlib.DEFLATED, wbits)
    block = bytes(min(total, MIB))
    return b"".join([c.compress(block) for _ in range(total // len(block))] + [c.flush()])


def _sliced(data: bytes, size: int = 65536):
    return lambda: (data[i:i + size] for i in range(0, len(data), size))


def _endless(piece: bytes, head: bytes = b""):
    def chunks():
        yield head
        while True:
            yield piece
    return chunks


async def _resolve(url):
    return PUBLIC_IP


def _serve(monkeypatch, chunks, headers=None, *, status=200, content_type="text/html"):
    """Chaque requête reçoit un corps servi en flux par `chunks()` ; octets servis, requêtes et réglages des clients
    httpx notés."""
    seen = SimpleNamespace(served=0, requests=[], clients=[])

    async def body():
        for chunk in chunks():
            seen.served += len(chunk)
            yield chunk

    def handler(request):
        seen.requests.append(request)
        return httpx.Response(status, headers={"content-type": content_type, **(headers or {})}, content=body())

    def client(*a, **k):
        seen.clients.append(k)
        return _REAL_CLIENT(*a, transport=httpx.MockTransport(handler), **k)

    monkeypatch.setattr(safe_fetch.fetch.httpx, "AsyncClient", client)
    monkeypatch.setattr(safe_fetch.fetch, "resolve_public_ip", _resolve)
    return seen


async def _get(max_bytes):
    return await safe_fetch.safe_get(URL, max_bytes)


async def _follow(max_bytes):
    return (await safe_fetch.safe_get_follow(URL, max_bytes))[0]


async def _post_read(max_bytes):
    return (await safe_fetch.safe_post_json_read(URL, {"a": 1}, max_bytes=max_bytes))[0]


async def _signed(max_bytes):
    out = await safe_fetch.signed_post(URL, b"{}", None, ip=PUBLIC_IP, max_chars=10 ** 9, max_bytes=max_bytes)
    return out.text


RAISING = [_get, _follow, _post_read]
READERS = [*RAISING, _signed]


async def _peak(coro):
    """(résultat, pic de mémoire Python alloué pendant `coro`)."""
    tracemalloc.start()
    tracemalloc.reset_peak()
    try:
        result = await coro
    finally:
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    return result, peak


class _FakeResp:
    def __init__(self, chunks, headers=None):
        self._chunks = chunks
        self.headers = headers or {}

    async def aiter_raw(self):
        for c in self._chunks:
            yield c


@pytest.mark.asyncio
async def test_read_bounded_truncates_to_max():
    out = await _read_bounded(_FakeResp([b"a" * 100, b"b" * 100, b"c" * 100]), 150)
    assert out == b"a" * 100 + b"b" * 50


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("name", ENCODINGS)
async def test_compressed_page_reads_like_the_plain_page(monkeypatch, reader, name):
    coding, encode = ENCODINGS[name]
    _serve(monkeypatch, _sliced(encode(PAGE_BYTES), 512), {"content-encoding": coding})
    assert await reader(len(PAGE_BYTES) + 1000) == PAGE


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("name", ENCODINGS)
async def test_compressed_page_is_cut_at_max_bytes_of_decoded_body(monkeypatch, reader, name):
    coding, encode = ENCODINGS[name]
    _serve(monkeypatch, _sliced(encode(PAGE_BYTES), 512), {"content-encoding": coding})
    assert await reader(1000) == PAGE_BYTES[:1000].decode()


@pytest.mark.asyncio
async def test_deflate_served_one_byte_at_a_time(monkeypatch):
    for encode in (zlib.compress, _raw_deflate):
        _serve(monkeypatch, _sliced(encode(PAGE[:300].encode()), 1), {"content-encoding": "deflate"})
        assert await _get(1000) == PAGE[:300]


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
async def test_gzip_bomb_stays_bounded_in_memory(monkeypatch, reader):
    bomb = _compressed_zeros(256 * MIB, 16 + zlib.MAX_WBITS)
    assert len(bomb) < MIB
    seen = _serve(monkeypatch, _sliced(bomb), {"content-encoding": "gzip"})
    max_bytes = 200_000
    text, peak = await _peak(reader(max_bytes))
    assert text == "\x00" * max_bytes
    assert peak < max_bytes + MIB
    assert seen.served <= 2 * 65536


@pytest.mark.asyncio
async def test_gzip_bomb_read_with_the_kb_limit_peaks_under_the_limit_plus_one_mib():
    bomb = _compressed_zeros(256 * MIB, 16 + zlib.MAX_WBITS)
    data, peak = await _peak(_read_bounded(_FakeResp(_sliced(bomb)(), {"content-encoding": "gzip"}), MAX_FETCH_BYTES))
    assert len(data) == MAX_FETCH_BYTES and data.count(0) == MAX_FETCH_BYTES
    assert peak < MAX_FETCH_BYTES + MIB


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", RAISING)
async def test_gzip_bomb_with_the_kb_limit_holds_only_the_buffer_and_the_text(monkeypatch, reader):
    """Le texte rendu pèse lui-même `max_bytes` : le pic compte le tampon lu et ce texte, rien d'autre."""
    _serve(monkeypatch, _sliced(_compressed_zeros(256 * MIB, 16 + zlib.MAX_WBITS)), {"content-encoding": "gzip"})
    text, peak = await _peak(reader(MAX_FETCH_BYTES))
    assert len(text) == MAX_FETCH_BYTES
    assert peak < 2 * MAX_FETCH_BYTES + MIB


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", RAISING)
async def test_stacked_gzip_is_refused_before_any_decoding(monkeypatch, reader):
    bomb = gzip.compress(_compressed_zeros(256 * MIB, 16 + zlib.MAX_WBITS))
    assert len(bomb) < 4096
    seen = _serve(monkeypatch, _sliced(bomb), {"content-encoding": "gzip, gzip"})
    tracemalloc.start()
    tracemalloc.reset_peak()
    try:
        with pytest.raises(ResponseRefused) as e:
            await reader(200_000)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert e.value.reason == "content_encoding"
    assert seen.served == 0
    assert peak < MIB


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("member_size", [MIB, 16 * 1024])
async def test_thousand_concatenated_gzip_members_stay_bounded(monkeypatch, reader, member_size):
    member = _compressed_zeros(member_size, 16 + zlib.MAX_WBITS)
    seen = _serve(monkeypatch, _sliced(member * 1000, 4096), {"content-encoding": "gzip"})
    max_bytes = 200_000
    text, peak = await _peak(reader(max_bytes))
    assert text == "\x00" * max_bytes
    assert peak < max_bytes + MIB
    assert seen.served < len(member) * 1000


@pytest.mark.asyncio
async def test_tiny_gzip_members_stop_at_the_member_cap(monkeypatch):
    member = gzip.compress(b"x")
    seen = _serve(monkeypatch, _sliced(member * 100_000, 4096), {"content-encoding": "gzip"})
    started = time.monotonic()
    assert await _get(MIB) == "x" * safe_fetch.body._MAX_GZIP_MEMBERS
    assert time.monotonic() - started < 2
    assert seen.served <= len(member) * safe_fetch.body._MAX_GZIP_MEMBERS + 2 * 4096


@pytest.mark.asyncio
async def test_gzip_members_served_one_byte_at_a_time(monkeypatch):
    parts = [PAGE_BYTES[:300], PAGE_BYTES[300:700], PAGE_BYTES[700:1000]]
    _serve(monkeypatch, _sliced(b"".join(gzip.compress(p) for p in parts), 1), {"content-encoding": "gzip"})
    assert await _get(5000) == PAGE_BYTES[:1000].decode("utf-8", errors="replace")


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
async def test_truncated_gzip_gives_its_decoded_start(monkeypatch, reader):
    whole = gzip.compress(PAGE_BYTES)
    _serve(monkeypatch, _sliced(whole[:len(whole) // 2], 512), {"content-encoding": "gzip"})
    text = await reader(len(PAGE_BYTES))
    assert len(text) > 1000 and PAGE.startswith(text.rstrip("\ufffd"))


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
async def test_concatenated_gzip_members_are_all_decoded(monkeypatch, reader):
    thirds = [PAGE_BYTES[:20_000], PAGE_BYTES[20_000:40_000], PAGE_BYTES[40_000:]]
    body = b"".join(gzip.compress(part) for part in thirds) + b"\x00" * 16
    _serve(monkeypatch, _sliced(body, 700), {"content-encoding": "gzip"})
    assert await reader(len(PAGE_BYTES) + 10) == PAGE
    assert await reader(45_000) == PAGE_BYTES[:45_000].decode()


EMPTY_DEFLATE_BLOCK = b"\x00\x00\x00\xff\xff"
ENDLESS = {
    "deflate-zlib": ("deflate", _endless(EMPTY_DEFLATE_BLOCK * 800, b"\x78\x9c")),
    "deflate-brut": ("deflate", _endless(EMPTY_DEFLATE_BLOCK * 800)),
    "gzip-membres-vides": ("gzip", _endless(gzip.compress(b"") * 200)),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("name", ENDLESS)
async def test_endless_stream_that_decodes_to_nothing_stops_after_max_bytes_raw(monkeypatch, reader, name):
    coding, chunks = ENDLESS[name]
    seen = _serve(monkeypatch, chunks, {"content-encoding": coding})
    assert await reader(10_000) == ""
    assert 10_000 < seen.served <= 10_000 + 4000 + 2


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", RAISING)
@pytest.mark.parametrize("coding", ["br", "zstd", "compress", "exotique", "utf-8", "binary", "gzip, identity",
                                    "deflate,gzip", "none, gzip"])
async def test_undecoded_or_stacked_coding_is_refused(monkeypatch, reader, coding):
    seen = _serve(monkeypatch, _sliced(gzip.compress(PAGE_BYTES)), {"content-encoding": coding})
    with pytest.raises(ResponseRefused) as e:
        await reader(1000)
    assert e.value.reason == "content_encoding" and seen.served == 0


def _bad_crc(data: bytes) -> bytes:
    return data[:-8] + bytes(b ^ 0xFF for b in data[-8:-4]) + data[-4:]


CORRUPT = [
    (b"ceci n'est pas du gzip", "gzip"),
    (_bad_crc(gzip.compress(PAGE_BYTES[:500])), "gzip"),
    (gzip.compress(PAGE_BYTES[:500]) + b"\x1f\x8b" + b"\xff" * 30, "gzip"),
    (b"\x78\x9c" + b"\xff" * 64, "deflate"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", RAISING)
@pytest.mark.parametrize("body, coding", CORRUPT)
async def test_corrupt_compressed_body_is_a_fetch_error(monkeypatch, reader, body, coding):
    _serve(monkeypatch, _sliced(body), {"content-encoding": coding})
    with pytest.raises(safe_fetch.FetchError) as e:
        await reader(10_000)
    assert e.value.reason == "content_encoding" and not isinstance(e.value, zlib.error)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 503])
@pytest.mark.parametrize("body, coding", [
    *CORRUPT,
    (gzip.compress(PAGE_BYTES), "br"),
    (gzip.compress(_compressed_zeros(256 * MIB, 16 + zlib.MAX_WBITS)), "gzip, gzip"),
])
async def test_signed_post_keeps_the_status_of_a_refused_body_and_ignores_the_body(monkeypatch, status, body, coding):
    seen = _serve(monkeypatch, _sliced(body), {"content-encoding": coding}, status=status,
                  content_type="application/json")
    out = await safe_fetch.signed_post(URL, b"{}", None, ip=PUBLIC_IP, max_bytes=10_000)
    assert (out.status, out.text, out.is_json, out.data) == (status, "", False, None)
    assert seen.served == 0 or coding in ("gzip", "deflate")


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
async def test_empty_gzip_body_and_spaced_uppercase_header(monkeypatch, reader):
    _serve(monkeypatch, lambda: iter(()), {"content-encoding": "gzip"})
    assert await reader(1000) == ""
    _serve(monkeypatch, _sliced(gzip.compress(PAGE_BYTES)), {"content-encoding": " GZIP "})
    assert await reader(len(PAGE_BYTES)) == PAGE
    _serve(monkeypatch, _sliced(PAGE_BYTES), {"content-encoding": "Identity"})
    assert await reader(len(PAGE_BYTES)) == PAGE
    _serve(monkeypatch, _sliced(PAGE_BYTES), {"content-encoding": " None "})
    assert await reader(len(PAGE_BYTES)) == PAGE


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", READERS)
async def test_every_read_asks_for_gzip_and_deflate_only(monkeypatch, reader):
    seen = _serve(monkeypatch, _sliced(PAGE_BYTES))
    await reader(100)
    assert [r.headers.get_list("accept-encoding") for r in seen.requests] == [["gzip, deflate"]]


@pytest.mark.asyncio
async def test_accept_encoding_given_by_the_caller_is_replaced(monkeypatch):
    seen = _serve(monkeypatch, _sliced(b"{}"))
    await safe_fetch.safe_post_json_read(URL, {}, headers={"accept-encoding": "br", "X-Note": "1"})
    await safe_fetch.signed_post(URL, b"{}", None, ip=PUBLIC_IP, headers={"Accept-Encoding": "br, zstd"})
    assert [r.headers.get_list("accept-encoding") for r in seen.requests] == [["gzip, deflate"]] * 2
    assert seen.requests[0].headers["x-note"] == "1"


@pytest.mark.asyncio
async def test_no_httpx_client_reads_proxy_or_certificates_from_the_environment(monkeypatch, tmp_path):
    seen = _serve(monkeypatch, _sliced(b"{}"), content_type="video/mp4")
    await safe_fetch.safe_get(URL, 100)
    await safe_fetch.safe_get_follow(URL, 100)
    await safe_fetch.safe_post_json_read(URL, {})
    await safe_fetch.safe_post_json(URL, {})
    await safe_fetch.safe_probe(URL)
    await safe_fetch.signed_post(URL, b"{}", None, ip=PUBLIC_IP)
    await safe_fetch.download("https://partner.example.test/v.mp4", tmp_path / "v.mp4", 100, ["video/"])
    assert len(seen.clients) == 7
    assert all(k.get("trust_env") is False for k in seen.clients)


@pytest.mark.asyncio
async def test_signed_post_without_max_bytes_reads_a_bounded_start(monkeypatch):
    seen = _serve(monkeypatch, _endless(b"x" * 65536))
    out = await safe_fetch.signed_post(URL, b"{}", None, ip=PUBLIC_IP, max_chars=100)
    assert out.status == 200 and out.text == "x" * 100 and not out.is_json
    assert seen.served <= safe_fetch.signed._SIGNED_POST_MAX_BYTES + 65536
