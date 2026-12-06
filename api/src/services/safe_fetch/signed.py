"""POST JSON signe (HMAC) vers une URL publique, connexion epinglee, sans redirection."""
import asyncio
import hashlib
import hmac
import ipaddress
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from .address import _is_public_ip, pin_url, resolve_public_ip
from .body import _decoded, _read_bounded
from .errors import FetchError, FetchTimeout, NotPublic, RedirectRefused, Unreachable


_SIGNED_POST_TOTAL_S = 10
_SIGNED_POST_RESERVED = {"host", "content-type", "content-length", "transfer-encoding",
                         "x-chapote-timestamp", "x-chapote-signature", "x-chapote-delivery"}
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")


def _valid_header(name: Any, value: Any) -> bool:
    return (isinstance(name, str) and _HEADER_NAME.fullmatch(name) is not None
            and isinstance(value, str) and value.isascii() and value.isprintable())


@dataclass(frozen=True)
class SignedResponse:
    status: int
    text: str
    is_json: bool = False
    data: Any = None


async def signed_post(url: str, body: bytes, secret: Optional[str], *,
                      timestamped: bool = True, delivery: Optional[str] = None,
                      ip: Optional[str] = None, max_chars: int = 2000,
                      headers: Optional[dict] = None, max_bytes: Optional[int] = None) -> SignedResponse:
    """POST JSON signe vers une URL https publique, connexion epinglee sur `ip`
    (resolue ici si absente), aucune redirection, 10 s au total, lecture de la reponse comprise.

    Horodate : `X-Chapote-Timestamp: <ts>`, `X-Chapote-Delivery: <delivery>` et
    `X-Chapote-Signature: sha256=HMAC(secret, "<ts>." + corps)`.
    Corps seul (`timestamped=False`) : `X-Chapote-Signature: sha256=HMAC(secret, corps)`.
    Sans secret, aucune signature. Le texte de la reponse est coupe a `max_chars`. Avec `max_bytes`, la reponse est
    lue en flux et s'arrete a `max_bytes` octets : texte et JSON ne portent que sur ce debut.
    `headers` s'ajoutent tels quels ; Host, Content-Type, Content-Length, Transfer-Encoding et les
    X-Chapote-Timestamp, -Signature et -Delivery qu'ils contiendraient sont ignores, quelle que soit la casse.
    Leve FetchError (https, IP invalide ou non publique, en-tete hors ASCII imprimable, hote injoignable,
    delai depasse) ou RedirectRefused."""
    if urlparse(url).scheme != "https":
        raise FetchError("URL invalide (https:// requis)")
    if ip is None:
        ip = await resolve_public_ip(url)
    else:
        try:
            parsed_ip = ipaddress.ip_address(ip)
        except ValueError:
            raise FetchError("Adresse invalide (refusée)")
        if not _is_public_ip(parsed_ip):
            raise NotPublic("Adresse non publique (refusée)")
    pinned_url, host_header, hostname = pin_url(url, ip)

    final_headers = {"Content-Type": "application/json", "Host": host_header}
    signed = body
    if timestamped:
        ts = str(int(time.time()))
        final_headers["X-Chapote-Timestamp"] = ts
        if delivery:
            final_headers["X-Chapote-Delivery"] = delivery
        signed = ts.encode() + b"." + body
    if secret:
        digest = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
        final_headers["X-Chapote-Signature"] = f"sha256={digest}"
    for name, value in (headers or {}).items():
        if not _valid_header(name, value):
            raise FetchError("En-tête invalide")
        if name.lower() not in _SIGNED_POST_RESERVED:
            final_headers[name] = value

    request = {"content": body, "headers": final_headers, "extensions": {"sni_hostname": hostname}}
    raw = None
    try:
        async with asyncio.timeout(_SIGNED_POST_TOTAL_S):
            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
                if max_bytes is None:
                    resp = await client.post(pinned_url, **request)
                    status, text = resp.status_code, resp.text
                else:
                    async with client.stream("POST", pinned_url, **request) as resp:
                        status = resp.status_code
                        raw = b"" if 300 <= status < 400 else await _read_bounded(resp, max_bytes)
                        text = _decoded(raw, resp.charset_encoding)
    except TimeoutError:
        raise FetchTimeout("délai dépassé")
    except httpx.HTTPError as exc:
        raise Unreachable(f"hôte injoignable ({type(exc).__name__})")
    if 300 <= status < 400:
        raise RedirectRefused("Redirection refusée par sécurité")
    try:
        data = resp.json() if raw is None else json.loads(raw)
    except ValueError:
        return SignedResponse(status, text[:max_chars])
    return SignedResponse(status, text[:max_chars], True, data)
