import functools
import logging
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security import hash_password, verify_password
from src.core.time import utcnow
from src.models.cm_mobile import CmBiometricKey
from src.models.user import User, WebAuthnCredential
from src.services.org_service import consume_invitations

logger = logging.getLogger(__name__)


class AuthenticationError(Exception):
    pass


@functools.cache
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(16))


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    """Lookup local + verify_password. Leve AuthenticationError sinon."""
    email = email.lower().strip()  # les emails sont stockes en minuscules
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None:
        # Même calcul bcrypt qu'un compte existant : le temps de réponse ne dit pas si l'adresse a un compte.
        verify_password(password, _dummy_hash())
    elif verify_password(password, user.hashed_password):
        if not user.is_active:
            raise AuthenticationError("Votre compte a été désactivé. Contactez un administrateur.")
        user.last_login = utcnow()
        await db.commit()
        return user

    raise AuthenticationError("Email ou mot de passe incorrect")


async def adopt_sso_account(db: AsyncSession, user: User, provider: str) -> bool:
    user.auth_source = provider
    user.hashed_password = hash_password(secrets.token_urlsafe(32))
    if user.email_verified:
        return False
    user.totp_enabled, user.totp_secret, user.twofa_recovery = False, None, None
    for cred in (await db.execute(select(WebAuthnCredential).where(
            WebAuthnCredential.user_id == user.id))).scalars().all():
        await db.delete(cred)
    now = utcnow()
    for key in (await db.execute(select(CmBiometricKey).where(
            CmBiometricKey.user_id == user.id, CmBiometricKey.revoked_at.is_(None)))).scalars().all():
        key.revoked_at = now
    user.email_verified = True
    await consume_invitations(db, user)
    return True


async def ensure_dev_admin(db: AsyncSession) -> None:
    """Seed du compte admin de dev (AUTO_LOGIN_ADMIN_DEV). Appele au demarrage."""
    if not (settings.AUTO_LOGIN_ADMIN_DEV and not settings.is_production):
        return
    result = await db.execute(select(User).where(User.email == settings.ADMIN_EMAIL))
    if result.scalar_one_or_none():
        return
    db.add(User(
        email=settings.ADMIN_EMAIL,
        name="Admin Dev",
        hashed_password=hash_password(settings.ADMIN_PASSWORD),
        is_superadmin=True,
        email_verified=True,
    ))
    await db.commit()
    logger.warning("Compte admin dev créé : %s (AUTO_LOGIN_ADMIN_DEV)", settings.ADMIN_EMAIL)
