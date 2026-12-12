"""Pont du MCP utilisateur vers les routes de l'API cm : un outil appelle une route existante en mémoire, au nom d'une
personne, et obtient la réponse que cette personne aurait avec sa session (mêmes contrôles, mêmes erreurs).

- `bind(app)` au démarrage : l'app FastAPI appelée par httpx `ASGITransport`, sans réseau.
- `call(user, method, path, allow=…)` : la route doit figurer dans la liste blanche `allow` de l'outil, couples
  (méthode, motif) où `{nom}` vaut un segment de chemin ; tout autre chemin est refusé sans appel.
- Pendant l'appel, `PRINCIPAL` (id de la personne, lu en premier par services/cm_deps.get_cm_user) et le canal « mcp » de
  `cm_features.CHANNEL` sont posés dans un contexte copié, propre à la requête : le contexte de l'appelant n'est
  jamais modifié, même sur une exception. Une requête externe ne peut pas les poser : aucun en-tête ne les lit.
- La requête pontée ne porte ni cookie ni `Authorization` : la personne agit comme une session, jamais comme le jeton
  de service des routines.
- Langue de la personne (`lang` « en ») transmise comme le site, par X-Chapote-Lang : messages des routes traduits.
- IP de l'appelant transmise comme le nginx de cm (X-Cm-Client-IP signé par CM_PROXY_KEY, lu par
  user_apps.client_ip) et comme adresse du client ASGI.
- Corps JSON (`json`) ou brut (`content` avec son `content_type`, ex. une image pour PUT /posts/{id}/cover).
- Réponse JSON bornée (`max_bytes`) ; erreur HTTP → `BridgeError` dont `message` reprend le `detail` de la route.
"""
from __future__ import annotations

import asyncio
import contextvars
import ipaddress
import json as jsonlib
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import request_context
from src.core.config import settings
from src.models.user import User
from src.services import cm_features, memberships

PRINCIPAL = request_context.PRINCIPAL

PREFIX = "/api/cm/"
# Serveurs MCP eux-mêmes : un outil ne doit jamais se rappeler à travers le pont.
_FORBIDDEN_PREFIXES = ("/api/cm/user-mcp", "/api/cm/mcp")
MAX_BYTES = 1_000_000
_BASE_URL = "http://cm-bridge.internal"
_SEGMENT = r"(?!\.\.?(?:/|$))[A-Za-z0-9_.:~-]+"
_PATH_CHARS = re.compile(r"/[A-Za-z0-9_.:~/-]*")
_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})

Allow = Iterable[tuple[str, str]]

_app = None


class BridgeError(Exception):
    """Appel refusé ou en échec. `status` : code HTTP de la route (0 si refusé avant l'appel) ; `message` : texte
    lisible ; `detail` : `detail` brut de la route (chaîne, objet ou liste) ; `code` : code machine de l'erreur."""

    def __init__(self, status_code: int, message: str, *, detail: Any = None, code: Optional[str] = None):
        super().__init__(message)
        self.status = status_code
        self.message = message
        self.detail = detail
        self.code = code


@dataclass(frozen=True)
class BridgeResponse:
    status: int
    data: Any
    next_cursor: Optional[str] = None


def bind(app) -> None:
    global _app
    _app = app


def _pattern(template: str) -> re.Pattern:
    out, pos = [], 0
    for m in re.finditer(r"\{[A-Za-z_][A-Za-z0-9_]*\}", template):
        out.append(re.escape(template[pos:m.start()]))
        out.append(_SEGMENT)
        pos = m.end()
    out.append(re.escape(template[pos:]))
    return re.compile("".join(out))


def allowed(method: str, path: str, allow: Allow) -> bool:
    """`path` (sans paramètres) est-il permis pour `method` par la liste blanche ?"""
    method = method.upper()
    if method not in _METHODS or not _PATH_CHARS.fullmatch(path) or not path.startswith(PREFIX):
        return False
    if "//" in path or path.startswith(_FORBIDDEN_PREFIXES):
        return False
    if any(seg in (".", "..") for seg in path.split("/")):
        return False
    return any(m.upper() == method and _pattern(t).fullmatch(path) for m, t in allow)


