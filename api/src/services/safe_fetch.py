"""Fetch HTTP sortant SECURISE (anti-SSRF) : ingestion KB, sondes, client MCP, notifications, appels signes et
telechargement de fichiers distants.

https uniquement, resolution DNS UNIQUE avec rejet des IP non publiques, connexion EPINGLEE sur l'IP validee (anti
DNS-rebinding TOCTOU : httpx ne re-resout pas l'hote, le Host HTTP et le SNI TLS — verification du certificat
comprise — restent le hostname d'origine), aucun redirect suivi sauf par safe_get_follow qui revalide chaque saut,
timeout 10 s par defaut (remplacable par l'appelant), lecture bornee en stream.
"""
import asyncio
import codecs
import errno
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import tempfile
import time
from contextlib import asynccontextmanager, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncIterator, Optional, Sequence, Union
from urllib.parse import urljoin, urlparse, urlunparse

import httpx


class FetchError(Exception):
    """Erreur de fetch sortant : message FR montrable a l'utilisateur, `reason` code court et stable,
    `retryable` vrai quand un nouvel essai plus tard peut reussir."""
    reason = "error"
    retryable = False

    def __init__(self, message: str = "", *, reason: Optional[str] = None, retryable: Optional[bool] = None):
        super().__init__(message)
        if reason is not None:
            self.reason = reason
        if retryable is not None:
            self.retryable = retryable


class UrlRefused(FetchError):
    """URL refusee avant toute connexion : `scheme`, `credentials`, `url`, ou `not_public` (NotPublic)."""
    reason = "url"


class RedirectRefused(FetchError):
    """Reponse 3xx d'un envoi qui ne suit aucune redirection."""
    reason = "redirect"


class HostNotFound(FetchError):
    """Nom d'hote sans adresse ; reessayable sur un echec DNS temporaire (EAI_AGAIN)."""
    reason = "unresolvable"


class NotPublic(UrlRefused):
    """Adresse resolue ou donnee non publique."""
    reason = "not_public"


class FetchTimeout(FetchError):
    """Delai depasse."""
    reason = "timeout"
    retryable = True


class Unreachable(FetchError):
    """Hote injoignable (connexion, TLS, protocole)."""
    reason = "unreachable"
    retryable = True


class HttpError(FetchError):
    """Statut HTTP d'erreur (`status`), raison `http_<code>`, reessayable pour 5xx, 408 et 429."""

    def __init__(self, status: int):
        super().__init__(f"réponse HTTP {status}", reason=f"http_{status}")
        self.status = status
        self.retryable = status >= 500 or status in (408, 429)


class ResponseRefused(FetchError):
    """Reponse refusee avant ou pendant sa lecture : `content_type`, `content_encoding` ou `too_large`."""


_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")


def _is_public_ip(ip: "ipaddress._BaseAddress") -> bool:
    """is_global, mais re-valide aussi l'IPv4 EMBARQUEE des adresses IPv6 de
    transition (6to4 2002::/16, IPv4-mapped ::ffff:0:0/96, NAT64 64:ff9b::/96).

    `is_global` ne re-teste pas systematiquement l'IPv4 encapsulee : NAT64 vers
    169.254.169.254 passe is_global=True sur CPython 3.11. On extrait l'IPv4 et
    on exige qu'elle soit elle-meme publique (defense en profondeur, ne repose
    pas seul sur is_global — cf. CVE-2024-4032)."""
    if not ip.is_global:
        return False
    if ip.version == 6:
        embedded = ip.sixtofour or ip.ipv4_mapped
        if embedded is None and ip in _NAT64_PREFIX:
            embedded = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if embedded is not None and not embedded.is_global:
            return False
    return True


