"""Messages privés Instagram en direct : Meta prévient (webhook « messages »), cm.chapote.fr relit.

Le webhook note « le compte X a du nouveau à l'instant T » (Redis, partagé entre les workers ; repli
mémoire si Redis manque) et enregistre `community.dm.received` : expéditeur, mid et heure du message, jamais le
texte.
Les pages ouvertes attendent ce signal (GET /api/cm/inbox/wait, attente longue) puis relisent la
conversation par l'API.
"""
import asyncio
import contextlib
import hashlib
import hmac
import logging
import time
from datetime import datetime, timezone
from typing import Iterable, Optional

from sqlalchemy import or_, select

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import IG_MODE_API, InstagramAccount
from src.services import cm_events, cm_keywords
from src.services import cm_inbox as inbox
from src.services.rate_limit import _get_redis, _redis_failed

logger = logging.getLogger("cm.ig_live")
# `payload["object"] != "instagram"` (plus bas) : type d'objet du webhook Meta, pas une branche par plateforme.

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


def _meta_time(ts) -> Optional[str]:
    """Horodatage Meta en millisecondes → ISO en UTC naïf ; absent ou illisible : None."""
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or ts <= 0:
        return None
    try:
        return datetime.fromtimestamp(ts / 1000, timezone.utc).replace(tzinfo=None).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def dm_events(payload: dict) -> list[dict]:
    """Messages reçus (pas ceux envoyés par le compte lui-même : is_echo) : {ig_id, mid, text, sender_id}, plus `at`
    (heure du message, ISO) quand Meta donne son horodatage."""
    out = []
    if not isinstance(payload, dict) or payload.get("object") != "instagram":
        return out
    for entry in payload.get("entry") or []:
        for ev in (entry or {}).get("messaging") or []:
            msg = (ev or {}).get("message") if isinstance(ev, dict) else None
            if not isinstance(msg, dict) or msg.get("is_echo") or msg.get("is_deleted") or not msg.get("mid"):
                continue
            me = ((ev.get("recipient") or {}).get("id")) or entry.get("id")
            if me:
                text = msg.get("text") or ("📎" if msg.get("attachments") else "")
                sender = (ev.get("sender") or {}).get("id")
                item = {"ig_id": str(me), "mid": str(msg["mid"]), "text": text,
                        "sender_id": str(sender) if sender else None}
                at = _meta_time(ev.get("timestamp"))
                if at:
                    item["at"] = at
                out.append(item)
    return out


def _mid_digest(mid: str) -> str:
    return hashlib.sha256(mid.encode()).hexdigest()[:40]


async def record_dm_received(events: list[dict]) -> None:
    """`community.dm.received` par message reçu et compte Instagram connecté en mode API qui le reçoit (un même
    compte connecté dans deux tiroirs : une ligne par tiroir) : expéditeur, mid et `at` (heure du message, sinon
    heure de réception), jamais le texte (tâche de fond après la réponse à Meta). Le mid Instagram, trop long pour la
    colonne dedup, y est réduit à son empreinte. Puis réponses par mot-clé (`cm_keywords.on_dm`), texte en mémoire
    seulement."""
    if not events:
        return
    received = utcnow()
    received_at = received.isoformat()
    ig_ids = {ev["ig_id"] for ev in events}
    acc_ids: list[int] = []
    async with AsyncSessionLocal() as db:
        try:
            accs = (await db.execute(select(InstagramAccount).where(
                InstagramAccount.revoked_at.is_(None), InstagramAccount.mode == IG_MODE_API,
                or_(InstagramAccount.ig_user_id.in_(ig_ids), InstagramAccount.ig_app_user_id.in_(ig_ids)))
                .order_by(InstagramAccount.id))).scalars().all()
            acc_ids = [a.id for a in accs]
            for ev in events:
                for acc in accs:
                    if ev["ig_id"] not in (acc.ig_user_id, acc.ig_app_user_id):
                        continue
                    await cm_events.emit(db, "community.dm.received", drawer=acc, subject=("instagram_account", acc.id),
                                         data={"platform": "instagram", "account_id": acc.id,
                                               "sender_id": ev.get("sender_id"), "mid": ev["mid"],
                                               "at": ev.get("at") or received_at},
                                         dedup=f"dm:{acc.id}:{_mid_digest(ev['mid'])}:received")
            await db.commit()
        except Exception as exc:  # noqa: BLE001
            with contextlib.suppress(Exception):     # tâche de fond en tête : une exception arrêterait les suivantes
                await db.rollback()
            logger.warning("Instagram : événements de message reçu non enregistrés (%d messages, comptes %s) : %s",
                           len(events), acc_ids, type(exc).__name__)
        await _keyword_replies(db, events, acc_ids, received)


