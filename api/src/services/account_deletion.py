"""« Supprimer mon compte » (DELETE /api/auth/me, routers/auth.py) : refus, revérification, fermeture immédiate du
compte et révocation de l'accès chez Apple.

- Revérification d'abord : mot de passe pour tout compte, sauf Google et Apple (sans mot de passe utilisable) qui
  doivent s'être connectés il y a moins de REAUTH_MINUTES minutes. Même règle que `deletionNeedsPassword` de
  shared/cm-core/account-deletion.ts.
- Puis refus, sans rien changer : compte administrateur (une app Chapote ou la plateforme), abonnement en cours dont
  la résiliation n'est pas programmée (facturation chapote.fr ou music), propriétaire d'une équipe qui a d'autres
  membres.
- Fermeture (`close_account`) : compte désactivé, sessions, téléphones et appareils de confiance fermés, comptes réseau
  possédés (tiroir et équipes dont la personne est seule) déconnectés, publications à venir annulées ; son tiroir
  n'est plus ouvert à celles et ceux à qui elle l'avait partagé (cm_access). Les jetons ne sont pas effacés : ils
  restent chiffrés, pour révoquer l'accès chez chaque plateforme quand les données du compte sont supprimées.
- Apple (`revoke_apple`), exigé par l'App Store : après le commit de la fermeture, pour ne tenir ni connexion ni verrou
  pendant l'appel. Un échec n'empêche pas la suppression : le jeton est gardé.
"""
from __future__ import annotations

import contextlib
import logging
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, Request, status
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import verify_password
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity
from src.models.auth_session import UserSession
from src.models.billing import BillingSubscription
from src.models.cm_mobile import CmMobileDevice
from src.models.music import MusicSubscription
from src.models.user import Membership, Organization, User
from src.services import apple_oauth, auth_sessions, cm_account_data, memberships, platforms
from src.services.crypto import decrypt_secret

logger = logging.getLogger(__name__)

DELETION_DAYS = 7
PRIVACY_EMAIL = "rgpd@chapote.fr"
REAUTH_MINUTES = 15
PASSWORDLESS_SOURCES = ("google", "apple")
# Statuts Stripe d'un abonnement qui peut encore facturer ou reprendre.
LIVE_SUBSCRIPTION = ("active", "trialing", "past_due", "unpaid", "paused")
# Premier paiement en cours : la session Checkout de music, créée sans `expires_at`, vit 24 h chez Stripe, et un
# abonnement chapote.fr « incomplete » y passe « incomplete_expired » au bout de 23 h. Au-delà, une ligne restée
# « incomplete » (webhook perdu) ne bloque plus.
PENDING_SUBSCRIPTION = "incomplete"
PENDING_SUBSCRIPTION_HOURS = 24
# music ne laisse résilier soi-même qu'un abonnement en essai ou actif (`_active_sub` de routers/music.py) : dans ces
# statuts-là, seule l'équipe peut le résilier. chapote.fr se résilie dans tous les cas par le portail Stripe.
MUSIC_TEAM_CANCELS = ("past_due", "unpaid", "paused")
# Sessions ouvertes sans que la personne se connecte : leur heure d'ouverture ne prouve pas une connexion récente.
_NOT_A_LOGIN = ("mobile_link", "provisional")

ADMIN_REFUSED = f"Compte administrateur : écrivez à {PRIVACY_EMAIL} pour le supprimer."
SUBSCRIPTION_REFUSED = "Abonnement en cours : résiliez-le avant de supprimer votre compte."
PAYMENT_PENDING_REFUSED = ("Paiement d'abonnement en cours : réessayez au bout de 24 h, ou résiliez l'abonnement une "
                           "fois le paiement abouti.")
MUSIC_SUBSCRIPTION_REFUSED = (f"Abonnement music impayé ou en pause : écrivez à {PRIVACY_EMAIL} pour le résilier "
                              "avant de supprimer votre compte.")
ORGANIZATION_REFUSED = ("Vous êtes propriétaire d'une équipe qui a d'autres membres : retirez-les avant de supprimer "
                        "votre compte.")
REAUTH_FAILED = "Mot de passe incorrect."
REAUTH_REQUIRED = "Pour confirmer, déconnectez-vous puis reconnectez-vous, et recommencez dans les {} minutes."


def _refused(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code, {"code": code, "message": message})


async def refuse_if_blocked(db: AsyncSession, user: User) -> None:
    """403 `account_admin`, 409 `subscription_active` ou 409 `organization_has_members`."""
    if user.is_superadmin or memberships.is_owner(user) or await memberships.is_any_admin(db, user):
        raise _refused(status.HTTP_403_FORBIDDEN, "account_admin", ADMIN_REFUSED)
    pending_since = utcnow() - timedelta(hours=PENDING_SUBSCRIPTION_HOURS)
    for model in (BillingSubscription, MusicSubscription):
        pending = and_(model.status == PENDING_SUBSCRIPTION, model.created_at > pending_since)
        # Résiliation déjà programmée : Stripe ne renouvellera pas.
        live = set((await db.execute(select(model.status).where(
            model.user_id == user.id, model.cancel_at_period_end.is_(False),
            or_(model.status.in_(LIVE_SUBSCRIPTION), pending)))).scalars())
        if model is MusicSubscription and live & set(MUSIC_TEAM_CANCELS):
            raise _refused(status.HTTP_409_CONFLICT, "subscription_active", MUSIC_SUBSCRIPTION_REFUSED)
        if live == {PENDING_SUBSCRIPTION}:
            raise _refused(status.HTTP_409_CONFLICT, "subscription_active", PAYMENT_PENDING_REFUSED)
        if live:
            raise _refused(status.HTTP_409_CONFLICT, "subscription_active", SUBSCRIPTION_REFUSED)
    others = (await db.execute(
        select(func.count()).select_from(Membership)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Organization.owner_user_id == user.id, Membership.user_id != user.id))).scalar_one()
    if others:
        raise _refused(status.HTTP_409_CONFLICT, "organization_has_members", ORGANIZATION_REFUSED)


