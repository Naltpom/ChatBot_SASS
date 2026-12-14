"""Purge des comptes e-mail jamais confirmés de la liste d'attente de cm, au ménage horaire (cm_jobs.housekeeping),
juste avant `account_purge.purge_due`.

Un compte n'est purgé que si tout est vrai (`eligible_sql`, puis `still_waiting` sur le compte verrouillé) :
- cm en bêta privée (`cm_launch.available()` faux) et pas en maintenance ;
- inscrit depuis cm (`signup_app`), par e-mail et mot de passe (`auth_source` « local »), adresse jamais confirmée
  (`cm_launch.email_confirmed`), actif (`is_active`), ni fermé (`deletion_requested_at`), ni accès donné (`cm_access`),
  ni accès bêta donné un jour par un admin, même retiré depuis (`cm_waitlist.invited_at`) ;
- une seule adhésion : cm, en liste d'attente, rôle « member » ; ni staff de cm, ni admin d'une app, ni superadmin,
  ni propriétaire de la plateforme ; `cm_launch.access_for` rend la liste d'attente (pas invité par un partage) ;
- une ligne `cm_waitlist` dont l'échéance de confirmation (`cm_launch.confirm_deadline_sql`) est passée : un compte
  sans ligne n'est jamais purgé ;
- prévenu : questionnaire commencé (`step` ≥ 1), rappel de `confirm_reminders_due` envoyé il y a
  `CONFIRM_REMIND_BEFORE` au moins ; questionnaire pas commencé (`step` 0), sans rappel ;
- rien qui montre un usage réel ou une attente : équipe possédée ou rejointe, invitation dans une équipe, bot,
  commande ou abonnement music (par compte ou par adresse), abonnement chapote.fr, client Stripe, compte réseau cm
  (possédé ou connecté) ou transfert en attente vers son adresse, publication cm, groupe, Google Drive relié, compte
  provisoire de parcours, clé d'accès (passkey) ou empreinte de l'app, double authentification, identité Apple ou
  Google reliée, avis envoyé depuis l'app, exception de fonctionnalité (app ou mcp) posée par un admin, « MCP
  disponible » éteint par un admin (l'activation d'un compte l'allume d'office : une ligne allumée ne compte pas),
  extension WordPress ou client MCP reliés.

Chaque compte retenu est fermé comme par « Supprimer mon compte » (`account_deletion.close_account`, sans e-mail),
relu (un accès donné ou une confirmation pendant la fermeture le rouvre), puis purgé tout de suite par
`account_purge.purge_user` (verrou, cascades). Une purge en échec laisse le compte fermé : `account_purge.purge_due`,
qui suit dans le même ménage, le reprend, puis chaque heure, avec son alerte de repli. BATCH comptes au plus par
passage, dans la limite du budget donné par le ménage. Aucun e-mail dans le cas normal ; journal sans adresse.

Rappel (`confirm_reminders_due`, tâche de chaque minute de cm_jobs.waitlist_reminders) : « ton compte et ta place
seront supprimés », une fois, aux comptes qui ont commencé le questionnaire et que cette purge supprimera.

« Retirer » depuis /admin/beta (`remove`) : mêmes règles sans les conditions propres aux inscriptions e-mail jamais
confirmées (inscrit depuis cm, par e-mail, adresse jamais confirmée, échéance passée, prévenu) et sans l'exclusion
de l'identité Apple (un compte créé par Apple en a toujours une). Le compte est fermé comme par « Supprimer mon
compte », sans e-mail, et `account_purge.purge_due` le purge au ménage suivant.
"""
from __future__ import annotations

import logging
import time
import traceback
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import ColumnElement, and_, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity
from src.models.billing import BillingSubscription
from src.models.bot import Bot
from src.models.cm import CmDriveLink, CmGoogleIdentity, CmGroup, CmGroupShare, CmPost, CmTransfer
from src.models.cm_admin import CmMcpAccess, CmUserFeature, CmUserFeatureMcp
from src.models.cm_journey import CmProvisional
from src.models.cm_launch import CmWaitlist
from src.models.cm_mobile import CmBiometricKey, CmFeedback
from src.models.emails import McpOAuthToken
from src.models.music import MusicOrder, MusicSubscription
from src.models.oauth import OAuthRedirectDomain, OAuthToken
from src.models.user import Invitation, Membership, Organization, User, UserApp, WebAuthnCredential
from src.services import account_deletion, account_purge, memberships, platforms
from src.services import cm_launch as launch
from src.services.email_service import (
    HELLO_EMAIL,
    HELLO_FROM,
    build_waitlist_confirm_reminder_email,
    send_account_email,
    verify_email_link,
)

