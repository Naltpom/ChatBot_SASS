"""Fichier d'une publication en réception, reçu par morceaux, et sa couverture : écriture commune aux routes de session
(PUT /posts/{id}/parts/{n}, /posts/{id}/items/{i}/parts/{n}, /posts/{id}/cover) et aux liens d'envoi signés
(PUT /uploads/{post_id}/{target}/parts/{n}, PUT /uploads/{post_id}/cover), qui n'ont pas de session.

Lien d'envoi : signé pour une personne, une publication, une cible et une expiration (`LINK_TTL` au plus) ; cible
`main` (fichier unique), `item-<i>` (élément i d'un carrousel) ou `cover`. Le message signé a son propre préfixe :
une signature de lien de téléchargement (/dl/) n'ouvre jamais un envoi, et l'inverse. Personne, expiration et
signature sont des paramètres d'URL : les journaux d'accès d'uvicorn et du nginx de cm n'écrivent pas les paramètres.
À l'usage, la personne doit toujours pouvoir utiliser le MCP de cm (compte actif, accès « MCP disponible » allumé…,
`cm_ai_connections.access_problem`) et modifier la publication.
"""
from __future__ import annotations

import hmac
import re
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlencode

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import POST_CANCELLED, POST_KIND_CAROUSEL, POST_RECEIVING, CmPost
from src.models.user import User
from src.services import cm_ai_connections, cm_post_create
from src.services import cm_service as cm

LINK_TTL = timedelta(hours=2)
MAIN = "main"
COVER = "cover"
ITEM_RE = re.compile(r"item-(\d{1,2})")
LINK_INVALID = "upload_link_invalid"
LINK_INVALID_MESSAGE = "Lien d'envoi invalide ou expiré : demandez de nouveaux liens."
NOT_WAITING_VIDEO = "Cette publication n'attend plus de vidéo."
NOT_WAITING_FILE = "Cette publication n'attend plus ce fichier."
OUT_OF_ORDER = "Morceaux reçus dans le désordre : relancez la publication."


def _timestamp(dt: datetime) -> int:
    return int(dt.replace(tzinfo=timezone.utc).timestamp())


def _link_refused(code: str, message: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": code, "message": message})


def sign(user_id: int, post_id: int, target: str, exp: int) -> str:
    msg = f"cm-upload:{user_id}:{post_id}:{target}:{exp}".encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, "sha256").hexdigest()


def item_of(target: str) -> Optional[int]:
    """Index de l'élément d'une cible `item-<i>`, sinon None."""
    m = ITEM_RE.fullmatch(target)
    return int(m.group(1)) if m else None


def part_target(target: str) -> Optional[int]:
    """None pour `main`, l'index de l'élément pour `item-<i>` ; 403 `upload_link_invalid` pour toute autre cible :
    une signature de couverture n'écrit jamais dans le fichier de la publication."""
    item = item_of(target)
    if target != MAIN and item is None:
        raise _link_refused(LINK_INVALID, LINK_INVALID_MESSAGE)
    return item


def valid(user_id: int, post_id: int, target: str, exp: int, sig: str) -> bool:
    if target not in (MAIN, COVER) and item_of(target) is None:
        return False
    if exp < _timestamp(utcnow()):
        return False
    return hmac.compare_digest(sig.encode(), sign(user_id, post_id, target, exp).encode())


async def require_mcp_access(db: AsyncSession, user: Optional[User]) -> None:
    """403 `<raison>` si la personne ne peut pas utiliser le MCP de cm (`cm_ai_connections.PROBLEM_MESSAGES`)."""
    problem = await cm_ai_connections.access_problem(db, user)
    if problem is not None:
        raise _link_refused(problem, cm_ai_connections.PROBLEM_MESSAGES[problem])


async def link_user(db: AsyncSession, user_id: int, post_id: int, target: str, exp: int, sig: str) -> User:
    """Personne d'un lien d'envoi : 403 `upload_link_invalid` (signature fausse, d'une autre publication, d'une
    autre cible ou expirée) avant toute lecture en base, puis 403 si elle ne peut plus utiliser le MCP."""
    if not valid(user_id, post_id, target, exp, sig):
        raise _link_refused(LINK_INVALID, LINK_INVALID_MESSAGE)
    user = await db.get(User, user_id)
    await require_mcp_access(db, user)
    return user


def _url(user_id: int, post_id: int, target: str, exp: int, path: str) -> str:
    query = urlencode({"uid": user_id, "exp": exp, "sig": sign(user_id, post_id, target, exp)})
    return f"{settings.CM_URL.rstrip('/')}/api/cm/uploads/{post_id}/{path}?{query}"