async def resolve_public_ip(url: str) -> str:
    """https:// + resolution DNS UNIQUE : TOUTES les IP resolues doivent etre
    publiques (is_global exclut prive/loopback/link-local/reserve/multicast/
    unspecified, + re-validation de l'IPv4 embarquee des adresses de transition),
    et la connexion se fera ensuite sur l'IP retournee — jamais de seconde
    resolution (anti DNS-rebinding TOCTOU)."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise FetchError("URL invalide (https:// requis)")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(parsed.hostname, None)
    except OSError as exc:
        temporary = isinstance(exc, socket.gaierror) and exc.errno == socket.EAI_AGAIN
        raise HostNotFound("Hôte introuvable", retryable=temporary)
    ips: list = []
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            raise NotPublic("Adresse non publique (refusée)")
        if not _is_public_ip(ip):
            raise NotPublic("Adresse non publique (refusée)")
        ips.append(ip)
    if not ips:
        raise HostNotFound("Hôte introuvable")
    # IPv4 d'abord (chemin le plus repandu), sinon la premiere IPv6 validee
    for ip in ips:
        if ip.version == 4:
            return str(ip)
    return str(ips[0])


def pin_url(url: str, ip: str) -> tuple[str, str, str]:
    """(pinned_url, host_header, hostname) : l'hote de l'URL est remplace par
    l'IP validee, le Host HTTP et le SNI TLS restent le hostname d'origine.

    Helper PARTAGE (anti DNS-rebinding) des envois de ce module. Toute requete
    epinglee doit passer pinned_url + header Host=host_header +
    extensions={"sni_hostname": hostname} a httpx."""
    parsed = urlparse(url)
    hostname = parsed.hostname
    host = f"[{hostname}]" if ":" in hostname else hostname
    host_header = host if parsed.port in (None, 443) else f"{host}:{parsed.port}"
    netloc = f"[{ip}]" if ":" in ip else ip
    if parsed.port:
        netloc += f":{parsed.port}"
    return urlunparse(parsed._replace(netloc=netloc)), host_header, hostname


@asynccontextmanager
async def _pinned_stream(method: str, url: str, *, headers: Optional[dict] = None,
                         **stream_kwargs) -> AsyncIterator[httpx.Response]:
    """Ouvre un stream httpx EPINGLE (anti DNS-rebinding), helper PARTAGE des
    fetch sortants : resolution DNS unique avec rejet des IP non publiques,
    connexion sur l'IP validee mais Host HTTP + SNI TLS = hostname d'origine,
    aucun redirect, timeout 10 s sauf `timeout` passe dans `stream_kwargs`. Le
    `Host` est toujours impose (ecrase tout Host fourni dans `headers`),
    `extensions={"sni_hostname": ...}` ajoute.

    L'appelant lit le corps (borne) DANS le `async with` ; un delai httpx depasse
    devient FetchTimeout, toute autre httpx.HTTPError Unreachable. NE filtre PAS
    le code de statut (chaque appelant a ses propres regles : 3xx/non-200/non-2xx)."""
    ip = await resolve_public_ip(url)
    pinned_url, host_header, hostname = pin_url(url, ip)
    final_headers = dict(headers or {})
    final_headers["Host"] = host_header
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            async with client.stream(
                method, pinned_url,
                headers=final_headers,
                extensions={"sni_hostname": hostname},
                **stream_kwargs,
            ) as resp:
                yield resp
    except httpx.TimeoutException:
        raise FetchTimeout("délai dépassé")
    except httpx.HTTPError:
        raise Unreachable("hôte injoignable")


async def _read_bounded(resp: httpx.Response, max_bytes: int) -> bytes:
    """Lecture en stream coupee a max_bytes (le corps reel peut etre plus gros :
    on s'arrete des qu'on a assez)."""
    read = 0
    parts: list[bytes] = []
    async for part in resp.aiter_bytes():
        parts.append(part)
        read += len(part)
        if read >= max_bytes:
            break
    return b"".join(parts)[:max_bytes]


async def safe_get(url: str, max_bytes: int) -> str:
    """GET borne : 3xx refusees, lecture en stream coupee a max_bytes,
    decodage texte tolerant (le HTML/XML sera de toute facon re-nettoye)."""
    async with _pinned_stream(
        "GET", url, headers={"User-Agent": "Chapote-KB/1.0"},
    ) as resp:
        if 300 <= resp.status_code < 400:
            raise FetchError("Redirection refusée par sécurité")
        if resp.status_code != 200:
            raise FetchError(f"réponse HTTP {resp.status_code}")
        data = await _read_bounded(resp, max_bytes)
    return data.decode("utf-8", errors="replace")


async def safe_get_follow(url: str, max_bytes: int, max_redirects: int = 4) -> tuple[str, str]:
    """GET qui SUIT les redirections, en restant 100 % anti-SSRF : CHAQUE saut
    repasse par `_pinned_stream` (resolution DNS unique + rejet des IP non
    publiques + epinglage sur l'IP validee, Host/SNI = hostname d'origine). La
    cible d'un 3xx est resolue via urljoin (Location relatif accepte) puis
    re-validee au tour suivant ; un saut vers http:// (non https) ou une IP
    privee leve FetchError. Boucle bornee a `max_redirects`.

    Renvoie (texte decode, url_finale). Sert au crawl des sites prospects, qui
    redirigent quasi toujours (www<->apex, http->https, slash final)."""
    current = url
    for _ in range(max_redirects + 1):
        async with _pinned_stream(
            "GET", current, headers={"User-Agent": "Chapote-KB/1.0"},
        ) as resp:
            if 300 <= resp.status_code < 400:
                location = resp.headers.get("location")
                if not location:
                    raise FetchError("Redirection sans cible")
                current = urljoin(current, location)
                continue
            if resp.status_code != 200:
                raise FetchError(f"réponse HTTP {resp.status_code}")
            data = await _read_bounded(resp, max_bytes)
            return data.decode("utf-8", errors="replace"), current
    raise FetchError("Trop de redirections")


async def safe_probe(url: str) -> int:
    """Probe de statut HTTP : ouvre le MEME stream epingle que safe_get (anti
    SSRF : https + IP publique imposes par resolve_public_ip, Host/SNI =
    hostname d'origine, aucun redirect SUIVI) mais NE rejette PAS les 3xx —
    retourne le code de statut tel quel sans lire le corps. Leve FetchError
    pour non-https / DNS / connexion / IP non publique."""
    async with _pinned_stream(
        "GET", url, headers={"User-Agent": "Chapote-KB/1.0"},
    ) as resp:
        return resp.status_code


async def safe_post_json_read(url: str, payload: dict, headers: Optional[dict] = None,
                              max_bytes: int = 100_000) -> tuple[str, dict]:
    """POST JSON dont la REPONSE est lue (client MCP) : meme pinning que
    safe_get, lecture bornee en stream, retour (corps texte, headers de
    reponse) — les headers servent a Mcp-Session-Id. 3xx refusees, statut
    hors 200-299 refuse (202 tolere : notifications MCP)."""
    post_headers = {"Content-Type": "application/json", **(headers or {})}
    async with _pinned_stream(
        "POST", url, headers=post_headers,
        content=json.dumps(payload).encode(),
    ) as resp:
        if 300 <= resp.status_code < 400:
            raise FetchError("Redirection refusée par sécurité")
        if not 200 <= resp.status_code < 300:
            raise FetchError(f"réponse HTTP {resp.status_code}")
        data = await _read_bounded(resp, max_bytes)
        resp_headers = dict(resp.headers)
    return data.decode("utf-8", errors="replace"), resp_headers


async def safe_post_json(url: str, payload: dict) -> None:
    """POST JSON de notification (webhook handoff) : meme pinning, pas de
    signature HMAC (notification simple), reponse ignoree. En stream comme
    safe_get : le corps de reponse (cible controlee par un tiers) n'est
    JAMAIS lu en memoire, le contexte ferme la connexion sans le charger."""
    async with _pinned_stream("POST", url, json=payload):
        pass  # statut/corps ignores volontairement (notification)


_SIGNED_POST_TOTAL_S = 10
_SIGNED_POST_RESERVED = {"host", "content-type", "content-length", "transfer-encoding",
                         "x-chapote-timestamp", "x-chapote-signature", "x-chapote-delivery"}
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")


def _valid_header(name: Any, value: Any) -> bool:
    return (isinstance(name, str) and _HEADER_NAME.fullmatch(name) is not None
            and isinstance(value, str) and value.isascii() and value.isprintable())


def _decoded(data: bytes, charset: Optional[str]) -> str:
    """Texte d'un debut de corps : un caractere coupe a la fin est laisse de cote."""
    try:
        decoder = codecs.getincrementaldecoder(charset or "utf-8")(errors="replace")
    except LookupError:
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    return decoder.decode(data)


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


DOWNLOAD_TOTAL_S = 300.0


@dataclass(frozen=True)
class Downloaded:
    size: int
    content_type: str


def _check_download_url(url: str) -> None:
    try:
        parsed = urlparse(url)
        parsed.port  # leve ValueError sur un port invalide
    except ValueError:
        raise UrlRefused("URL invalide", reason="url")
    if parsed.port == 0:
        raise UrlRefused("URL invalide", reason="url")
    if parsed.scheme != "https":
        raise UrlRefused("URL invalide (https:// requis)", reason="scheme")
    if "@" in parsed.netloc:
        raise UrlRefused("Identifiants refusés dans l'URL", reason="credentials")
    host = (parsed.hostname or "").rstrip(".")
    if not host:
        raise UrlRefused("URL invalide", reason="url")
    if host == "localhost" or host.endswith(".localhost"):
        raise NotPublic("Adresse non publique (refusée)")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return
    if not _is_public_ip(ip):
        raise NotPublic("Adresse non publique (refusée)")


def _accepted(content_type: str, accept: Sequence[str]) -> bool:
    return bool(content_type) and any(
        content_type.startswith(a.lower()) if a.endswith("/") else content_type == a.lower() for a in accept)


def _checked_download(resp: httpx.Response, max_bytes: int, accept: Sequence[str]) -> str:
    if 300 <= resp.status_code < 400:
        raise RedirectRefused("Redirection refusée par sécurité")
    if resp.status_code != 200:
        raise HttpError(resp.status_code)
    if resp.headers.get("content-encoding", "").strip().lower() not in ("", "identity"):
        raise ResponseRefused("Encodage de contenu refusé", reason="content_encoding")
    content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    if not _accepted(content_type, accept):
        raise ResponseRefused("Type de fichier refusé", reason="content_type")
    length = resp.headers.get("content-length", "").strip()
    if length.isdigit() and int(length) > max_bytes:
        raise ResponseRefused("Fichier trop volumineux", reason="too_large")
    return content_type


@contextmanager
def _disk_errors():
    try:
        yield
    except OSError as exc:
        raise FetchError("Écriture du fichier impossible", reason="disk",
                         retryable=exc.errno == errno.ENOSPC) from exc


async def download(url: str, dest: Union[str, os.PathLike], max_bytes: int, accept: Sequence[str], *,
                   timeout: float = DOWNLOAD_TOTAL_S, connect_timeout: float = 10,
                   read_timeout: float = 30) -> Downloaded:
    """GET d'un fichier distant ecrit en flux dans `dest`, rend `Downloaded(size, content_type)`.

    `accept` : types admis, un element finissant par `/` est un prefixe (`"video/"`), sinon un type exact
    (`"application/pdf"`), compare au `Content-Type` sans ses parametres. `timeout` borne tout le
    telechargement, `connect_timeout` et `read_timeout` chaque connexion et chaque lecture.
    Un `Content-Encoding` autre que `identity` est refuse et le corps est lu brut : aucun decodeur ne tourne.
    Ecrit dans un fichier temporaire (0600) du dossier de `dest`, synchronise sur le disque puis renomme en `dest`
    seulement en cas de succes : en cas d'erreur, rien ne reste sur le disque. Leve TypeError si `accept` est une
    chaine, UrlRefused (`scheme`, `credentials`, `url`, `not_public` avant toute connexion), HostNotFound,
    RedirectRefused (3xx, corps non lu), HttpError, ResponseRefused (`content_type`, `content_encoding`,
    `too_large`), FetchTimeout, Unreachable ou FetchError `disk` (ecriture impossible, reessayable si disque plein)."""
    if isinstance(accept, str):
        raise TypeError("accept doit être une suite de types, pas une chaîne")
    _check_download_url(url)
    target = Path(dest)
    tmp: Optional[str] = None
    try:
        async with asyncio.timeout(timeout):
            async with _pinned_stream(
                "GET", url, headers={"User-Agent": "Chapote/1.0", "Accept-Encoding": "identity"},
                timeout=httpx.Timeout(read_timeout, connect=connect_timeout),
            ) as resp:
                content_type = _checked_download(resp, max_bytes, accept)
                size = 0
                with _disk_errors():
                    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".part")
                    with os.fdopen(fd, "wb") as out:
                        async for chunk in resp.aiter_raw():
                            size += len(chunk)
                            if size > max_bytes:
                                raise ResponseRefused("Fichier trop volumineux", reason="too_large")
                            out.write(chunk)
                        out.flush()
                        os.fsync(out.fileno())
        with _disk_errors():
            os.replace(tmp, target)
        tmp = None
    except TimeoutError:
        raise FetchTimeout("délai dépassé")
    finally:
        if tmp is not None:
            with suppress(FileNotFoundError):
                os.unlink(tmp)
    return Downloaded(size, content_type)
