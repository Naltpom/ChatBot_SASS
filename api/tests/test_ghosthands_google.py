"""App Ghost Hands : connexion Google native (/api/music/app/google), second facteur dans l'app (/api/music/app/2fa)
et réglages de la double authentification (/api/music/app/account/2fa)."""
import pyotp
import pytest
from webauthn.helpers import bytes_to_base64url

from sqlalchemy import select

from src.models.user import User, UserApp, WebAuthnCredential

from src.services import google_accounts
from src.services.crypto import encrypt_secret
from src.services.google_oauth import GoogleAuthError

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)


@pytest.fixture
def google(monkeypatch):
    async def verify(credential: str) -> dict:
        if not credential.startswith("g:"):
            raise GoogleAuthError("Token Google invalide")
        email = credential[2:]
        return {"email": email, "email_verified": True, "name": "Gus", "sub": f"g-{email}"}

    async def no_avatar(url):
        return None
    monkeypatch.setattr(google_accounts, "verify_google_id_token", verify)
    monkeypatch.setattr(google_accounts, "fetch_and_store_avatar", no_avatar)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_native_google_sign_in_opens_a_device_session(pg_session, ghapp, google):
    known = await _user(pg_session, "known@t.dev", auth_source="google", email_verified=True)
    await _user(pg_session, "otp@t.dev", auth_source="google", email_verified=True, totp_enabled=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.post("/api/music/app/google", json={"credential": "g:known@t.dev", "platform": "android"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["user"]["email"] == "known@t.dev" and out["refresh_token"]
        r = await c.http.get("/api/music/app/me", headers=_bearer(out))
        assert r.status_code == 200 and r.json()["user"]["id"] == known.id

        r = await c.http.post("/api/music/app/google", json={"credential": "g:new@t.dev"})
        assert r.status_code == 200 and r.json()["user"]["email"] == "new@t.dev"
        new_id = r.json()["user"]["id"]
        apps = dict((await pg_session.execute(select(UserApp.user_id, UserApp.app).where(
            UserApp.app == "music", UserApp.user_id.in_((known.id, new_id))))).all())
        assert set(apps) == {known.id, new_id}
        assert (await pg_session.get(User, new_id, populate_existing=True)).signup_app == "music"

        r = await c.http.post("/api/music/app/google", json={"credential": "g:otp@t.dev"})
        assert r.status_code == 403 and r.json()["detail"] == "two_factor_required"
        r = await c.http.post("/api/music/app/google", json={"credential": "forged"})
        assert r.status_code == 401


SECRET = pyotp.random_base32()


async def _sign_in(c, email: str):
    return await c.http.post("/api/music/app/google", json={"credential": f"g:{email}", "platform": "android"})


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_two_factor_is_asked_in_the_app(pg_session, ghapp, google):
    await _user(pg_session, "otp@t.dev", auth_source="google", email_verified=True, totp_enabled=True,
                totp_secret=encrypt_secret(SECRET))
    pk = await _user(pg_session, "key@t.dev", auth_source="google", email_verified=True)
    pg_session.add(WebAuthnCredential(user_id=pk.id, credential_id=bytes_to_base64url(b"\x01\x02"),
                                      public_key=bytes_to_base64url(b"\x05\x06"), sign_count=0, name="k"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await _sign_in(c, "key@t.dev")
        assert r.status_code == 403 and r.json()["detail"] == "two_factor_required" and "challenge" not in r.json()

        r = await _sign_in(c, "otp@t.dev")
        assert r.status_code == 403
        body = r.json()
        assert body["detail"] == "two_factor_required" and body["methods"] == ["totp", "recovery"]
        challenge = body["challenge"]

        r = await c.http.post("/api/music/app/2fa", json={"challenge": challenge, "code": "000000"})
        assert r.status_code == 400 and r.json()["detail"] == "wrong_code"
        r = await c.http.post("/api/music/app/2fa", json={"challenge": challenge, "code": pyotp.TOTP(SECRET).now(),
                                                          "platform": "android"})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["email"] == "otp@t.dev" and r.json()["refresh_token"]
        r = await c.http.post("/api/music/app/2fa", json={"challenge": challenge, "code": pyotp.TOTP(SECRET).now()})
        assert r.status_code == 401 and r.json()["detail"] == "challenge_expired"
        r = await c.http.post("/api/music/app/2fa", json={"challenge": "forged", "code": "000000"})
        assert r.status_code == 401 and r.json()["detail"] == "challenge_expired"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_two_factor_settings_in_the_app(pg_session, ghapp, google):
    await _user(pg_session, "me@t.dev", auth_source="google", email_verified=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        auth = _bearer((await _sign_in(c, "me@t.dev")).json())
        r = await c.http.get("/api/music/app/account/2fa", headers=auth)
        assert r.json() == {"totp_enabled": False, "recovery_remaining": 0, "enabled": False}

        r = await c.http.post("/api/music/app/account/2fa/totp/setup", headers=auth)
        secret = r.json()["secret"]
        assert r.json()["otpauth_uri"].startswith("otpauth://totp/")
        r = await c.http.post("/api/music/app/account/2fa/totp/enable", headers=auth, json={"code": "000000"})
        assert r.status_code == 400
        r = await c.http.post("/api/music/app/account/2fa/totp/enable", headers=auth,
                              json={"code": pyotp.TOTP(secret).now()})
        codes = r.json()["recovery_codes"]
        assert r.status_code == 200 and len(codes) > 1
        r = await c.http.get("/api/music/app/account/2fa", headers=auth)
        assert r.json() == {"totp_enabled": True, "recovery_remaining": len(codes), "enabled": True}

        r = await _sign_in(c, "me@t.dev")
        r = await c.http.post("/api/music/app/2fa", json={"challenge": r.json()["challenge"], "code": codes[0],
                                                          "kind": "recovery"})
        assert r.status_code == 200, r.text
        r = await c.http.get("/api/music/app/account/2fa", headers=auth)
        assert r.json()["recovery_remaining"] == len(codes) - 1

        r = await c.http.post("/api/music/app/account/2fa/recovery", headers=auth,
                              json={"code": pyotp.TOTP(secret).now()})
        assert r.status_code == 200 and len(r.json()["recovery_codes"]) == len(codes)
        r = await c.http.post("/api/music/app/account/2fa/totp/disable", headers=auth, json={"code": "000000"})
        assert r.status_code == 400
        r = await c.http.post("/api/music/app/account/2fa/totp/disable", headers=auth,
                              json={"code": pyotp.TOTP(secret).now()})
        assert r.status_code == 204
        r = await c.http.get("/api/music/app/account/2fa", headers=auth)
        assert r.json()["totp_enabled"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_passkey_account_adds_totp_on_the_site_only(pg_session, ghapp):
    pk = await _user(pg_session, "key@t.dev", email_verified=True)
    pg_session.add(WebAuthnCredential(user_id=pk.id, credential_id=bytes_to_base64url(b"\x03\x04"),
                                      public_key=bytes_to_base64url(b"\x05\x06"), sign_count=0, name="k"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        auth = _bearer(await _link(c, pk))
        r = await c.http.post("/api/music/app/account/2fa/totp/setup", headers=auth)
        assert r.status_code == 403 and r.json()["detail"] == "two_factor_on_site"
