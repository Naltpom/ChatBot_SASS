"""App Ghost Hands : connexion avec Google native (/api/music/app/google)."""
import pytest

from src.services import avatar, google_accounts
from src.services.google_oauth import GoogleAuthError

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, ghapp  # noqa: F401  (fixture)


@pytest.fixture
def google(monkeypatch):
    """Le jeton vaut l'adresse qu'il prouve ; « bad » est refusé comme un jeton d'une autre app."""
    async def _claims(credential):
        if credential == "bad":
            raise GoogleAuthError("Token Google invalide")
        return {"email": credential, "email_verified": True, "name": "Neo", "sub": credential}

    async def _no_avatar(_url):
        return None

    monkeypatch.setattr(google_accounts, "verify_google_id_token", _claims)
    monkeypatch.setattr(avatar, "fetch_and_store_avatar", _no_avatar)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_native_google_sign_in_opens_a_device_session(pg_session, ghapp, google):
    known = await _user(pg_session, "known@t.dev", auth_source="google", email_verified=True)
    await _user(pg_session, "otp@t.dev", auth_source="google", email_verified=True, totp_enabled=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.post("/api/music/app/google", json={"credential": "known@t.dev", "platform": "android"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["user"]["email"] == "known@t.dev" and out["refresh_token"]
        r = await c.http.get("/api/music/app/me", headers=_bearer(out))
        assert r.status_code == 200 and r.json()["user"]["id"] == known.id

        r = await c.http.post("/api/music/app/google", json={"credential": "new@t.dev"})
        assert r.status_code == 200 and r.json()["user"]["email"] == "new@t.dev"

        r = await c.http.post("/api/music/app/google", json={"credential": "otp@t.dev"})
        assert r.status_code == 403 and r.json()["detail"] == "two_factor_required"
        r = await c.http.post("/api/music/app/google", json={"credential": "bad"})
        assert r.status_code == 401
