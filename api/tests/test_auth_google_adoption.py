"""Connexion Google à un compte à mot de passe dont l'adresse n'a jamais été prouvée (POST /api/auth/google,
services/auth_service.adopt_sso_account) : l'auteur du compte, peut-être un tiers, perd tous ses accès (mot de
passe, double authentification, clés, sessions, appareils) et le titulaire entre sans défi. DB réelle : révocations
et suppressions persistées."""
import hashlib
from datetime import timedelta

import httpx
import pyotp
import pytest
import jwt
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, hash_password, verify_password
from src.core.time import utcnow
from src.main import app
from src.models.auth_session import TrustedDevice, UserSession
from src.models.cm_mobile import CmBiometricKey, CmMobileDevice
from src.models.user import Invitation, Membership, Organization, User, WebAuthnCredential
from src.services import login_alerts
from src.services.auth_sessions import TRUSTED_COOKIE
from src.services.crypto import encrypt_secret

EMAIL = "victime@t.dev"
SQUATTER_PW = "Sq4tt3rSecret!42"


@pytest.fixture
def db_app(pg_session):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture(autouse=True)
def _local_limits(monkeypatch):
    """Limiteurs en mémoire (pas de Redis), vidés avant et après chaque test : les identifiants et l'adresse du
    client se répètent d'un test à l'autre."""
    from src.services import rate_limit as rl

    monkeypatch.setattr(settings, "REDIS_URL", None, raising=False)

    def _clear():
        for obj in vars(rl).values():
            mem = getattr(obj, "_memory", None)
            if mem is None:
                continue
            for attr in ("_events", "_seen", "_counts"):
                if hasattr(mem, attr):
                    getattr(mem, attr).clear()

    _clear()
    yield
    _clear()


@pytest.fixture(autouse=True)
def google(monkeypatch):
    """Jeton Google accepté pour EMAIL, sans photo ni e-mail d'alerte envoyé."""
    from src.routers import auth as auth_router
    from src.services import avatar

    async def _claims(_credential):
        return {"email": EMAIL, "name": "Victime", "picture": None}

    async def _no_avatar(_url):
        return None

    monkeypatch.setattr(auth_router, "verify_google_id_token", _claims)
    monkeypatch.setattr(avatar, "fetch_and_store_avatar", _no_avatar)
    monkeypatch.setattr(login_alerts, "send_account_email", lambda *a, **kw: None)


