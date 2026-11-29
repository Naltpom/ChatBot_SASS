"""Textes légaux de Chapote CM versionnés : conditions d'utilisation (/terms), confidentialité (/privacy),
conditions de vente (/cgv). Écrits et publiés par l'admin de la plateforme (/admin/legal).

Cycle d'une version
- Brouillon : un seul par texte, modifiable, invisible des utilisateurs.
- Publication : la version reçoit le numéro suivant (1, 2…) et n'est plus modifiable. Elle s'applique à partir de
  sa date d'entrée en vigueur (`effective_at`, la publication si vide) : avant, la page publique montre encore la
  version en vigueur avec un lien vers la prochaine. Sans aucune version publiée, la page garde son texte
  d'origine (cm/src/legal/*.md).
- `requires_acceptance` : chaque personne inscrite AVANT la publication voit un bandeau « Nos conditions
  évoluent — Lire / J'accepte » (site et app) jusqu'à son accord. Le bandeau ne bloque rien (choix assumé : pas
  de blocage de la publication après la date d'entrée en vigueur, qui couperait des publications programmées).
  Une personne inscrite après a accepté le texte du moment en créant son compte. Accepter une version vaut pour
  les précédentes ; une version plus récente qui demande un accord le redemande.
- `notify` : un e-mail (français ou anglais selon la personne) prévient chaque personne inscrite avant la
  publication. Envoi par lots, au rythme de `BATCH` par minute (tâche planifiée de services/cm_jobs.py) : la ligne
  cm_legal_emails est posée AVANT l'envoi, une seule par personne et version (contrainte unique) ; un nouvel
  essai, un redémarrage ou deux serveurs n'envoient donc jamais deux fois (au pire un e-mail perdu si le serveur
  s'arrête pendant l'envoi : il passe en « échec » au bout de `STALE`).

Personnes concernées : les comptes actifs qui utilisent Chapote CM (site ou app : user_apps « cm », profil cm,
inscription dans l'app ou téléphone relié), pas les seuls clients de chapote.fr.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import and_, exists, func, literal, select, union, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.i18n import trf
from src.models.cm import CmProfile
from src.models.cm_admin import CmLegalAcceptance, CmLegalEmail, CmLegalVersion
from src.models.cm_mobile import CmMobileDevice, CmUserIdentity
from src.models.user import User, UserApp
from src.services import email_service
from src.services.cm_notif_prefs import resolve_lang

logger = logging.getLogger(__name__)

PARIS = ZoneInfo("Europe/Paris")
# Texte → (libellé, libellé anglais, page du site).
KINDS: dict[str, tuple[str, str, str]] = {
    "terms": ("Conditions d’utilisation", "Terms of use", "/terms"),
    "privacy": ("Politique de confidentialité", "Privacy policy", "/privacy"),
    "sales": ("Conditions de vente", "Terms of sale", "/cgv"),
}
SUBJECT = {
    "terms": "Nos conditions d’utilisation évoluent",
    "privacy": "Notre politique de confidentialité évolue",
    "sales": "Nos conditions de vente évoluent",
}
CHANGE = {
    "terms": "Les conditions d’utilisation de Chapote CM changent le {}.",
    "privacy": "La politique de confidentialité de Chapote CM change le {}.",
    "sales": "Les conditions de vente de Chapote CM changent le {}.",
}
BATCH = 50                       # e-mails par minute au plus
SEND_INTERVAL = 0.5              # secondes entre deux e-mails d'un lot
STALE = timedelta(minutes=15)    # e-mail réservé et jamais confirmé : considéré comme raté
MAX_CONTENT = 200_000
MAX_SUMMARY = 2_000
_MONTHS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre")


class LegalError(ValueError):
    """Demande refusée (texte inconnu, brouillon absent, version déjà publiée…) : message pour l'admin."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def label(kind: str, lang: Optional[str]) -> str:
    fr, en, _ = KINDS[kind]
    return en if lang == "en" else fr


def page_url(kind: str, version: Optional[int] = None) -> str:
    path = KINDS[kind][2]
    return f"{path}?version={version}" if version else path


