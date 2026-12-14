"""Vérification d'un jeton d'identité Apple (« Se connecter avec Apple », flux jeton d'identité).

Le client (app iOS ou site) tire un nonce au sort, donne à Apple son SHA-256 hexadécimal, puis nous envoie le jeton
signé par Apple avec le nonce brut : un jeton intercepté ne sert à rien sans ce nonce brut.

Contrôles : signature RS256 contre les clés publiques d'Apple (JWKS en cache), émetteur, audience (bundle de l'app
ou Services ID du site), expiration, nonce, `sub`. L'adresse n'est pas exigée ici : Apple peut ne pas la donner, ou
donner un relais privé. Le nonce ne protège pas du rejeu d'une requête entière (jeton et nonce brut) : l'appelant
rend chaque jeton à usage unique par `token_digest`.

Le code d'autorisation est échangé contre un jeton de rafraîchissement (`exchange_code`, gardé par
`keep_refresh_token`), révocable à la suppression du compte (`revoke_refresh_token`), comme l'App Store l'exige. Les
deux appels signent un client_secret avec la clé de l'équipe : sans APPLE_TEAM_ID, APPLE_KEY_ID et
APPLE_PRIVATE_KEY, la connexion avec Apple est coupée.
"""
import asyncio
import contextlib
import hashlib
import hmac
import logging
import time
from typing import Any, Optional

import httpx
import jwt
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models.apple_identity import AppleIdentity
from src.services.crypto import encrypt_secret

logger = logging.getLogger(__name__)

APPLE_ISS = "https://appleid.apple.com"
APPLE_KEYS_URL = f"{APPLE_ISS}/auth/keys"
APPLE_TOKEN_URL = f"{APPLE_ISS}/auth/token"
APPLE_REVOKE_URL = f"{APPLE_ISS}/auth/revoke"
# Apple exige, à l'échange d'un code obtenu par le site, l'adresse de retour que le site a donnée à Sign in with
# Apple JS ; l'app iOS n'en a pas.
WEB_REDIRECT_PATH = "/connexion"
PRIVATE_RELAY_DOMAIN = "privaterelay.appleid.com"
CLIENT_SECRET_TTL_S = 300
HTTP_TIMEOUT_S = 5
KID_MAX_LEN = 100

# Clés d'Apple (kid -> jwk). Apple fait tourner ses clés : un kid inconnu provoque un rechargement, au plus une fois
# par minute, réussi ou non, et un seul à la fois, pour que des jetons forgés ou une panne d'Apple ne déclenchent pas
# une requête chacun. Au-delà de 24 h le cache est rechargé, sinon une clé retirée par Apple resterait acceptée.
_keys_cache: dict[str, dict] = {}
_last_fetch = float("-inf")
_keys_loaded_at = float("-inf")
_REFETCH_MIN_S = 60.0
_KEYS_TTL_S = 24 * 3600.0
_fetch_lock = asyncio.Lock()
# Les tests y posent un httpx.MockTransport.
_transport: Optional[httpx.AsyncBaseTransport] = None

_KEYS_UNREACHABLE = "Clés d'Apple injoignables : réessayez dans un instant"
_KEY_UNKNOWN = "Clé de signature Apple inconnue"


class AppleAuthError(Exception):
    """Jeton Apple invalide ou non vérifiable (401 pour l'appelant)."""


class AppleNotConfigured(AppleAuthError):
    """Connexion avec Apple coupée faute de configuration (503 pour l'appelant)."""


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=HTTP_TIMEOUT_S, transport=_transport)


def audiences() -> list[str]:
    """APPLE_CLIENT_IDS (virgules ou espaces) puis le Services ID du site, sans doublon."""
    out = [a for a in (settings.APPLE_CLIENT_IDS or "").replace(",", " ").split() if a]
    web = (settings.APPLE_WEB_SERVICE_ID or "").strip()
    if web and web not in out:
        out.append(web)
    return out


def enabled() -> bool:
    """Clé de l'équipe posée et au moins une audience : sans la clé, aucun jeton ne serait révocable."""
    return bool(settings.APPLE_TEAM_ID and settings.APPLE_KEY_ID and settings.APPLE_PRIVATE_KEY and audiences())


def public_config() -> dict[str, Any]:
    """Champs Apple de /api/cm/public-config : `apple_client_ids`, audiences acceptées (l'app cherche son identifiant
    de bundle dans la liste), et `apple_web_client_id`, Services ID du site ou None. Vides si Apple est coupé."""
    if not enabled():
        return {"apple_client_ids": [], "apple_web_client_id": None}
    return {"apple_client_ids": audiences(),
            "apple_web_client_id": (settings.APPLE_WEB_SERVICE_ID or "").strip() or None}


