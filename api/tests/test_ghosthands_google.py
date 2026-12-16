"""App Ghost Hands sur Android : connexion Google native (/api/music/app/google)."""
import pytest

from src.services import google_accounts
from src.services.google_oauth import GoogleAuthError

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, ghapp  # noqa: F401  (fixture)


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

        r = await c.http.post("/api/music/app/google", json={"credential": "g:otp@t.dev"})
        assert r.status_code == 403 and r.json()["detail"] == "two_factor_required"
        r = await c.http.post("/api/music/app/google", json={"credential": "forged"})
        assert r.status_code == 401
