"""Sessions révocables et glissantes, appareils de confiance, re-vérification, alerte de nouvelle connexion,
connexion par clé d'accès sans mot de passe (services/auth_sessions.py, services/login_alerts.py,
routers/auth.py, routers/twofa.py). DB réelle : ce sont des requêtes et des révocations persistées."""
import re
from datetime import timedelta
from pathlib import Path

import httpx
import pyotp
import pytest
import jwt
from sqlalchemy import func, select
from starlette.requests import Request
from webauthn.helpers import bytes_to_base64url

from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    AUTH_COOKIE_NAME,
    create_dashboard_token,
    require_superadmin,
    session_has_mfa,
)
from src.core.time import utcnow
from src.main import app
from src.models.auth_session import TrustedDevice, UserSession
from src.models.cm import CmProfile
from src.models.cm_mobile import CmMobileDevice
from src.models.cm_notifications import CmNotification
from src.models.user import User, WebAuthnCredential
from src.services import auth_sessions, login_alerts
from src.services import twofa_service as tf
from src.services.emails_access import access_problem

from test_twofa import _PW, _seed_user, _twofa_local_limits  # noqa: F401  (fixture)

CHROME_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
CHROME_WIN_NEXT = CHROME_WIN.replace("131.0.0.0", "132.0.0.0")
FIREFOX_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.1; rv:132.0) Gecko/20100101 Firefox/132.0"
SAFARI_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                 "Version/17.1 Mobile/15E148 Safari/604.1")
EDGE_WIN = CHROME_WIN + " Edg/131.0.0.0"
CHROME_ANDROID = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0.0.0 Mobile Safari/537.36")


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


async def _sessions(db, user_id: int) -> list[UserSession]:
    return list((await db.execute(select(UserSession).where(UserSession.user_id == user_id)
                                  .order_by(UserSession.id).execution_options(populate_existing=True))).scalars())


def _request_with(token: str) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"",
                    "headers": [(b"cookie", f"{AUTH_COOKIE_NAME}={token}".encode())]})


# ------------------------------------------------------------------ libellés ---

def test_device_labels():
    assert auth_sessions.device_label(CHROME_WIN) == "Chrome · Windows"
    assert auth_sessions.device_label(CHROME_WIN_NEXT) == "Chrome · Windows"   # mise à jour : même appareil
    assert auth_sessions.device_label(EDGE_WIN) == "Edge · Windows"
    assert auth_sessions.device_label(FIREFOX_MAC) == "Firefox · Mac"
    assert auth_sessions.device_label(SAFARI_IPHONE) == "Safari · iPhone"
    assert auth_sessions.device_label(CHROME_ANDROID) == "Chrome · Android"
    assert auth_sessions.device_label("okhttp/4.12.0", "cm-mobile") == "Application"
    assert auth_sessions.device_label("Chapote/12 CFNetwork/1490 Darwin/23.2.0") == "Application · iPhone"
    assert auth_sessions.device_label(None) == "Appareil inconnu"


