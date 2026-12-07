"""Message privé et commentaire d'appel envoyés par une automatisation de Chain Maker : gardes, réservation, un seul
envoi.

Message privé (`send_dm`).

Contrôles dans l'ordre, le premier qui refuse donne le résultat (`cm_inbox_actions.AutoResult`) :
1. droits : edit du tiroir et du compte, compte visible et non révoqué -> skipped access_removed ;
2. compte en mode routine -> skipped not_supported ;
3. permission « messages » absente -> skipped platform_refused:permission_pending ;
4. message reçu il y a 24 h ou plus -> failed dm_window_closed, sans appel à Instagram ;
5. réservation de moins de 24 h de la même règle pour la même personne sur le même compte -> skipped
   already_replied ;
6. limite de débit `reply_limiter` -> skipped quota ;
7. lecture de la conversation : permission -> skipped permission_pending ; autre erreur -> failed
   platform_refused:<code>. Heure du message reçu connue : la fenêtre est ouverte (Meta la compte depuis ce message,
   que la conversation peut ne pas montrer encore) et le compte a déjà répondu s'il a écrit après lui -> skipped
   already_replied. Inconnue : fenêtre de 24 h fermée dans la conversation -> failed dm_window_closed ; le compte a
   écrit après le dernier message de la personne -> skipped already_replied ;
8. sous verrou consultatif sur (règle, compte, personne) : réservation relue, écrite dans cm_events
   (`community.dm.sent`, jamais le texte) et validée ; relue ensuite à son run_id (une ligne de même clé déjà là :
   skipped already_replied), puis un seul envoi. Refus certain d'Instagram : réservation
   retirée ; issue incertaine : gardée, jamais de nouvel essai.

L'essai (`dm_refusal`) s'arrête au contrôle 5 : rien n'est écrit, rien n'est appelé, la limite de débit n'est pas
consommée.

Commentaire d'appel sous une publication Instagram (`call_comment`), un seul par cible toutes règles confondues :
1. droits -> skipped access_removed ;
2. compte en mode routine -> skipped not_supported ;
3. permission « commentaires » absente ou compte à reconnecter -> skipped platform_refused:permission_pending ;
4. réservation `content.target.call_comment` de la cible (dedup `target:<id>:call_comment`), ou commentaire de premier
   niveau du compte déjà enregistré sous le média -> skipped already_present. La route `/inbox/media/comment` ne prend
   ni ce verrou ni cette réservation : un commentaire qu'elle poste pendant ou après ce contrôle n'est pas vu, et elle
   peut commenter après l'automatisation ;
5. limite de débit `reply_limiter` -> skipped quota ;
6. sous verrou consultatif sur la cible : 4 relu, réservation écrite (jamais le texte) et validée, relue à son run_id,
   puis un seul appel. Refus certain : réservation retirée ; issue incertaine : gardée, jamais de nouvel essai ;
   épinglage refusé : ok, `pinned` faux. L'essai (`call_comment_refusal`) s'arrête au contrôle 4.

`run_id` est attendu des deux envois (id de l'exécution). Avec None, l'unicité reste tenue par le verrou pris avant la
relecture.
Aucune transaction ne reste ouverte pendant un appel à Instagram.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional, Union

import httpx
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import CmComment
from src.models.cm_events import CmEvent
from src.services import cm_access
from src.services import cm_events
from src.services import cm_flags
from src.services import cm_inbox as inbox
from src.services import cm_inbox_actions as actions
from src.services import cm_inbox_messages as messages
from src.services import cm_service as cm
from src.services import instagram_service as ig
from src.services import platforms
from src.services.cm_bricks import Reason as R
from src.services.cm_tenant import Tenant
from src.services.platforms import instagram as ig_platform

AutoResult = actions.AutoResult
logger = logging.getLogger(__name__)

PLATFORM = "instagram"
SENT = "community.dm.sent"
SUBJECT = "instagram_account"
# Plus long message accepté (celui des routes de messages, et d'Instagram).
MAX_TEXT = 1000
MAX_RECIPIENT = 64
ONCE_PER = timedelta(hours=24)
LOCK_CLASS = 0x63446D73        # pg_advisory_xact_lock(classe, hashtext(règle, compte, personne)) : « cDms »
PERMISSION_PENDING = f"{R.PLATFORM_REFUSED}:permission_pending"
ALREADY_SENT = "Message privé déjà envoyé à cette personne par cette automatisation il y a moins de 24 h."
ANSWERED = "Le compte a déjà écrit à cette personne après son dernier message."
NO_RECIPIENT = "Destinataire du message introuvable."
NO_MESSAGE_ID = "Instagram n'a pas rendu l'identifiant du message : il a pu partir."

CALL_COMMENT = "content.target.call_comment"
# Plus long commentaire accepté (celui de la route du commentaire d'appel, et d'Instagram).
MAX_COMMENT = 2200
CALL_LOCK_CLASS = 0x63436D74   # pg_advisory_xact_lock(classe, hashtext(dedup de la cible)) : « cCmt »
ALREADY_COMMENTED = "Commentaire d'appel déjà posté sous cette publication."
NO_MEDIA = "Publication Instagram introuvable."

Received = Union[datetime, str, None]


def _received(at: Received) -> Optional[datetime]:
    """Heure UTC naïve du message reçu : datetime, ou ISO 8601 (« Z » et « +0000 » compris) ; absente ou illisible :
    None."""
    if isinstance(at, datetime):
        return cm.to_utc_naive(at)
    return cm._parse_time(at) if isinstance(at, str) else None


def _dedup(rule_id: int, account_id: int, recipient_id: str, now: datetime) -> str:
    # Deux réservations permises ont 24 h d'écart au moins : jamais le même numéro de jour, jamais la même clé.
    day = int(now.replace(tzinfo=timezone.utc).timestamp() // ONCE_PER.total_seconds())
    return f"dm:{rule_id}:{PLATFORM}:{account_id}:{recipient_id}:{day}"


async def _reserved(db: AsyncSession, rule_id: int, account_id: int, recipient_id: str, now: datetime) -> bool:
    data = CmEvent.data
    stmt = select(CmEvent.id).where(CmEvent.key == SENT, CmEvent.occurred_at > now - ONCE_PER,
                                    data["platform"].as_string() == PLATFORM,
                                    data["account_id"].as_string() == str(account_id),
                                    data["recipient_id"].as_string() == recipient_id,
                                    data["rule_id"].as_string() == str(rule_id))
    return (await db.execute(stmt.limit(1))).first() is not None


def _dm_key(rule_id: int, account_id: int, recipient_id: str) -> str:
    return f"{rule_id}:{PLATFORM}:{account_id}:{recipient_id}"


async def _lock(db: AsyncSession, cls: int, key: str) -> None:
    await db.execute(select(func.pg_advisory_xact_lock(cls, func.hashtext(key))))


async def _account(db: AsyncSession, tenant: Tenant, account_id: int, routine: str = "routine_dm",
                   check: Optional[Callable] = None) -> tuple[object, Optional[AutoResult]]:
    """(compte, refus) : contrôles 1 à 3, gardes des routes de messages traduites. `routine` : code PENDING du mode
    routine ; `check` : permission du compte, par défaut celle des messages (`dm_check`)."""
    try:
        cm_access.require(tenant, "edit")
        acc = await messages.account(db, tenant, account_id, PLATFORM)
        cm_access.require_account(tenant, PLATFORM, acc.id, "edit")
    except HTTPException:
        return None, AutoResult("skipped", R.ACCESS_REMOVED)
    if inbox.capabilities(PLATFORM, acc)["source"] != "api":
        return acc, AutoResult("skipped", R.NOT_SUPPORTED, inbox.PENDING[routine])
    try:
        (check or platforms.get(PLATFORM).dm_check)(acc)
    except HTTPException as e:
        message = e.detail.get("message") if isinstance(e.detail, dict) else str(e.detail)
        return acc, AutoResult("skipped", PERMISSION_PENDING, message)
    return acc, None


async def _checks(db: AsyncSession, tenant: Tenant, account_id: int, recipient_id: str, at: Received,
                  rule_id: int) -> tuple[object, Optional[AutoResult]]:
    """(compte, refus) : contrôles 1 à 5, sans écriture ni appel externe."""
    if not recipient_id or len(recipient_id) > MAX_RECIPIENT:
        return None, AutoResult("failed", R.INVALID, NO_RECIPIENT)
    acc, refused = await _account(db, tenant, account_id)
    if refused is not None:
        return acc, refused
    now = utcnow()
    received = _received(at)
    if received is not None and now - received >= inbox.DM_WINDOW:
        return acc, AutoResult("failed", R.DM_WINDOW_CLOSED, ig_platform.DM_WINDOW_MESSAGE)
    if await _reserved(db, rule_id, acc.id, recipient_id, now):
        return acc, AutoResult("skipped", R.ALREADY_REPLIED, ALREADY_SENT)
    return acc, None


async def dm_refusal(db: AsyncSession, tenant: Tenant, account_id: int, recipient_id: str, at: Received, *,
                     rule_id: int) -> Optional[AutoResult]:
    """Refus de `send_dm` pour l'essai (contrôles 1 à 5), None si rien ne refuse avant la limite de débit. N'écrit
    rien, n'appelle pas Instagram, ne consomme pas `reply_limiter`."""
    _acc, refused = await _checks(db, tenant, account_id, str(recipient_id or ""), at, rule_id)
    return refused