def _parts_url(user_id: int, post_id: int, target: str, exp: int) -> str:
    return _url(user_id, post_id, target, exp, f"{target}/parts/{{index}}")


def links(post: CmPost, user_id: int) -> dict:
    """Liens d'envoi de la publication pour cette personne. `parts_url` (`{index}` = numéro du morceau, à partir de
    0) seulement pendant la réception d'un fichier unique de taille annoncée : un fichier que cm télécharge depuis
    une adresse n'en a pas et ne reçoit aucun morceau. `items` (un `parts_url` par élément) pour un carrousel en
    réception ; `cover_url` tant que la publication n'est pas annulée."""
    if post.status == POST_CANCELLED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Publication annulée.")
    until = (utcnow() + LINK_TTL).replace(microsecond=0)
    exp = _timestamp(until)
    receiving = post.status == POST_RECEIVING
    parts_url, part_count, items = None, 0, None
    if receiving and post.kind == POST_KIND_CAROUSEL:
        items = [{"index": i, "part_count": -(-int(it.get("size") or 0) // cm.PART_SIZE),
                  "parts_url": _parts_url(user_id, post.id, f"item-{i}", exp)}
                 for i, it in enumerate(post.items or [])]
    elif receiving and post.media_path and post.video_size:
        parts_url = _parts_url(user_id, post.id, MAIN, exp)
        part_count = -(-int(post.video_size or 0) // cm.PART_SIZE)
    return {"post_id": post.id, "part_size": cm.PART_SIZE, "part_count": part_count, "parts_url": parts_url,
            "items": items, "cover_url": _url(user_id, post.id, COVER, exp, COVER), "expires_at": cm.iso(until)}


def _write_chunk(path: str, size: int, received: int, index: int, content: bytes) -> int:
    """Écrit le morceau `index` d'un fichier de `size` octets dont `received` sont déjà là ; rend le nouveau total.
    Un morceau déjà reçu est ignoré (renvoi après une réponse perdue)."""
    start = index * cm.PART_SIZE
    if index < 0 or start >= size:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Morceau hors limites.")
    expected = min(cm.PART_SIZE, size - start)
    if len(content) != expected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Taille du morceau {index} incorrecte ({len(content)} octets, {expected} attendus).")
    if start + expected <= received:
        return received
    if start != received:
        raise HTTPException(status.HTTP_409_CONFLICT, OUT_OF_ORDER)
    with open(path, "r+b") as f:
        f.seek(start)
        f.write(content)
    return start + expected


async def write_part(db: AsyncSession, post: CmPost, index: int, content: bytes) -> int:
    """Morceau `index` du fichier unique d'une publication en réception (ligne verrouillée par l'appelant) ; rend
    les octets reçus."""
    if post.status != POST_RECEIVING or not post.media_path:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_WAITING_VIDEO)
    received = _write_chunk(post.media_path, post.video_size, post.received_bytes, index, content)
    if received != post.received_bytes:
        post.received_bytes = received
        await db.commit()
    return received


async def write_item_part(db: AsyncSession, post: CmPost, item: int, index: int, content: bytes) -> int:
    """Morceau `index` de l'élément `item` d'un carrousel en réception (ligne verrouillée par l'appelant) ; rend les
    octets reçus de cet élément."""
    items = list(post.items or [])
    if post.status != POST_RECEIVING or post.kind != POST_KIND_CAROUSEL or not (0 <= item < len(items)) \
            or not items[item].get("path"):
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_WAITING_FILE)
    it = dict(items[item])
    received = _write_chunk(it["path"], it["size"], it["received"], index, content)
    if received != it["received"]:
        it["received"] = received
        items[item] = it
        post.items = items
        post.received_bytes = sum(int(x.get("received") or 0) for x in items)
        await db.commit()
    return received


def refuse_cancelled(post: CmPost) -> None:
    if post.status == POST_CANCELLED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Publication annulée.")


async def write_cover(db: AsyncSession, post: CmPost, data: bytes, user_id: int) -> list[tuple[str, str]]:
    """Couverture JPEG ou PNG (8 Mo au plus) d'une publication non annulée. Commit à faire par l'appelant, puis
    `cm_post_store.drop_sources` sur ce qui est rendu (comme `cm_post_create.write_cover`)."""
    refuse_cancelled(post)
    try:
        kind = cm_post_create.cover_kind(data)
    except cm_post_create.PostCreateError as e:
        raise HTTPException(e.status, e.detail, headers=e.headers)
    return await cm_post_create.write_cover(db, post, data, kind, user_id)