# ------------------------------------------------------------ cycle de vie ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_login_opens_listed_session_and_logout_revokes_it(db_app, mails):
    db = db_app
    user = await _seed_user(db, email="sess@test.dev")
    async with _browser() as a:
        r = await _login(a, "sess@test.dev")
        raw = next(h for h in r.headers.get_list("set-cookie") if h.startswith(AUTH_COOKIE_NAME))
        # Cookie de 30 jours (session glissante), plus de 24 h.
        assert "Max-Age=2592000" in raw and "httponly" in raw.lower()
        claims = _claims(a)
        assert claims["sid"] and claims["exp"] - claims["iat"] == 30 * 86400 and "mfa" not in claims
        (row,) = await _sessions(db, user.id)
        assert row.sid == claims["sid"] and row.method == "password" and row.app == "cm" and not row.mfa
        assert row.ip_hash and "10.0.0.1" not in row.ip_hash and len(row.ip_hash) == 64
        assert row.expires_at - row.created_at == timedelta(days=90)
        listed = (await a.get("/api/auth/sessions")).json()
        assert [(s["kind"], s["label"], s["current"], s["trusted"]) for s in listed["sessions"]] == [
            ("web", "Chrome · Windows", True, False)]
        token = a.cookies.get(AUTH_COOKIE_NAME)
        assert (await a.post("/api/auth/logout")).status_code == 200
    (row,) = await _sessions(db, user.id)
    assert row.revoked_at is not None
    # Le jeton rejoué après la déconnexion ne vaut plus rien.
    async with _browser() as thief:
        thief.cookies.set(AUTH_COOKIE_NAME, token)
        r = await thief.get("/api/auth/me")
        assert r.status_code == 401 and r.json()["detail"] == "Session expirée : reconnectez-vous."
    assert mails == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_login_in_same_browser_closes_its_previous_session(db_app, mails):
    db = db_app
    user = await _seed_user(db, email="twice@test.dev")
    async with _browser() as a:
        await _login(a, "twice@test.dev")
        await _login(a, "twice@test.dev")
    first, second = await _sessions(db, user.id)
    assert first.revoked_at is not None and second.revoked_at is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_revoke_one_then_all_others_including_phones(db_app, mails):
    db = db_app
    user = await _seed_user(db, email="multi@test.dev")
    async with _browser(CHROME_WIN, "10.0.0.1") as a, _browser(FIREFOX_MAC, "10.0.0.2") as b, \
            _browser(SAFARI_IPHONE, "10.0.0.3") as c, _browser("okhttp/4.12.0", "10.0.0.4", "cm-mobile") as phone:
        for x in (a, b, c):
            await _login(x, "multi@test.dev")
        # Téléphone : jeton de l'app (did) obtenu depuis une session.
        dev = (await a.post("/api/cm/mobile/devices", json={"name": "Pixel 8", "platform": "android"})).json()
        phone.cookies.set(AUTH_COOKIE_NAME, dev["session"])
        assert (await phone.get("/api/auth/me")).status_code == 200
        listed = (await a.get("/api/auth/sessions")).json()["sessions"]
        assert listed[0]["current"] and listed[0]["label"] == "Chrome · Windows"
        assert {(s["kind"], s["label"]) for s in listed} == {
            ("web", "Chrome · Windows"), ("web", "Firefox · Mac"), ("web", "Safari · iPhone"), ("mobile", "Pixel 8")}
        # Déconnecter le Firefox : refusé tout de suite, les autres restent.
        firefox = next(s for s in listed if s["label"] == "Firefox · Mac")
        r = await a.delete(f"/api/auth/sessions/web/{firefox['id']}")
        assert r.json() == {"ok": True, "current": False}
        assert (await b.get("/api/auth/me")).status_code == 401
        assert (await c.get("/api/auth/me")).status_code == 200
        # Une autre personne ne peut pas déconnecter mes appareils.
        await _seed_user(db, email="other@test.dev")
        async with _browser(CHROME_WIN, "10.0.0.9") as o:
            await _login(o, "other@test.dev")
            safari = next(s for s in listed if s["label"] == "Safari · iPhone")
            assert (await o.delete(f"/api/auth/sessions/web/{safari['id']}")).status_code == 404
            assert (await o.delete(f"/api/auth/sessions/mobile/{dev_id(listed)}")).status_code == 404
        # Tous les autres : Safari et le téléphone ; celui-ci reste connecté.
        assert (await a.post("/api/auth/sessions/revoke-others")).json() == {"ok": True, "signed_out": 2}
        assert (await c.get("/api/auth/me")).status_code == 401
        r = await phone.get("/api/auth/me")
        assert r.status_code == 401 and r.json()["detail"] == "Appareil déconnecté : reconnectez-vous."
        assert (await a.get("/api/auth/me")).status_code == 200
        # Se déconnecter soi-même depuis la liste : cookie effacé.
        me = (await a.get("/api/auth/sessions")).json()["sessions"][0]
        r = await a.delete(f"/api/auth/sessions/web/{me['id']}")
        assert r.json()["current"] is True
        assert any(h.startswith(f"{AUTH_COOKIE_NAME}=\"\"") or "Max-Age=0" in h for h in r.headers.get_list("set-cookie"))