def day_text(dt: datetime, lang: Optional[str]) -> str:
    """« 1 janvier 2027 » / « January 1, 2027 » (jour à Paris)."""
    d = dt.replace(tzinfo=timezone.utc).astimezone(PARIS)
    if lang == "en":
        return d.strftime("%B ") + f"{d.day}, {d.year}"
    return f"{d.day} {_MONTHS_FR[d.month - 1]} {d.year}"


def parse_day(value: Optional[str]) -> Optional[datetime]:
    """« 2027-01-01 » → minuit à Paris ce jour-là, en UTC (naïf, comme toutes les dates de la base)."""
    if not value:
        return None
    try:
        d = date.fromisoformat(value[:10])
    except ValueError:
        raise LegalError("Date d’entrée en vigueur invalide.")
    return datetime(d.year, d.month, d.day, tzinfo=PARIS).astimezone(timezone.utc).replace(tzinfo=None)


def in_force_at(v: CmLegalVersion) -> datetime:
    return v.effective_at or v.published_at


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise LegalError("Texte inconnu.", 404)
    return kind


# --------------------------------------------------------------------------
# Personnes concernées
# --------------------------------------------------------------------------

def cm_user_ids():
    """Sous-requête : les comptes qui utilisent Chapote CM (site ou app)."""
    return union(select(UserApp.user_id).where(UserApp.app == "cm"), select(CmProfile.user_id),
                 select(CmUserIdentity.user_id), select(CmMobileDevice.user_id)).subquery()


def _audience(published_at: datetime):
    """Condition : compte actif de Chapote CM, inscrit au plus tard à la publication."""
    ids = cm_user_ids()
    return and_(User.is_active.is_(True), User.created_at <= published_at, User.id.in_(select(ids.c.user_id)))


async def audience_count(db: AsyncSession, published_at: datetime) -> int:
    return int(await db.scalar(select(func.count()).select_from(User).where(_audience(published_at))) or 0)


# --------------------------------------------------------------------------
# Lecture publique
# --------------------------------------------------------------------------

def _published(kind: str):
    return select(CmLegalVersion).where(CmLegalVersion.kind == kind, CmLegalVersion.version.is_not(None))


async def current(db: AsyncSession, kind: str, now: Optional[datetime] = None) -> Optional[CmLegalVersion]:
    """Version en vigueur : la plus récente publiée dont la date d'entrée en vigueur est passée."""
    now = now or utcnow()
    eff = func.coalesce(CmLegalVersion.effective_at, CmLegalVersion.published_at)
    return (await db.execute(_published(_kind(kind)).where(eff <= now).order_by(CmLegalVersion.version.desc())
                             .limit(1))).scalar_one_or_none()


async def upcoming(db: AsyncSession, kind: str, now: Optional[datetime] = None) -> Optional[CmLegalVersion]:
    """Prochaine version (publiée, pas encore en vigueur)."""
    now = now or utcnow()
    eff = func.coalesce(CmLegalVersion.effective_at, CmLegalVersion.published_at)
    return (await db.execute(_published(_kind(kind)).where(eff > now).order_by(CmLegalVersion.version.desc())
                             .limit(1))).scalar_one_or_none()


async def get_version(db: AsyncSession, kind: str, version: int) -> Optional[CmLegalVersion]:
    return (await db.execute(_published(_kind(kind)).where(CmLegalVersion.version == version))).scalar_one_or_none()


def public_out(v: CmLegalVersion, lang: Optional[str], now: Optional[datetime] = None) -> dict:
    now = now or utcnow()
    en = lang == "en"
    return {"kind": v.kind, "version": v.version, "title": label(v.kind, lang),
            "content": (v.content_en if en and v.content_en else v.content),
            "summary": (v.summary_en if en and v.summary_en else v.summary) or None,
            "published_at": iso(v.published_at), "effective_at": iso(in_force_at(v)),
            "in_force": in_force_at(v) <= now, "requires_acceptance": bool(v.requires_acceptance),
            "url": page_url(v.kind, v.version)}


# --------------------------------------------------------------------------
# Acceptation
# --------------------------------------------------------------------------

