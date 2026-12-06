"""Adresses du fetch sortant : IP publique, resolution DNS unique, epinglage et controle d'URL sans DNS."""
import asyncio
import ipaddress
import socket
from urllib.parse import urlparse, urlunparse

import httpx

from .errors import FetchError, HostNotFound, NotPublic, UrlRefused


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
    """(pinned_url, host_header, hostname) : l'hote de l'URL est remplace par
    l'IP validee, le Host HTTP et le SNI TLS restent le hostname d'origine.

    Helper PARTAGE (anti DNS-rebinding) des envois de safe_fetch. Toute requete
    epinglee doit passer pinned_url + header Host=host_header +
    extensions={"sni_hostname": hostname} a httpx. Un nom internationalise est
    rendu en IDNA (`xn--…`), comme le resolveur l'a recu ; un nom que l'IDNA
    refuse leve UnicodeError."""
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
    """Raison du refus de `download` pour cette URL avant toute connexion (`scheme`, `credentials`, `url`,
    `not_public`), ou None ; aucune resolution DNS : d'un nom d'hote autre que localhost, seule la forme est jugee
    ici, l'adresse l'est a la resolution. Une IPv4 ecrite autrement qu'en quatre nombres decimaux (`127.1`,
    `2130706433`, `0x7f000001`) est refusee : `not_public` si l'adresse lue n'est pas publique, `url` sinon."""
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
