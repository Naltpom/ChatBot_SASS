"""Journal de diagnostic de cm (lecture seule, jeton de service) : échecs et réussites des connexions
Instagram / TikTok, déconnexions, rappels de Meta. Sert à comprendre un « lien invalide ou expiré » ou une
déconnexion sans avoir accès aux journaux du serveur.

Rien de secret n'y entre : ni code, ni jeton, ni state complet (seulement ses champs utiles et 8 caractères du
jti). Gardé dans Redis (300 derniers événements, 7 jours), sinon en mémoire du processus.
"""
import json
import logging
import time
from collections import deque
from typing import Any, Optional

from src.services.rate_limit import _get_redis, _redis_failed

logger = logging.getLogger("cm.debug")

_KEY = "cm:debug:events"
_MAX = 300
_TTL = 7 * 24 * 3600
_memory: deque = deque(maxlen=_MAX)


def _clean(v: Any) -> Any:
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v if not isinstance(v, str) else v[:500]
    if isinstance(v, dict):
        return {str(k)[:60]: _clean(x) for k, x in list(v.items())[:30]}
    if isinstance(v, (list, tuple, set)):
        return [_clean(x) for x in list(v)[:30]]
    return str(v)[:500]


def state_info(claims: Optional[dict]) -> dict:
    """Champs utiles d'un state décodé (jamais le state lui-même)."""
    c = claims or {}
    exp = c.get("exp")
    return {"sub": c.get("sub"), "org": c.get("org"), "grp": c.get("grp"), "app": c.get("app"),
            "jti": str(c.get("jti") or "")[:8] or None,
            "expires_in_s": int(exp - time.time()) if isinstance(exp, (int, float)) else None}


async def record(kind: str, **data: Any) -> None:
    """N'échoue jamais : un journal de diagnostic ne doit pas casser une connexion."""
    try:
        ev = json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kind": kind, **_clean(data)},
                        ensure_ascii=False, default=str)
    except Exception:  # noqa: BLE001
        return
    r = _get_redis()
    if r is not None:
        try:
            pipe = r.pipeline()
            pipe.lpush(_KEY, ev)
            pipe.ltrim(_KEY, 0, _MAX - 1)
            pipe.expire(_KEY, _TTL)
            await pipe.execute()
            return
        except Exception as exc:  # pragma: no cover - panne Redis
            _redis_failed(exc)
    _memory.appendleft(ev)


async def read(limit: int = 100, kind: Optional[str] = None) -> list[dict]:
    rows: list[str] = []
    r = _get_redis()
    if r is not None:
        try:
            rows = [x.decode() if isinstance(x, bytes) else x for x in await r.lrange(_KEY, 0, _MAX - 1)]
        except Exception as exc:  # pragma: no cover
            _redis_failed(exc)
            rows = list(_memory)
    else:
        rows = list(_memory)
    out = []
    for x in rows:
        try:
            ev = json.loads(x)
        except ValueError:
            continue
        if kind and not str(ev.get("kind", "")).startswith(kind):
            continue
        out.append(ev)
        if len(out) >= limit:
            break
    return out