async def _keyword_replies(db, events: list[dict], acc_ids: list[int], received: datetime) -> None:
    for ev in events:
        for acc_id in acc_ids:
            try:
                # Relu par son id : un rollback précédent a expiré les comptes chargés.
                acc = await db.get(InstagramAccount, acc_id)
                own = (acc.ig_user_id, acc.ig_app_user_id) if acc is not None else ()
                if ev["ig_id"] not in own or ev.get("sender_id") in own:
                    continue
                at = datetime.fromisoformat(ev["at"]) if ev.get("at") else received
                await cm_keywords.on_dm(db, "instagram", acc, ev.get("sender_id"), ev.get("text"), ev["mid"], at)
            except Exception as exc:  # noqa: BLE001
                with contextlib.suppress(Exception):
                    await db.rollback()
                logger.warning("Instagram : réponse par mot-clé à un message reçu impossible (compte %s) : %s",
                               acc_id, type(exc).__name__)


def comment_ids(payload: dict) -> set[str]:
    """Comptes Instagram qui ont reçu un commentaire (champ comments) : leurs commentaires sont relus."""
    if not isinstance(payload, dict) or payload.get("object") != "instagram":
        return set()
    return {str(e["id"]) for e in payload.get("entry") or [] if isinstance(e, dict) and e.get("id")
            and any(isinstance(c, dict) and c.get("field") == "comments" for c in e.get("changes") or [])}


async def sync_comments(ig_ids: set[str]) -> None:
    """Relit tout de suite les commentaires des comptes concernés (tâche de fond après la réponse à Meta)."""
    if not ig_ids:
        return
    async with AsyncSessionLocal() as db:
        accs = (await db.execute(select(InstagramAccount).where(
            InstagramAccount.revoked_at.is_(None), InstagramAccount.mode == IG_MODE_API,
            or_(InstagramAccount.ig_user_id.in_(ig_ids), InstagramAccount.ig_app_user_id.in_(ig_ids))))).scalars().all()
        # Relus un par un par leur id : l'échec d'un compte fait un rollback, qui expire les autres.
        acc_ids = [a.id for a in accs]
        for acc_id in acc_ids:
            try:
                acc = await db.get(InstagramAccount, acc_id)
                if acc is not None and inbox.capabilities("instagram", acc)["read"]:
                    await inbox.sync_account(db, "instagram", acc)
            except Exception as exc:  # noqa: BLE001
                await db.rollback()
                logger.info("Instagram : relecture des commentaires impossible (compte %s) : %s", acc_id, type(exc).__name__)
        # Réponses automatiques par mot-clé : parties dès l'arrivée du commentaire (sans attendre la tâche planifiée).
        if acc_ids:
            try:
                await cm_keywords.auto_due(db, account_ids={("instagram", i) for i in acc_ids})
            except Exception as exc:  # noqa: BLE001
                await db.rollback()
                logger.info("Instagram : réponses par mot-clé non envoyées : %s", type(exc).__name__)
    await mark(ig_ids)


_SEEN = "cm:igseen:"


def seen_events(payload: dict) -> list[tuple[str, str, float]]:
    """Accusés de lecture (champ messaging_seen) : (compte, personne qui a lu, heure de lecture en s)."""
    out = []
    if not isinstance(payload, dict) or payload.get("object") != "instagram":
        return out
    for entry in payload.get("entry") or []:
        for ev in (entry or {}).get("messaging") or []:
            if isinstance(ev, dict) and isinstance(ev.get("read"), dict):
                reader, me = ((ev.get("sender") or {}).get("id")), ((ev.get("recipient") or {}).get("id"))
                ts = ev.get("timestamp") or 0
                if reader and me:
                    out.append((str(me), str(reader), float(ts) / 1000 if ts > 1e11 else float(ts or time.time())))
    return out


async def mark_seen(events: list[tuple[str, str, float]]) -> None:
    """Garde seulement l'heure de la dernière lecture par (compte, personne) : rien du message."""
    if not events:
        return
    r = _get_redis()
    for me, reader, at in events:
        key = f"{_SEEN}{me}:{reader}"
        if r is not None:
            try:
                await r.set(key, repr(at), ex=30 * 24 * 3600)
                continue
            except Exception as exc:  # pragma: no cover
                _redis_failed(exc)
        _memory[key] = at


async def seen_at(my_ids: Iterable[str], reader: Optional[str]) -> float:
    if not reader:
        return 0.0
    keys = [f"{_SEEN}{i}:{reader}" for i in my_ids if i]
    r = _get_redis()
    if r is not None and keys:
        try:
            return max([float(v) for v in await r.mget(keys) if v] or [0.0])
        except Exception as exc:  # pragma: no cover
            _redis_failed(exc)
    return max([_memory.get(k, 0.0) for k in keys] or [0.0])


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
