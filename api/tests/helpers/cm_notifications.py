import base64
import json
import secrets
from types import SimpleNamespace
import pytest
from src.core.config import settings
from src.services import web_push
from helpers.cm import _ig_api, _ig_routine, cmenv  # noqa: F401  (fixture)


FCM = "https://fcm.googleapis.com/fcm/send/"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _browser_keys():
    """Clés d'un faux navigateur (P-256 + secret d'authentification), tirées au sort."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = secrets.token_bytes(16)
    return key, {"p256dh": _b64(pub), "auth": _b64(auth)}, auth


@pytest.fixture
def vapid(monkeypatch):
    """Web Push activé avec une paire VAPID générée pour le test ; envois enregistrés, jamais envoyés."""
    pub, priv = web_push.generate_keys()
    monkeypatch.setattr(settings, "WEB_PUSH_VAPID_PUBLIC_KEY", pub)
    monkeypatch.setattr(settings, "WEB_PUSH_VAPID_PRIVATE_KEY", priv)
    monkeypatch.setattr(settings, "WEB_PUSH_CONTACT", "mailto:test@chapote.test")
    monkeypatch.setattr(settings, "REDIS_URL", "")       # limiteur en mémoire
    sent: list[dict] = []
    codes: dict[str, int] = {}

    def fake_post(sub, payload):
        sent.append({"endpoint": sub["endpoint"], "payload": json.loads(payload)})
        code = codes.get(sub["endpoint"], 201)
        if code < 0:
            raise RuntimeError("service injoignable")
        return code
    monkeypatch.setattr(web_push, "_post", fake_post)
    return SimpleNamespace(public=pub, sent=sent, codes=codes)
