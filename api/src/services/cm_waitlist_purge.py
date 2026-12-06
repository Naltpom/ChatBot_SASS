"""Purge des comptes e-mail jamais confirmés de la liste d'attente de cm, au ménage horaire (cm_jobs.housekeeping),
juste avant `account_purge.purge_due`.

Un compte n'est purgé que si tout est vrai (`_eligible_sql`, puis `_still_waiting` sur le compte verrouillé) :
- cm en bêta privée (`cm_launch.available()` faux) et pas en maintenance ;
- inscrit depuis cm (`signup_app`), par e-mail et mot de passe (`auth_source` « local »), adresse jamais confirmée
  (`cm_launch.email_confirmed`), ni fermé (`deletion_requested_at`) ni accès donné (`cm_access`) ;
- une seule adhésion : cm, en liste d'attente, rôle « member » ; ni staff de cm, ni admin d'une app, ni superadmin,
  ni propriétaire de la plateforme ; `cm_launch.access_for` rend la liste d'attente (pas invité par un partage) ;
- une ligne `cm_waitlist` dont l'échéance de confirmation (`cm_launch.confirm_deadline_sql`) est passée : un compte
  sans ligne n'est jamais purgé ;
- rien qui montre un usage réel : équipe possédée ou rejointe, bot, commande ou abonnement music (par compte ou par
  adresse), abonnement chapote.fr, client Stripe, compte réseau cm (possédé ou connecté), publication cm, groupe,
  Google Drive relié, compte provisoire de parcours, clé d'accès (passkey), double authentification, identité Apple ou
  Google reliée, avis envoyé depuis l'app.

Chaque compte retenu est fermé comme par « Supprimer mon compte » (`account_deletion.close_account`, sans e-mail) puis
purgé tout de suite par `account_purge.purge_user` (verrou, cascades). Une purge en échec laisse le compte fermé :
`account_purge.purge_due`, qui suit dans le même ménage, le reprend, puis chaque heure, avec son alerte de repli.
BATCH comptes au plus par passage. Aucun e-mail dans le cas normal ; journal sans adresse.
"""
from __future__ import annotations

import logging
import traceback
from datetime import datetime
from typing import Optional

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity
from src.models.billing import BillingSubscription
from src.models.bot import Bot
from src.models.cm import CmDriveLink, CmGoogleIdentity, CmGroup, CmGroupShare, CmPost
from src.models.cm_journey import CmProvisional
from src.models.cm_launch import CmWaitlist
from src.models.cm_mobile import CmFeedback
from src.models.music import MusicOrder, MusicSubscription
from src.models.user import Membership, Organization, User, UserApp, WebAuthnCredential
from src.services import account_deletion, account_purge, memberships, platforms
from src.services import cm_launch as launch

logger = logging.getLogger(__name__)

BATCH = 50


def _same_email(column) -> ColumnElement[bool]:
    return func.lower(column) == func.lower(User.email)


def _activity_sql() -> list[ColumnElement[bool]]:
    """Données qui montrent un usage réel du compte, chacune excluant la purge (sous-requêtes corrélées à users)."""
    uid = User.id
    found = [
        exists().where(Organization.owner_user_id == uid),
        exists().where(Membership.user_id == uid),
        exists().where(Bot.owner_user_id == uid),
        exists().where(or_(MusicOrder.user_id == uid, _same_email(MusicOrder.email))),
        exists().where(or_(MusicSubscription.user_id == uid, _same_email(MusicSubscription.email))),
        exists().where(BillingSubscription.user_id == uid),
        exists().where(or_(CmPost.owner_user_id == uid, CmPost.user_id == uid)),
        exists().where(CmGroup.owner_user_id == uid),
        exists().where(or_(CmDriveLink.owner_user_id == uid, CmDriveLink.connected_by_user_id == uid)),
        exists().where(CmProvisional.user_id == uid),
        exists().where(WebAuthnCredential.user_id == uid),
        exists().where(AppleIdentity.user_id == uid),
        exists().where(CmGoogleIdentity.user_id == uid),
        exists().where(CmFeedback.user_id == uid),
        # Même règle que cm_launch.invited : un partage refusé n'ouvre pas cm.
        exists().where(or_(CmGroupShare.user_id == uid, _same_email(CmGroupShare.email)),
                       CmGroupShare.status != "declined"),
    ]
    for adapter in platforms.ALL:
        model = adapter.model
        connected_by = getattr(model, "connected_by_user_id", None)
        mine = model.owner_user_id == uid
        found.append(exists().where(or_(mine, connected_by == uid) if connected_by is not None else mine))
    return found