def dev_id(listed: list[dict]) -> int:
    return next(s["id"] for s in listed if s["kind"] == "mobile")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_mobile_revocation_refuses_its_session_token_at_once(db_app, mails):
    db = db_app
    user = await _seed_user(db, email="phone@test.dev")
    async with _browser() as a, _browser("okhttp/4.12.0", "10.0.0.4", "cm-mobile") as phone:
        await _login(a, "phone@test.dev")
        dev = (await a.post("/api/cm/mobile/devices", json={"name": "Galaxy"})).json()
        phone.cookies.set(AUTH_COOKIE_NAME, dev["session"])
        assert _claims(phone)["did"] and (await phone.get("/api/auth/me")).status_code == 200
        # Depuis le téléphone : « tous les autres » garde le téléphone, ferme le navigateur.
        listed = (await phone.get("/api/auth/sessions")).json()["sessions"]
        assert [s["kind"] for s in listed if s["current"]] == ["mobile"]
        assert (await phone.post("/api/auth/sessions/revoke-others")).json()["signed_out"] == 1
        assert (await a.get("/api/auth/me")).status_code == 401
        assert (await phone.get("/api/auth/me")).status_code == 200
        # Ancienne route de l'app (DELETE /api/cm/mobile/devices) : même effet immédiat.
        async with _browser(FIREFOX_MAC, "10.0.0.5") as b:
            await _login(b, "phone@test.dev")
            assert (await b.delete(f"/api/cm/mobile/devices/{dev_id(listed)}")).status_code == 200
        assert (await phone.get("/api/auth/me")).status_code == 401
    db.expire_all()
    assert (await db.get(CmMobileDevice, dev_id(listed))).revoked_at is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_password_change_and_reset_sign_out_other_devices(db_app, mails, monkeypatch):
    db = db_app
    from src.routers import auth as auth_router
    monkeypatch.setattr(auth_router, "send_account_email", lambda *a, **k: None)
    user = await _seed_user(db, email="pwd@test.dev")
    async with _browser(CHROME_WIN, "10.0.1.1") as a, _browser(FIREFOX_MAC, "10.0.1.2") as b:
        await _login(a, "pwd@test.dev")
        await _login(b, "pwd@test.dev")
        db.add(TrustedDevice(user_id=user.id, token_hash="x" * 64, expires_at=utcnow() + timedelta(days=3)))
        await db.commit()
        r = await a.post("/api/auth/password", json={"current_password": _PW, "new_password": "Nouveau-mdp-42"})
        assert r.json() == {"changed": True}
        assert (await a.get("/api/auth/me")).status_code == 200
        assert (await b.get("/api/auth/me")).status_code == 401
    db.expire_all()
    assert (await db.execute(select(TrustedDevice))).scalar_one().revoked_at is not None
    # Réinitialisation par e-mail depuis un navigateur sans session : tout est fermé.
    from src.core.security import create_password_reset_token
    await db.refresh(user)
    async with _browser(SAFARI_IPHONE, "10.0.1.3") as c:
        r = await c.post("/api/auth/password/reset",
                         json={"token": create_password_reset_token(user.id, user.hashed_password),
                               "new_password": "Encore-un-mdp-42"})
        assert r.json() == {"changed": True}
    assert all(s.revoked_at is not None for s in await _sessions(db, user.id))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_legacy_token_without_session_stays_valid(db_app):
    db = db_app
    user = await _seed_user(db, email="legacy@test.dev")
    async with _browser() as a:
        a.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))   # jeton d'avant (24 h, sans sid)
        r = await a.get("/api/auth/me")
        assert r.status_code == 200 and not r.headers.get_list("set-cookie")
        assert (await a.get("/api/auth/sessions")).json() == {"sessions": [], "trusted_devices": []}
        assert (await a.post("/api/auth/logout")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sliding_session_renewal_touch_idle_and_absolute_expiry(db_app):
    db = db_app
    user = await _seed_user(db, email="slide@test.dev")
    async with _browser() as a:
        await _login(a, "slide@test.dev")
        sid = _claims(a)["sid"]
        (row,) = await _sessions(db, user.id)
        # Cookie de deux jours : la requête suivante en reçoit un neuf, même session.
        now = utcnow()
        old = jwt.encode({"sub": str(user.id), "scope": "dashboard", "sid": sid, "iat": now - timedelta(days=2),
                          "exp": now + timedelta(days=28)}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        a.cookies.clear()
        a.cookies.set(AUTH_COOKIE_NAME, old)
        row.last_seen_at = now - timedelta(hours=1)
        await db.commit()
        auth_sessions._cache.clear()
        r = await a.get("/api/auth/me")
        assert r.status_code == 200
        raw = next(h for h in r.headers.get_list("set-cookie") if h.startswith(f"{AUTH_COOKIE_NAME}="))
        assert "Max-Age=2592000" in raw
        renewed = jwt.decode(raw.split(";")[0].split("=", 1)[1], settings.JWT_SECRET_KEY,
                             algorithms=[settings.JWT_ALGORITHM])
        assert renewed["sid"] == sid and renewed["iat"] > (now - timedelta(minutes=1)).timestamp()
        a.cookies.clear()
        a.cookies.set(AUTH_COOKIE_NAME, raw.split(";")[0].split("=", 1)[1])
        await db.refresh(row)
        assert row.last_seen_at > now - timedelta(minutes=1)   # activité notée
        # Cookie récent : rien de reposé.
        assert not (await a.get("/api/auth/me")).headers.get_list("set-cookie")
        # 30 jours sans activité : expirée.
        row.last_seen_at = utcnow() - timedelta(days=31)
        await db.commit()
        auth_sessions._cache.clear()
        assert (await a.get("/api/auth/me")).status_code == 401
        # Plafond absolu atteint : expirée même active.
        row.last_seen_at, row.expires_at = utcnow(), utcnow() - timedelta(minutes=1)
        await db.commit()
        auth_sessions._cache.clear()
        assert (await a.get("/api/auth/me")).status_code == 401


# --------------------------------------------------------- appareil de confiance ---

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


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trusted_device_skips_2fa_until_expiry_or_revocation(db_app, mails):
    db = db_app
    user, secret = await _totp_user(db, "trust@test.dev")
    async with _browser() as a:
        r = await _login_2fa(a, "trust@test.dev", secret, remember=True)
        raw = next(h for h in r.headers.get_list("set-cookie") if h.startswith(auth_sessions.TRUSTED_COOKIE))
        low = raw.lower()
        assert "httponly" in low and "path=/api/auth" in low and "samesite=lax" in low and "max-age=1209600" in low
        assert "domain=" not in low                       # limité à l'hôte (cm.chapote.fr)
        dev = (await db.execute(select(TrustedDevice))).scalar_one()
        assert dev.token_hash not in raw and dev.expires_at - dev.created_at == timedelta(days=14)
        assert _claims(a).get("mfa") is True
        await a.post("/api/auth/logout")
        # Même navigateur, même compte : plus de second facteur ; session `trusted`, pas `mfa`.
        r = await _login(a, "trust@test.dev")
        assert r.json()["email"] == "trust@test.dev" and "challenge" not in r.json()
        assert _claims(a).get("trusted") is True and "mfa" not in _claims(a)
        row = (await _sessions(db, user.id))[-1]
        assert row.trusted and not row.mfa and row.trusted_device_id == dev.id
        listed = (await a.get("/api/auth/sessions")).json()
        assert listed["sessions"][0]["trusted"] is True
        assert [(d["id"], d["current"], d["label"]) for d in listed["trusted_devices"]] == [
            (dev.id, True, "Chrome · Windows")]
        # Autre navigateur (pas le cookie) : second facteur demandé.
        async with _browser(FIREFOX_MAC, "10.0.2.2") as b:
            assert (await _login(b, "trust@test.dev")).json()["twofa_required"] is True
        # Expiré : redemandé.
        await a.post("/api/auth/logout")
        dev.expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()
        assert (await _login(a, "trust@test.dev")).json()["twofa_required"] is True
        dev.expires_at = utcnow() + timedelta(days=1)
        await db.commit()
        assert "challenge" not in (await _login(a, "trust@test.dev")).json()
        # Retiré depuis la liste : redemandé.
        assert (await a.delete(f"/api/auth/trusted-devices/{dev.id}")).json() == {"ok": True}
        await a.post("/api/auth/logout")
        assert (await _login(a, "trust@test.dev")).json()["twofa_required"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trust_is_per_account_and_cm_only(db_app, mails):
    db = db_app
    u1, s1 = await _totp_user(db, "t1@test.dev")
    u2, s2 = await _totp_user(db, "t2@test.dev")
    async with _browser() as a:
        await _login_2fa(a, "t1@test.dev", s1, remember=True)
        await a.post("/api/auth/logout")
        await _login_2fa(a, "t2@test.dev", s2, remember=True)
        await a.post("/api/auth/logout")
        # Le cookie garde un jeton par compte : les deux comptes sont de confiance sur ce navigateur.
        assert len(a.cookies.get(auth_sessions.TRUSTED_COOKIE).split(".")) == 2
        assert "challenge" not in (await _login(a, "t1@test.dev")).json()
        await a.post("/api/auth/logout")
        assert "challenge" not in (await _login(a, "t2@test.dev")).json()
    # chapote.fr (sans en-tête cm) : la case est ignorée, aucun cookie de confiance.
    async with _browser(app_name="chapote") as c:
        r = await _login_2fa(c, "t1@test.dev", s1, remember=True)
        assert not any(h.startswith(auth_sessions.TRUSTED_COOKIE) for h in r.headers.get_list("set-cookie"))
    # Sans la case : rien de mémorisé.
    async with _browser(FIREFOX_MAC, "10.0.3.3") as d:
        r = await _login_2fa(d, "t1@test.dev", s1, remember=False)
        assert not any(h.startswith(auth_sessions.TRUSTED_COOKIE) for h in r.headers.get_list("set-cookie"))
    assert (await db.execute(select(func.count()).select_from(TrustedDevice))).scalar_one() == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_superadmin_trusted_session_needs_step_up_for_admin_and_emails(db_app, mails, monkeypatch):
    db = db_app
    user, secret = await _totp_user(db, "boss@test.dev", superadmin=True)
    async with _browser() as a:
        await _login_2fa(a, "boss@test.dev", secret, remember=True)
        await a.post("/api/auth/logout")
        await _login(a, "boss@test.dev")                       # appareil de confiance : sans second facteur
        trusted_token = a.cookies.get(AUTH_COOKIE_NAME)
        sid = _claims(a)["sid"]
        # Session de confiance : pas d'ajout de méthode de vérification (sinon elle franchirait la re-vérification).
        for path in ("/api/auth/2fa/webauthn/register/begin", "/api/auth/2fa/totp/setup"):
            r = await a.post(path)
            assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required", path
        # Re-vérification : même challenge que le login, puis la session COURANTE devient mfa.
        r = await a.post("/api/auth/2fa/step-up")
        assert r.json()["twofa_required"] is True and r.json()["methods"]["totp"] is True
        r = await a.post("/api/auth/2fa/login/totp", json={"challenge": r.json()["challenge"],
                                                            "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 200
        upgraded = _claims(a)
        assert upgraded["sid"] == sid and upgraded["mfa"] is True and "trusted" not in upgraded
        mfa_token = a.cookies.get(AUTH_COOKIE_NAME)
        assert (await a.post("/api/auth/2fa/webauthn/register/begin")).status_code == 200   # après re-vérification
    rows = await _sessions(db, user.id)
    assert rows[-1].mfa and rows[-1].sid == sid and len([r for r in rows if r.revoked_at is None]) == 1
    # Règles de production : admin et emails.chapote.fr refusent la session de confiance, acceptent la mfa.
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "TWOFA_ENFORCE_ADMIN", True)
    with pytest.raises(Exception) as err:
        await require_superadmin(_request_with(trusted_token), user, db)
    assert getattr(err.value, "detail", None) == "twofa_session_required"
    assert await access_problem(db, user, _request_with(trusted_token)) == "twofa_session_required"
    assert not session_has_mfa(_request_with(trusted_token))
    assert await require_superadmin(_request_with(mfa_token), user, db) is user
    assert await access_problem(db, user, _request_with(mfa_token)) is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_step_up_without_second_factor_is_refused(db_app):
    db = db_app
    await _seed_user(db, email="nofa@test.dev")
    async with _browser() as a:
        await _login(a, "nofa@test.dev")
        r = await a.post("/api/auth/2fa/step-up")
        assert r.status_code == 400 and r.json()["detail"] == "twofa_setup_required"


# ------------------------------------------------------- alerte nouvelle connexion ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_login_alert_only_for_unknown_devices(db_app, mails, monkeypatch):
    db = db_app
    from src.routers import auth as auth_router
    monkeypatch.setattr(auth_router, "send_account_email", lambda *a, **k: None)   # e-mail de confirmation
    a = _browser(CHROME_WIN, "10.0.4.1")
    r = await a.post("/api/auth/register", json={"name": "Nina", "email": "nina@test.dev", "password": _PW,
                                                  "account_type": "perso", "invites": [],
                                                  "website": "", "elapsed_ms": 5000})
    assert r.status_code == 200
    assert a.cookies.get(auth_sessions.DEVICE_COOKIE)
    user = (await db.execute(select(User).where(User.email == "nina@test.dev"))).scalar_one()
    # Première connexion après l'inscription, même sur un autre appareil : pas d'alerte.
    async with _browser(SAFARI_IPHONE, "10.0.4.2") as b:
        await _login(b, "nina@test.dev")
    # Navigateur déjà vu (même mis à jour, depuis une autre adresse) : son cookie d'appareil, pas d'alerte.
    device = a.cookies.get(auth_sessions.DEVICE_COOKIE)
    await a.aclose()
    async with _browser(CHROME_WIN_NEXT, "10.0.4.3") as c:
        c.cookies.set(auth_sessions.DEVICE_COOKIE, device)
        await _login(c, "nina@test.dev")
    assert mails == []
    # Même libellé « Chrome · Windows », mais autre machine (autre cookie, autre adresse) : alerte.
    async with _browser(CHROME_WIN, "10.0.4.9") as other:
        await _login(other, "nina@test.dev")
    assert len(mails) == 1
    mails.clear()
    await db.execute(CmNotification.__table__.delete())
    await db.commit()
    # Appareil jamais vu : e-mail + cloche.
    d = _browser(FIREFOX_MAC, "10.0.4.4")
    await _login(d, "nina@test.dev")
    assert len(mails) == 1
    m = mails[0]
    assert m["to"] == ["nina@test.dev"] and m["subject"] == "Nouvelle connexion à Chapote" and m["kind"] == "new_login"
    assert "Firefox · Mac" in m["body"] and "/reglages/securite#appareils" in m["body"] and "heure de Paris" in m["body"]
    notif = (await db.execute(select(CmNotification))).scalar_one()
    assert notif.user_id == user.id and notif.kind == "new_login" and notif.data["link"] == "/reglages/securite#appareils"
    assert notif.data["pref"] == "new_login" and notif.title == "Nouvelle connexion à Chapote" and "Firefox · Mac" in notif.body
    # Revu ensuite (même navigateur) : plus d'alerte. En anglais si la personne a choisi l'anglais.
    await _login(d, "nina@test.dev")
    await d.aclose()
    assert len(mails) == 1
    db.add(CmProfile(user_id=user.id, language="en"))
    await db.commit()
    async with _browser(EDGE_WIN, "10.0.4.6") as f:
        await _login(f, "nina@test.dev")
    assert len(mails) == 2 and mails[1]["subject"] == "New sign-in to Chapote" and mails[1]["lang"] == "en"
    assert "Paris time" in mails[1]["body"] and "Edge · Windows" in mails[1]["body"]
    # L'app : un téléphone déjà enregistré (même avant les sessions) vaut appareil connu ; un autre système, non.
    db.add(CmMobileDevice(user_id=user.id, token_hash="h" * 64, platform="android", last_used_at=utcnow()))
    await db.commit()
    async with _browser("okhttp/4.12.0 (Linux; Android 14)", "10.0.4.7", app_name="cm-mobile") as g:
        await _login(g, "nina@test.dev")
    assert len(mails) == 2
    async with _browser("Expo/1017 CFNetwork/1490 Darwin/23.2.0", "10.0.4.8", app_name="cm-mobile") as h:
        await _login(h, "nina@test.dev")
    assert len(mails) == 3


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_login_alert_follows_notification_settings(db_app, mails, monkeypatch):
    """L'alerte passe par les réglages de notifications : téléphone (même pendant une visite du site) et
    navigateur réglables ; l'e-mail détaillé et la cloche toujours (impossible à couper), jamais un second
    e-mail générique ; une seule alerte par connexion."""
    import json

    from src.services import cm_notif_email, cm_notif_prefs, cm_push
    db = db_app
    generic: list = []
    monkeypatch.setattr(cm_notif_email, "send_account_email", lambda *a, **k: generic.append(a))
    expo: list = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        expo.extend(body)
        return httpx.Response(200, json={"data": [{"status": "ok"} for _ in body]})
    monkeypatch.setattr(cm_push, "_transport", httpx.MockTransport(handler))
    user = await _seed_user(db, email="pia@test.dev")
    # Compte antérieur aux sessions, passé la période d'apprentissage de ses appareils (14 jours).
    db.add(UserSession(user_id=user.id, sid="old", created_at=utcnow() - timedelta(days=20),
                       last_seen_at=utcnow() - timedelta(days=3), expires_at=utcnow() + timedelta(days=80),
                       user_agent=SAFARI_IPHONE, app="cm", method="password"))
    db.add(CmMobileDevice(user_id=user.id, token_hash="p" * 64, platform="android",
                          push_token="ExponentPushToken[pppppppppppp]", last_used_at=utcnow()))
    db.add(CmProfile(user_id=user.id, web_seen_at=utcnow()))      # sur le site en ce moment : téléphone quand même
    await db.commit()
    async with _browser(FIREFOX_MAC, "10.0.5.1") as a:
        await _login(a, "pia@test.dev")
    assert len(mails) == 1 and generic == []
    assert [m["title"] for m in expo] == ["Nouvelle connexion à Chapote"] and expo[0]["data"]["type"] == "new_login"
    # L'e-mail ne se coupe pas ; le téléphone, si.
    prefs = await cm_notif_prefs.prefs_of(db, user.id)
    with pytest.raises(cm_notif_prefs.PrefsError):
        prefs.set_channel("new_login", "email", False)
    prefs.set_channel("new_login", "phone", False)
    await cm_notif_prefs.save_prefs(db, user.id, prefs)
    await db.commit()
    async with _browser(EDGE_WIN, "10.0.5.2") as b:
        await _login(b, "pia@test.dev")
    assert len(mails) == 2 and len(expo) == 1 and generic == []
    rows = (await db.execute(select(CmNotification).where(CmNotification.user_id == user.id))).scalars().all()
    assert len(rows) == 2 and all(r.kind == "new_login" for r in rows)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_alert_when_a_trusted_device_opens_the_session(db_app, mails):
    db = db_app
    user, secret = await _totp_user(db, "calm@test.dev")
    db.add(UserSession(user_id=user.id, sid="old", created_at=utcnow() - timedelta(days=20),
                       last_seen_at=utcnow() - timedelta(days=3), expires_at=utcnow() + timedelta(days=80),
                       user_agent=SAFARI_IPHONE, app="cm", method="password"))
    await db.commit()
    async with _browser() as a:
        await _login_2fa(a, "calm@test.dev", secret, remember=True)    # nouveau navigateur : alerte
        assert len(mails) == 1
        await a.post("/api/auth/logout")
        # Historique sans ce navigateur : seule la confiance de l'appareil évite l'alerte.
        for row in await _sessions(db, user.id):
            row.user_agent = SAFARI_IPHONE
        await db.commit()
        await _login(a, "calm@test.dev")                               # appareil de confiance : jamais d'alerte
    assert len(mails) == 1


# ------------------------------------------------- clés d'accès (cm.chapote.fr) ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_passwordless_passkey_login_opens_mfa_session(db_app, mails, monkeypatch):
    db = db_app
    seen: dict = {}

    def _verify(*args, **kw):
        seen.update(kw)
        return 9

    monkeypatch.setattr(tf, "verify_authentication", _verify)
    user = await _seed_user(db, email="pk@test.dev")
    cred_id = bytes_to_base64url(b"\x0a\x0b\x0c")
    db.add(WebAuthnCredential(user_id=user.id, credential_id=cred_id, public_key=bytes_to_base64url(b"\x01"),
                              sign_count=3, name="Windows Hello"))
    await db.commit()
    async with _browser() as a:
        begin = (await a.post("/api/auth/2fa/passkey/begin")).json()
        assert '"userVerification": "required"' in begin["options"] and '"allowCredentials": []' in begin["options"]
        body = {"ceremony": begin["ceremony"], "credential": {"id": cred_id}}
        r = await a.post("/api/auth/2fa/passkey/complete", json=body)
        assert r.status_code == 200 and r.json()["email"] == "pk@test.dev"
        assert seen["require_user_verification"] is True and _claims(a)["mfa"] is True
        # Défi à usage unique ; clé inconnue refusée.
        assert (await a.post("/api/auth/2fa/passkey/complete", json=body)).status_code == 401
        other = (await a.post("/api/auth/2fa/passkey/begin")).json()
        r = await a.post("/api/auth/2fa/passkey/complete",
                         json={"ceremony": other["ceremony"], "credential": {"id": "inconnue"}})
        assert r.status_code == 401 and r.json()["detail"] == "Clé d'accès non reconnue."
    row = (await _sessions(db, user.id))[-1]
    assert row.method == "passkey" and row.mfa
    db.expire_all()
    cred = (await db.execute(select(WebAuthnCredential))).scalar_one()
    assert cred.sign_count == 9 and cred.last_used_at is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_first_passkey_on_site_gives_recovery_codes(db_app, monkeypatch):
    db = db_app
    user = await _seed_user(db, email="pkreg@test.dev")
    ids = iter([bytes_to_base64url(b"\x01\x02\x03"), bytes_to_base64url(b"\x04\x05\x06")])
    monkeypatch.setattr(tf, "verify_registration", lambda *a, **k: (next(ids), "pub", 0))
    async with _browser() as a:
        await _login(a, "pkreg@test.dev")
        for expect_codes in (True, False):
            assert (await a.post("/api/auth/2fa/webauthn/register/begin")).status_code == 200
            r = await a.post("/api/auth/2fa/webauthn/register/complete", json={"name": "PC", "credential": {}})
            assert r.status_code == 200, r.text
            assert (len(r.json()["recovery_codes"]) == 10) if expect_codes else r.json()["recovery_codes"] is None
    await db.refresh(user)
    assert len(user.twofa_recovery) == 10


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_recovery_codes_regenerated_with_a_passkey(db_app, mails, monkeypatch):
    """Compte protégé par clé d'accès seulement (pas d'application d'authentification) : la clé remplace le code à
    6 chiffres pour refaire les codes de secours. Défi limité aux clés du compte, à usage unique."""
    db = db_app
    monkeypatch.setattr(tf, "verify_authentication", lambda *a, **k: 5)
    user = await _seed_user(db, email="pkcodes@test.dev")
    other = await _seed_user(db, email="pkother@test.dev")
    mine, theirs = bytes_to_base64url(b"\x21\x22"), bytes_to_base64url(b"\x31\x32")
    db.add_all([WebAuthnCredential(user_id=user.id, credential_id=mine, public_key="pub", sign_count=0, name="PC"),
                WebAuthnCredential(user_id=other.id, credential_id=theirs, public_key="pub", sign_count=0, name="PC")])
    user.twofa_recovery = ["vieux"]
    await db.commit()
    async with _browser() as a:
        begin = (await a.post("/api/auth/2fa/passkey/begin")).json()
        assert (await a.post("/api/auth/2fa/passkey/complete",
                             json={"ceremony": begin["ceremony"], "credential": {"id": mine}})).status_code == 200
        # Complete sans begin : refusé.
        r = await a.post("/api/auth/2fa/recovery/regenerate/passkey/complete", json={"credential": {"id": mine}})
        assert r.status_code == 400
        begin = (await a.post("/api/auth/2fa/recovery/regenerate/passkey/begin")).json()
        assert mine in begin["options"] and theirs not in begin["options"]
        # La clé d'un autre compte ne vaut pas, et le défi est consommé.
        r = await a.post("/api/auth/2fa/recovery/regenerate/passkey/complete", json={"credential": {"id": theirs}})
        assert r.status_code == 400
        r = await a.post("/api/auth/2fa/recovery/regenerate/passkey/complete", json={"credential": {"id": mine}})
        assert r.status_code == 400
        assert (await a.post("/api/auth/2fa/recovery/regenerate/passkey/begin")).status_code == 200
        r = await a.post("/api/auth/2fa/recovery/regenerate/passkey/complete", json={"credential": {"id": mine}})
        assert r.status_code == 200, r.text
        assert len(r.json()["recovery_codes"]) == 10
    await db.refresh(user)
    assert len(user.twofa_recovery) == 10 and "vieux" not in user.twofa_recovery
    # Sans clé d'accès : rien à proposer.
    async with _browser() as c:
        nobody = await _seed_user(db, email="nokey@test.dev")
        assert nobody.id
        await _login(c, "nokey@test.dev")
        assert (await c.post("/api/auth/2fa/recovery/regenerate/passkey/begin")).status_code == 400


def test_cm_nginx_exposes_the_auth_routes_of_the_cm_front():
    """Routes que le site cm et l'app mobile appellent : relayées par le nginx de cm.chapote.fr."""
    conf = (Path(__file__).resolve().parents[2] / "cm/nginx.conf").read_text()
    rx = re.compile(re.search(r"location ~ (\^/api/auth/\S+) \{", conf).group(1))
    for path in ("/api/auth/sessions", "/api/auth/sessions/revoke-others", "/api/auth/sessions/web/12",
                 "/api/auth/sessions/mobile/3", "/api/auth/trusted-devices/4", "/api/auth/2fa/step-up",
                 "/api/auth/2fa/passkey/begin", "/api/auth/2fa/passkey/complete",
                 "/api/auth/2fa/webauthn/register/begin", "/api/auth/2fa/webauthn/register/complete",
                 "/api/auth/2fa/login/webauthn/begin", "/api/auth/2fa/login/webauthn/complete",
                 "/api/auth/password/reset", "/api/auth/login", "/api/auth/2fa/login/totp",
                 "/api/auth/2fa/recovery/regenerate/passkey/begin", "/api/auth/2fa/recovery/regenerate/passkey/complete",
                 "/api/auth/google", "/api/auth/apple", "/api/auth/register", "/api/auth/verify-email/request",
                 "/api/auth/verify-email/confirm"):
        assert rx.match(path), path
    for closed in ("/api/auth/dev-login", "/api/auth/sessions/web/x", "/api/auth/verify-email/confirm/x",
                   "/api/auth/apple/x"):
        assert not rx.match(closed), closed


# ------------------------------------------------------------ comptes de test ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_seed_test_accounts_dev_only_and_idempotent(pg_engine, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from scripts import seed_test_accounts as seed
    from src.core.security import verify_password

    monkeypatch.setattr(seed, "AsyncSessionLocal", async_sessionmaker(pg_engine, class_=AsyncSession,
                                                                       expire_on_commit=False))
    monkeypatch.setattr(settings, "ENV", "production")
    with pytest.raises(SystemExit):
        await seed.seed("chapote-test")
    monkeypatch.setattr(settings, "ENV", "dev")
    assert {state for _, state in await seed.seed("chapote-test")} == {"créé"}
    async with seed.AsyncSessionLocal() as db:
        solo = (await db.execute(select(User).where(User.email == "cm-solo@example.com"))).scalar_one()
        # Remis à zéro au passage suivant : la 2FA activée entre-temps est coupée.
        solo.totp_enabled, solo.twofa_recovery = True, ["h"]
        await db.commit()
    assert {state for _, state in await seed.seed("autre-mot-de-passe")} == {"remis à zéro"}
    async with seed.AsyncSessionLocal() as db:
        users = (await db.execute(select(User).where(User.email.like("cm-%@example.com")))).scalars().all()
        assert len(users) == len(seed.ACCOUNTS)
        assert all(not u.totp_enabled and not u.twofa_recovery and not u.is_superadmin for u in users)
        assert all(verify_password("autre-mot-de-passe", u.hashed_password) for u in users)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_english_client_keeps_every_cookie_of_the_response(db_app, mails):
    """Réponse traduite en anglais (middleware translate_response) : les en-têtes Set-Cookie multiples (session +
    appareil de confiance) sont tous gardés, sinon « C'est mon appareil » en anglais ne connecterait personne."""
    db = db_app
    _, secret = await _totp_user(db, "en-trust@test.dev")
    async with _browser() as a:
        a.headers["X-Chapote-Lang"] = "en"
        r = await _login_2fa(a, "en-trust@test.dev", secret, remember=True)
        names = [h.split("=", 1)[0] for h in r.headers.get_list("set-cookie")]
        assert AUTH_COOKIE_NAME in names and auth_sessions.TRUSTED_COOKIE in names
        assert (await a.get("/api/auth/me")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_password_reset_revokes_plugin_and_mcp_grants(db_app, mails, monkeypatch):
    from src.core.security import create_password_reset_token
    from src.models.emails import McpOAuthClient, McpOAuthToken
    from src.models.oauth import OAuthToken
    from src.routers import auth as auth_router
    monkeypatch.setattr(auth_router, "send_account_email", lambda *a, **k: None)
    db = db_app
    user = await _seed_user(db, email="grants@test.dev")
    client = McpOAuthClient(client_id="client-g", redirect_uris=[])
    db.add(client)
    await db.flush()
    db.add_all([
        McpOAuthToken(client_pk=client.id, user_id=user.id, family_id="f-g", access_hash="b" * 64,
                      access_expires_at=utcnow() + timedelta(hours=1)),
        OAuthToken(user_id=user.id, client_id="chapote_wp", refresh_token_hash="c" * 64,
                   expires_at=utcnow() + timedelta(days=90)),
    ])
    await db.commit()
    async with _browser() as c:
        r = await c.post("/api/auth/password/reset",
                         json={"token": create_password_reset_token(user.id, user.hashed_password),
                               "new_password": "Encore-un-mdp-42"})
        assert r.json() == {"changed": True}
    db.expire_all()
    assert (await db.execute(select(McpOAuthToken))).scalar_one().revoked_at is not None
    assert (await db.execute(select(OAuthToken))).scalar_one().is_revoked is True
