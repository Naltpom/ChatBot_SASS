"""« Supprimer mon compte » : revérification avant toute suppression (services/account_deletion.py). Mot de passe,
connexion Google ou Apple de moins de 15 minutes (navigateur et téléphone), second facteur d'une session ouverte par un
appareil de confiance. DB réelle."""
import secrets
from datetime import timedelta

import pyotp
import pytest
from sqlalchemy import update

from src.core.security import AUTH_COOKIE_NAME
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity
from src.models.auth_session import UserSession
from src.models.cm_mobile import CmMobileDevice
from src.models.user import User
from src.services import auth_sessions

from deletion_helpers import _assert_open, _code, _delete, _fresh, _phone, apple_revoke, google  # noqa: F401
from helpers.auth_apple import _apple_login, apple, configured, token as apple_token  # noqa: F401  (fixtures)
from helpers.auth_sessions import _browser, _claims, _login, _totp_user, db_app, mails  # noqa: F401
from helpers.auth_stepup_guards import _trusted_only
from helpers.twofa import _PW, _seed_user, _twofa_local_limits  # noqa: F401  (fixture)


# ------------------------------------------------------------------ CA2 ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_wrong_or_missing_password_changes_nothing_and_is_rate_limited(db_app, mails):
    db = db_app
    user = await _seed_user(db, email="bob@test.dev")
    async with _browser() as a:
        await _login(a, "bob@test.dev")
        for attempt in (await _delete(a, "pas-le-bon"), await _delete(a), await _delete(a, "")):
            assert attempt.status_code == 403 and _code(attempt) == "reauth_failed"
            assert attempt.json()["detail"]["message"] == "Mot de passe incorrect."
        await _assert_open(db, user.id)
        assert (await a.get("/api/auth/me")).status_code == 200
        statuses = [(await _delete(a, "pas-le-bon")).status_code for _ in range(8)]
        assert statuses[-1] == 429 and set(statuses) <= {403, 429}
        r = await _delete(a, _PW)
        assert r.status_code == 429
    await _assert_open(db, user.id)


# ------------------------------------------------------------------ CA3 ---

async def _age_session(db, client, minutes: int) -> None:
    sid = _claims(client)["sid"]
    await db.execute(update(UserSession).where(UserSession.sid == sid)
                     .values(created_at=utcnow() - timedelta(minutes=minutes)))
    await db.commit()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_account_needs_a_login_less_than_15_minutes_old(db_app, mails, google, apple_revoke):
    db = db_app
    user = User(email="gaby@test.dev", name="Gaby", hashed_password="x", auth_source="google", email_verified=True)
    db.add(user)
    await db.commit()
    async with _browser() as a:
        assert (await a.post("/api/auth/google", json={"credential": "gaby@test.dev"})).status_code == 200
        await _age_session(db, a, 16)
        r = await _delete(a)
        assert r.status_code == 403 and _code(r) == "reauth_required"
        assert r.json()["detail"]["message"] == (
            "Pour confirmer, déconnectez-vous puis reconnectez-vous, et recommencez dans les 15 minutes.")
        await _assert_open(db, user.id)
        # Session ouverte par le lien de l'app vers le navigateur : pas une connexion.
        row = UserSession(user_id=user.id, sid=secrets.token_urlsafe(16), created_at=utcnow(), last_seen_at=utcnow(),
                          expires_at=utcnow() + timedelta(hours=1), method="mobile_link", app="cm")
        db.add(row)
        await db.commit()
        async with _browser() as linked:
            linked.cookies.set(AUTH_COOKIE_NAME, auth_sessions._token_for(row)[0])
            r = await _delete(linked)
            assert r.status_code == 403 and _code(r) == "reauth_required"
        await _age_session(db, a, 14)
        r = await _delete(a)
        assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False


