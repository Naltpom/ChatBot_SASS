"""App Ghost Hands : connexion par e-mail, inscription avec code, mot de passe oublié et suppression du compte."""
import jwt
import pyotp
import pytest
from sqlalchemy import select

from src.core.security import hash_password
from src.models.music import MusicAppDevice
from src.models.user import User
from src.routers import music_app
from src.services import google_accounts, music_app_codes
from src.services.crypto import encrypt_secret
from src.services.google_oauth import GoogleAuthError

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, ghapp  # noqa: F401  (fixture)

PASSWORD = "correct horse"


async def _local(db, email, **kw):
    user = await _user(db, email, **{"email_verified": True, **kw})
    user.hashed_password = hash_password(PASSWORD)
    return user


@pytest.fixture
def mail(ghapp, monkeypatch):
    sent: list[tuple[str, str]] = []

    async def _always(key):
        return True
    monkeypatch.setattr(music_app.auth_limiter, "check", _always)
    monkeypatch.setattr(music_app, "_send_code", lambda to, subject, intro, code: sent.append((to, code)))
    monkeypatch.setattr(music_app, "_notify", lambda to, subject, text: None)
    return sent


@pytest.fixture
def google(monkeypatch):
    async def verify(credential: str) -> dict:
        if not credential.startswith("g:"):
            raise GoogleAuthError("Token Google invalide")
        return {"email": credential[2:], "email_verified": True, "name": "Gus", "sub": f"g-{credential[2:]}"}
    async def no_avatar(url):
        return None
    monkeypatch.setattr(google_accounts, "verify_google_id_token", verify)
    monkeypatch.setattr(google_accounts, "fetch_and_store_avatar", no_avatar)