async def pending(db: AsyncSession, user: User) -> list[CmLegalVersion]:
    """Versions que cette personne doit accepter : pour chaque texte, la dernière version publiée qui demande un
    accord, publiée après son inscription, si elle n'a accepté ni elle ni une version plus récente."""
    out = []
    for kind in KINDS:
        base = (await db.execute(_published(kind).where(CmLegalVersion.requires_acceptance.is_(True))
                                 .order_by(CmLegalVersion.version.desc()).limit(1))).scalar_one_or_none()
        if base is None or (user.created_at and base.published_at <= user.created_at):
            continue
        done = await db.scalar(select(exists().where(
            CmLegalAcceptance.user_id == user.id, CmLegalAcceptance.version_id == CmLegalVersion.id,
            CmLegalVersion.kind == kind, CmLegalVersion.version >= base.version)))
        if not done:
            out.append(base)
    return out


async def accept(db: AsyncSession, user: User, ids: Iterable[int], via: Optional[str]) -> int:
    """Accord de la personne aux versions données (publiées). Rejouer ne change rien. Pas de commit."""
    ids = sorted({int(i) for i in ids})
    if not ids:
        raise LegalError("Aucune version à accepter.")
    rows = (await db.execute(select(CmLegalVersion.id).where(CmLegalVersion.id.in_(ids),
                                                             CmLegalVersion.version.is_not(None)))).scalars().all()
    if len(rows) != len(ids):
        raise LegalError("Version introuvable.", 404)
    now = utcnow()
    via = via if via in ("web", "app") else None
    for vid in ids:
        await db.execute(pg_insert(CmLegalAcceptance).values(user_id=user.id, version_id=vid, accepted_at=now, via=via)
                         .on_conflict_do_nothing(index_elements=["user_id", "version_id"]))
    return len(ids)


def pending_out(v: CmLegalVersion, lang: Optional[str]) -> dict:
    out = public_out(v, lang)
    out.pop("content")
    out["id"] = v.id
    return out


# --------------------------------------------------------------------------
# Administration : brouillons, publication, suivi
# --------------------------------------------------------------------------

def _clean(text: Optional[str], limit: int) -> Optional[str]:
    if text is None:
        return None
    text = text.replace("\r\n", "\n").strip()
    if len(text) > limit:
        raise LegalError("Texte trop long.")
    return text or None


async def draft_of(db: AsyncSession, kind: str) -> Optional[CmLegalVersion]:
    return (await db.execute(select(CmLegalVersion).where(CmLegalVersion.kind == _kind(kind),
                                                          CmLegalVersion.version.is_(None)))).scalar_one_or_none()


async def save_draft(db: AsyncSession, kind: str, fields: dict, by: Optional[int]) -> CmLegalVersion:
    """Crée ou modifie le brouillon du texte (champs donnés seulement). Pas de commit."""
    d = await draft_of(db, kind)
    now = utcnow()
    if d is None:
        if not _clean(fields.get("content"), MAX_CONTENT):
            raise LegalError("Le texte est vide.")
        d = CmLegalVersion(kind=kind, content="", created_by=by, created_at=now, requires_acceptance=False, notify=True)
        db.add(d)
    if "content" in fields:
        content = _clean(fields["content"], MAX_CONTENT)
        if not content:
            raise LegalError("Le texte est vide.")
        d.content = content
    for name, limit in (("content_en", MAX_CONTENT), ("summary", MAX_SUMMARY), ("summary_en", MAX_SUMMARY)):
        if name in fields:
            setattr(d, name, _clean(fields[name], limit))
    if "effective_at" in fields:
        d.effective_at = parse_day(fields["effective_at"])
    for name in ("requires_acceptance", "notify"):
        if fields.get(name) is not None:
            setattr(d, name, bool(fields[name]))
    d.updated_at = now
    await db.flush()
    return d


async def delete_draft(db: AsyncSession, kind: str) -> None:
    d = await draft_of(db, kind)
    if d is None:
        raise LegalError("Pas de brouillon.", 404)
    await db.delete(d)


