"""Réponses automatiques par mot-clé (onglet Commentaires → Mot-clé).

Une règle = des mots (BETA, bêta…), des variantes du message privé ({pseudo} = la personne) et de la réponse
publique (facultative), chacune tirée au hasard,
les comptes et groupes de comptes visés (toujours choisis : jamais « tous les comptes ») et un interrupteur « Auto ». Un commentaire correspond quand il contient l'un des mots
en mot entier, sans tenir compte des majuscules ni des accents : « BETA », « beta », « Bêta », « je veux la bêta ! »
correspondent à BETA ; « alphabetaxx » non.

Auto : dès l'arrivée du commentaire (webhook Instagram → ig_live.sync_comments), et à chaque tour de la tâche
planifiée (cm_jobs) en repli, chaque personne qui a écrit le mot dans les 7 derniers jours
(fenêtre de la réponse privée Instagram) reçoit le message, une seule fois par règle (cm_keyword_sends), puis la
réponse publique. Un envoi refusé est noté et n'est pas retenté : la personne reste dans la liste à contacter à la main.
"""
import logging
import random
import re
import unicodedata
from datetime import timedelta
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import CmComment, CmKeywordRule, CmKeywordSend, InstagramAccount
from src.services import cm_inbox as inbox
from src.services import cm_service as cm

# Fonction propre à Instagram (adaptateur : supports_keywords) : les filtres « instagram » de ce module restent
# littéraux (contrat du registre, cm_keywords:121/170 ; ig.conversation_with est hors interface).

logger = logging.getLogger("cm.keywords")

MAX_RULES = 20
MAX_WORDS = 10
MAX_VARIANTS = 10
SENDS_PER_TICK = 30          # par tour (1 min) et pour toute l'instance : Instagram n'aime pas les rafales
AUTO_SYNC_EVERY = timedelta(minutes=5)


def fold(s: str) -> str:
    """Minuscules, sans accents (é → e, œ reste œ), espaces simplifiés."""
    s = unicodedata.normalize("NFKD", s or "").casefold()
    return re.sub(r"\s+", " ", "".join(ch for ch in s if not unicodedata.combining(ch))).strip()


def clean_words(words: Iterable[str]) -> list[str]:
    out, seen = [], set()
    for w in words or []:
        w = re.sub(r"\s+", " ", str(w or "")).strip()
        if len(w) < 2 or fold(w) in seen:
            continue
        seen.add(fold(w))
        out.append(w[:40])
    return out[:MAX_WORDS]


def _pattern(words: Iterable[str]) -> Optional[re.Pattern]:
    parts = [re.escape(fold(w)) for w in words if fold(w)]
    if not parts:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(sorted(parts, key=len, reverse=True)) + r")(?!\w)")


def matches(text: Optional[str], words: Iterable[str]) -> bool:
    p = _pattern(words)
    return bool(p and text and p.search(fold(text)))


def sql_prefilter(words: Iterable[str]):
    """Filtre SQL large (contient l'un des mots, sans accents ni casse) ; `matches` fait le tri fin (mot entier)."""
    from src.services import cm_paging as paging
    conds = [func.unaccent(CmComment.text).ilike(func.unaccent(paging.like(w)), escape="\\") for w in words]
    return or_(*conds) if conds else None


def render(template: Optional[str], author: Optional[str]) -> str:
    return (template or "").replace("{pseudo}", (author or "").lstrip("@")).strip()


def clean_variants(items: Iterable[str], size: int) -> list[str]:
    out = []
    for x in items or []:
        x = str(x or "").strip()[:size]
        if x and x not in out:
            out.append(x)
    return out[:MAX_VARIANTS]


def pick(variants: Optional[list[str]], author: Optional[str]) -> Optional[str]:
    v = [x for x in variants or [] if x]
    return render(random.choice(v), author) if v else None


def author_key(c: CmComment) -> str:
    return str(c.author_id or (c.author or "").lower() or f"c{c.id}")[:150]


def rule_out(r: CmKeywordRule, stats: Optional[dict] = None) -> dict:
    s = stats or {}
    return {"id": r.id, "words": r.words or [], "messages": r.messages or [], "public_replies": r.public_replies or [],
            "public_replies_new": r.public_replies_new or [],
            "accounts": r.accounts or [], "groups": r.groups or [], "auto": bool(r.auto), "sent": s.get("sent", 0), "failed": s.get("failed", 0),
            "last_sent_at": s.get("last"), "created_at": cm.iso(r.created_at)}


