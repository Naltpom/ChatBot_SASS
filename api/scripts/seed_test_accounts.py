"""Comptes de test pour développer et essayer cm (Chapote CM) à plusieurs : quelques personnes avec un mot de
passe connu, SANS double authentification, prêtes à se connecter sur le site (http://localhost:3003) et dans l'app.

Refuse de tourner en production (`settings.is_production` : ENV autre que « dev » / « development »).
Idempotent : relancer remet chaque compte dans son état de départ (mot de passe, 2FA coupée, clés d'accès et
empreintes retirées, appareils de confiance oubliés) sans toucher à ses comptes, groupes ou publications.

Adresses en @example.com (domaine réservé, jamais distribué) : aucun e-mail ne part vraiment.

Usage (depuis api/, avec la base de dev) :
    python -m scripts.seed_test_accounts                  # mot de passe par défaut : chapote-test
    python -m scripts.seed_test_accounts --password 'Autre-mot-de-passe'

À côté : l'auto-login superadmin de dev (POST /api/auth/dev-login, ENV=dev + AUTO_LOGIN_ADMIN_DEV=true,
compte ADMIN_EMAIL) sert à chapote.fr ; pour cm, se connecter avec un de ces comptes. Voir scripts/README.md.
"""
import argparse
import asyncio
from datetime import date

from sqlalchemy import delete, select, update

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.security import hash_password
from src.core.time import utcnow
from src.models.auth_session import TrustedDevice
from src.models.cm_mobile import CmBiometricKey, CmUserIdentity
from src.models.user import User, WebAuthnCredential

DEFAULT_PASSWORD = "chapote-test"

# (e-mail, prénom, nom) : un créateur seul, une agence et son monteur, un client de l'agence.
ACCOUNTS = (
    ("cm-solo@example.com", "Sacha", "Solo"),
    ("cm-agence@example.com", "Alex", "Agence"),
    ("cm-monteur@example.com", "Morgan", "Monteur"),
    ("cm-client@example.com", "Camille", "Client"),
)


async def seed(password: str) -> list[tuple[str, str]]:
    """Crée ou remet à zéro les comptes ; renvoie [(e-mail, « créé » | « remis à zéro »)]."""
    if settings.is_production:
        raise SystemExit("Refusé : comptes de test interdits en production (ENV=%s)." % settings.ENV)
    hashed = hash_password(password)
    now = utcnow()
    done: list[tuple[str, str]] = []
    async with AsyncSessionLocal() as db:
        for email, first, last in ACCOUNTS:
            user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            created = user is None
            if created:
                user = User(email=email, name=f"{first} {last}", hashed_password=hashed)
                db.add(user)
                await db.flush()
            user.hashed_password, user.auth_source, user.is_active, user.email_verified = hashed, "local", True, True
            user.is_superadmin = False
            user.totp_enabled, user.totp_secret, user.twofa_recovery = False, None, None
            user.webauthn_challenge = user.webauthn_challenge_at = None
            await db.execute(delete(WebAuthnCredential).where(WebAuthnCredential.user_id == user.id))
            await db.execute(update(CmBiometricKey).where(
                CmBiometricKey.user_id == user.id, CmBiometricKey.revoked_at.is_(None)).values(revoked_at=now))
            await db.execute(update(TrustedDevice).where(
                TrustedDevice.user_id == user.id, TrustedDevice.revoked_at.is_(None)).values(revoked_at=now))
            # Inscription de l'app déjà faite (nom, âge, conditions acceptées) : on arrive directement dans l'app.
            if await db.get(CmUserIdentity, user.id) is None:
                db.add(CmUserIdentity(user_id=user.id, first_name=first, last_name=last, birth_date=date(1990, 1, 1),
                                      terms_version=settings.CM_TERMS_VERSION, terms_accepted_at=now,
                                      created_at=now, updated_at=now))
            done.append((email, "créé" if created else "remis à zéro"))
        await db.commit()
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Comptes de test cm (dev uniquement).")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help=f"mot de passe commun (défaut : {DEFAULT_PASSWORD})")
    args = parser.parse_args()
    if len(args.password) < 8:
        raise SystemExit("Mot de passe trop court (8 caractères minimum).")
    for email, state in asyncio.run(seed(args.password)):
        print(f"{email:28} {state}")
    print(f"Mot de passe : {args.password} — sans double authentification.")


if __name__ == "__main__":
    main()
