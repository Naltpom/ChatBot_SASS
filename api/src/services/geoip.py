"""Pays et ville d'une adresse IP, lus dans la base MMDB de GEOIP_CITY_DB (DB-IP IP to City Lite, licence CC BY 4.0 :
lien d'attribution vers DB-IP.com sur les pages qui affichent le résultat).

La base est ouverte au premier appel et gardée pour le processus. Chemin vide, fichier absent ou illisible : None,
avec un seul avertissement par chemin. Adresse privée, réservée ou invalide : None, sans lire la base. L'inscription
ne dépend jamais de la géolocalisation."""
import ipaddress
import logging
from dataclasses import dataclass
from typing import Any, Optional

import maxminddb

from src.core.config import settings

logger = logging.getLogger(__name__)

CITY_MAX = 120


@dataclass(frozen=True)
class Place:
    country: Optional[str]
    city: Optional[str]


_readers: dict[str, Any] = {}
_warned: set[str] = set()


def _warn_once(path: str, reason: str) -> None:
    if path in _warned:
        return
    _warned.add(path)
    logger.warning("Géolocalisation IP indisponible (%s) : pays et ville non relevés", reason)


def _reader() -> Optional[Any]:
    path = (settings.GEOIP_CITY_DB or "").strip()
    if not path:
        _warn_once(path, "GEOIP_CITY_DB vide")
        return None
    if path in _readers:
        return _readers[path]
    try:
        reader = maxminddb.open_database(path)
    except (OSError, ValueError, maxminddb.InvalidDatabaseError) as e:
        _warn_once(path, f"base illisible : {type(e).__name__}")
        reader = None
    _readers[path] = reader
    return reader


def _public(ip: Optional[str]) -> Optional[str]:
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return str(addr) if addr.is_global else None


def _text(record: Any, *keys: str) -> Optional[str]:
    for key in keys:
        record = record.get(key) if isinstance(record, dict) else None
    return (record.strip() or None) if isinstance(record, str) else None


def lookup(ip: Optional[str]) -> Optional[Place]:
    """Pays (code ISO à deux lettres) et ville (nom anglais) de l'adresse, ou None si rien n'est connu."""
    addr = _public(ip)
    if addr is None:
        return None
    reader = _reader()
    if reader is None:
        return None
    try:
        record = reader.get(addr)
    except (OSError, ValueError, maxminddb.InvalidDatabaseError) as e:
        _warn_once((settings.GEOIP_CITY_DB or "").strip(), f"lecture en échec : {type(e).__name__}")
        return None
    country = _text(record, "country", "iso_code")
    city = _text(record, "city", "names", "en")
    if country is None and city is None:
        return None
    return Place(country.upper()[:2] if country else None, city[:CITY_MAX] if city else None)