async def _conversation(db: AsyncSession, acc, recipient_id: str,
                        received: Optional[datetime]) -> Optional[AutoResult]:
    """Contrôle 7 : refus lu dans la conversation avec la personne (`received` : heure du message reçu, de moins de
    24 h, ou None), None si l'envoi est permis."""
    adapter = platforms.get(PLATFORM)
    try:
        _cid, msgs = await adapter.dm_read_with(db, acc, recipient_id)
    except Exception as e:  # noqa: BLE001 - toute erreur de lecture est classée ; rien n'est envoyé
        _uncertain, code, message = actions.platform_error(e)
        if code == "scope_missing":
            return AutoResult("skipped", PERMISSION_PENDING, inbox.PENDING[adapter.dm_pending_code])
        return AutoResult("failed", f"{R.PLATFORM_REFUSED}:{code}", message)
    mine = ig_platform.own_ids(acc)
    ours = [m for m in msgs if str((m.get("from") or {}).get("id") or "") in mine]     # le plus récent d'abord
    if received is not None:
        answered = bool(ours) and (cm._parse_time(ours[0].get("created_time")) or received) > received
        return AutoResult("skipped", R.ALREADY_REPLIED, ANSWERED) if answered else None
    if not inbox.dm_window_open(msgs, mine):
        return AutoResult("failed", R.DM_WINDOW_CLOSED, ig_platform.DM_WINDOW_MESSAGE)
    if ours and msgs[0] is ours[0]:
        return AutoResult("skipped", R.ALREADY_REPLIED, ANSWERED)
    return None