def is_private_relay(email: Optional[str]) -> bool:
    return bool(email) and email.strip().lower().endswith("@" + PRIVATE_RELAY_DOMAIN)


def _flag(value: Any) -> bool:
    """Apple envoie `email_verified` et `is_private_email` en booléen ou en chaîne selon le flux."""
    return str(value).lower() == "true"


async def _fetch_keys() -> dict[str, dict]:
    global _last_fetch, _keys_loaded_at
    _last_fetch = time.monotonic()
    try:
        async with _client() as client:
            resp = await client.get(APPLE_KEYS_URL)
            resp.raise_for_status()
        keys = {k["kid"]: k for k in resp.json().get("keys", [])
                if isinstance(k, dict) and isinstance(k.get("kid"), str)}
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as e:
        # ValueError : réponse qui n'est pas du JSON ; TypeError, AttributeError : JSON d'une autre forme.
        logger.warning("Apple : clés injoignables (%s)", type(e).__name__)
        raise AppleAuthError(_KEYS_UNREACHABLE) from e
    if not keys:
        raise AppleAuthError(_KEYS_UNREACHABLE)
    _keys_cache.clear()
    _keys_cache.update(keys)
    _keys_loaded_at = time.monotonic()
    return keys


def _fresh() -> bool:
    return time.monotonic() - _keys_loaded_at < _KEYS_TTL_S


async def _key_for(kid: str) -> dict:
    if kid in _keys_cache and _fresh():
        return _keys_cache[kid]
    async with _fetch_lock:
        # Un autre appel a pu recharger pendant l'attente du verrou.
        if kid in _keys_cache and _fresh():
            return _keys_cache[kid]
        if time.monotonic() - _last_fetch < _REFETCH_MIN_S:
            if kid in _keys_cache:
                return _keys_cache[kid]
            raise AppleAuthError(_KEY_UNKNOWN if _keys_cache else _KEYS_UNREACHABLE)
        try:
            keys = await _fetch_keys()
        except AppleAuthError:
            # Apple en panne : une clé déjà connue reste valable en attendant.
            if kid in _keys_cache:
                return _keys_cache[kid]
            raise
    if kid not in keys:
        raise AppleAuthError(_KEY_UNKNOWN)
    return keys[kid]


def nonce_digest(raw_nonce: str) -> str:
    """Ce que le client donne à Apple : SHA-256 hexadécimal (minuscules) du nonce brut."""
    return hashlib.sha256(raw_nonce.encode()).hexdigest()


def token_digest(token: str) -> str:
    """Empreinte d'un jeton d'identité, gardée jusqu'à son expiration pour qu'il ne serve qu'une fois."""
    return hashlib.sha256(token.encode()).hexdigest()


async def verify_apple_id_token(token: str, raw_nonce: str) -> dict[str, Any]:
    """Claims vérifiés : `sub`, `aud` (l'audience reconnue), `exp`, `email_verified` et `is_private_email` en
    booléens, `email` si Apple le donne. Lève AppleNotConfigured, ou AppleAuthError pour un jeton refusé."""
    if not enabled():
        raise AppleNotConfigured("Connexion avec Apple non configurée")
    auds = audiences()
    if not raw_nonce:
        raise AppleAuthError("Nonce manquant")
    try:
        kid = jwt.get_unverified_header(token).get("kid")
    except (jwt.PyJWTError, AttributeError) as e:
        raise AppleAuthError("Jeton Apple illisible") from e
    if not isinstance(kid, str) or not kid or len(kid) > KID_MAX_LEN:
        raise AppleAuthError("Jeton Apple sans identifiant de clé")

    jwk = await _key_for(kid)
    try:
        # L'audience reconnue est choisie juste après, parmi celles de la configuration.
        claims = jwt.decode(token, jwt.PyJWK(jwk, algorithm="RS256").key, algorithms=["RS256"],
                            options={"verify_aud": False})
    except jwt.PyJWTError as e:
        raise AppleAuthError(f"Jeton Apple invalide ({e})") from e

    if claims.get("iss") != APPLE_ISS:
        raise AppleAuthError("Émetteur du jeton inattendu")
    aud = claims.get("aud")
    matching = [a for a in (aud if isinstance(aud, list) else [aud]) if a in auds]
    if not matching:
        raise AppleAuthError("Jeton Apple émis pour une autre application")
    if "exp" not in claims:
        raise AppleAuthError("Jeton Apple sans date d'expiration")
    if not hmac.compare_digest(str(claims.get("nonce") or ""), nonce_digest(raw_nonce)):
        raise AppleAuthError("Jeton Apple : nonce incorrect")
    if not claims.get("sub"):
        raise AppleAuthError("Jeton Apple sans identifiant")
    claims["aud"] = matching[0]
    claims["email_verified"] = _flag(claims.get("email_verified"))
    claims["is_private_email"] = _flag(claims.get("is_private_email")) or is_private_relay(claims.get("email"))
    return claims


