"""Vérification d'un jeton d'identité Apple (« Se connecter avec Apple », flux jeton d'identité).

L'app iOS (AuthenticationServices, via expo-apple-authentication) et le site (Sign in with Apple JS, en
fenêtre surgissante) obtiennent un JWT signé par Apple et nous l'envoient avec le nonce BRUT qu'ils ont tiré
au sort. Ils ont donné à Apple l'empreinte SHA-256 (hexadécimale) de ce nonce, qu'Apple recopie dans le jeton :
un jeton intercepté ne sert donc à rien sans le nonce brut, qui n'a jamais quitté l'appareil avant cet envoi.

On vérifie, sur le modèle de google_oauth.py (python-jose + httpx, aucune dépendance nouvelle) :
  1. la signature RS256 contre les clés publiques d'Apple (JWKS, en cache, rafraîchi sur une clé inconnue) ;
  2. l'émetteur (`iss == https://appleid.apple.com`) et l'expiration (`exp`, par jwt.decode) ;
  3. l'audience : identifiant du bundle de l'app ou identifiant de service du site (APPLE_CLIENT_IDS) — un jeton
     émis pour une autre app est refusé ;
  4. le nonce : `nonce == sha256(nonce brut)`.
L'adresse e-mail n'est PAS exigée ici (Apple peut ne pas la donner, ou donner un relais privé) : c'est la route
qui décide quoi faire selon que le `sub` est déjà relié à un compte.

Le nonce lie le jeton à l'appareil qui l'a demandé ; il ne suffit PAS contre le rejeu d'une requête entière
(jeton + nonce brut, ex. lus dans un journal) : c'est la route qui rend chaque jeton à usage unique
(table apple_used_tokens, `token_digest`).

Révocation (règle de l'App Store : une app qui propose « Se connecter avec Apple » révoque les jetons de la
personne quand elle supprime son compte) : le site et l'app envoient aussi le code d'autorisation, échangé une
fois contre un jeton de rafraîchissement (`exchange_code`), gardé chiffré et révoqué à la suppression
(`revoke_refresh_token`). Ces deux appels demandent un client_secret signé par la clé privée Apple de l'équipe
(APPLE_TEAM_ID, APPLE_KEY_ID, APPLE_PRIVATE_KEY) ; sans elle, la connexion marche mais rien n'est gardé.
"""
import asyncio
import logging
import hashlib
import hmac
import time
from typing import Optional

import httpx
from jose import JWTError, jwt

from src.core.config import settings

logger = logging.getLogger(__name__)

APPLE_KEYS_URL = "https://appleid.apple.com/auth/keys"
APPLE_ISS = "https://appleid.apple.com"
APPLE_TOKEN_URL = "https://appleid.apple.com/auth/token"
APPLE_REVOKE_URL = "https://appleid.apple.com/auth/revoke"
# Adresse de retour déclarée chez Apple pour le site (cm/src/components/AppleButton.tsx, REDIRECT_PATH) : Apple
# exige la même à l'échange d'un code obtenu par le site. L'app iOS n'en a pas.
WEB_REDIRECT_PATH = "/connexion"
# Adresses « Masquer mon adresse e-mail » : relais d'Apple vers la vraie boîte de la personne.
PRIVATE_RELAY_DOMAIN = "privaterelay.appleid.com"

# Cache process des JWK (kid -> jwk). Apple fait tourner ses clés : sur un `kid` inconnu on rafraîchit, mais au
# plus une fois par minute, réussite ou échec (des jetons forgés avec des `kid` au hasard, ou une panne d'Apple, ne
# déclenchent pas une requête chacun), un seul appel à la fois (verrou). Le cache vieillit aussi : au-delà de
# _KEYS_TTL_S on recharge même pour un `kid` connu, sinon une clé retirée par Apple resterait acceptée.
_keys_cache: dict[str, dict] = {}
_last_fetch = 0.0
_keys_loaded_at = 0.0
_REFETCH_MIN_S = 60.0
_KEYS_TTL_S = 24 * 3600.0
_fetch_lock = asyncio.Lock()
# Transport HTTP remplaçable par les tests (JWKS simulé), comme services/instagram_service.py.
_transport: Optional[httpx.AsyncBaseTransport] = None


class AppleAuthError(Exception):
    """Jeton Apple invalide / non vérifiable (mappé en 401 côté routeur)."""


class AppleNotConfigured(AppleAuthError):
    """Aucune audience configurée : la connexion Apple est coupée (bouton masqué partout)."""