def _wrong(code: str) -> str:
    return f"{(int(code) + 1) % 10 ** 6:06d}"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_email_sign_in(pg_session, mail):
    await _local(pg_session, "pw@t.dev")
    await _local(pg_session, "otp@t.dev", totp_enabled=True,
                totp_secret=encrypt_secret(pyotp.random_base32()))
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.post("/api/music/app/login", json={"email": " PW@t.dev", "password": PASSWORD,
                                                             "platform": "ios"})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["email"] == "pw@t.dev"
        r = await c.http.post("/api/music/app/login", json={"email": "pw@t.dev", "password": "nope"})
        assert r.status_code == 400 and r.json()["detail"] == "wrong_credentials"
        r = await c.http.post("/api/music/app/login", json={"email": "ghost@t.dev", "password": PASSWORD})
        assert r.status_code == 400 and r.json()["detail"] == "wrong_credentials"
        r = await c.http.post("/api/music/app/login", json={"email": "otp@t.dev", "password": PASSWORD})
        assert r.status_code == 403 and r.json()["challenge"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_signup_with_an_emailed_code(pg_session, mail):
    await _user(pg_session, "taken@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.post("/api/music/app/signup", json={"name": "Ana", "email": "taken@t.dev",
                                                              "password": PASSWORD})
        assert r.status_code == 409 and r.json()["detail"] == "email_taken"
        r = await c.http.post("/api/music/app/signup", json={"name": "Ana", "email": "ana@t.dev", "password": "short"})
        assert r.status_code == 422

        r = await c.http.post("/api/music/app/signup", json={"name": "Ana", "email": "Ana@t.dev",
                                                              "password": PASSWORD})
        assert r.status_code == 200, r.text
        token = r.json()["token"]
        to, code = mail[-1]
        assert to == "ana@t.dev" and len(code) == 6 and code not in token

        r = await c.http.post("/api/music/app/signup/resend", json={"email": "ana@t.dev"})
        assert r.status_code == 200 and len(mail) == 2
        r = await c.http.post("/api/music/app/signup/resend", json={"email": "nobody@t.dev"})
        assert r.status_code == 200 and r.json()["token"] and len(mail) == 2
        r = await c.http.post("/api/music/app/signup/verify", json={"token": token, "code": _wrong(code)})
        assert r.status_code == 400 and r.json()["detail"] == "wrong_code"
        r = await c.http.post("/api/music/app/signup/verify", json={"token": token, "code": code,
                                                                     "platform": "android"})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["email"] == "ana@t.dev"
        user = (await pg_session.execute(select(User).where(User.email == "ana@t.dev"))).scalar_one()
        await pg_session.refresh(user)
        assert user.email_verified
        r = await c.http.post("/api/music/app/signup/verify", json={"token": token, "code": code})
        assert r.status_code == 400 and r.json()["detail"] == "code_expired"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_code_attempts_are_limited(mail):
    token, code = music_app_codes.issue("a@t.dev", "signup")
    for _ in range(music_app_codes.MAX_ATTEMPTS):
        with pytest.raises(Exception) as e:
            await music_app_codes.check(token, _wrong(code), "signup")
        assert e.value.detail == "wrong_code"
    with pytest.raises(Exception) as e:
        await music_app_codes.check(token, code, "signup")
    assert e.value.status_code == 429
    reset_token, _ = music_app_codes.issue("a@t.dev", "reset")
    with pytest.raises(Exception) as e:
        await music_app_codes.check(reset_token, code, "signup")
    assert e.value.detail == "code_expired"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_forgotten_password(pg_session, mail):
    user = await _local(pg_session, "pw@t.dev")
    await _user(pg_session, "sso@t.dev", auth_source="google")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.post("/api/music/app/login", json={"email": "pw@t.dev", "password": PASSWORD})
        old = r.json()
        shapes = set()
        for email in ("ghost@t.dev", "sso@t.dev", "pw@t.dev"):
            r = await c.http.post("/api/music/app/password/forgot", json={"email": email})
            assert r.status_code == 200
            claims = jwt.decode(r.json()["token"], options={"verify_signature": False})
            shapes.add((tuple(sorted(claims)), len(claims["fp"]), claims["sub"] == email))
        assert len(shapes) == 1 and len(mail) == 1

        r = await c.http.post("/api/music/app/password/forgot", json={"email": "pw@t.dev"})
        token = r.json()["token"]
        _, code = mail[-1]
        r = await c.http.post("/api/music/app/password/reset", json={"token": token, "code": code,
                                                                      "new_password": "short"})
        assert r.status_code == 422
        r = await c.http.post("/api/music/app/password/reset", json={"token": token, "code": code,
                                                                      "new_password": "new password"})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["id"] == user.id
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": old["refresh_token"]})
        assert r.status_code == 401
        r = await c.http.post("/api/music/app/login", json={"email": "pw@t.dev", "password": "new password"})
        assert r.status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_account_deletion_from_the_app(pg_session, mail, google):
    await _local(pg_session, "pw@t.dev")
    await _user(pg_session, "sso@t.dev", auth_source="google", email_verified=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.post("/api/music/app/login", json={"email": "pw@t.dev", "password": PASSWORD})
        session = r.json()
        r = await c.http.post("/api/music/app/account/delete", json={"password": "nope"}, headers=_bearer(session))
        assert r.status_code == 403
        r = await c.http.post("/api/music/app/account/delete", json={"password": PASSWORD}, headers=_bearer(session))
        assert r.status_code == 200, r.text
        assert r.json()["deleted"]
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": session["refresh_token"]})
        assert r.status_code == 401
        live = (await pg_session.execute(select(MusicAppDevice.id).where(
            MusicAppDevice.user_id == session["user"]["id"], MusicAppDevice.revoked_at.is_(None)))).all()
        assert live == []

        r = await c.http.post("/api/music/app/google", json={"credential": "g:sso@t.dev"})
        sso = r.json()
        r = await c.http.post("/api/music/app/account/delete", json={}, headers=_bearer(sso))
        assert r.status_code == 403
        for forged in ("g:other@t.dev", "forged"):
            r = await c.http.post("/api/music/app/account/delete", json={"google_credential": forged},
                                  headers=_bearer(sso))
            assert r.status_code == 403
        r = await c.http.post("/api/music/app/account/delete", json={"google_credential": "g:sso@t.dev"},
                              headers=_bearer(sso))
        assert r.status_code == 200, r.text
        user = (await pg_session.execute(select(User).where(User.email == "sso@t.dev"))).scalar_one()
        await pg_session.refresh(user)
        assert not user.is_active
