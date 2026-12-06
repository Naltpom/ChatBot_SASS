"""Lancement de cm.chapote.fr : bêta privée (liste d'attente) et maintenance, pour le site et l'app mobile.

Réglages du .env, relus à chaque requête (aucun rebuild, aucune nouvelle version de l'app) :
- `CM_APP_AVAILABLE` faux = bêta privée (faux par défaut en production : docker-compose.prod.yml) ; ouverture
  programmée possible avec `CM_APP_OPEN_AT` (heure de Paris) ; L'inscription et la connexion marchent toujours, mais une
  personne sans accès voit la liste d'attente (formulaire bêta) au lieu de l'app ;
- `CM_APP_MAINTENANCE` vrai = page de maintenance pour tous, sauf le staff ;
- `CM_APP_MAINTENANCE_FIN` : fin prévue, affichée (heure de Paris si sans fuseau).

Qui a l'accès pendant la bêta privée (`access_for`) :
- le staff : admins de cm (et le propriétaire de la plateforme), adresses de `CM_ACCESS_EMAILS`, compte de la
  routine (`CM_SERVICE_USER_EMAIL`, ou rôle « service » sur cm) ;
- les membres de cm : adhésion `user_apps` (app « cm ») à l'état `active` (services/memberships.py) : comptes inscrits
  avant la liste d'attente, personnes acceptées dans la bêta ; `users.cm_access` (« actif » / « beta ») en garde le
  libellé, écrit en même temps ;
- les personnes invitées par quelqu'un : un groupe partagé avec elles (invitation acceptée ou en attente).
Un compte chapote.fr ou music n'est pas membre de cm : il voit « Rejoindre la bêta », comme une personne sans compte.

La garde (`gate`) est posée sur les routeurs /api/cm/… : elle ne regarde que la session (cookie). Sans
session, elle laisse passer (la route répond elle-même 401, ou elle est publique : liens signés des
vidéos, webhooks Meta). Un jeton Bearer (routine, plugin) n'est jamais bloqué. Refus : 403 (liste
d'attente) ou 503 (maintenance), avec l'en-tête `X-Cm-Access` que le site et l'app lisent pour
afficher la bonne page. Session d'un compte provisoire (parcours d'inscription, jeton `prov`) : seulement les
routes du parcours (services/cm_provisional.path_allowed), sinon 403 `X-Cm-Access: provisional`.

Liste d'attente : seuls les comptes confirmés (`email_confirmed`) ont un numéro et sont comptés (compteur public,
total, classement, chiffres de l'administration), reçoivent le ticket, les relances, l'e-mail d'ouverture, et sont
annoncés aux superadmins. Numéro : rang parmi les comptes confirmés, dans l'ordre d'inscription (`created_at` de la
ligne) ; il n'est pas figé, un compte inscrit plus tôt qui confirme plus tard décale de 1 les numéros d'après. Un compte
non confirmé garde sa ligne (visible dans l'administration) ; s'il sera supprimé par services/cm_waitlist_purge.py et
a commencé le questionnaire, il reçoit un rappel deux jours avant son échéance de confirmation
(`confirm_reminders_due`), et la suppression attend deux jours au moins après ce rappel.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm_launch import CmWaitlist
from src.models.user import User, UserApp
from src.services.email_service import (
    HELLO_EMAIL,
    HELLO_FROM,
    build_waitlist_confirm_reminder_email,
    send_account_email,
    verify_email_link,
)

logger = logging.getLogger(__name__)

PARIS = ZoneInfo("Europe/Paris")
OK, WAITLIST, MAINTENANCE = "ok", "waitlist", "maintenance"
GRANTED = ("beta", "actif")
HEADER = "X-Cm-Access"

# Routes /api/cm/… qui restent ouvertes à une session sans accès : l'état du lancement et le formulaire,
# l'apparence et la langue du compte (/profile), la connexion de l'app mobile (appareils, refresh, identité
# demandée à l'inscription, avis), le lien d'invitation à un groupe (on y entre par invitation) et la
# partie publique de l'assistant.
OPEN_PREFIXES = (
    "/api/cm/launch/",
    "/api/cm/profile",
    "/api/cm/public-config",
    "/api/cm/health",
    "/api/cm/mobile/",
    "/api/cm/invite-links/",
    "/api/cm/join",
    "/api/cm/assistant/public",
)


def _emails(raw: Optional[str]) -> set[str]:
    return {e.strip().lower() for e in (raw or "").split(",") if e.strip()}


def maintenance_end() -> Optional[datetime]:
    """Fin prévue de la maintenance (UTC, avec fuseau), ou None (vide ou illisible)."""
    return _paris_iso(settings.CM_APP_MAINTENANCE_FIN, "CM_APP_MAINTENANCE_FIN")


def _paris_iso(raw: str, name: str) -> Optional[datetime]:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        d = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        logger.warning("%s illisible : %r (attendu 2026-12-05T18:00)", name, raw)
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=PARIS)
    return d.astimezone(timezone.utc)


def opens_at() -> Optional[datetime]:
    """Ouverture programmée (CM_APP_OPEN_AT, UTC), ou None."""
    return _paris_iso(settings.CM_APP_OPEN_AT, "CM_APP_OPEN_AT")


def available() -> bool:
    """cm ouvert au public : CM_APP_AVAILABLE, ou l'heure d'ouverture programmée est passée."""
    if settings.CM_APP_AVAILABLE:
        return True
    at = opens_at()
    return at is not None and datetime.now(timezone.utc) >= at


def _z(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat().replace("+00:00", "Z") if d else None


def public_state() -> dict:
    """Ce que tout le monde peut savoir (page d'accueil, écran de connexion de l'app)."""
    end = maintenance_end()
    is_open = available()
    return {
        "available": is_open,
        "opens_at": None if is_open else _z(opens_at()),
        "maintenance": bool(settings.CM_APP_MAINTENANCE),
        "maintenance_end": _z(end),
    }


def is_team(user) -> bool:
    """Équipe déclarée dans le .env : CM_ACCESS_EMAILS, compte de la routine."""
    email = (user.email or "").strip().lower()
    service = (settings.CM_SERVICE_USER_EMAIL or "").strip().lower()
    return email in _emails(settings.CM_ACCESS_EMAILS) or (bool(service) and email == service)


def is_staff(user) -> bool:
    """Équipe de cm : admins de cm (propriétaire compris), rôle « service », équipe du .env. Adhésions chargées par
    get_current_user (services/memberships.load)."""
    from src.services import memberships
    return memberships.is_admin(user, "cm") or memberships.is_service(user, "cm") or is_team(user)


# Une adresse Google ou Apple est vérifiée par le fournisseur, même si `email_verified` est resté faux en base.
CONFIRMED_SOURCES = ("google", "apple")
CONFIRM_DELAY = timedelta(days=7)
CONFIRM_REMIND_BEFORE = timedelta(days=2)
CONFIRM_BATCH = 50


def email_confirmed(user) -> bool:
    """Adresse confirmée : vérifiée par le lien de confirmation, ou compte Google ou Apple."""
    return bool(user.email_verified) or (user.auth_source or "local") in CONFIRMED_SOURCES


def confirmed_sql() -> ColumnElement[bool]:
    """`email_confirmed` en SQL, sur la table users (requête jointe à users)."""
    return or_(User.email_verified.is_(True), User.auth_source.in_(CONFIRMED_SOURCES))


def counted_sql() -> ColumnElement[bool]:
    """Lignes de cm_waitlist comptées et numérotées (compte confirmé), sans jointure à users."""
    return CmWaitlist.user_id.in_(select(User.id).where(confirmed_sql()))


def _waiting_sql() -> ColumnElement[bool]:
    return or_(User.cm_access.is_(None), User.cm_access.notin_(GRANTED))


def confirm_deadline_sql() -> ColumnElement[datetime]:
    """Échéance de confirmation : `confirm_deadline`, sinon CONFIRM_DELAY après la plus récente des deux créations, du
    compte et de sa ligne : un compte créé bien plus tôt qui rejoint la liste a lui aussi ce délai (requête jointe à
    users et cm_waitlist)."""
    return func.coalesce(CmWaitlist.confirm_deadline,
                         func.greatest(User.created_at, CmWaitlist.created_at) + CONFIRM_DELAY)


async def tickets_due(db: AsyncSession, now: Optional[datetime] = None) -> list[tuple[CmWaitlist, User]]:
    """Demandes finalisées dont le ticket attend la confirmation de l'adresse : compte confirmé, ticket pas envoyé,
    toujours en attente (ni accès donné, ni membre actif de cm). Seulement les demandes finalisées depuis moins de
    CONFIRM_DELAY : une demande plus ancienne sans ticket n'attend pas de confirmation, elle ne reçoit pas de ticket
    tardif."""
    from src.services import memberships
    now = now or utcnow()
    member = exists().where(UserApp.user_id == User.id, UserApp.app == "cm", UserApp.status == memberships.ACTIVE)
    return list((await db.execute(
        select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
        .where(CmWaitlist.filled_at.isnot(None), CmWaitlist.filled_at >= now - CONFIRM_DELAY,
               CmWaitlist.welcomed_at.is_(None), confirmed_sql(), User.is_active.is_(True), _waiting_sql(), ~member)
        .order_by(CmWaitlist.filled_at.asc()).limit(CONFIRM_BATCH))).all())


async def confirm_reminders_due(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Rappel unique « ton compte et ta place seront supprimés », à partir de deux jours avant l'échéance de
    confirmation, aux comptes qui ont commencé le questionnaire (`step` ≥ 1) et que la purge de la liste d'attente
    supprimera : mêmes règles (cm_waitlist_purge, SQL puis Python) évaluées deux jours plus tard. Une échéance passée
    sans rappel en reçoit un aussi : la purge attend CONFIRM_REMIND_BEFORE après lui. Lien de confirmation vers cm,
    dans la langue de la ligne. Rend le nombre d'envois."""
    from src.services import cm_waitlist_purge as purge
    if available() or settings.CM_APP_MAINTENANCE:
        return 0
    now = now or utcnow()
    rows = (await db.execute(
        select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
        .where(CmWaitlist.step >= 1, CmWaitlist.confirm_reminded_at.is_(None),
               purge.rules_sql(now + CONFIRM_REMIND_BEFORE))
        .order_by(CmWaitlist.created_at.asc()).limit(CONFIRM_BATCH))).all()
    sent = 0
    for e, u in rows:
        if not await purge.still_waiting(db, u):
            continue
        # Réservé d'abord : deux tâches en même temps n'envoient qu'un rappel.
        res = await db.execute(sa_update(CmWaitlist)
                               .where(CmWaitlist.user_id == e.user_id, CmWaitlist.confirm_reminded_at.is_(None))
                               .values(confirm_reminded_at=now).execution_options(synchronize_session=False))
        await db.commit()
        if not res.rowcount:
            continue
        subject, text = build_waitlist_confirm_reminder_email(verify_email_link(u, "cm"), e.lang)
        send_account_email([u.email], subject, text, error_label="cm waitlist confirm reminder", kind="verify",
                           from_addr=HELLO_FROM, reply_to=HELLO_EMAIL, lang=e.lang)
        sent += 1
    return sent


