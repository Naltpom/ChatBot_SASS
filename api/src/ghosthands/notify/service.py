"""Notifications push de l'app Ghost Hands, envoyées par le service Expo (APNs pour iOS, FCM pour Android).
Destinataires, réglages et textes sont lus pendant la requête ; l'appel à Expo part après la réponse."""
import logging
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Optional

import httpx
from fastapi import BackgroundTasks
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.ghosthands.core.auth import is_blocked
from src.ghosthands.notify import texts
from src.ghosthands.notify.models import GhComeback, GhNotifyPrefs, GhPushToken
from src.ghosthands.social.models import GhProfile
from src.ghosthands.social.common import blocked_ids
from src.models.music import MusicAppDevice
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

EXPO_URL = "https://exp.host/--/api/v2/push/send"
KINDS = ("likes", "comments", "friends", "messages", "requests", "daily", "offers", "streak", "songday", "scores",
         "comeback")
KIND_OF = {"like": "likes", "like_anon": "likes", "comment": "comments", "friend_request": "friends", "friend_accept": "friends",
           "message": "messages", "message_song": "messages", "request": "requests", "daily": "daily",
           "offer_downgrade": "offers", "offer_winback": "offers", "offer_upgrade": "offers", "streak": "streak",
           "songday": "songday", "beaten": "scores", "challenge": "scores"}
LANGS = ("en", "fr")
BATCH = 100
DEFAULT_OFFSET = 60
QUIET = timedelta(hours=12)
_once = SingleUseTokens("rl:ghpush:", 24 * 3600)
TOLD_SLICE = 6 * 3600
_told = SingleUseTokens("rl:ghpushtold:", 24 * 3600)
_transport: Optional[httpx.AsyncBaseTransport] = None


def title_of(snapshot: Optional[dict]) -> str:
    return (snapshot or {}).get("title") or "Ghost Hands"


async def handle_of(db: AsyncSession, user_id: int) -> Optional[str]:
    p = await db.get(GhProfile, user_id)
    return p.handle if p is not None and p.hidden_at is None else None


async def register(db: AsyncSession, user_id: int, device_id: int, token: str, lang: str,
                   utc_offset: Optional[int] = None) -> None:
    lang = lang if lang in LANGS else "en"
    await db.execute(delete(GhPushToken).where(GhPushToken.token == token, GhPushToken.device_id != device_id))
    await db.execute(pg_insert(GhPushToken).values(device_id=device_id, user_id=user_id, token=token, lang=lang,
                                                   utc_offset=utc_offset)
                     .on_conflict_do_update(index_elements=["device_id"], set_={"token": token, "lang": lang,
                                                                                "user_id": user_id, "utc_offset": utc_offset}))


async def unregister(db: AsyncSession, device_id: int) -> None:
    await db.execute(delete(GhPushToken).where(GhPushToken.device_id == device_id))


async def prefs(db: AsyncSession, user_id: int) -> dict[str, bool]:
    row = await db.get(GhNotifyPrefs, user_id)
    off = set(row.off or []) if row else set()
    return {k: k not in off for k in KINDS}


async def save_prefs(db: AsyncSession, user_id: int, changes: dict[str, bool]) -> dict[str, bool]:
    current = await prefs(db, user_id)
    current.update({k: v for k, v in changes.items() if k in KINDS})
    off = [k for k in KINDS if not current[k]]
    await db.execute(pg_insert(GhNotifyPrefs).values(user_id=user_id, off=off)
                     .on_conflict_do_update(index_elements=["user_id"], set_={"off": off}))
    return current


def muted(kind: str):
    """Comptes qui ont coupé ce type."""
    return select(GhNotifyPrefs.user_id).where(GhNotifyPrefs.off.cast(JSONB).contains([kind]))


async def relaunched(db: AsyncSession, now: datetime) -> set[int]:
    """Comptes relancés il y a peu : les rappels généraux les laissent tranquilles."""
    return set((await db.execute(select(GhComeback.user_id).where(GhComeback.sent_at > now - QUIET))).scalars())


def local_time(now: datetime, offset: Optional[int]) -> datetime:
    """Heure du téléphone, celle de Paris en hiver quand son décalage est inconnu."""
    return now + timedelta(minutes=DEFAULT_OFFSET if offset is None else offset)