async def _withdraw(db: AsyncSession, dedup: str, run_id: Optional[int], cls: int, key: str) -> None:
    """Retire la réservation `dedup` de cette exécution, sous le verrou (`cls`, `key`) de sa pose, et valide."""
    await _lock(db, cls, key)
    data = (await db.execute(select(CmEvent.data).where(CmEvent.dedup == dedup))).scalar_one_or_none()
    if data is not None and data.get("run_id") == run_id:
        await cm_events.withdraw(db, dedup)
    await db.commit()


async def _send(db: AsyncSession, acc, recipient_id: str, text: str, rule_id: int,
                run_id: Optional[int]) -> AutoResult:
    """Contrôle 8 : réservation relue puis posée et validée sous verrou, relue à son run_id, puis un seul envoi."""
    now = utcnow()
    await _lock(db, LOCK_CLASS, _dm_key(rule_id, acc.id, recipient_id))
    if await _reserved(db, rule_id, acc.id, recipient_id, now):
        await db.commit()
        return AutoResult("skipped", R.ALREADY_REPLIED, ALREADY_SENT)
    dedup = _dedup(rule_id, acc.id, recipient_id, now)
    await cm_events.emit(db, SENT, drawer=acc, subject=(SUBJECT, acc.id), dedup=dedup,
                         data={"platform": PLATFORM, "account_id": acc.id, "recipient_id": recipient_id,
                               "rule_id": rule_id, "run_id": run_id})
    await db.commit()
    # Relue hors verrou : une ligne n'est retirée que par l'exécution qui l'a posée. INSERT … ON CONFLICT DO NOTHING
    # garde une ligne de même clé que `_reserved` n'a pas vue : l'envoi n'est permis que si la ligne porte ce run_id.
    data = (await db.execute(select(CmEvent.data).where(CmEvent.dedup == dedup))).scalar_one_or_none()
    await db.commit()
    if data is None or data.get("run_id") != run_id:
        return AutoResult("skipped", R.ALREADY_REPLIED, ALREADY_SENT)
    try:
        mid = await platforms.get(PLATFORM).dm_send_raw(db, acc, recipient_id, text)
    except Exception as e:  # noqa: BLE001 - toute erreur de l'envoi est classée, jamais rejouée
        uncertain, code, message = _send_error(e, "send_dm")
        if not uncertain:
            await _withdraw(db, dedup, run_id, LOCK_CLASS, _dm_key(rule_id, acc.id, recipient_id))
            if isinstance(e, ig.InstagramError):
                # Message des routes : explication « demande de message », sauf pour les codes qu'elle n'explique pas.
                message = ig_platform.send_error(e).detail["message"]
            return AutoResult("failed", f"{R.PLATFORM_REFUSED}:{code}", message, called=True)
        result = AutoResult("failed", R.SEND_UNCERTAIN, message, called=True)
    else:
        result = AutoResult("ok", called=True) if mid else AutoResult("failed", R.SEND_UNCERTAIN, NO_MESSAGE_ID,
                                                                      called=True)
    try:
        await db.commit()       # l'envoi a pu lire ou marquer le compte (jeton) : transaction ouverte
    except Exception as err:  # noqa: BLE001 - la réservation validée avant l'envoi reste : jamais de nouvel essai
        # Sans trace : le message (PendingRollbackError compris) peut reprendre les paramètres de la requête.
        logger.error("send_dm : validation impossible après l'envoi (%s)", type(err).__name__)
        await db.rollback()
    return result


