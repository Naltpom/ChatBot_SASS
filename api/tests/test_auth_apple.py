"""« Se connecter avec Apple » : services/apple_oauth.py et champs Apple de /api/cm/public-config.

Jetons signés par une clé RSA de test, clés publiques d'Apple simulées par httpx.MockTransport."""
import base64
import hashlib
import time

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jose import jwt

from src.core.config import Settings, settings
from src.main import app
from src.services import apple_oauth

BUNDLE = "fr.chapote.cm"
WEB = "fr.chapote.cm.web"
NONCE = "nonce-brut-0123456789abcdef"
KID = "test-kid"


def _b64(n: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes((n.bit_length() + 7) // 8, "big")).decode().rstrip("=")


def _pem(key) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PUB = _KEY.public_key().public_numbers()
JWKS = {"keys": [{"kty": "RSA", "kid": KID, "use": "sig", "alg": "RS256", "n": _b64(_PUB.n), "e": _b64(_PUB.e)}]}
TEAM_KEY = _pem(ec.generate_private_key(ec.SECP256R1())).decode()


def token(sub="000123.abc", email="ana@t.dev", email_verified=True, aud=BUNDLE, nonce=NONCE,
          iss="https://appleid.apple.com", exp_in=600, kid=KID, key=_KEY, **extra) -> str:
    now = int(time.time())
    claims = {"iss": iss, "aud": aud, "sub": sub, "iat": now, "exp": now + exp_in,
              "nonce": hashlib.sha256(nonce.encode()).hexdigest() if nonce is not None else None, **extra}
    if email is not None:
        claims.update(email=email, email_verified="true" if email_verified else "false")
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, _pem(key), algorithm="RS256",
                      headers={"kid": kid})


class FakeApple:
    """JWKS simulé : compte les requêtes, peut tomber en panne."""

    def __init__(self):
        self.calls = 0
        self.down = False

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert str(req.url) == apple_oauth.APPLE_KEYS_URL
        self.calls += 1
        return httpx.Response(503) if self.down else httpx.Response(200, json=JWKS)


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", BUNDLE)
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", WEB)
    monkeypatch.setattr(settings, "APPLE_TEAM_ID", "TEAM123456")
    monkeypatch.setattr(settings, "APPLE_KEY_ID", "KEY1234567")
    monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", TEAM_KEY)


@pytest.fixture
def apple(monkeypatch, configured):
    fake = FakeApple()
    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(apple_oauth, "_keys_cache", {})
    monkeypatch.setattr(apple_oauth, "_last_fetch", float("-inf"))
    monkeypatch.setattr(apple_oauth, "_keys_loaded_at", float("-inf"))
    return fake


async def _public_config() -> dict:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/api/cm/public-config")
    assert r.status_code == 200
    return r.json()


@pytest.mark.asyncio
async def test_public_config_lists_audiences_when_configured(configured, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "google-id")
    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", f"{BUNDLE}, autre.bundle  troisieme.bundle")
    assert await _public_config() == {
        "google_client_id": "google-id", "app_url": settings.APP_URL,
        "apple_client_ids": [BUNDLE, "autre.bundle", "troisieme.bundle", WEB], "apple_web_client_id": WEB}

    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", Settings.model_fields["APPLE_CLIENT_IDS"].default)
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", None)
    cfg = await _public_config()
    assert cfg["apple_client_ids"] == [BUNDLE] and cfg["apple_web_client_id"] is None
    assert cfg["google_client_id"] == "google-id" and cfg["app_url"] == settings.APP_URL

    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", f"{WEB},{BUNDLE}")
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", WEB)
    assert (await _public_config())["apple_client_ids"] == [WEB, BUNDLE]


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["APPLE_TEAM_ID", "APPLE_KEY_ID", "APPLE_PRIVATE_KEY"])
async def test_without_team_key_apple_is_off(apple, monkeypatch, missing):
    monkeypatch.setattr(settings, missing, None)
    cfg = await _public_config()
    assert cfg["apple_client_ids"] == [] and cfg["apple_web_client_id"] is None
    with pytest.raises(apple_oauth.AppleNotConfigured):
        await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 0


@pytest.mark.asyncio
async def test_valid_token_for_app_and_site(apple):
    claims = await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert claims["sub"] == "000123.abc" and claims["aud"] == BUNDLE
    assert claims["email_verified"] is True and claims["is_private_email"] is False
    claims = await apple_oauth.verify_apple_id_token(token(aud=["autre.app", WEB]), NONCE)
    assert claims["aud"] == WEB