async def publish(db: AsyncSession, kind: str, by: Optional[int], now: Optional[datetime] = None) -> CmLegalVersion:
    """Publie le brouillon : numéro suivant, date d'entrée en vigueur (aujourd'hui si vide), e-mails à envoyer.
    Pas de commit."""
    now = now or utcnow()
    d = (await db.execute(select(CmLegalVersion).where(CmLegalVersion.kind == _kind(kind),
                                                       CmLegalVersion.version.is_(None)).with_for_update())).scalar_one_or_none()
    if d is None:
        raise LegalError("Pas de brouillon à publier.", 404)
    if (d.notify or d.requires_acceptance) and not d.summary:
        raise LegalError("Résumez ce qui change : il figure dans l’e-mail et le bandeau.")
    if d.effective_at and d.effective_at < now - timedelta(days=1):
        raise LegalError("La date d’entrée en vigueur est passée.")
    last = await db.scalar(select(func.max(CmLegalVersion.version)).where(CmLegalVersion.kind == kind))
    d.version = (last or 0) + 1
    d.published_at, d.published_by, d.updated_at = now, by, now
    if d.effective_at is None or d.effective_at < now:
        d.effective_at = now
    if d.notify:
        d.emails_total, d.emails_done_at = await audience_count(db, now), None
    else:
        d.emails_total, d.emails_done_at = 0, now
    await db.flush()
    return d


async def admin_out(db: AsyncSession, lang: Optional[str], history: int = 10) -> list[dict]:
    """Chaque texte : brouillon, version en vigueur, prochaine, dernières versions publiées avec leur suivi
    (accords, e-mails)."""
    now = utcnow()
    out = []
    for kind in KINDS:
        d = await draft_of(db, kind)
        versions = (await db.execute(_published(kind).order_by(CmLegalVersion.version.desc()).limit(history))).scalars().all()
        cur, nxt = await current(db, kind, now), await upcoming(db, kind, now)
        items = []
        for v in versions:
            row = {**public_out(v, lang, now), "id": v.id, "content": v.content, "content_en": v.content_en,
                   "summary": v.summary, "summary_en": v.summary_en, "notify": bool(v.notify)}
            if v.requires_acceptance:
                row["audience"] = await audience_count(db, v.published_at)
                row["accepted"] = int(await db.scalar(select(func.count()).select_from(CmLegalAcceptance)
                                                      .where(CmLegalAcceptance.version_id == v.id)) or 0)
            if v.notify:
                counts = dict((await db.execute(select(CmLegalEmail.status, func.count()).where(CmLegalEmail.version_id == v.id)
                                                .group_by(CmLegalEmail.status))).all())
                row["emails"] = {"total": v.emails_total, "sent": counts.get("sent", 0), "failed": counts.get("failed", 0),
                                 "done": v.emails_done_at is not None}
            items.append(row)
        out.append({"kind": kind, "title": label(kind, lang), "url": KINDS[kind][2],
                    "current": cur.version if cur else None, "upcoming": nxt.version if nxt else None,
                    "draft": None if d is None else {
                        "id": d.id, "content": d.content, "content_en": d.content_en, "summary": d.summary,
                        "summary_en": d.summary_en, "effective_at": iso(d.effective_at),
                        "requires_acceptance": bool(d.requires_acceptance), "notify": bool(d.notify),
                        "updated_at": iso(d.updated_at)},
                    "versions": items})
    return out


# --------------------------------------------------------------------------
# E-mails de publication (tâche planifiée)
# --------------------------------------------------------------------------

def build_email(v: CmLegalVersion, name: str, lang: Optional[str]) -> tuple[str, str]:
    """(sujet, texte) de l'e-mail d'une nouvelle version, dans la langue de la personne."""
    site = settings.CM_URL.rstrip("/")
    summary = (v.summary_en if lang == "en" and v.summary_en else v.summary) or ""
    action = (trf("Un bandeau vous demandera votre accord dans Chapote CM (site ou application).", lang)
              if v.requires_acceptance else trf("Vous n’avez rien à faire.", lang))
    parts = (trf("Bonjour {},", lang, name), trf(CHANGE[v.kind], lang, day_text(in_force_at(v), lang)),
             trf("Ce qui change :", lang) + "\n" + summary if summary else "", action,
             site + page_url(v.kind, v.version), trf(email_service.EMAIL_SIGNATURE, lang))
    return trf(SUBJECT[v.kind], lang), "\n\n".join(p for p in parts if p)