async def send_dm(db: AsyncSession, tenant: Tenant, account_id: int, recipient_id: str, text: Optional[str],
                  at: Received, *, rule_id: int, run_id: Optional[int]) -> AutoResult:
    """Envoie `text` en message privé à la personne `recipient_id` (id Instagram) depuis le compte Instagram
    `account_id`, au nom de l'automatisation `rule_id` (exécution `run_id`), au plus une fois par règle, personne et
    compte sur 24 h. `at` : heure du message reçu de la personne (ISO 8601 ou datetime), None si inconnue (la
    fenêtre de 24 h est alors lue dans la conversation seulement). Texte vide ou de plus de MAX_TEXT caractères :
    failed invalid. `called` : l'envoi a été tenté. Chaque sortie valide : aucune transaction ne reste ouverte.
    `run_id` attendu (voir l'en-tête du module)."""
    text = (text or "").strip()
    if not text or len(text) > MAX_TEXT:
        await db.commit()
        return AutoResult("failed", R.INVALID, "Écrivez le message." if not text
                          else f"Message trop long : {MAX_TEXT} caractères au plus.")
    recipient_id = str(recipient_id or "")
    acc, refused = await _checks(db, tenant, account_id, recipient_id, at, rule_id)
    if refused is None:
        try:
            await messages.check_rate(tenant, messages.TOO_MANY_MESSAGES)
        except HTTPException:
            refused = AutoResult("skipped", R.QUOTA, messages.TOO_MANY_MESSAGES)
    await db.commit()
    if refused is not None:
        return refused
    refused = await _conversation(db, acc, recipient_id, _received(at))
    if refused is not None:
        await db.commit()
        return refused
    return await _send(db, acc, recipient_id, text, rule_id, run_id)