logger = logging.getLogger(__name__)

BATCH = 50
# Part au plus de ce passage dans le budget du ménage (account_purge.PASS_BUDGET_SECONDS pour les deux purges) : la
# purge des comptes fermés, qui suit, garde le reste.
PASS_BUDGET_SECONDS = 30.0
CONFIRM_REMIND_BEFORE = timedelta(days=2)


def _same_email(column) -> ColumnElement[bool]:
    return func.lower(column) == func.lower(User.email)


def _activity_sql(apple: bool = True) -> list[ColumnElement[bool]]:
    """Données qui montrent un usage réel du compte, chacune excluant la purge (sous-requêtes corrélées à users).
    Une sous-requête par colonne, sans OR : Postgres en fait des anti-jointures, par l'index de la colonne ou par
    hachage sur l'adresse en minuscules, au lieu de relire chaque table pour chaque compte. `apple` faux : l'identité
    Apple reliée n'en fait pas partie."""
    uid = User.id
    by_user = [
        Organization.owner_user_id, Membership.user_id, Bot.owner_user_id, MusicOrder.user_id,
        MusicSubscription.user_id, BillingSubscription.user_id, CmPost.owner_user_id, CmPost.user_id,
        CmGroup.owner_user_id, CmDriveLink.owner_user_id, CmDriveLink.connected_by_user_id, CmProvisional.user_id,
        WebAuthnCredential.user_id, CmGoogleIdentity.user_id, CmFeedback.user_id,
        CmUserFeature.user_id, CmUserFeatureMcp.user_id, OAuthToken.user_id,
        OAuthRedirectDomain.user_id, McpOAuthToken.user_id, CmBiometricKey.user_id,
    ]
    if apple:
        by_user.append(AppleIdentity.user_id)
    for adapter in platforms.ALL:
        model = adapter.model
        by_user.append(model.owner_user_id)
        if getattr(model, "connected_by_user_id", None) is not None:
            by_user.append(model.connected_by_user_id)
    # Même règle que cm_launch.invited : un partage refusé n'ouvre pas cm.
    share = CmGroupShare.status != "declined"
    return [
        *[exists().where(column == uid) for column in by_user],
        *[exists().where(_same_email(column)) for column in (MusicOrder.email, MusicSubscription.email,
                                                              Invitation.email)],
        # L'activation allume « MCP disponible » d'office : seule une ligne éteinte, posée par un admin, compte.
        exists().where(CmMcpAccess.user_id == uid, CmMcpAccess.enabled.is_(False)),
        exists().where(CmGroupShare.user_id == uid, share),
        exists().where(_same_email(CmGroupShare.email), share),
        exists().where(_same_email(CmTransfer.to_email), CmTransfer.status == "pending"),
    ]


def _waiting_only() -> list[ColumnElement[bool]]:
    """Seule adhésion : la liste d'attente de cm, rôle « member » ; ni accès donné (même retiré depuis), ni client
    Stripe, ni superadmin, propriétaire, double authentification ou admin d'une app."""
    uid = User.id
    waiting = exists().where(UserApp.user_id == uid, UserApp.app == "cm", UserApp.status == memberships.WAITLIST,
                             UserApp.role == memberships.MEMBER)
    elsewhere = exists().where(UserApp.user_id == uid, UserApp.app != "cm")
    return [
        User.cm_access.is_(None), CmWaitlist.invited_at.is_(None), User.stripe_customer_id.is_(None),
        User.is_superadmin.is_(False), User.is_platform_owner.is_(False), User.totp_enabled.is_(False),
        ~memberships.admin_filter("chapote"), func.lower(User.email) != memberships.owner_email(),
        waiting, ~elsewhere,
    ]


def _rules(now: datetime) -> list[ColumnElement[bool]]:
    return [
        User.signup_app == "cm", User.auth_source == "local", ~launch.confirmed_sql(),
        *_waiting_only(),
        launch.confirm_deadline_sql() < now,
        *[~e for e in _activity_sql()],
    ]