def client_secret(client_id: str) -> str:
    """JWT ES256 signé par la clé de l'équipe, valable 5 minutes, demandé par /auth/token et /auth/revoke."""
    now = int(time.time())
    key = (settings.APPLE_PRIVATE_KEY or "").replace("\\n", "\n")
    claims = {"iss": settings.APPLE_TEAM_ID, "iat": now, "exp": now + CLIENT_SECRET_TTL_S, "aud": APPLE_ISS,
              "sub": client_id}
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": settings.APPLE_KEY_ID})


def _redirect_for(client_id: str) -> Optional[str]:
    web = (settings.APPLE_WEB_SERVICE_ID or "").strip()
    return settings.CM_URL.rstrip("/") + WEB_REDIRECT_PATH if web and client_id == web else None


async def exchange_code(code: str, client_id: str) -> Optional[str]:
    """Code d'autorisation -> jeton de rafraîchissement, ou None. Ne lève jamais : un échec ne bloque pas la
    connexion, le jeton ne sert qu'à la révocation. Seul le type d'erreur est journalisé, jamais la clé."""
    if not code or not enabled():
        return None
    data = {"client_id": client_id, "code": code, "grant_type": "authorization_code"}
    redirect = _redirect_for(client_id)
    if redirect:
        data["redirect_uri"] = redirect
    try:
        data["client_secret"] = client_secret(client_id)
        async with _client() as client:
            resp = await client.post(APPLE_TOKEN_URL, data=data)
            resp.raise_for_status()
        token = resp.json().get("refresh_token")
    except Exception as e:  # noqa: BLE001 — clé mal collée, Apple injoignable ou réponse inattendue
        logger.warning("Apple : échange du code d'autorisation en échec (%s)", type(e).__name__)
        return None
    if not isinstance(token, str) or not token:
        logger.warning("Apple : échange du code sans jeton de rafraîchissement")
        return None
    return token


async def keep_refresh_token(db: AsyncSession, identity_id: int, code: str, client_id: str) -> None:
    """Échange le code et garde le jeton chiffré, avec l'app ou le site qui l'a obtenu, sur l'identité qui n'en a
    pas encore. À appeler une fois la connexion commitée : l'appel à Apple (jusqu'à HTTP_TIMEOUT_S) ne tient alors ni
    connexion du pool ni verrou, et le code n'est pas consommé pour une connexion qui finirait en conflit. Ne lève
    jamais : un échec laisse l'identité sans jeton et le code de la connexion suivante sera échangé à son tour."""
    refresh = await exchange_code(code, client_id)
    if not refresh:
        return
    try:
        # Deux connexions simultanées sans jeton : la première écriture gagne, la seconde ne la remplace pas.
        await db.execute(update(AppleIdentity)
                         .where(AppleIdentity.id == identity_id, AppleIdentity.refresh_token.is_(None))
                         .values(refresh_token=encrypt_secret(refresh), client_id=client_id)
                         .execution_options(synchronize_session="fetch"))
        await db.commit()
    except Exception as e:  # noqa: BLE001 — base indisponible ou clé de chiffrement absente
        logger.warning("Apple : jeton de rafraîchissement non gardé (%s)", type(e).__name__)
        with contextlib.suppress(Exception):
            await db.rollback()


async def revoke_refresh_token(token: str, client_id: str) -> bool:
    """Révoque un jeton de rafraîchissement chez Apple. True si Apple l'a accepté ; ne lève jamais."""
    if not token or not enabled():
        return False
    try:
        data = {"client_id": client_id, "client_secret": client_secret(client_id), "token": token,
                "token_type_hint": "refresh_token"}
        async with _client() as client:
            resp = await client.post(APPLE_REVOKE_URL, data=data)
            resp.raise_for_status()
    except Exception as e:  # noqa: BLE001 — clé mal collée ou Apple injoignable
        logger.warning("Apple : révocation en échec (%s)", type(e).__name__)
        return False
    return True
