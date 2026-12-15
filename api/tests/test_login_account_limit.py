"""Connexion par mot de passe : limite des échecs par adresse que seul un navigateur déjà connecté franchit, temps
de réponse identique pour une adresse inconnue."""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.routers import auth as auth_router
from src.services import auth_service, rate_limit
from src.services.auth_sessions import DEVICE_COOKIE
from helpers.twofa import _PW, _App, _seed_user


async def _any_ip(key):
    return True


async def _login(c, email, password, cookies=None):
    c.cookies.clear()
    if cookies:
        c.cookies.update(cookies)
    return (await c.post("/api/auth/login", json={"email": email, "password": password})).status_code


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failures_spread_over_many_ips_lock_new_browsers(pg_session: AsyncSession, monkeypatch):
    monkeypatch.setattr(auth_router.auth_limiter, "check", _any_ip)
    await _seed_user(pg_session, email="cible@test.dev")
    await _seed_user(pg_session, email="autre@test.dev")
    async with _App(pg_session) as c:
        for _ in range(10):
            assert await _login(c, "Cible@test.dev", "mauvais") == 401
        assert await _login(c, "cible@test.dev", _PW) == 429
        assert await _login(c, "cible@test.dev", "mauvais") == 429
        assert await _login(c, "autre@test.dev", _PW) == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_browser_already_signed_in_still_gets_through(pg_session: AsyncSession, monkeypatch):
    monkeypatch.setattr(auth_router.auth_limiter, "check", _any_ip)
    await _seed_user(pg_session, email="cible@test.dev")
    async with _App(pg_session) as c:
        assert await _login(c, "cible@test.dev", _PW) == 200
        device = {DEVICE_COOKIE: c.cookies[DEVICE_COOKIE]}
        await c.post("/api/auth/logout")
        for _ in range(10):
            assert await _login(c, "cible@test.dev", "mauvais") == 401
        assert await _login(c, "cible@test.dev", _PW) == 429
        assert await _login(c, "cible@test.dev", "mauvais", device) == 401
        assert await _login(c, "cible@test.dev", _PW, device) == 200
        assert await _login(c, "cible@test.dev", _PW, {DEVICE_COOKIE: "x" * 43}) == 429


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_successful_logins_never_lock_the_account(pg_session: AsyncSession, monkeypatch):
    monkeypatch.setattr(auth_router.auth_limiter, "check", _any_ip)
    await _seed_user(pg_session, email="cible@test.dev")
    async with _App(pg_session) as c:
        for _ in range(12):
            assert await _login(c, "cible@test.dev", _PW) == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unknown_address_still_runs_bcrypt(pg_session: AsyncSession, monkeypatch):
    seen = []
    real = auth_service.verify_password

    def spy(plain, hashed):
        seen.append(hashed)
        return real(plain, hashed)

    monkeypatch.setattr(auth_service, "verify_password", spy)
    with pytest.raises(auth_service.AuthenticationError):
        await auth_service.authenticate(pg_session, "personne@test.dev", "x")
    assert seen == [auth_service._dummy_hash()]


@pytest.mark.asyncio
async def test_take_counts_until_full_and_give_back_frees_the_slot(monkeypatch):
    monkeypatch.setattr(rate_limit, "_get_redis", lambda: None)
    limiter = rate_limit.RateLimiter("rl:test:", 2, 60)
    first = await limiter.take("k")
    assert first is not None
    assert await limiter.take("k") is not None
    assert await limiter.take("k") is None
    await limiter.give_back("k", first)
    assert await limiter.take("k") is not None
    assert await limiter.take("k") is None