def _eligible_sql(now: datetime) -> ColumnElement[bool]:
    """Partie SQL de la règle (requête jointe à users et cm_waitlist)."""
    uid = User.id
    waiting = exists().where(UserApp.user_id == uid, UserApp.app == "cm", UserApp.status == memberships.WAITLIST,
                             UserApp.role == memberships.MEMBER)
    elsewhere = exists().where(UserApp.user_id == uid, UserApp.app != "cm")
    return and_(
        User.signup_app == "cm", User.auth_source == "local", ~launch.confirmed_sql(),
        User.deletion_requested_at.is_(None), User.cm_access.is_(None), User.stripe_customer_id.is_(None),
        User.is_superadmin.is_(False), User.is_platform_owner.is_(False), User.totp_enabled.is_(False),
        ~memberships.admin_filter("chapote"),
        waiting, ~elsewhere,
        launch.confirm_deadline_sql() < now,
        *[~e for e in _activity_sql()],
    )


async def _candidates(db: AsyncSession, now: datetime, after: int) -> list[int]:
    ids = list((await db.execute(
        select(User.id).join(CmWaitlist, CmWaitlist.user_id == User.id)
        .where(User.id > after, _eligible_sql(now)).order_by(User.id).limit(BATCH))).scalars())
    await db.commit()
    return ids


async def _lock(db: AsyncSession, user_id: int, now: datetime) -> Optional[User]:
    """Le compte, verrouillé jusqu'au commit de sa fermeture, s'il est toujours éligible : une confirmation, un accès
    donné ou un autre processus entre-temps le font écarter."""
    return (await db.execute(
        select(User).join(CmWaitlist, CmWaitlist.user_id == User.id)
        .where(User.id == user_id, _eligible_sql(now))
        .with_for_update(of=User, skip_locked=True).execution_options(populate_existing=True))).scalar_one_or_none()


async def _still_waiting(db: AsyncSession, user: User) -> bool:
    """Règles écrites en Python : équipe déclarée dans le .env (CM_ACCESS_EMAILS, compte de la routine), adresse du
    propriétaire, accès calculé par cm_launch."""
    await memberships.load(db, user, refresh=True)
    if launch.email_confirmed(user) or launch.is_staff(user) or memberships.is_owner(user):
        return False
    if await memberships.is_any_admin(db, user):
        return False
    return await launch.access_for(db, user) == launch.WAITLIST


def _log_error(what: str, user_id: int, error: Exception) -> None:
    """Classe et pile d'appels, sans le message : celui d'une erreur SQL cite ses paramètres, dont l'adresse."""
    logger.error("Liste d'attente cm, compte %s : %s (%s)\n%s", user_id, what, type(error).__name__,
                 "".join(traceback.format_tb(error.__traceback__)).rstrip())


async def _purge_one(db: AsyncSession, user_id: int, now: datetime) -> Optional[bool]:
    """None : compte écarté ou fermeture en échec (rien de changé) ; True : purgé ; False : fermé, pas encore purgé."""
    try:
        user = await _lock(db, user_id, now)
        if user is None or not await _still_waiting(db, user):
            await db.rollback()
            return None
        await account_deletion.close_account(db, user)
    except Exception as e:  # noqa: BLE001 — rien n'est validé, les autres comptes continuent
        await db.rollback()
        _log_error("fermeture en échec", user_id, e)
        return None
    try:
        return await account_purge.purge_user(db, user_id) == "purged"
    except Exception as e:  # noqa: BLE001 — compte fermé : account_purge.purge_due le reprend
        await db.rollback()
        _log_error("purge en échec, reprise par la purge des comptes fermés", user_id, e)
        return False


async def purge_due(db: AsyncSession) -> int:
    """Étape du ménage horaire : BATCH comptes fermés au plus, par ordre d'identifiant. Rend le nombre purgé."""
    if launch.available() or settings.CM_APP_MAINTENANCE:
        return 0
    now = utcnow()
    after, closed, purged = 0, 0, 0
    while closed < BATCH and (ids := await _candidates(db, now, after)):
        for user_id in ids:
            if closed >= BATCH:
                break
            after = user_id
            outcome = await _purge_one(db, user_id, now)
            closed += outcome is not None
            purged += outcome is True
    if closed:
        logger.info("Liste d'attente cm : %s compte(s) non confirmé(s) purgé(s), %s fermé(s) en attente de purge",
                    purged, closed - purged)
    return purged