async def _reserve(db: AsyncSession, v: CmLegalVersion) -> list[int]:
    """Réserve le lot suivant de destinataires (au plus BATCH) ; [] quand tout le monde a été servi."""
    sent = select(CmLegalEmail.user_id).where(CmLegalEmail.version_id == v.id)
    pick = (select(User.id).where(_audience(v.published_at), User.id.not_in(sent)).order_by(User.id).limit(BATCH))
    now = utcnow()
    stmt = (pg_insert(CmLegalEmail).from_select(
        ["version_id", "user_id", "status", "created_at"],
        select(literal(v.id), pick.subquery().c.id, literal("reserved"), literal(now)))
        .on_conflict_do_nothing(index_elements=["version_id", "user_id"]).returning(CmLegalEmail.user_id))
    return list((await db.execute(stmt)).scalars().all())


async def deliver(session_factory, version_id: int, user_ids: list[int], interval: float = SEND_INTERVAL) -> int:
    """Envoie les e-mails réservés, un par un, puis note le résultat. Rend le nombre d'e-mails partis."""
    ok = 0
    async with session_factory() as db:
        v = await db.get(CmLegalVersion, version_id)
        if v is None:
            return 0
        people = (await db.execute(select(User.id, User.email, User.name, CmProfile.language, CmProfile.locale)
                                   .outerjoin(CmProfile, CmProfile.user_id == User.id).where(User.id.in_(user_ids)))).all()
        for i, (uid, email, name, language, locale) in enumerate(people):
            if i and interval:
                await asyncio.sleep(interval)
            lang = resolve_lang(language, locale)
            try:
                subject, text = build_email(v, (name or "").split(" ")[0] or email, lang)
                sent = await email_service.deliver_account_email([email], subject, text, kind="cm_legal", lang=lang)
            except Exception:  # noqa: BLE001 - un e-mail raté ne bloque pas le reste du lot
                logger.exception("cm : e-mail de texte légal en échec (version %s)", version_id)
                sent = False
            ok += 1 if sent else 0
            await db.execute(update(CmLegalEmail).where(CmLegalEmail.version_id == version_id, CmLegalEmail.user_id == uid)
                             .values(status="sent" if sent else "failed", sent_at=utcnow() if sent else None))
            await db.commit()
    return ok


async def send_due(db: AsyncSession, session_factory=None, background: bool = True) -> int:
    """Tâche planifiée (une fois par minute) : réserve le lot suivant d'e-mails de chaque version publiée qui en a
    encore à envoyer, puis l'envoie en tâche de fond (sans retarder les publications programmées). Un lot encore
    en cours d'envoi bloque le suivant (rythme : BATCH par minute au plus). Rend le nombre de personnes réservées."""
    from src.core.database import AsyncSessionLocal

    session_factory = session_factory or AsyncSessionLocal
    now = utcnow()
    # Réservés et jamais confirmés (serveur arrêté pendant l'envoi) : comptés comme ratés, jamais renvoyés.
    await db.execute(update(CmLegalEmail).where(CmLegalEmail.status == "reserved", CmLegalEmail.created_at < now - STALE)
                     .values(status="failed"))
    versions = (await db.execute(select(CmLegalVersion).where(CmLegalVersion.version.is_not(None),
                                                              CmLegalVersion.notify.is_(True),
                                                              CmLegalVersion.emails_done_at.is_(None)))).scalars().all()
    total = 0
    for v in versions:
        busy = await db.scalar(select(exists().where(CmLegalEmail.version_id == v.id, CmLegalEmail.status == "reserved")))
        if busy:
            continue
        ids = await _reserve(db, v)
        if not ids:
            # Fin seulement si plus personne n'attend : un lot réservé au même moment par un autre serveur (conflit,
            # rien de rendu ici) ne clôt pas l'envoi.
            left = select(User.id).where(_audience(v.published_at), User.id.not_in(
                select(CmLegalEmail.user_id).where(CmLegalEmail.version_id == v.id)))
            if not await db.scalar(select(left.exists())):
                v.emails_done_at = now
            await db.commit()
            continue
        await db.commit()       # réservation posée avant le moindre envoi
        total += len(ids)
        if background:
            from src.services.background import spawn_background
            spawn_background(deliver(session_factory, v.id, ids), error_label="cm : e-mails des textes légaux")
        else:
            await deliver(session_factory, v.id, ids, interval=0)
    await db.commit()
    return total

