"""Messages privés Instagram en direct : Meta prévient (webhook « messages »), cm.chapote.fr relit.

Rien n'est stocké du message lui-même : le webhook ne fait que noter « le compte X a du nouveau à
l'instant T » (Redis, partagé entre les workers ; repli mémoire si Redis manque). Les pages ouvertes
attendent ce signal (GET /api/cm/inbox/wait, attente longue) puis relisent la conversation par l'API,
comme avant.
"""
import asyncio
import hashlib
import hmac
import logging
import time
from typing import Iterable, Optional

from src.core.config import settings
from src.services.rate_limit import _get_redis, _redis_failed

logger = logging.getLogger("cm.ig_live")

_KEY = "cm:igdm:"
_TTL = 2 * 24 * 3600
_memory: dict[str, float] = {}


def signature_ok(body: bytes, header: Optional[str]) -> bool:
    """En-tête X-Hub-Signature-256 = « sha256=<hmac du corps avec le secret de l'app Instagram> »."""
    secret = settings.INSTAGRAM_CLIENT_SECRET
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header[7:].strip().lower(), expected)


def touched_ids(payload: dict) -> set[str]:
    """IDs des comptes Instagram concernés par un envoi de Meta (objet « instagram », champ messages)."""
    if not isinstance(payload, dict) or payload.get("object") != "instagram":
        return set()
    out: set[str] = set()
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        events = entry.get("messaging") or []
        changes = [c for c in (entry.get("changes") or []) if isinstance(c, dict) and str(c.get("field", "")).startswith("message")]
        if (events or changes) and entry.get("id"):
            out.add(str(entry["id"]))
        for ev in events:   # l'autre côté de la conversation peut aussi être un de nos comptes
            for side in ("sender", "recipient"):
                sid = ((ev or {}).get(side) or {}).get("id")
                if sid:
                    out.add(str(sid))
    return out


async def mark(ids: Iterable[str]) -> None:
    now = time.time()
    ids = [i for i in ids if i]
    if not ids:
        return
    r = _get_redis()
    if r is not None:
        try:
            pipe = r.pipeline()
            for i in ids:
                pipe.set(_KEY + i, repr(now), ex=_TTL)
            await pipe.execute()
            return
        except Exception as exc:  # pragma: no cover - panne Redis
            _redis_failed(exc)
    for i in ids:
        _memory[i] = now


async def last(ids: Iterable[str]) -> float:
    ids = [i for i in ids if i]
    if not ids:
        return 0.0
    r = _get_redis()
    if r is not None:
        try:
            vals = await r.mget([_KEY + i for i in ids])
            return max([float(v) for v in vals if v] or [0.0])
        except Exception as exc:  # pragma: no cover
            _redis_failed(exc)
    return max([_memory.get(i, 0.0) for i in ids] or [0.0])


async def wait(ids: list[str], since: float, timeout: float = 25.0, step: float = 1.0) -> float:
    """Attend qu'un des comptes ait du nouveau après `since` ; rend l'heure du dernier signal."""
    end = time.monotonic() + timeout
    while True:
        at = await last(ids)
        if at > since or time.monotonic() >= end:
            return at
        await asyncio.sleep(step)
