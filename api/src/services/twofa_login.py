"""Second facteur partagé par la connexion du site (/api/auth/2fa) et celle des apps qui ouvrent leur propre session
(Ghost Hands) : challenge de connexion, barrière anti-bruteforce, code TOTP ou de secours, gestion du TOTP."""
import hashlib
from typing import Literal

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MAX_2FA_CHALLENGE_FAILURES
from src.core.security import decode_twofa_challenge_payload
from src.models.user import User
from src.services import twofa_service as tf
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.rate_limit import twofa_challenge_failures, twofa_challenge_store, twofa_verify_limiter
from src.services.user_apps import client_ip

CHALLENGE_SPENT = "Challenge 2FA déjà utilisé ou expiré."
TOO_MANY = "Trop de tentatives, réessayez dans quelques minutes"
WRONG_CODE = "Code invalide."
WRONG_RECOVERY_CODE = "Code de secours invalide."


async def user_by_challenge(db: AsyncSession, challenge: str) -> tuple[User, str]:
    payload = decode_twofa_challenge_payload(challenge)
    user_id = int(payload["sub"])
    challenge_key = payload.get("jti") or hashlib.sha256(challenge.encode()).hexdigest()
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Utilisateur introuvable")
    return user, challenge_key


def _ip_key(request: Request, user_id: int) -> str:
    return f"{user_id}:{client_ip(request)}"


async def throttle_management(request: Request, user_id: int) -> None:
    if not await twofa_verify_limiter.check(_ip_key(request, user_id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY)


async def enforce_verify(request: Request, user_id: int, challenge_key: str) -> None:
    """Barrière avant toute vérification : limite par IP, challenge pas encore consommé, et un crédit du challenge
    décompté atomiquement (la rotation d'IP ne multiplie pas les essais)."""
    if not await twofa_verify_limiter.check(_ip_key(request, user_id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY)
    if await twofa_challenge_store.is_used(challenge_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, CHALLENGE_SPENT)
    if await twofa_challenge_failures.incr(challenge_key) > MAX_2FA_CHALLENGE_FAILURES:
        await twofa_challenge_store.claim(challenge_key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, CHALLENGE_SPENT)


async def reset_counters(request: Request, user_id: int, challenge_key: str) -> None:
    """Succès : un usage normal répété depuis la même IP ne bloque jamais."""
    await twofa_verify_limiter.reset(_ip_key(request, user_id))
    await twofa_challenge_failures.reset(challenge_key)


async def consume_challenge(challenge_key: str) -> None:
    """Réservation atomique après une vérification réussie : une seule session par challenge, même en concurrence."""
    if not await twofa_challenge_store.claim(challenge_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, CHALLENGE_SPENT)


def code_matches(user: User, code: str, kind: Literal["totp", "recovery"]) -> bool:
    """Code TOTP du compte, ou code de secours, retiré de la liste s'il sert (commit laissé à l'appelant)."""
    if kind == "totp":
        secret = decrypt_secret(user.totp_secret)
        return bool(user.totp_enabled and secret and tf.verify_totp(secret, code))
    matched, remaining = tf.consume_recovery_code(user.twofa_recovery, code)
    if matched:
        user.twofa_recovery = remaining
    return matched


async def login_with_code(db: AsyncSession, request: Request, challenge: str, code: str,
                          kind: Literal["totp", "recovery"]) -> User:
    """Compte du challenge une fois le code TOTP ou de secours vérifié ; le challenge est consommé. Le code de secours
    utilisé est retiré (commit laissé à l'appelant, qui ouvre la session)."""
    user, challenge_key = await user_by_challenge(db, challenge)
    await enforce_verify(request, user.id, challenge_key)
    if not code_matches(user, code, kind):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, WRONG_CODE if kind == "totp" else WRONG_RECOVERY_CODE)
    await consume_challenge(challenge_key)
    await reset_counters(request, user.id, challenge_key)
    return user


async def totp_setup(db: AsyncSession, user: User) -> tuple[str, str]:
    """Secret TOTP en attente (chiffré en base), à confirmer par totp_enable. Renvoie (secret, URI otpauth)."""
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "TOTP déjà activé — désactivez-le d'abord pour le régénérer.")
    secret = tf.new_totp_secret()
    user.totp_secret = encrypt_secret(secret)
    await db.commit()
    return secret, tf.totp_provisioning_uri(secret, user.email)


async def totp_enable(db: AsyncSession, request: Request, user: User, code: str) -> list[str]:
    """Active le TOTP avec un premier code et renvoie les codes de secours, montrés une seule fois."""
    await throttle_management(request, user.id)
    secret = decrypt_secret(user.totp_secret)
    if not secret:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Aucun enrôlement TOTP en cours — relancez la configuration.")
    if not tf.verify_totp(secret, code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code invalide. Réessayez.")
    plain, hashed = tf.new_recovery_codes()
    user.totp_enabled = True
    user.twofa_recovery = hashed
    await db.commit()
    return plain


async def totp_disable(db: AsyncSession, request: Request, user: User, code: str) -> None:
    """Retire le TOTP après un code TOTP ou de secours ; les clés d'accès restent."""
    await throttle_management(request, user.id)
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "TOTP non activé.")
    secret = decrypt_secret(user.totp_secret)
    ok = bool(secret) and tf.verify_totp(secret, code)
    if not ok:
        ok, remaining = tf.consume_recovery_code(user.twofa_recovery, code)
        if ok:
            user.twofa_recovery = remaining
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code invalide.")
    user.totp_enabled = False
    user.totp_secret = None
    user.twofa_recovery = None
    await db.commit()


async def recovery_regenerate(db: AsyncSession, request: Request, user: User, code: str) -> list[str]:
    """Nouveaux codes de secours (les anciens ne valent plus) après un code TOTP."""
    await throttle_management(request, user.id)
    secret = decrypt_secret(user.totp_secret)
    if not (user.totp_enabled and secret and tf.verify_totp(secret, code)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code TOTP invalide.")
    plain, hashed = tf.new_recovery_codes()
    user.twofa_recovery = hashed
    await db.commit()
    return plain
