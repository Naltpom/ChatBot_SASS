"""Adresses du fetch sortant : IP publique, resolution DNS unique, epinglage et controle d'URL sans DNS."""
import asyncio
import ipaddress
import socket
from urllib.parse import urlparse, urlunparse

import httpx

from .errors import FetchError, HostNotFound, NotPublic, UrlRefused


_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")


def _is_public_ip(ip: "ipaddress._BaseAddress") -> bool:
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
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise FetchError("URL invalide (https:// requis)")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(parsed.hostname, None)
    except UnicodeError:
        raise UrlRefused("URL invalide", reason="url")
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
    parsed = urlparse(url)
    hostname = parsed.hostname
    if ":" not in hostname:
        hostname = hostname.encode("idna").decode("ascii")
    host = f"[{hostname}]" if ":" in hostname else hostname
    host_header = host if parsed.port in (None, 443) else f"{host}:{parsed.port}"
    netloc = f"[{ip}]" if ":" in ip else ip
    if parsed.port:
        netloc += f":{parsed.port}"
    return urlunparse(parsed._replace(netloc=netloc)), host_header, hostname


def check_download_url(url: object) -> str | None:
    if not isinstance(url, str):
        return "url"
    try:
        _check_download_url(url)
    except UrlRefused as exc:
        return exc.reason
    return None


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
    try:
        # le nom tel que getaddrinfo le recoit, point final compris : `a..` y leve UnicodeError
        encoded = parsed.hostname.encode("idna")
        httpx.URL(url)
    except (ValueError, httpx.InvalidURL):
        raise UrlRefused("URL invalide", reason="url")
    if len(encoded.rstrip(b".")) > 253:
        raise UrlRefused("URL invalide", reason="url")
    if host == "localhost" or host.endswith(".localhost"):
        raise NotPublic("Adresse non publique (refusée)")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is None:
        try:
            # forme abregee, decimale, octale ou hexadecimale (`127.1`, `2130706433`) que getaddrinfo lit comme une IPv4
            packed = socket.inet_aton(host)
        except (OSError, ValueError):
            return
        if _is_public_ip(ipaddress.IPv4Address(packed)):
            raise UrlRefused("URL invalide", reason="url")
        raise NotPublic("Adresse non publique (refusée)")
    if not _is_public_ip(ip):
        raise NotPublic("Adresse non publique (refusée)")
