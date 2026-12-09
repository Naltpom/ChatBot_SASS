"""Aides communes aux outils du MCP utilisateur : périmètre de lecture, tiroirs de la personne, pages, réduction des
réponses. Les outils eux-mêmes : cm_user_mcp_read_content.py, cm_user_mcp_read_community.py.

Un outil ne reçoit jamais d'identifiant d'espace : le tiroir se déduit du filtre ou de l'objet visé.
- Lectures qui acceptent la vue combinée de l'app (`?scope=`) : `perimeter` (tous les tiroirs, un groupe, un compte).
- Lectures rangées par tiroir (bibliothèque, mots-clés, étiquettes) : `across_drawers` / `in_all_drawers` parcourent
  les tiroirs de la personne (`GET /spaces`), dans l'ordre de l'app.
- Objet sans tiroir connu (vidéo de la bibliothèque, commentaire) : `first_found` essaie chaque tiroir.
- Compte « plateforme:id » : `drawer_of_account` lit son tiroir dans `GET /accounts`.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from typing import Annotated, Any, Awaitable, Callable, Literal, Optional, TypeVar

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from src.i18n import tr
from src.services import cm_user_mcp_bridge
from src.services.cm_user_mcp import bridge, caller

T = TypeVar("T")

SPACES = ("GET", "/api/cm/spaces")
ACCOUNTS = ("GET", "/api/cm/accounts")
SCOPE_ALL = "all"
LIST_TEXT_MAX = 500

Account = Annotated[Optional[str], Field(
    pattern=r"^[a-z_]{2,20}:[0-9]{1,12}$",
    description="Un seul compte, « plateforme:id » tel que rendu par content_list_accounts (ex. instagram:12).")]
GroupId = Annotated[Optional[int], Field(ge=1, description="Seulement les comptes de ce groupe (content_list_groups).")]
Cursor = Annotated[Optional[str], Field(max_length=600,
                                         description="Page suivante : `next_cursor` de l'appel précédent.")]
Search = Annotated[Optional[str], Field(max_length=100, description="Recherche dans les textes.")]
Order = Annotated[Optional[Literal["asc", "desc"]], Field(description="Sens du tri.")]

BAD_CURSOR = "Curseur de pagination invalide."


def perimeter(account: Optional[str], group_id: Optional[int]) -> dict[str, str]:
    """Paramètre `scope` de la vue combinée de l'app : tous les tiroirs, un groupe, un compte, ou les deux."""
    parts = ([f"group:{group_id}"] if group_id else []) + ([f"acc:{account}"] if account else [])
    return {"scope": "/".join(parts) or SCOPE_ALL}


def account_key(platform: Any, account_id: Any) -> str:
    return f"{platform}:{account_id}"


def clip(text: Any, limit: int = LIST_TEXT_MAX) -> Any:
    """Texte coupé à `limit` caractères dans une liste (le détail d'un objet le rend en entier)."""
    if isinstance(text, str) and len(text) > limit:
        return text[:limit] + "…"
    return text


def pick(row: dict, *keys: str) -> dict:
    return {k: row.get(k) for k in keys}


def params(**values: Any) -> dict[str, Any]:
    """Paramètres de requête sans les valeurs absentes ; booléens comme l'app (« true »/« false »)."""
    out: dict[str, Any] = {}
    for k, v in values.items():
        if v is None:
            continue
        if isinstance(v, bool):
            out[k] = "true" if v else "false"
        else:
            out[k] = v.isoformat() if hasattr(v, "isoformat") else v
    return out


@dataclass(frozen=True)
class Drawer:
    org_id: Optional[int]
    owner: str
    mine: bool

    def tag(self) -> dict:
        return {"owner": self.owner, "mine": self.mine}


async def drawers() -> list[Drawer]:
    """Tiroirs de la personne, le sien d'abord, puis ceux qu'on lui a partagés (au moins le sien)."""
    me = caller().person.name
    r = await bridge(*SPACES, allow=[SPACES])
    return [Drawer(s.get("org_id"), (s.get("owner_name") or me) if s.get("org_id") is not None else me,
                   s.get("org_id") is None) for s in r.data or []]


async def drawer_of_account(account: str) -> Drawer:
    """Tiroir du compte « plateforme:id » visible par la personne ; sinon l'erreur de l'app (404)."""
    r = await bridge(*ACCOUNTS, allow=[ACCOUNTS], params={"scope": f"acc:{account}"})
    org_id = (r.data or [{}])[0].get("org_id")
    found = next((d for d in await drawers() if d.org_id == org_id), None)
    return found or Drawer(org_id, caller().person.name, org_id is None)


async def first_found(fetch: Callable[[Drawer], Awaitable[T]]) -> tuple[Drawer, T]:
    """Premier tiroir où `fetch` trouve l'objet ; introuvable partout : l'erreur 404 du dernier tiroir."""
    found = await drawers()
    for d in found[:-1]:
        try:
            return d, await fetch(d)
        except cm_user_mcp_bridge.BridgeError as e:
            if e.status != 404:
                raise
    return found[-1], await fetch(found[-1])


async def in_all_drawers(fetch: Callable[[Drawer], Awaitable[list]]) -> list:
    """Éléments de tous les tiroirs, marqués de leur propriétaire. Un tiroir qui refuse (fonction fermée, 403/404) est
    passé ; s'ils refusent tous, l'erreur du premier."""
    out, errors, found = [], [], await drawers()
    for d in found:
        try:
            out += [{**item, **d.tag()} for item in await fetch(d)]
        except cm_user_mcp_bridge.BridgeError as e:
            if e.status not in (403, 404):
                raise
            errors.append(e)
    if errors and len(errors) == len(found):
        raise errors[0]
    return out


def _encode(index: int, inner: Optional[str]) -> str:
    return base64.urlsafe_b64encode(f"{index}.{inner or ''}".encode()).decode().rstrip("=")


def _decode(cursor: Optional[str], count: int) -> tuple[int, Optional[str]]:
    if not cursor:
        return 0, None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        index, _, inner = raw.partition(".")
        i = int(index)
    except (ValueError, binascii.Error, UnicodeDecodeError):
        raise ToolError(tr(BAD_CURSOR, caller().lang))
    if not 0 <= i < count:
        raise ToolError(tr(BAD_CURSOR, caller().lang))
    return i, inner or None


async def across_drawers(fetch: Callable[[Drawer, Optional[str], int], Awaitable[tuple[list, Optional[str]]]],
                         cursor: Optional[str], limit: int) -> tuple[list, Optional[str]]:
    """Liste paginée d'une route rangée par tiroir, parcourue tiroir après tiroir : `fetch(tiroir, curseur de la route,
    nombre voulu)` rend (éléments, curseur suivant de la route). Le curseur rendu porte le rang du tiroir et celui de la
    route. Un tiroir qui répond 404 (dossier d'un autre tiroir) compte pour vide."""
    found = await drawers()
    i, inner = _decode(cursor, len(found))
    items: list = []
    while True:
        d = found[i]
        try:
            got, nxt = await fetch(d, inner, limit - len(items))
        except cm_user_mcp_bridge.BridgeError as e:
            if e.status != 404:
                raise
            got, nxt = [], None
        items += [{**item, **d.tag()} for item in got]
        if nxt:
            return items, _encode(i, nxt)
        i, inner = i + 1, None
        if i >= len(found):
            return items, None
        if len(items) >= limit:
            return items, _encode(i, None)
