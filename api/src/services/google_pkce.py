"""PKCE (RFC 7636, méthode S256) pour les flux OAuth Google côté serveur : YouTube et Google Drive.

Google le recommande aussi pour les clients web (« Utiliser des flux sécurisés » du bilan de projet de la
Google Auth Platform). Le code_verifier n'est stocké nulle part : il est dérivé du `state` signé par une clé du
serveur (HMAC-SHA256), donc secret (le state circule dans l'URL, pas la clé) et propre à chaque autorisation.
Le même state revient à l'échange du code, ce qui redonne le même verifier.
"""
import base64
import hashlib
import hmac

from src.core.config import settings


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def verifier(state: str) -> str:
    """43 caractères [A-Za-z0-9-_] : dans la plage 43-128 exigée par la RFC."""
    key = f"google-pkce:{settings.JWT_SECRET_KEY}".encode()
    return _b64(hmac.new(key, state.encode(), hashlib.sha256).digest())


def challenge(state: str) -> str:
    return _b64(hashlib.sha256(verifier(state).encode("ascii")).digest())


def authorize_params(state: str) -> dict:
    return {"code_challenge": challenge(state), "code_challenge_method": "S256"}


def token_params(state: str | None) -> dict:
    """Champ à joindre à l'échange du code ; rien sans state (appel ancien, la demande n'avait pas de PKCE)."""
    return {"code_verifier": verifier(state)} if state else {}
