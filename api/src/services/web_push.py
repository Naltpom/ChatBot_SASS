"""Notifications du navigateur (Web Push) pour cm.chapote.fr, même onglet fermé.

Le navigateur donne un abonnement (adresse du service de notification + deux clés) ; on y envoie un
message chiffré (aes128gcm) et signé avec notre clé VAPID. Envoi par `pywebpush`, dans un fil à part
(il ne bloque jamais le reste). Sans clés VAPID (settings vides) : rien n'est envoyé.

Générer une paire de clés (une fois, sur le serveur) : `python -m src.services.web_push >> .env`
(écrit WEB_PUSH_VAPID_PUBLIC_KEY et WEB_PUSH_VAPID_PRIVATE_KEY, sans rien afficher).
"""
import asyncio
import base64
import json
import logging
from typing import Optional
from urllib.parse import urlsplit

from src.core.config import settings

logger = logging.getLogger(__name__)

TTL_SECONDS = 24 * 3600
TIMEOUT = 10
PARALLEL = 8
# Services de notification des navigateurs (Chrome, Edge, Firefox, Safari) : on n'envoie nulle part ailleurs.
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "push.services.mozilla.com",
              "notify.windows.com", "push.apple.com")
# Session HTTP injectable (tests : faux `requests.Session`, aucun appel réseau).
_session = None


def enabled() -> bool:
    return bool(settings.WEB_PUSH_VAPID_PUBLIC_KEY and settings.WEB_PUSH_VAPID_PRIVATE_KEY)


def public_key() -> Optional[str]:
    return settings.WEB_PUSH_VAPID_PUBLIC_KEY if enabled() else None


def endpoint_ok(endpoint: str) -> bool:
    try:
        u = urlsplit(endpoint)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def generate_keys() -> tuple[str, str]:
    """Nouvelle paire VAPID (P-256) : (publique, privée), en base64url."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return _b64(public), _b64(key.private_numbers().private_value.to_bytes(32, "big"))


def _post(sub: dict, payload: str) -> int:
    """Envoie un message ; rend le code HTTP du service de notification (201 = accepté)."""
    from pywebpush import WebPushException, webpush
    contact = settings.WEB_PUSH_CONTACT or "mailto:contact@chapote.fr"
    try:
        r = webpush(subscription_info=sub, data=payload, vapid_private_key=settings.WEB_PUSH_VAPID_PRIVATE_KEY,
                    vapid_claims={"sub": contact}, ttl=TTL_SECONDS, timeout=TIMEOUT, requests_session=_session)
        return getattr(r, "status_code", 201)
    except WebPushException as exc:
        return getattr(exc.response, "status_code", 0) or 0


async def send_all(messages: list[dict]) -> tuple[set[int], set[int]]:
    """messages : [{sub_id, endpoint, p256dh, auth, payload}] → (abonnements servis, abonnements morts 404/410).
    Ne lève jamais : une erreur est notée dans les journaux et le message est perdu."""
    if not messages or not enabled():
        return set(), set()
    sem = asyncio.Semaphore(PARALLEL)
    sent: set[int] = set()
    dead: set[int] = set()

    async def one(m: dict) -> None:
        sub = {"endpoint": m["endpoint"], "keys": {"p256dh": m["p256dh"], "auth": m["auth"]}}
        async with sem:
            try:
                code = await asyncio.to_thread(_post, sub, json.dumps(m["payload"], ensure_ascii=False))
            except Exception as exc:  # noqa: BLE001 - jamais bloquant
                logger.warning("web push : envoi en échec (%s)", type(exc).__name__)
                return
        if 200 <= code < 300:
            sent.add(m["sub_id"])
        elif code in (404, 410):
            dead.add(m["sub_id"])
        else:
            logger.info("web push : refusé par le service de notification (%s)", code)

    await asyncio.gather(*(one(m) for m in messages))
    return sent, dead


if __name__ == "__main__":
    pub, priv = generate_keys()
    print(f"WEB_PUSH_VAPID_PUBLIC_KEY={pub}")
    print(f"WEB_PUSH_VAPID_PRIVATE_KEY={priv}")