async def invited(db: AsyncSession, user) -> bool:
    """Invitée par quelqu'un : un groupe partagé avec elle (pas refusé). cm ne lit pas les équipes de chapote.fr
    (docs/CM_FUSION_SPEC.md) : être membre d'une équipe de chatbots n'ouvre pas cm."""
    from src.models.cm import CmGroupShare

    email = (user.email or "").strip().lower()
    q = select(exists().where(or_(CmGroupShare.user_id == user.id, func.lower(CmGroupShare.email) == email),
                              CmGroupShare.status != "declined"))
    return bool((await db.execute(q)).scalar())


async def access_for(db: AsyncSession, user) -> str:
    """OK, WAITLIST ou MAINTENANCE pour cette personne, d'après le .env et son adhésion à cm."""
    from src.services import memberships
    await memberships.load(db, user)
    if is_staff(user):
        return OK
    if settings.CM_APP_MAINTENANCE:
        return MAINTENANCE
    # Membre de cm (adhésion), ou libellé d'accès écrit avec elle (cm_launch.grant, migration des adhésions).
    if available() or memberships.is_member(user, "cm") or user.cm_access in GRANTED:
        return OK
    return OK if await invited(db, user) else WAITLIST


async def grant(db: AsyncSession, user, value: Optional[str]) -> None:
    """Accès à cm donné ou retiré par un admin (« beta », « actif », ou None) : adhésion cm (active ou liste
    d'attente) et libellé `users.cm_access`, écrits ensemble. Pas de commit."""
    from src.services import memberships
    user.cm_access = value
    await memberships.set_membership(db, user, "cm", status=memberships.ACTIVE if value in GRANTED else memberships.WAITLIST)