def removable_sql() -> ColumnElement[bool]:
    """Règle de « Retirer » (requête jointe à users et cm_waitlist) : compte ouvert, seulement en liste d'attente, sans
    rien qui montre un usage réel, identité Apple permise."""
    return and_(User.deletion_requested_at.is_(None), User.is_active.is_(True), *_waiting_only(),
                *[~e for e in _activity_sql(apple=False)])


def _warned_sql(now: datetime) -> ColumnElement[bool]:
    return or_(CmWaitlist.step == 0, CmWaitlist.confirm_reminded_at <= now - CONFIRM_REMIND_BEFORE)


def rules_sql(now: datetime) -> ColumnElement[bool]:
    """Règle sans la condition du rappel, sur un compte ouvert (requête jointe à users et cm_waitlist) :
    `confirm_reminders_due` l'évalue CONFIRM_REMIND_BEFORE plus tard pour choisir qui prévenir."""
    return and_(User.deletion_requested_at.is_(None), User.is_active.is_(True), *_rules(now))


def eligible_sql(now: datetime) -> ColumnElement[bool]:
    """Partie SQL de la règle de purge (requête jointe à users et cm_waitlist)."""
    return and_(rules_sql(now), _warned_sql(now))


async def _candidates(db: AsyncSession, now: datetime, after: int) -> list[int]:
    ids = list((await db.execute(
        select(User.id).join(CmWaitlist, CmWaitlist.user_id == User.id)
        .where(User.id > after, eligible_sql(now)).order_by(User.id).limit(BATCH))).scalars())
    await db.commit()
    return ids


async def _lock(db: AsyncSession, user_id: int, now: datetime) -> Optional[User]:
    """Le compte, verrouillé jusqu'au commit de sa fermeture, s'il est toujours éligible : une confirmation, un accès
    donné ou un autre processus entre-temps le font écarter."""
    return (await db.execute(
        select(User).join(CmWaitlist, CmWaitlist.user_id == User.id)
        .where(User.id == user_id, eligible_sql(now))
        .with_for_update(of=User, skip_locked=True).execution_options(populate_existing=True))).scalar_one_or_none()


async def still_waiting(db: AsyncSession, user: User, *, unconfirmed: bool = True) -> bool:
    """Règles écrites en Python : équipe déclarée dans le .env (CM_ACCESS_EMAILS, compte de la routine), adresse du
    propriétaire, accès calculé par cm_launch ; `unconfirmed` : adresse jamais confirmée exigée."""
    await memberships.load(db, user, refresh=True)
    if (unconfirmed and launch.email_confirmed(user)) or launch.is_staff(user) or memberships.is_owner(user):
        return False
    if await memberships.is_any_admin(db, user):
        return False
    return await launch.access_for(db, user) == launch.WAITLIST


async def _still_due_once_closed(db: AsyncSession, user_id: int, now: datetime) -> bool:
    """La règle relue sur le compte fermé, verrouillé le temps de la lecture : le verrou de `_lock` tombe au commit de
    la fermeture, un admin a pu donner l'accès ou la personne confirmer son adresse entre les deux."""
    user = (await db.execute(
        select(User).join(CmWaitlist, CmWaitlist.user_id == User.id)
        .where(User.id == user_id, User.deletion_requested_at.is_not(None), *_rules(now), _warned_sql(now))
        .with_for_update(of=User).execution_options(populate_existing=True))).scalar_one_or_none()
    due = user is not None and await still_waiting(db, user)
    await db.commit()
    return due


async def _reopen(db: AsyncSession, user_id: int) -> None:
    """Annule `close_account` sur un compte qui n'avait ni compte réseau ni équipe : seules ses sessions restent
    fermées."""
    await db.execute(update(User).where(User.id == user_id)
                     .values(is_active=True, deletion_requested_at=None, deletion_alerted_at=None))
    await db.commit()


def _log_error(what: str, user_id: int, error: Exception) -> None:
    """Classe et pile d'appels, sans le message : celui d'une erreur SQL cite ses paramètres, dont l'adresse."""
    logger.error("Liste d'attente cm, compte %s : %s (%s)\n%s", user_id, what, type(error).__name__,
                 "".join(traceback.format_tb(error.__traceback__)).rstrip())


