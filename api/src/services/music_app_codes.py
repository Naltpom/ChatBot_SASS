"""Codes à 6 chiffres envoyés par e-mail à l'app Ghost Hands (inscription, mot de passe oublié).

Le code ne quitte le serveur que dans l'e-mail : l'app reçoit un jeton signé qui porte une empreinte du code liée à son
`jti`. Vérification : empreinte, essais limités par jeton, usage unique.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

import jwt
from fastapi import HTTPException, status

from src.core.config import settings
from src.core.security import _encode
from src.services.rate_limit import RateLimiter, SingleUseTokens

CODE_TTL = timedelta(minutes=15)
MAX_ATTEMPTS = 5

attempt_limiter = RateLimiter("rl:ghmailcode:", MAX_ATTEMPTS, int(CODE_TTL.total_seconds()))
used_codes = SingleUseTokens("rl:ghmailcodeused:", int(CODE_TTL.total_seconds()))


def _mac(jti: str, code: str) -> str:
    return hmac.new(settings.JWT_SECRET_KEY.encode(), f"{jti}:{code}".encode(), hashlib.sha256).hexdigest()


def issue(email: str, purpose: str, fingerprint: str | None = None) -> tuple[str, str]:
    """(jeton pour l'app, code pour l'e-mail). Le jeton se lit en clair : il ne porte que l'adresse, que l'appelant
    connaît déjà, et une empreinte du compte au même format qu'une valeur aléatoire, pour qu'une adresse sans compte
    reçoive un jeton qu'on ne distingue pas (et qu'aucun code n'ouvre)."""
    code = f"{secrets.randbelow(10 ** 6):06d}"
    jti = secrets.token_urlsafe(16)
    token = _encode({"sub": email, "scope": f"ghosthands_{purpose}", "jti": jti, "ch": _mac(jti, code),
                     "fp": fingerprint or secrets.token_hex(8)}, CODE_TTL)
    return token, code


async def check(token: str, code: str, purpose: str) -> dict:
    """Claims du jeton si le code est le bon. 400 `code_expired`, `wrong_code` ou 429 `too_many_attempts`."""
    expired = HTTPException(status.HTTP_400_BAD_REQUEST, "code_expired")
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise expired
    jti = payload.get("jti")
    if payload.get("scope") != f"ghosthands_{purpose}" or not isinstance(jti, str) or not payload.get("ch"):
        raise expired
    if await used_codes.is_used(jti):
        raise expired
    if not await attempt_limiter.check(jti):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too_many_attempts")
    if not hmac.compare_digest(_mac(jti, code.strip()), str(payload["ch"])):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "wrong_code")
    if not await used_codes.claim(jti):
        raise expired
    return payload
