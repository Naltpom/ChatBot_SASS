import base64
import hashlib
import secrets
import time
import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
import jwt
from src.core.config import settings
from src.core.security import AUTH_COOKIE_NAME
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


_PUB = _KEY.public_key().public_numbers()


JWKS = {"keys": [{"kty": "RSA", "kid": KID, "use": "sig", "alg": "RS256", "n": _b64(_PUB.n), "e": _b64(_PUB.e)}]}


_TEAM = ec.generate_private_key(ec.SECP256R1())


TEAM_KEY = _pem(_TEAM).decode()


def token(sub="000123.abc", email="ana@t.dev", email_verified=True, aud=BUNDLE, nonce=NONCE,
          iss="https://appleid.apple.com", exp_in=600, kid=KID, key=_KEY, **extra) -> str:
    now = int(time.time())
    # jti : deux jetons émis dans la même seconde restent distincts (chaque jeton ne sert qu'une fois).
    claims = {"iss": iss, "aud": aud, "sub": sub, "iat": now, "exp": now + exp_in, "jti": secrets.token_hex(8),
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


def _browser(**cookies) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("10.0.0.1", 1234)),
                          base_url="http://test", headers={"X-Chapote-App": "cm"})
    for name, value in cookies.items():
        c.cookies.set(name, value)
    return c


async def _apple_login(tok: str, nonce: str = NONCE, name=None, code=None,
                       **cookies) -> tuple[httpx.Response, str | None]:
    body = ({"id_token": tok, "nonce": nonce} | ({"name": name} if name is not None else {})
            | ({"authorization_code": code} if code is not None else {}))
    async with _browser(**cookies) as c:
        r = await c.post("/api/auth/apple", json=body)
        return r, c.cookies.get(AUTH_COOKIE_NAME)