def audiences() -> list[str]:
    """Audiences acceptées : APPLE_CLIENT_IDS (virgules ou espaces) + l'identifiant de service du site."""
    raw = (settings.APPLE_CLIENT_IDS or "").replace(",", " ").split()
    web = (settings.APPLE_WEB_SERVICE_ID or "").strip()
    out = [a for a in raw if a]
    if web and web not in out:
        out.append(web)
    return out


def enabled() -> bool:
    return bool(audiences())


def public_config() -> dict:
    """Pour /api/cm/public-config : le site montre son bouton si `apple_web_client_id` est donné, l'app si
    son identifiant de bundle est dans `apple_client_ids` (valeurs publiques, comme le Client ID Google)."""
    web = (settings.APPLE_WEB_SERVICE_ID or "").strip() or None
    return {"apple_web_client_id": web, "apple_client_ids": audiences()}


def is_private_relay(email: str | None) -> bool:
    return bool(email) and email.lower().strip().endswith("@" + PRIVATE_RELAY_DOMAIN)


def _flag(value) -> bool:
    """Apple envoie `email_verified` / `is_private_email` en booléen ou en chaîne « true » selon le flux."""
    return str(value).lower() == "true"


async def _fetch_keys() -> dict[str, dict]:
    """Clés publiques d'Apple ; lève AppleAuthError si Apple ne répond pas ou répond autre chose qu'un JWKS."""
    global _last_fetch, _keys_loaded_at
    _last_fetch = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=5, transport=_transport) as client:
            resp = await client.get(APPLE_KEYS_URL)
            resp.raise_for_status()
        keys = {k["kid"]: k for k in resp.json().get("keys", []) if isinstance(k, dict) and isinstance(k.get("kid"), str)}
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        # ValueError couvre une réponse qui n'est pas du JSON ; TypeError/AttributeError un JSON d'une autre forme.
        raise AppleAuthError("Clés d'Apple injoignables : réessayez dans un instant")
    if not keys:
        raise AppleAuthError("Clés d'Apple injoignables : réessayez dans un instant")
    _keys_cache.clear()
    _keys_cache.update(keys)
    _keys_loaded_at = time.monotonic()
    return keys


async def _key_for(kid: str) -> dict:
    now = time.monotonic()
    fresh = now - _keys_loaded_at < _KEYS_TTL_S
    if kid in _keys_cache and fresh:
        return _keys_cache[kid]
    async with _fetch_lock:
        # Un autre appel vient peut-être de recharger pendant l'attente du verrou.
        if kid in _keys_cache and time.monotonic() - _keys_loaded_at < _KEYS_TTL_S:
            return _keys_cache[kid]
        if time.monotonic() - _last_fetch < _REFETCH_MIN_S:
            # Rechargement trop récent (réussi ou non) : on s'en tient au cache, même un peu vieux.
            if kid in _keys_cache:
                return _keys_cache[kid]
            if _keys_cache:
                raise AppleAuthError("Clé de signature Apple inconnue")
            raise AppleAuthError("Clés d'Apple injoignables : réessayez dans un instant")
        try:
            keys = await _fetch_keys()  # rotation des clés, ou cache trop vieux : on recharge
        except AppleAuthError:
            if kid in _keys_cache:      # Apple en panne : la clé connue reste valable en attendant
                return _keys_cache[kid]
            raise
    if kid not in keys:
        raise AppleAuthError("Clé de signature Apple inconnue")
    return keys[kid]


def nonce_digest(raw_nonce: str) -> str:
    """Ce que le site et l'app donnent à Apple : SHA-256 hexadécimal (minuscules) du nonce brut."""
    return hashlib.sha256(raw_nonce.encode()).hexdigest()