def _slice() -> int:
    return int(utcnow().timestamp()) // TOLD_SLICE


async def told_recently(user_id: int) -> bool:
    """Prévenu d'un événement (like, message…) dans les 12 à 18 dernières heures, comptées par tranches de 6 h."""
    now = _slice()
    for i in range(3):
        if await _told.is_used(f"{user_id}:{now - i}"):
            return True
    return False


def message(token: str, title: str, body: str, url: str) -> dict:
    return {"to": token, "title": title, "body": body, "sound": "default", "data": {"url": url}}


async def notify(db: AsyncSession, background: Optional[BackgroundTasks], user_id: int, event: str, values: dict,
                 url: str, sender_id: Optional[int] = None, once: Optional[str] = None) -> None:
    """Prévient `user_id` sur ses téléphones, sauf s'il a coupé ce type (un événement hors KIND_OF, comme une
    sanction, ne se coupe pas), s'il est l'auteur de l'action ou si l'un a
    bloqué l'autre. `once` : clé qui n'envoie qu'une fois par jour (un like retiré puis remis). Sans `background`,
    l'envoi est attendu."""
    kind = KIND_OF.get(event)
    if user_id == sender_id or (kind is not None and not (await prefs(db, user_id))[kind]):
        return
    if sender_id is not None and sender_id in await blocked_ids(db, user_id):
        return
    if await is_blocked(db, user_id):
        return
    rows = (await db.execute(select(GhPushToken.token, GhPushToken.lang)
                             .join(MusicAppDevice, MusicAppDevice.id == GhPushToken.device_id)
                             .where(GhPushToken.user_id == user_id, MusicAppDevice.revoked_at.is_(None)))).all()
    if not rows or (once and not await _once.claim(once)):
        return
    await _told.claim(f"{user_id}:{_slice()}")
    out = [message(token, *texts.render(event, lang, values), url) for token, lang in rows]
    if background is None:
        await send(out)
    else:
        background.add_task(send, out)


async def plan_changed(db: AsyncSession, background: Optional[BackgroundTasks], user_id: int) -> None:
    """Notification silencieuse : l'app ouverte relit l'abonnement du compte tout de suite."""
    rows = (await db.execute(select(GhPushToken.token).join(MusicAppDevice, MusicAppDevice.id == GhPushToken.device_id)
                             .where(GhPushToken.user_id == user_id, MusicAppDevice.revoked_at.is_(None)))).scalars().all()
    # Apple n'accepte une notification d'arrière-plan qu'en priorité normale.
    out = [{"to": token, "data": {"refresh": "plan"}, "priority": "normal", "_contentAvailable": True} for token in rows]
    if not out:
        return
    if background is None:
        await send(out)
    else:
        background.add_task(send, out)


async def broadcast(db: AsyncSession, event: str, values: dict, url: str, exclude: Collection[int] = ()) -> int:
    """Prévient tous les comptes, sauf `exclude`, qui ont un téléphone et n'ont pas coupé ce type ; renvoie le nombre de téléphones."""
    kind = KIND_OF[event]
    stmt = (select(GhPushToken.token, GhPushToken.lang).join(MusicAppDevice, MusicAppDevice.id == GhPushToken.device_id)
            .where(MusicAppDevice.revoked_at.is_(None), GhPushToken.user_id.not_in(muted(kind)),
                   GhPushToken.user_id.not_in(exclude)))
    out = [message(token, *texts.render(event, lang, values), url) for token, lang in (await db.execute(stmt)).all()]
    if out:
        await send(out)
    return len(out)


async def send(messages: list[dict]) -> None:
    dead: list[str] = []
    try:
        async with httpx.AsyncClient(transport=_transport, timeout=15) as client:
            for i in range(0, len(messages), BATCH):
                chunk = messages[i:i + BATCH]
                r = await client.post(EXPO_URL, json=chunk, headers={"Accept": "application/json"})
                r.raise_for_status()
                for msg, ticket in zip(chunk, r.json().get("data") or []):
                    if ticket.get("status") == "error" and (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                        dead.append(msg["to"])
        if dead:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(GhPushToken).where(GhPushToken.token.in_(dead)))
                await db.commit()
    except Exception:
        logger.exception("ghost hands : envoi des notifications en échec")