@dataclass(frozen=True)
class CallComment:
    """Résultat de `call_comment` : `result` comme celui de `send_dm` (épinglage refusé : ok avec le message de
    l'adaptateur) ; commentaire posté (ok seulement) : `comment_id` (CmComment, écrit par le compte, statut ignored)
    et `pinned`."""
    result: AutoResult
    comment_id: Optional[int] = None
    pinned: bool = False


def _call_dedup(target_id: int) -> str:
    return f"target:{target_id}:call_comment"


async def _call_present(db: AsyncSession, acc, target_id: int, media_id: str) -> bool:
    """Contrôle 4 : réservation de la cible, ou commentaire de premier niveau du compte enregistré sous le média."""
    if (await db.execute(select(CmEvent.id).where(CmEvent.dedup == _call_dedup(target_id)))).first() is not None:
        return True
    names = {acc.username.lstrip("@").lower()} if acc.username else set()
    own = cm_flags.own_sql({PLATFORM: (ig_platform.own_ids(acc), names)})
    stmt = select(CmComment.id).where(CmComment.platform == PLATFORM, CmComment.account_id == acc.id,
                                      CmComment.media_id == media_id, own,
                                      or_(CmComment.parent_external_id.is_(None), CmComment.parent_external_id == ""))
    return (await db.execute(stmt.limit(1))).first() is not None


async def _call_checks(db: AsyncSession, tenant: Tenant, account_id: int, target_id: int,
                       media_id: str) -> tuple[object, Optional[AutoResult]]:
    """(compte, refus) : contrôles 1 à 4, sans écriture ni appel externe."""
    if not media_id:
        return None, AutoResult("skipped", R.NOT_FOUND, NO_MEDIA)
    acc, refused = await _account(db, tenant, account_id, "routine_api", messages.check_media_comment)
    if refused is not None:
        return acc, refused
    if await _call_present(db, acc, target_id, media_id):
        return acc, AutoResult("skipped", R.ALREADY_PRESENT, ALREADY_COMMENTED)
    return acc, None


async def call_comment_refusal(db: AsyncSession, tenant: Tenant, account_id: int, target_id: int,
                               media_id: Optional[str]) -> Optional[AutoResult]:
    """Refus de `call_comment` pour l'essai (contrôles 1 à 4), None si rien ne refuse avant la limite de débit.
    N'écrit rien, n'appelle pas Instagram, ne consomme pas `reply_limiter`."""
    _acc, refused = await _call_checks(db, tenant, account_id, target_id, str(media_id or ""))
    return refused


def _send_error(e: Exception, what: str) -> tuple[bool, str, str]:
    """`actions.platform_error`, même classement, sans la trace d'une erreur inattendue : son message peut porter le
    texte envoyé (paramètres d'une requête SQL qui échoue après le POST). `what` : envoi nommé dans le journal."""
    known = tuple(c for a in platforms.INBOX for c in (a.error_class, a.reconnect_class))
    if isinstance(e, known + (httpx.TransportError, TimeoutError)):
        return actions.platform_error(e)
    logger.error("%s : erreur inattendue pendant l'appel à Instagram (%s)", what, type(e).__name__)
    return True, "error", type(e).__name__


