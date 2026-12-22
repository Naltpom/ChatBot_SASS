"""Mode admin de l'app Ghost Hands : routes de l'admin de music appelées avec le jeton d'appareil."""
import pyotp
import pytest

from src.core.config import settings
from src.routers import music_app
from src.services.crypto import encrypt_secret
from src.services.rate_limit import twofa_verify_limiter

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

ADMIN_ROUTES = ("/api/admin/music/social/reports", "/api/admin/music/social/reviews", "/api/admin/music/social/appeals",
                "/api/admin/music/submissions", "/api/admin/music/beta", "/api/admin/music/feedback", "/api/music/admin/members",
                "/api/music/app/admin/todo")


def _production(monkeypatch):
    monkeypatch.setattr(type(settings), "is_production", property(lambda self: True))
    monkeypatch.setattr(settings, "TWOFA_ENFORCE_ADMIN", True)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_app_token_reaches_admin_routes_for_admins_only(pg_session, ghapp):
    admin = await _user(pg_session, "gh-admin@t.dev", is_superadmin=True)
    member = await _user(pg_session, "gh-member@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tm = await _link(c, admin), await _link(c, member)
        assert (await c.http.get("/api/music/app/me", headers=_bearer(ta))).json()["admin"] is True
        assert (await c.http.get("/api/music/app/me", headers=_bearer(tm))).json()["admin"] is False
        for path in ADMIN_ROUTES:
            assert (await c.http.get(path, headers=_bearer(ta))).status_code == 200, path
            assert (await c.http.get(path, headers=_bearer(tm))).status_code == 403, path
        todo = (await c.http.get("/api/music/app/admin/todo", headers=_bearer(ta))).json()
        assert set(todo) == {"reports", "checks", "appeals", "beta", "feedback"}
        m = (await c.http.get(f"/api/admin/music/social/members/{member.id}", headers=_bearer(ta))).json()
        assert m["entitlement"]["plan"] is None and "counts" in m
        assert (await c.http.get("/api/admin/music/social/reports")).status_code == 401
        h = c.as_(admin)
        assert (await h.get("/api/admin/music/social/reports", headers={"Authorization": "Bearer other"})).status_code == 200
        h.cookies.clear()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_production_admin_device_needs_second_factor(pg_session, ghapp, monkeypatch):
    secret = pyotp.random_base32()
    admin = await _user(pg_session, "gh-mfa@t.dev", is_superadmin=True, totp_enabled=True,
                        totp_secret=encrypt_secret(secret))
    await pg_session.commit()
    async with Client(pg_session) as c:
        plain = await _link(c, admin)
        _production(monkeypatch)
        r = await c.http.get("/api/admin/music/social/reports", headers=_bearer(plain))
        assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required"
        r = await c.http.post("/api/music/app/admin/unlock", headers=_bearer(plain), json={"code": "000000"})
        assert r.status_code == 400
        r = await c.http.post("/api/music/app/admin/unlock", headers=_bearer(plain),
                              json={"code": pyotp.TOTP(secret).now()})
        assert r.status_code == 204
        assert (await c.http.get("/api/admin/music/social/reports", headers=_bearer(plain))).status_code == 200
        assert (await c.http.get("/api/music/admin/members", headers=_bearer(plain))).status_code == 200

        monkeypatch.setattr(type(settings), "is_production", property(lambda self: False))
        monkeypatch.setattr(music_app, "session_has_mfa", lambda request: True)
        verified = await _link(c, admin)
        _production(monkeypatch)
        assert (await c.http.get("/api/admin/music/social/reports", headers=_bearer(verified))).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unlock_refused_to_members(pg_session, ghapp, monkeypatch):
    member = await _user(pg_session, "gh-nope@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, member)
        r = await c.http.post("/api/music/app/admin/unlock", headers=_bearer(t), json={"code": "123456"})
        assert r.status_code == 403
        assert (await c.http.post("/api/music/app/admin/unlock", json={"code": "123456"})).status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unlock_locks_the_device_after_repeated_failures(pg_session, ghapp, monkeypatch):
    secret = pyotp.random_base32()
    admin = await _user(pg_session, "gh-lock@t.dev", is_superadmin=True, totp_enabled=True,
                        totp_secret=encrypt_secret(secret))
    await pg_session.commit()

    async def _always(key):
        return True
    monkeypatch.setattr(twofa_verify_limiter, "check", _always)
    async with Client(pg_session) as c:
        t = await _link(c, admin)
        codes = [(await c.http.post("/api/music/app/admin/unlock", headers=_bearer(t), json={"code": "000000"})).status_code
                 for _ in range(6)]
        assert codes[0] == 400 and codes[-1] == 401
        r = await c.http.post("/api/music/app/admin/unlock", headers=_bearer(t), json={"code": pyotp.TOTP(secret).now()})
        assert r.status_code == 401