async def verify_apple_id_token(token: str, raw_nonce: str) -> dict:
    """Renvoie les claims vérifiés (`sub`, et si Apple les donne `email`, `email_verified`,
    `is_private_email`) ou lève AppleAuthError. Exige au moins une audience configurée."""
    auds = audiences()
    if not auds:
        raise AppleNotConfigured("Connexion avec Apple non configurée")
    if not raw_nonce:
        raise AppleAuthError("Nonce manquant")
    try:
        kid = jwt.get_unverified_header(token).get("kid")
    except (JWTError, AttributeError):
        raise AppleAuthError("Jeton Apple illisible")
    # En-tête forgé (`"kid": ["a"]`, nombre, chaîne géante) : refusé avant toute recherche dans le cache.
    if not kid or not isinstance(kid, str) or len(kid) > 100:
        raise AppleAuthError("Jeton Apple sans identifiant de clé")

    jwk = await _key_for(kid)
    try:
        # Audience vérifiée juste après (python-jose n'en accepte qu'une, nous en avons deux : app et site).
        claims = jwt.decode(token, jwk, algorithms=["RS256"], options={"verify_aud": False, "verify_at_hash": False})
    except JWTError as e:
        raise AppleAuthError(f"Jeton Apple invalide ({e})")

    if claims.get("iss") != APPLE_ISS:
        raise AppleAuthError("Émetteur du jeton inattendu")
    aud = claims.get("aud")
    aud_list = aud if isinstance(aud, list) else [aud]
    if not any(a in auds for a in aud_list):
        raise AppleAuthError("Jeton Apple émis pour une autre application")
    if "exp" not in claims:
        raise AppleAuthError("Jeton Apple sans date d'expiration")
    if not hmac.compare_digest(str(claims.get("nonce") or ""), nonce_digest(raw_nonce)):
        raise AppleAuthError("Jeton Apple : nonce incorrect")
    if not claims.get("sub"):
        raise AppleAuthError("Jeton Apple sans identifiant")
    claims["email_verified"] = _flag(claims.get("email_verified"))
    claims["is_private_email"] = _flag(claims.get("is_private_email")) or is_private_relay(claims.get("email"))
    claims["aud"] = next(a for a in aud_list if a in auds)   # l'audience reconnue : client_id de l'échange
    return claims


def token_digest(token: str) -> str:
    """Empreinte d'un jeton d'identité, gardée jusqu'à son expiration pour qu'il ne serve qu'une fois."""
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ révocation ---

def revocation_enabled() -> bool:
    """Clé privée de l'équipe configurée : les codes d'autorisation sont échangés et les jetons révocables."""
    return bool(settings.APPLE_TEAM_ID and settings.APPLE_KEY_ID and settings.APPLE_PRIVATE_KEY)


def client_secret(client_id: str) -> str:
    """client_secret d'Apple : JWT ES256 signé par la clé .p8 de l'équipe, valable 5 minutes."""
    now = int(time.time())
    key = (settings.APPLE_PRIVATE_KEY or "").replace("\\n", "\n")   # clé collée sur une ligne dans l'env
    return jwt.encode({"iss": settings.APPLE_TEAM_ID, "iat": now, "exp": now + 300, "aud": APPLE_ISS, "sub": client_id},
                      key, algorithm="ES256", headers={"kid": settings.APPLE_KEY_ID})


def _redirect_for(client_id: str) -> Optional[str]:
    web = (settings.APPLE_WEB_SERVICE_ID or "").strip()
    return settings.CM_URL.rstrip("/") + WEB_REDIRECT_PATH if web and client_id == web else None


async def exchange_code(code: str, client_id: str) -> Optional[str]:
    """Code d'autorisation (usage unique, 5 minutes) -> jeton de rafraîchissement, ou None. Ne lève jamais : un
    échec ne doit pas bloquer la connexion (le jeton servira seulement à la révocation)."""
    if not code or not revocation_enabled():
        return None
    data = {"client_id": client_id, "code": code, "grant_type": "authorization_code"}
    redirect = _redirect_for(client_id)
    if redirect:
        data["redirect_uri"] = redirect
    try:
        data["client_secret"] = client_secret(client_id)
        async with httpx.AsyncClient(timeout=5, transport=_transport) as client:
            resp = await client.post(APPLE_TOKEN_URL, data=data)
            resp.raise_for_status()
        token = resp.json().get("refresh_token")
    except Exception as e:                       # noqa: BLE001 — clé mal collée, Apple injoignable, réponse inattendue
        logger.warning("Apple : échange du code d'autorisation en échec (%s)", type(e).__name__)
        return None
    return token if isinstance(token, str) and token else None


async def revoke_refresh_token(token: str, client_id: str) -> bool:
    """Révoque chez Apple (suppression du compte). True si Apple l'a accepté ; ne lève jamais."""
    if not token or not revocation_enabled():
        return False
    try:
        data = {"client_id": client_id, "client_secret": client_secret(client_id), "token": token,
                "token_type_hint": "refresh_token"}
        async with httpx.AsyncClient(timeout=5, transport=_transport) as client:
            resp = await client.post(APPLE_REVOKE_URL, data=data)
            resp.raise_for_status()
    except Exception as e:                       # noqa: BLE001
        logger.warning("Apple : révocation en échec (%s)", type(e).__name__)
        return False
    return True