async def _purge_one(db: AsyncSession, user_id: int, now: datetime) -> Optional[bool]:
    """None : compte écarté, fermeture en échec ou compte rouvert (rien de changé) ; True : purgé ; False : fermé, pas
    encore purgé."""
    try:
        user = await _lock(db, user_id, now)
        if user is None or not await still_waiting(db, user):
            await db.rollback()
            return None
        await account_deletion.close_account(db, user)
    except Exception as e:  # noqa: BLE001 — rien n'est validé, les autres comptes continuent
        await db.rollback()
        _log_error("fermeture en échec", user_id, e)
        return None
    try:
        if not await _still_due_once_closed(db, user_id, now):
            await _reopen(db, user_id)
            logger.info("Liste d'attente cm, compte %s : changé pendant la fermeture, rouvert", user_id)
            return None
        return await account_purge.purge_user(db, user_id) == "purged"
    except Exception as e:  # noqa: BLE001 — compte fermé : account_purge.purge_due le reprend
        await db.rollback()
        _log_error("purge en échec, reprise par la purge des comptes fermés", user_id, e)
        return False


async def purge_due(db: AsyncSession, budget: float = PASS_BUDGET_SECONDS) -> int:
    """Étape du ménage horaire : BATCH comptes fermés au plus, par ordre d'identifiant, dans la limite de `budget`
    secondes. Rend le nombre purgé."""
    if launch.available() or settings.CM_APP_MAINTENANCE:
        return 0
    now = utcnow()
    deadline = time.monotonic() + budget
    after, closed, purged = 0, 0, 0
    while closed < BATCH and time.monotonic() < deadline and (ids := await _candidates(db, now, after)):
        for user_id in ids:
            if closed >= BATCH or time.monotonic() >= deadline:
                break
            after = user_id
            outcome = await _purge_one(db, user_id, now)
            closed += outcome is not None
            purged += outcome is True
    if closed:
        logger.info("Liste d'attente cm : %s compte(s) non confirmé(s) purgé(s), %s fermé(s) en attente de purge",
                    purged, closed - purged)
    return purged


async def confirm_reminders_due(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Rappel unique « ton compte et ta place seront supprimés », à partir de deux jours avant l'échéance de
    confirmation, aux comptes qui ont commencé le questionnaire (`step` ≥ 1) et que cette purge supprimera : mêmes
    règles (`rules_sql` puis `still_waiting`) évaluées deux jours plus tard. Une échéance passée sans rappel en reçoit
    un aussi : la purge attend CONFIRM_REMIND_BEFORE après lui. Lien de confirmation vers cm, dans la langue de la
    ligne. Rend le nombre d'envois."""
    if launch.available() or settings.CM_APP_MAINTENANCE:
        return 0
    now = now or utcnow()
    rows = (await db.execute(
        select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
        .where(CmWaitlist.step >= 1, CmWaitlist.confirm_reminded_at.is_(None), rules_sql(now + CONFIRM_REMIND_BEFORE))
        .order_by(CmWaitlist.created_at.asc()).limit(launch.CONFIRM_BATCH))).all()
    sent = 0
    for e, u in rows:
        if not await still_waiting(db, u):
            continue
        # Réservé d'abord : deux tâches en même temps n'envoient qu'un rappel.
        res = await db.execute(update(CmWaitlist)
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


async def removable(db: AsyncSession, user_id: int) -> Optional[User]:
    """Le compte, verrouillé jusqu'au prochain commit, si « Retirer » est permis (`removable_sql` puis
    `still_waiting` sans l'exigence d'adresse non confirmée) ; sinon None, transaction annulée."""
    user = (await db.execute(
        select(User).join(CmWaitlist, CmWaitlist.user_id == User.id)
        .where(User.id == user_id, removable_sql())
        .with_for_update(of=User).execution_options(populate_existing=True))).scalar_one_or_none()
    if user is None or not await still_waiting(db, user, unconfirmed=False):
        await db.rollback()
        return None
    return user


async def remove(db: AsyncSession, user_id: int) -> bool:
    """« Retirer » un compte de la liste d'attente depuis /admin/beta : fermé comme par « Supprimer mon compte », sans
    e-mail, purgé par `account_purge.purge_due` au ménage suivant. Faux si le compte ne peut pas être retiré (rien ne
    change)."""
    user = await removable(db, user_id)
    if user is None:
        return False
    await account_deletion.close_account(db, user)
    logger.info("Liste d'attente cm, compte %s : retiré depuis l'administration, purge au prochain ménage", user_id)
    return True