async def stats(db: AsyncSession, rule_ids: list[int]) -> dict[int, dict]:
    if not rule_ids:
        return {}
    rows = (await db.execute(select(CmKeywordSend.rule_id, CmKeywordSend.error.is_(None), func.count(), func.max(CmKeywordSend.sent_at))
                             .where(CmKeywordSend.rule_id.in_(rule_ids))
                             .group_by(CmKeywordSend.rule_id, CmKeywordSend.error.is_(None)))).all()
    out: dict[int, dict] = {}
    for rid, ok, n, last in rows:
        d = out.setdefault(rid, {"sent": 0, "failed": 0, "last": None})
        d["sent" if ok else "failed"] += n
        if ok and last:
            d["last"] = cm.iso(last)
    return out


async def rule_accounts(db: AsyncSession, r: CmKeywordRule) -> list[InstagramAccount]:
    """Comptes Instagram actifs visés par la règle : ceux qu'elle coche, plus ceux de ses groupes (lus à chaque fois :
    un compte ajouté au groupe est visé, un compte retiré ne l'est plus). Rien de coché : aucun compte."""
    keep = {str(k) for k in (r.accounts or [])}
    gids = [int(g) for g in (r.groups or []) if str(g).isdigit()]
    if gids:
        from src.models.cm import CmGroup, CmGroupAccount
        rows = (await db.execute(select(CmGroupAccount.account_id).join(CmGroup, CmGroup.id == CmGroupAccount.group_id).where(
            CmGroupAccount.group_id.in_(gids), CmGroupAccount.platform == "instagram",
            CmGroup.organization_id == r.organization_id if r.organization_id else CmGroup.owner_user_id == r.owner_user_id))).scalars().all()
        keep |= {f"instagram:{a}" for a in rows}
    if not keep:
        return []
    q = select(InstagramAccount).where(InstagramAccount.revoked_at.is_(None),
                                       InstagramAccount.organization_id == r.organization_id if r.organization_id
                                       else InstagramAccount.owner_user_id == r.owner_user_id)
    return [a for a in (await db.execute(q)).scalars().all() if f"instagram:{a.id}" in keep]


async def candidates(db: AsyncSession, r: CmKeywordRule, limit: int = 100) -> list[tuple[CmComment, InstagramAccount]]:
    """Commentaires pas encore traités, de moins de 7 jours, qui contiennent l'un des mots, une ligne par personne,
    personnes déjà contactées par cette règle exclues."""
    accs = {a.id: a for a in await rule_accounts(db, r)}
    words = r.words or []
    if not accs or not words:
        return []
    since = utcnow() - timedelta(days=inbox.PRIVATE_REPLY_DAYS) + timedelta(minutes=5)
    rows = (await db.execute(select(CmComment).where(
        CmComment.platform == "instagram", CmComment.account_id.in_(list(accs)), CmComment.parent_external_id.is_(None),
        CmComment.status == "new", CmComment.private_replied_at.is_(None), CmComment.pending_action.is_(None),
        CmComment.published_at >= since, sql_prefilter(words))
        .order_by(CmComment.published_at.asc()).limit(limit * 3))).scalars().all()
    done = {(a, k) for a, k in (await db.execute(select(CmKeywordSend.account_id, CmKeywordSend.author_key)
                                                 .where(CmKeywordSend.rule_id == r.id))).all()}
    out, seen = [], set()
    for c in rows:
        acc = accs[c.account_id]
        k = (c.account_id, author_key(c))
        if k in done or k in seen or not matches(c.text, words):
            continue
        if (c.author or "").lstrip("@").lower() == (acc.username or "").lstrip("@").lower():
            continue                                   # le compte lui-même
        seen.add(k)
        out.append((c, acc))
        if len(out) >= limit:
            break
    return out


