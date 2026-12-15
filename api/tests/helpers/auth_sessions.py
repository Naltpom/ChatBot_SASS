import httpx
import pyotp
import pytest
import jwt
from starlette.requests import Request
from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    AUTH_COOKIE_NAME,
)
from src.main import app
from src.models.user import User
from src.services import login_alerts
from src.services import twofa_service as tf
from helpers.twofa import _PW, _seed_user, _twofa_local_limits  # noqa: F401  (fixture)


CHROME_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")


FIREFOX_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.1; rv:132.0) Gecko/20100101 Firefox/132.0"


SAFARI_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                 "Version/17.1 Mobile/15E148 Safari/604.1")


EDGE_WIN = CHROME_WIN + " Edg/131.0.0.0"


@pytest.fixture
def db_app(pg_session):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def mails(monkeypatch):
    """E-mails d'alerte capturés (jamais envoyés)."""
    sent: list[dict] = []
    monkeypatch.setattr(login_alerts, "send_account_email",
                        lambda to, subject, body, **kw: sent.append({"to": to, "subject": subject, "body": body, **kw}))
    return sent


def _browser(ua: str = CHROME_WIN, ip: str = "10.0.0.1", app_name: str = "cm") -> httpx.AsyncClient:
    """Un navigateur : son propre jar de cookies, son User-Agent, son adresse."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 1234)), base_url="http://test",
                             headers={"User-Agent": ua, "X-Chapote-App": app_name})


def _claims(client: httpx.AsyncClient) -> dict:
    return jwt.decode(client.cookies.get(AUTH_COOKIE_NAME), settings.JWT_SECRET_KEY,
                      algorithms=[settings.JWT_ALGORITHM])


async def _login(client: httpx.AsyncClient, email: str) -> httpx.Response:
    r = await client.post("/api/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, r.text
    return r


def _request_with(token: str) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"",
                    "headers": [(b"cookie", f"{AUTH_COOKIE_NAME}={token}".encode())]})


async def _totp_user(db, email: str, superadmin: bool = False) -> tuple[User, str]:
    secret = tf.new_totp_secret()
    user = await _seed_user(db, email=email, totp_secret=secret, totp_enabled=True)
    user.is_superadmin = superadmin
    if superadmin:                              # ancien superadmin = admin de chaque app (tests/app_admins.py)
        from app_admins import make_admin
        await make_admin(db, user)
    await db.commit()
    return user, secret


async def _login_2fa(client, email: str, secret: str, remember: bool) -> httpx.Response:
    r = await _login(client, email)
    assert r.json()["twofa_required"] is True
    r = await client.post("/api/auth/2fa/login/totp", json={
        "challenge": r.json()["challenge"], "code": pyotp.TOTP(secret).now(), "remember_device": remember})
    assert r.status_code == 200, r.text
    return r