def _browser(ip: str) -> httpx.AsyncClient:
    """Un navigateur : son propre jar de cookies et son adresse."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 1234)), base_url="http://test",
                             headers={"X-Chapote-App": "cm"})


async def _squatted_account(db, *, with_factors: bool = False, email_verified: bool = False) -> User:
    """Compte local créé avec l'adresse de la victime et le mot de passe du tiers, adresse jamais prouvée sauf
    `email_verified`."""
    user = User(email=EMAIL, name="Tiers", hashed_password=hash_password(SQUATTER_PW), is_active=True,
                auth_source="local", email_verified=email_verified)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    if with_factors:
        await _add_factors(db, user)
    return user


async def _add_factors(db, user: User) -> None:
    """TOTP avec codes de secours, une clé d'accès et une clé biométrique de l'app."""
    user.totp_enabled = True
    user.totp_secret = encrypt_secret(pyotp.random_base32())
    user.twofa_recovery = ["hash-de-secours"]
    db.add_all([
        WebAuthnCredential(user_id=user.id, credential_id="cle-du-tiers", public_key="pub", sign_count=0,
                           name="PC du tiers"),
        CmBiometricKey(user_id=user.id, name="Téléphone du tiers", secret_hash="b" * 64),
    ])
    await db.commit()
    await db.refresh(user)


async def _squatter_session(email: str = EMAIL) -> str:
    """Le tiers se connecte par mot de passe ; renvoie son cookie de session."""
    async with _browser("10.0.0.66") as squatter:
        r = await squatter.post("/api/auth/login", json={"email": email, "password": SQUATTER_PW})
        assert r.status_code == 200, r.text
        assert (await squatter.get("/api/auth/me")).status_code == 200
        return squatter.cookies.get(AUTH_COOKIE_NAME)


async def _me_status(cookie: str) -> int:
    async with _browser("10.0.0.99") as c:
        c.cookies.set(AUTH_COOKIE_NAME, cookie)
        return (await c.get("/api/auth/me")).status_code


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_adoption_closes_the_squatter_session(db_app):
    db = db_app
    user = await _squatted_account(db)
    squatter_cookie = await _squatter_session()

    async with _browser("10.0.0.1") as victim:
        r = await victim.post("/api/auth/google", json={"credential": "jeton"})
        assert r.status_code == 200, r.text
        assert r.json()["id"] == user.id
        assert victim.cookies.get(AUTH_COOKIE_NAME)

    assert await _me_status(squatter_cookie) == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_adoption_wipes_factors_posed_without_a_proven_address(db_app):
    db = db_app
    user = await _squatted_account(db, with_factors=True)
    user_id = user.id

    async with _browser("10.0.0.1") as victim:
        r = await victim.post("/api/auth/google", json={"credential": "jeton"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert "challenge" not in body and body["id"] == user_id
        assert victim.cookies.get(AUTH_COOKIE_NAME)

    db.expire_all()
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    assert user.totp_enabled is False
    assert user.totp_secret is None and user.twofa_recovery is None
    assert user.email_verified is True and user.auth_source == "google"
    creds = (await db.execute(select(WebAuthnCredential).where(WebAuthnCredential.user_id == user_id))).scalars().all()
    assert creds == []
    key = (await db.execute(select(CmBiometricKey).where(CmBiometricKey.user_id == user_id))).scalar_one()
    assert key.revoked_at is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_adoption_leaves_only_the_new_session(db_app):
    db = db_app
    user = await _squatted_account(db)
    user_id = user.id
    squatter_cookie = await _squatter_session()
    db.add_all([
        CmMobileDevice(user_id=user_id, token_hash="m" * 64, platform="android", last_used_at=utcnow()),
        TrustedDevice(user_id=user_id, token_hash="t" * 64, expires_at=utcnow() + timedelta(days=3)),
    ])
    await db.commit()
    before = {s.sid for s in (await db.execute(select(UserSession).where(UserSession.user_id == user_id))).scalars()}
    assert before

    async with _browser("10.0.0.1") as victim:
        r = await victim.post("/api/auth/google", json={"credential": "jeton"})
        assert r.status_code == 200, r.text
        victim_cookie = victim.cookies.get(AUTH_COOKIE_NAME)

    async with _browser("10.0.0.66") as squatter:
        r = await squatter.post("/api/auth/login", json={"email": EMAIL, "password": SQUATTER_PW})
        assert r.status_code == 401, r.text

    db.expire_all()
    devices = (await db.execute(select(CmMobileDevice).where(CmMobileDevice.user_id == user_id))).scalars().all()
    trusted = (await db.execute(select(TrustedDevice).where(TrustedDevice.user_id == user_id))).scalars().all()
    assert devices and all(d.revoked_at is not None for d in devices)
    assert trusted and all(t.revoked_at is not None for t in trusted)
    sessions = (await db.execute(select(UserSession).where(UserSession.user_id == user_id))).scalars().all()
    assert all(s.revoked_at is not None for s in sessions if s.sid in before)
    active = [s for s in sessions if s.revoked_at is None]
    assert len(active) == 1 and active[0].sid not in before
    victim_sid = jwt.decode(victim_cookie, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])["sid"]
    assert active[0].sid == victim_sid

    assert await _me_status(victim_cookie) == 200
    assert await _me_status(squatter_cookie) == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_adoption_turns_pending_invitations_into_memberships(db_app):
    db = db_app
    org_id = await _team_inviting(db)
    user = await _squatted_account(db)
    user_id = user.id

    async with _browser("10.0.0.1") as victim:
        r = await victim.post("/api/auth/google", json={"credential": "jeton"})
        assert r.status_code == 200, r.text

    db.expire_all()
    memberships = (await db.execute(select(Membership).where(Membership.user_id == user_id))).scalars().all()
    assert [(m.organization_id, m.role) for m in memberships] == [(org_id, "admin")]
    assert (await db.execute(select(Invitation).where(Invitation.email == EMAIL))).scalars().all() == []


async def _team_inviting(db) -> int:
    """Équipe d'un autre compte avec une invitation en attente pour EMAIL ; renvoie son id."""
    owner = User(email="proprio@t.dev", name="Proprio", hashed_password=hash_password("x"), is_active=True,
                 email_verified=True)
    db.add(owner)
    await db.flush()
    org = Organization(name="Équipe", owner_user_id=owner.id)
    db.add(org)
    await db.flush()
    db.add(Invitation(organization_id=org.id, email=EMAIL, role="admin"))
    await db.commit()
    return org.id


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_adoption_with_invitation_and_membership_for_the_same_team(db_app):
    db = db_app
    user = await _squatted_account(db)
    user_id = user.id
    org_id = await _team_inviting(db)
    db.add(Membership(user_id=user_id, organization_id=org_id, role="member", permissions={}))
    await db.commit()

    async with _browser("10.0.0.1") as victim:
        r = await victim.post("/api/auth/google", json={"credential": "jeton"})
        assert r.status_code == 200, r.text

    db.expire_all()
    memberships = (await db.execute(select(Membership).where(Membership.user_id == user_id))).scalars().all()
    assert [(m.organization_id, m.role) for m in memberships] == [(org_id, "member")]
    assert (await db.execute(select(Invitation).where(Invitation.email == EMAIL))).scalars().all() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_adoption_from_the_squatter_browser_keeps_nothing_of_it(db_app):
    db = db_app
    user = await _squatted_account(db)
    user_id = user.id
    trust_token = "jeton-de-confiance-du-navigateur-du-tiers"
    trust_hash = hashlib.sha256(trust_token.encode()).hexdigest()
    db.add(TrustedDevice(user_id=user_id, token_hash=trust_hash, expires_at=utcnow() + timedelta(days=3)))
    await db.commit()

    async with _browser("10.0.0.66") as browser:
        r = await browser.post("/api/auth/login", json={"email": EMAIL, "password": SQUATTER_PW})
        assert r.status_code == 200, r.text
        squatter_cookie = browser.cookies.get(AUTH_COOKIE_NAME)
        assert squatter_cookie
        browser.cookies.set(TRUSTED_COOKIE, trust_token)

        r = await browser.post("/api/auth/google", json={"credential": "jeton"})
        assert r.status_code == 200, r.text
        new_cookie = browser.cookies.get(AUTH_COOKIE_NAME)
        assert new_cookie and new_cookie != squatter_cookie

    assert await _me_status(squatter_cookie) == 401
    assert await _me_status(new_cookie) == 200

    db.expire_all()
    active = (await db.execute(select(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)))).scalars().all()
    new_sid = jwt.decode(new_cookie, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])["sid"]
    assert [s.sid for s in active] == [new_sid]
    trusted = (await db.execute(select(TrustedDevice).where(
        TrustedDevice.token_hash == trust_hash))).scalar_one()
    assert trusted.revoked_at is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_on_a_verified_account_keeps_factors_and_sessions(db_app):
    db = db_app
    user = await _squatted_account(db, email_verified=True)
    user_id = user.id
    session_cookie = await _squatter_session()
    await _add_factors(db, user)
    totp_secret, recovery = user.totp_secret, user.twofa_recovery

    async with _browser("10.0.0.1") as caller:
        r = await caller.post("/api/auth/google", json={"credential": "jeton"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["twofa_required"] is True and body.get("challenge")
        assert caller.cookies.get(AUTH_COOKIE_NAME) is None

    db.expire_all()
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    assert user.totp_enabled is True
    assert user.totp_secret == totp_secret and user.twofa_recovery == recovery
    assert user.auth_source == "google"
    assert not verify_password(SQUATTER_PW, user.hashed_password)
    creds = (await db.execute(select(WebAuthnCredential).where(WebAuthnCredential.user_id == user_id))).scalars().all()
    assert len(creds) == 1
    key = (await db.execute(select(CmBiometricKey).where(CmBiometricKey.user_id == user_id))).scalar_one()
    assert key.revoked_at is None

    assert await _me_status(session_cookie) == 200