async def _session_user(request: Request, db: AsyncSession):
    """La personne de la session (cookie), ou None : jamais d'erreur ici, la route s'en charge."""
    from src.core.security import get_optional_user
    return await get_optional_user(request, db)


async def gate(request: Request, db: AsyncSession = Depends(get_db)) -> None:
    """Garde des routeurs /api/cm/… (voir l'en-tête du module)."""
    path = request.url.path
    from src.services import auth_sessions, cm_provisional
    if (auth_sessions.session_claims(request) or {}).get("prov"):
        # Compte provisoire d'un parcours d'inscription : seulement les routes du parcours (sans lecture en base),
        # et jamais pendant une maintenance (pas de staff parmi eux).
        if not cm_provisional.path_allowed(path, request.method):
            raise cm_provisional.refused_response()
        if settings.CM_APP_MAINTENANCE:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "Chapote CM est en maintenance. Revenez un peu plus tard.",
                                headers={HEADER: MAINTENANCE})
        return
    if path.startswith(OPEN_PREFIXES):
        return
    if (request.headers.get("authorization") or "")[:7].lower() == "bearer ":
        return
    if not settings.CM_APP_MAINTENANCE and available():
        return                                   # ouvert à tous : pas de lecture en base
    user = await _session_user(request, db)
    if user is None:
        return
    access = await access_for(db, user)
    if access == MAINTENANCE:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Chapote CM est en maintenance. Revenez un peu plus tard.",
                            headers={HEADER: MAINTENANCE})
    if access == WAITLIST:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Chapote CM est en bêta privée : vous êtes sur la liste d'attente.",
                            headers={HEADER: WAITLIST})


async def gate_cm_app(request: Request, db: AsyncSession = Depends(get_db)) -> None:
    """Même garde pour /api/tiktok/… et /api/youtube/…, que chapote.fr utilise aussi : seulement
    pour les appels du site et de l'app cm (en-tête X-Chapote-App : cm ou cm-mobile)."""
    if (request.headers.get("x-chapote-app") or "").strip().lower() in ("cm", "cm-mobile"):
        await gate(request, db)