@pytest.mark.asyncio
async def test_flags_read_as_bool_or_string_and_private_relay(apple):
    claims = await apple_oauth.verify_apple_id_token(
        token(email="x7k2@PrivateRelay.AppleID.com", email_verified=False), NONCE)
    assert claims["email_verified"] is False and claims["is_private_email"] is True
    claims = await apple_oauth.verify_apple_id_token(token(email=None, is_private_email=True), NONCE)
    assert claims["is_private_email"] is True and "email" not in claims


@pytest.mark.asyncio
@pytest.mark.parametrize("bad, nonce, message", [
    (dict(aud="com.autre.app"), NONCE, "autre application"),
    (dict(exp_in=-120), NONCE, "invalide"),
    (dict(), "un-autre-nonce-0123456789", "nonce"),
    (dict(nonce=None), NONCE, "nonce"),
    (dict(), "", "Nonce manquant"),
    (dict(iss="https://accounts.google.com"), NONCE, "Émetteur"),
    (dict(key=_OTHER), NONCE, "invalide"),
    (dict(sub=""), NONCE, "sans identifiant$"),
])
async def test_rejected_tokens(apple, bad, nonce, message):
    with pytest.raises(apple_oauth.AppleAuthError, match=message):
        await apple_oauth.verify_apple_id_token(token(**bad), nonce)


@pytest.mark.asyncio
async def test_unreadable_token_and_bad_kid_never_reach_apple(apple):
    with pytest.raises(apple_oauth.AppleAuthError, match="illisible"):
        await apple_oauth.verify_apple_id_token("pas-un-jeton", NONCE)
    now = int(time.time())
    forged = jwt.encode({"sub": "x", "exp": now + 60}, _pem(_KEY), algorithm="RS256", headers={"kid": ["a"]})
    with pytest.raises(apple_oauth.AppleAuthError, match="identifiant de clé"):
        await apple_oauth.verify_apple_id_token(forged, NONCE)
    with pytest.raises(apple_oauth.AppleAuthError, match="identifiant de clé"):
        await apple_oauth.verify_apple_id_token(token(kid="k" * 101), NONCE)
    assert apple.calls == 0


@pytest.mark.asyncio
async def test_keys_loaded_once_for_two_logins(apple):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    await apple_oauth.verify_apple_id_token(token(sub="autre"), NONCE)
    assert apple.calls == 1


@pytest.mark.asyncio
async def test_unknown_kid_reloads_at_most_once_a_minute(apple, monkeypatch):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    for kid in ("ailleurs", "encore", "toujours"):
        with pytest.raises(apple_oauth.AppleAuthError, match="inconnue"):
            await apple_oauth.verify_apple_id_token(token(kid=kid), NONCE)
    assert apple.calls == 1

    monkeypatch.setattr(apple_oauth, "_last_fetch", time.monotonic() - 61)
    with pytest.raises(apple_oauth.AppleAuthError, match="inconnue"):
        await apple_oauth.verify_apple_id_token(token(kid="ailleurs"), NONCE)
    assert apple.calls == 2
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 2


@pytest.mark.asyncio
async def test_keys_reloaded_after_24_hours(apple, monkeypatch):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    old = time.monotonic() - 24 * 3600 - 1
    monkeypatch.setattr(apple_oauth, "_keys_loaded_at", old)
    monkeypatch.setattr(apple_oauth, "_last_fetch", old)
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 2
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 2


@pytest.mark.asyncio
async def test_cached_key_survives_apple_outage(apple, monkeypatch):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    apple.down = True
    old = time.monotonic() - 24 * 3600 - 1
    monkeypatch.setattr(apple_oauth, "_keys_loaded_at", old)
    monkeypatch.setattr(apple_oauth, "_last_fetch", old)
    claims = await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert claims["sub"] == "000123.abc" and apple.calls == 2
    with pytest.raises(apple_oauth.AppleAuthError, match="inconnue"):
        await apple_oauth.verify_apple_id_token(token(kid="nouvelle"), NONCE)
    assert apple.calls == 2


@pytest.mark.asyncio
async def test_apple_unreachable_on_first_load(apple):
    apple.down = True
    with pytest.raises(apple_oauth.AppleAuthError, match="injoignables"):
        await apple_oauth.verify_apple_id_token(token(), NONCE)
    with pytest.raises(apple_oauth.AppleAuthError, match="injoignables"):
        await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 1


def test_digests():
    assert apple_oauth.nonce_digest("abc") == hashlib.sha256(b"abc").hexdigest()
    assert apple_oauth.token_digest("a.b.c") == hashlib.sha256(b"a.b.c").hexdigest()
    assert apple_oauth.token_digest("a.b.c") != apple_oauth.token_digest("a.b.d")