def needs_password(user: User) -> bool:
    return user.auth_source not in PASSWORDLESS_SOURCES


async def _login_time(db: AsyncSession, request: Request, user_id: int) -> Optional[datetime]:
    """Heure de la connexion qui a ouvert la session de cette requête : session du navigateur (`sid`) ou téléphone
    (`did`). None si on ne sait pas."""
    claims = auth_sessions.session_claims(request) or {}
    if str(claims.get("sub")) != str(user_id):
        return None
    if claims.get("sid"):
        row = (await db.execute(select(UserSession).where(UserSession.sid == claims["sid"]))).scalar_one_or_none()
        return row.created_at if row is not None and row.method not in _NOT_A_LOGIN else None
    if claims.get("did"):
        dev = await db.get(CmMobileDevice, int(claims["did"]))
        if dev is None or dev.user_id != user_id:
            return None
        # Toute session, même ancienne, peut créer un téléphone (POST /api/cm/mobile/devices, /connect puis
        # /token) : le téléphone ne prouve rien seul. L'app se connecte par une session (Google, Apple, mot de passe)
        # juste avant de créer son téléphone : on retient la dernière ouverte avant lui, donc plus ancienne que lui.
        # Les deux heures viennent de utcnow() du serveur, la session committée avant la demande du téléphone : pas
        # de marge.
        login = (await db.execute(select(func.max(UserSession.created_at)).where(
            UserSession.user_id == user_id, UserSession.created_at <= dev.created_at,
            or_(UserSession.method.is_(None), UserSession.method.not_in(_NOT_A_LOGIN))))).scalar_one_or_none()
        return login
    return None


async def check_reauth(db: AsyncSession, request: Request, user: User, password: Optional[str]) -> None:
    """403 `reauth_failed` (mot de passe faux ou absent) ou 403 `reauth_required` (connexion Google ou Apple trop
    ancienne). 403 et non 401 : une faute de frappe ne doit pas déconnecter."""
    if needs_password(user):
        if not password or not verify_password(password, user.hashed_password):
            raise _refused(status.HTTP_403_FORBIDDEN, "reauth_failed", REAUTH_FAILED)
        return
    opened = await _login_time(db, request, user.id)
    if opened is None or utcnow() - opened > timedelta(minutes=REAUTH_MINUTES):
        raise _refused(status.HTTP_403_FORBIDDEN, "reauth_required", REAUTH_REQUIRED.format(REAUTH_MINUTES))


async def close_account(db: AsyncSession, user: User) -> None:
    """Ferme le compte tout de suite, en une seule transaction, et committe. Comptes réseau fermés : ceux de son
    tiroir et ceux des équipes chapote.fr dont la personne est propriétaire (refuse_if_blocked : elle y est seule)."""
    now = utcnow()
    user.is_active = False
    user.deletion_requested_at = now
    own_teams = select(Organization.id).where(Organization.owner_user_id == user.id)
    for adapter in platforms.ALL:
        model = adapter.model
        for acc in (await db.execute(select(model).where(
                or_(model.owner_user_id == user.id, model.organization_id.in_(own_teams)),
                model.revoked_at.is_(None)))).scalars().all():
            acc.revoked_at = now
            await cm_account_data.on_disconnect(db, adapter.name, acc)
    await auth_sessions.revoke_others(db, user.id, None)
    await db.commit()


async def revoke_apple(db: AsyncSession, user_id: int) -> None:
    """Révoque chez Apple chaque jeton de rafraîchissement du compte ; celui qu'Apple accepte est effacé. À appeler
    après le commit de la fermeture. Ne lève pas."""
    try:
        rows = (await db.execute(select(AppleIdentity.id, AppleIdentity.refresh_token, AppleIdentity.client_id).where(
            AppleIdentity.user_id == user_id, AppleIdentity.refresh_token.is_not(None))
            .order_by(AppleIdentity.id))).all()
        await db.commit()
    except Exception as e:  # noqa: BLE001 — compte déjà fermé : la réponse reste un succès, jetons gardés
        await _apple_interrupted(db, user_id, e)
        return
    for ident_id, encrypted, client_id in rows:
        try:
            token = decrypt_secret(encrypted)
            if token and await apple_oauth.revoke_refresh_token(token, client_id or ""):
                await db.execute(update(AppleIdentity).where(AppleIdentity.id == ident_id).values(refresh_token=None))
                await db.commit()
            else:
                logger.warning("Apple : accès du compte %s non révoqué, jeton gardé", user_id)
        except Exception as e:  # noqa: BLE001 — une identité en échec n'empêche pas de révoquer les suivantes
            await _apple_interrupted(db, user_id, e)


async def _apple_interrupted(db: AsyncSession, user_id: int, error: Exception) -> None:
    logger.warning("Apple : révocation du compte %s interrompue (%s), jeton gardé", user_id, type(error).__name__)
    with contextlib.suppress(Exception):
        await db.rollback()
