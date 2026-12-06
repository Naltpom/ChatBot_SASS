"""Lecture bornee d'un corps de reponse, decompression comprise, et decodage texte de son debut."""
import codecs
import zlib
from typing import Optional

import httpx

from .errors import ResponseRefused


ACCEPT_ENCODING = "gzip, deflate"
_GZIP_MAGIC = b"\x1f\x8b"
_DECODED_CODINGS = {"identity", "gzip", "x-gzip", "deflate"}
_STEP = 64 * 1024
_MAX_GZIP_MEMBERS = 1000


def _content_coding(resp: httpx.Response) -> str:
    """Seul codage du corps, en minuscules (`none` vaut `identity`) ; refuse un codage non decode ou empile."""
    codings = [c.strip().lower() for c in resp.headers.get("content-encoding", "").split(",") if c.strip()]
    if not codings or codings == ["none"]:
        return "identity"
    if len(codings) > 1 or codings[0] not in _DECODED_CODINGS:
        raise ResponseRefused("Encodage de contenu refusé", reason="content_encoding")
    return codings[0]


def _has_zlib_header(head: bytes) -> bool:
    return head[0] & 0x0F == 8 and head[0] >> 4 <= 7 and (head[0] << 8 | head[1]) % 31 == 0


class _BoundedDecoder:
    """Decompresse par morceaux de `_STEP` octets au plus, directement dans le tampon de l'appelant.

    gzip : membres concatenes decodes l'un apres l'autre, `_MAX_GZIP_MEMBERS` au plus (au-dela la lecture s'arrete
    sur ce qui est decode) ; octets de fin qui ne commencent pas un membre ignores, octets de fin qui commencent par
    l'en-tete gzip mais n'en sont pas un : ResponseRefused `content_encoding`.
    deflate : zlib si l'en-tete zlib est valide, sinon deflate brut (serveurs qui oublient l'en-tete)."""

    def __init__(self, coding: str):
        self._gzip = coding != "deflate"
        self._head = b""
        self._obj = None
        self._members = 0
        self.done = False

    def _start(self, data: bytes) -> bytes:
        """Ouvre le decompresseur d'un membre des que ses deux premiers octets sont la ; rend les octets a decoder."""
        self._head += data
        if len(self._head) < 2:
            return b""
        data, self._head = self._head, b""
        if self._gzip:
            if (self._members and not data.startswith(_GZIP_MAGIC)) or self._members >= _MAX_GZIP_MEMBERS:
                self.done = True
                return b""
            self._obj = zlib.decompressobj(16 + zlib.MAX_WBITS)
        else:
            self._obj = zlib.decompressobj(zlib.MAX_WBITS if _has_zlib_header(data) else -zlib.MAX_WBITS)
        self._members += 1
        return data

    def feed(self, data: bytes, out: bytearray, max_bytes: int) -> None:
        """Ajoute a `out` les octets decodes de `data` tant que `out` a moins de `max_bytes` octets ; le reste non
        consomme de `data` est abandonne. Un appel a `decompress` sans entree vide la sortie que zlib retient
        encore quand la precedente a rempli sa part."""
        try:
            while not self.done and len(out) < max_bytes:
                if self._obj is None:
                    if not data:
                        return
                    data = self._start(data)
                    continue
                want = min(_STEP, max_bytes - len(out))
                piece = self._obj.decompress(data, want)
                out += piece
                if self._obj.eof:
                    data = self._obj.unused_data
                    if self._gzip:
                        self._obj = None
                    else:
                        self.done = True
                elif len(piece) < want:
                    return
                else:
                    data = self._obj.unconsumed_tail
        except zlib.error:
            raise ResponseRefused("Réponse compressée illisible", reason="content_encoding")


async def _read_bounded(resp: httpx.Response, max_bytes: int) -> bytearray:
    """Les `max_bytes` premiers octets du corps decode, lu en flux par `aiter_raw`, dans un seul tampon rendu tel quel
    (`.decode`, `json.loads` et `_decoded` l'acceptent : pas de copie en `bytes`).

    Codages decodes : identity (ou `none`), gzip, x-gzip, deflate ; tout autre codage, ou plusieurs empiles, leve
    ResponseRefused `content_encoding` avant toute lecture, comme un flux compresse illisible. La lecture
    s'arrete des que `max_bytes` octets sont decodes ou que plus de `max_bytes` octets bruts sont lus : la memoire
    reste de l'ordre de `max_bytes` + 64 Kio + un morceau brut, quel que soit le taux de compression."""
    coding = _content_coding(resp)
    decoder = None if coding == "identity" else _BoundedDecoder(coding)
    out = bytearray()
    if max_bytes <= 0:
        return out
    raw = 0
    async for chunk in resp.aiter_raw():
        raw += len(chunk)
        if decoder is None:
            out += memoryview(chunk)[:max_bytes - len(out)]
        else:
            decoder.feed(chunk, out, max_bytes)
        if len(out) >= max_bytes or raw > max_bytes or (decoder is not None and decoder.done):
            break
    return out


def _decoded(data: bytes | bytearray, charset: Optional[str]) -> str:
    """Texte d'un debut de corps : un caractere coupe a la fin est laisse de cote."""
    try:
        decoder = codecs.getincrementaldecoder(charset or "utf-8")(errors="replace")
    except LookupError:
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    return decoder.decode(data)