async def _age_login_and_phone(db, user_id: int, login_minutes: int, phone_minutes: int) -> None:
    await db.execute(update(UserSession).where(UserSession.user_id == user_id)
                     .values(created_at=utcnow() - timedelta(minutes=login_minutes)))
    await db.execute(update(CmMobileDevice).where(CmMobileDevice.user_id == user_id)
                     .values(created_at=utcnow() - timedelta(minutes=phone_minutes)))
    await db.commit()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_new_phone_does_not_make_an_old_login_recent(db_app, mails, google, apple_revoke):
    db = db_app
    user = User(email="hugo@test.dev", name="Hugo", hashed_password="x", auth_source="google", email_verified=True)
    db.add(user)
    await db.commit()
    async with _browser() as a:
        assert (await a.post("/api/auth/google", json={"credential": "hugo@test.dev"})).status_code == 200
        await _age_session(db, a, 16)
        _, phone = await _phone(a, db)
        async with phone:
            assert (await phone.get("/api/auth/me")).status_code == 200
            r = await _delete(phone)
            assert r.status_code == 403 and _code(r) == "reauth_required", r.text
    await _assert_open(db, user.id)
    assert apple_revoke.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_phone_link_session_before_the_phone_is_not_a_login(db_app, mails, google, apple_revoke):
    db = db_app
    user = User(email="ines@test.dev", name="Ines", hashed_password="x", auth_source="google", email_verified=True)
    db.add(user)
    await db.commit()
    async with _browser() as a:
        assert (await a.post("/api/auth/google", json={"credential": "ines@test.dev"})).status_code == 200
        await _age_session(db, a, 16)
        link = UserSession(user_id=user.id, sid=secrets.token_urlsafe(16), created_at=utcnow() - timedelta(minutes=1),
                           last_seen_at=utcnow(), expires_at=utcnow() + timedelta(hours=1), method="mobile_link",
                           app="cm")
        db.add(link)
        await db.commit()
        _, phone = await _phone(a, db)
        async with phone:
            r = await _delete(phone)
            assert r.status_code == 403 and _code(r) == "reauth_required", r.text
            await _assert_open(db, user.id)
            # Même session vue comme une vraie connexion : c'est bien son `method` qui l'écartait.
            await db.execute(update(UserSession).where(UserSession.id == link.id).values(method="google"))
            await db.commit()
            r = await _delete(phone)
            assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False
    assert apple_revoke.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apple_account_on_the_phone_right_after_signing_in_in_the_app(db_app, mails, apple, apple_revoke):
    db = db_app
    user = User(email="alix@test.dev", name="Alix", hashed_password="x", auth_source="apple", email_verified=True)
    db.add(user)
    await db.flush()
    db.add(AppleIdentity(user_id=user.id, sub="s-alix", email="alix@test.dev", is_private_email=False))
    await db.commit()
    r, cookie = await _apple_login(apple_token(sub="s-alix", email="alix@test.dev"))
    assert r.status_code == 200, r.text
    async with _browser() as a:
        a.cookies.set(AUTH_COOKIE_NAME, cookie)
        _, phone = await _phone(a, db)
        # Comme finishCookieLogin de mobile/src/lib/auth.ts : le cookie de la connexion est rendu aussitôt.
        assert (await a.post("/api/auth/logout")).status_code == 200
        async with phone:
            await _age_login_and_phone(db, user.id, login_minutes=17, phone_minutes=16)
            r = await _delete(phone)
            assert r.status_code == 403 and _code(r) == "reauth_required"
            await _assert_open(db, user.id)
            await _age_login_and_phone(db, user.id, login_minutes=3, phone_minutes=2)
            r = await _delete(phone)
            assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False


# ------------------------------------------------------------------ CA4 ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trusted_device_session_needs_the_second_factor_first(db_app, mails):
    db = db_app
    user, secret = await _totp_user(db, "tess@test.dev")
    async with _browser() as a:
        await _trusted_only(a, "tess@test.dev", secret)
        r = await _delete(a, _PW)
        assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required"
        await _assert_open(db, user.id)
        r = await a.post("/api/auth/2fa/step-up")
        r = await a.post("/api/auth/2fa/login/totp", json={"challenge": r.json()["challenge"],
                                                            "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 200 and _claims(a)["mfa"] is True
        r = await _delete(a, _PW)
        assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False