async def first_contact(db: AsyncSession, acc: InstagramAccount, c: CmComment) -> Optional[bool]:
    """True : la personne n'a jamais écrit au compte (le message privé arrivera dans ses « demandes de messages ») ;
    False : elle lui a déjà écrit (conversation acceptée) ; None : on ne sait pas (routine, API indisponible)."""
    if not c.author_id or getattr(acc, "mode", None) != "api" or not inbox.capabilities("instagram", acc).get("messages"):
        return None
    try:
        from src.services import instagram_service as ig
        convs = await ig.conversation_with(await ig.valid_token(db, acc), acc.ig_user_id, c.author_id)
    except Exception as e:                          # réseau, permission… : on ne sait pas
        logger.info("cm : conversation avec %s non lue (%s)", c.author_id, type(e).__name__)
        return None
    me = {str(acc.ig_user_id), str(getattr(acc, "ig_app_user_id", "") or "")}
    for cv in convs:
        for m in ((cv.get("messages") or {}).get("data") or []):
            if str((m.get("from") or {}).get("id")) not in me:
                return False                        # la personne a déjà écrit au compte : la conversation est acceptée
    return True


def public_for(r: CmKeywordRule, first: Optional[bool]) -> list[str]:
    """Premier contact (ou inconnu) : les variantes « demandes de messages » si la règle en a ; sinon les autres."""
    if first is not False and r.public_replies_new:
        return r.public_replies_new
    return r.public_replies or []


async def send_one(db: AsyncSession, r: CmKeywordRule, c: CmComment, acc: InstagramAccount) -> Optional[str]:
    """Réponse privée puis réponse publique ; l'envoi est noté (une fois par personne). Renvoie l'erreur, sinon None."""
    send = CmKeywordSend(rule_id=r.id, comment_id=c.id, platform=c.platform, account_id=c.account_id,
                         author_key=author_key(c), author=c.author, sent_at=utcnow())
    db.add(send)
    try:
        await db.commit()                           # réservé avant d'envoyer : jamais deux messages à la même personne
    except IntegrityError:                          # webhook et tâche planifiée en même temps : l'autre envoie
        await db.rollback()
        return None
    err = None
    first = await first_contact(db, acc, c)          # avant l'envoi : après, la conversation existe
    try:
        await inbox.act(db, c, acc, "private_reply", pick(r.messages, c.author), r.created_by_user_id)
    except HTTPException as e:
        d = e.detail
        err = (d.get("message") if isinstance(d, dict) else str(d))[:500]
    except Exception as e:                          # réseau, jeton… : noté, pas retenté
        err = type(e).__name__
    public = pick(public_for(r, first), c.author)
    if err is None and public and not c.pending_action:
        # Compte « routine » : une seule action en file par commentaire (la réponse privée) ; sinon réponse publique.
        try:
            await inbox.act(db, c, acc, "reply", public, r.created_by_user_id)
        except Exception as e:
            logger.info("cm : réponse publique du mot-clé %s non envoyée (%s)", r.id, type(e).__name__)
            await db.rollback()
    await db.rollback()
    row = await db.get(CmKeywordSend, send.id)
    if row is not None:
        row.error, row.first_contact = err, first
    await db.commit()
    return err


async def auto_due(db: AsyncSession, account_ids: Optional[set[int]] = None) -> None:
    """Envoie les réponses des règles « Auto » : à l'arrivée d'un commentaire (webhook Instagram, `account_ids` = les
    comptes concernés) et à chaque tour de la tâche planifiée (chaque minute, repli si le webhook n'arrive pas)."""
    rules = (await db.execute(select(CmKeywordRule).where(CmKeywordRule.auto.is_(True)).order_by(CmKeywordRule.id))).scalars().all()
    budget = SENDS_PER_TICK
    for r in rules:
        if budget <= 0:
            return
        for c, acc in await candidates(db, r, limit=budget):
            if account_ids is not None and acc.id not in account_ids:
                continue
            caps = inbox.capabilities("instagram", acc)
            if caps.get("source") == "api" and not caps.get("private_reply"):
                continue                            # permission « messages » pas encore accordée : rien n'est tenté
            await send_one(db, r, c, acc)
            budget -= 1


async def auto_accounts(db: AsyncSession) -> set[int]:
    """Comptes Instagram concernés par une règle « Auto » : leurs commentaires sont relus plus souvent."""
    out: set[int] = set()
    for r in (await db.execute(select(CmKeywordRule).where(CmKeywordRule.auto.is_(True)))).scalars().all():
        out |= {a.id for a in await rule_accounts(db, r)}
    return out