async def _post(db: AsyncSession, acc, target_id: int, media_id: str, text: str, pin: bool, rule_id: int,
                run_id: Optional[int]) -> CallComment:
    """Contrôle 6 : contrôle 4 relu et réservation posée et validée sous verrou, relue à son run_id, puis un seul
    appel."""
    dedup = _call_dedup(target_id)
    await _lock(db, CALL_LOCK_CLASS, dedup)
    if await _call_present(db, acc, target_id, media_id):
        await db.commit()
        return CallComment(AutoResult("skipped", R.ALREADY_PRESENT, ALREADY_COMMENTED))
    await cm_events.emit(db, CALL_COMMENT, drawer=acc, subject=("target", target_id), dedup=dedup,
                         data={"platform": PLATFORM, "account_id": acc.id, "media_id": media_id, "rule_id": rule_id,
                               "run_id": run_id})
    await db.commit()
    data = (await db.execute(select(CmEvent.data).where(CmEvent.dedup == dedup))).scalar_one_or_none()
    await db.commit()
    if data is None or data.get("run_id") != run_id:
        return CallComment(AutoResult("skipped", R.ALREADY_PRESENT, ALREADY_COMMENTED))
    try:
        got = await platforms.get(PLATFORM).media_comment_raw(db, acc, media_id, text, pin)
    except Exception as e:  # noqa: BLE001 - toute erreur de l'appel est classée, jamais rejouée
        uncertain, code, message = _send_error(e, "call_comment")
        if not uncertain:
            await _withdraw(db, dedup, run_id, CALL_LOCK_CLASS, dedup)
            return CallComment(AutoResult("failed", f"{R.PLATFORM_REFUSED}:{code}", message, called=True))
        try:
            await db.commit()
        except Exception as err:  # noqa: BLE001 - la réservation validée avant l'appel reste : jamais de nouvel essai
            # Sans trace : le message (PendingRollbackError compris) peut reprendre les paramètres de la requête.
            logger.error("call_comment : validation impossible après un commentaire incertain (%s)", type(err).__name__)
            await db.rollback()
        return CallComment(AutoResult("failed", R.SEND_UNCERTAIN, message, called=True))
    return CallComment(AutoResult("ok", message=got["message"], called=True), got["comment_id"], bool(got["pinned"]))


async def call_comment(db: AsyncSession, tenant: Tenant, account_id: int, target_id: int, media_id: Optional[str],
                       text: Optional[str], *, pin: bool, rule_id: int, run_id: Optional[int]) -> CallComment:
    """Commentaire de premier niveau `text` du compte Instagram `account_id` sous sa publication `media_id`
    (`external_id` de la cible `target_id`, relue par l'appelant), épinglé si `pin` et si Instagram l'accepte, au nom
    de l'automatisation `rule_id` (exécution `run_id`, attendu), au plus une fois par cible. Texte vide ou de plus de
    MAX_COMMENT caractères : failed invalid ; `media_id` vide : skipped not_found. Chaque sortie valide : aucune
    transaction ne reste ouverte."""
    text = (text or "").strip()
    if not text or len(text) > MAX_COMMENT:
        await db.commit()
        return CallComment(AutoResult("failed", R.INVALID, "Écrivez le commentaire." if not text
                                      else f"Commentaire trop long : {MAX_COMMENT} caractères au plus."))
    media_id = str(media_id or "")
    acc, refused = await _call_checks(db, tenant, account_id, target_id, media_id)
    if refused is None:
        try:
            await messages.check_rate(tenant, messages.TOO_MANY_REPLIES)
        except HTTPException:
            refused = AutoResult("skipped", R.QUOTA, messages.TOO_MANY_REPLIES)
    await db.commit()
    if refused is not None:
        return CallComment(refused)
    return await _post(db, acc, target_id, media_id, text, pin, rule_id, run_id)