async def principal_user(db: AsyncSession, user_id: int):
    """La personne pontée, avec les contrôles de la session (compte actif, adhésions lues pour la requête)."""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Utilisateur introuvable")
    await memberships.load(db, user)
    return user


def _client_ip(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw.strip()))
    except ValueError:
        return None


def _message(status_code: int, body: Any) -> tuple[str, Any, Optional[str]]:
    if not isinstance(body, dict):
        return f"Erreur {status_code}.", body, None
    detail, code = body.get("detail"), body.get("code")
    if isinstance(detail, str) and detail:
        return detail, detail, code
    if isinstance(detail, dict):
        text = detail.get("message") or detail.get("detail")
        if isinstance(text, str) and text:
            return text, detail, detail.get("code") or code
    if isinstance(detail, list) and detail:
        parts = []
        for e in detail[:3]:
            if isinstance(e, dict):
                loc = ".".join(str(x) for x in e.get("loc", ()) if x != "body")
                parts.append(f"{loc} : {e.get('msg')}" if loc else str(e.get("msg")))
        if parts:
            return " ; ".join(parts), detail, code
    text = body.get("message")
    return (text if isinstance(text, str) and text else f"Erreur {status_code}."), detail, code


async def call(user, method: str, path: str, *, allow: Allow, params: Optional[Mapping[str, Any]] = None,
               json: Any = None, content: Optional[bytes] = None, content_type: Optional[str] = None,
               client_ip: Optional[str] = None, lang: Optional[str] = None,
               max_bytes: int = MAX_BYTES) -> BridgeResponse:
    """Appelle `method path` au nom de `user` (objet avec `.id`), avec un corps JSON (`json`) ou brut (`content` de
    type `content_type`), jamais les deux. Réponse 2xx : `BridgeResponse` (`data` = JSON, None pour un corps vide ;
    `next_cursor` = en-tête X-Next-Cursor). Sinon `BridgeError`."""
    method = method.upper()
    if _app is None:
        raise RuntimeError("pont du MCP utilisateur non lié (bind)")
    if content is not None and (json is not None or not content_type):
        raise ValueError("corps brut : sans `json`, avec son `content_type`")
    if PRINCIPAL.get() is not None:
        raise RuntimeError("appel ponté imbriqué")
    uid = getattr(user, "id", None)
    if not isinstance(uid, int):
        raise BridgeError(0, "Personne inconnue.", code="no_principal")
    if not allowed(method, path, allow):
        raise BridgeError(0, "Action non permise pour cet outil.", code="not_allowed")

    ip = _client_ip(client_ip)
    headers = {"accept": "application/json"}
    if lang == "en":
        headers["x-chapote-lang"] = "en"
    if ip and settings.CM_PROXY_KEY:
        headers.update({"x-cm-client-ip": ip, "x-cm-proxy-key": settings.CM_PROXY_KEY})
    if content is not None:
        headers["content-type"] = content_type
    transport = httpx.ASGITransport(app=_app, raise_app_exceptions=False,
                                    **({"client": (ip, 0)} if ip else {}))

    async def run() -> httpx.Response:
        PRINCIPAL.set(uid)
        cm_features.CHANNEL.set(cm_features.MCP)
        async with httpx.AsyncClient(transport=transport, base_url=_BASE_URL, headers=headers) as client:
            return await client.request(method, path, params=params, json=json, content=content)

    resp = await asyncio.create_task(run(), context=contextvars.copy_context())

    raw = resp.content
    if len(raw) > max_bytes:
        raise BridgeError(resp.status_code, "Réponse trop volumineuse : affinez la demande.", code="too_large")
    body: Any = None
    if raw:
        try:
            body = jsonlib.loads(raw)
        except ValueError:
            if resp.is_success:
                raise BridgeError(resp.status_code, "Réponse illisible.", code="not_json")
    if not resp.is_success:
        message, detail, code = _message(resp.status_code, body)
        raise BridgeError(resp.status_code, message, detail=detail, code=code)
    return BridgeResponse(status=resp.status_code, data=body, next_cursor=resp.headers.get("x-next-cursor"))
