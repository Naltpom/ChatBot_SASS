"""Connexion par mot de passe : limite des échecs par compte et par IP, temps de réponse identique pour une adresse
inconnue."""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.routers import auth as auth_router
from src.services import auth_service, rate_limit
from test_twofa import _PW, _App, _seed_user


async def _any_ip(key):
    return True


def _from(monkeypatch, ip):
    monkeypatch.setattr(auth_router, "client_ip", lambda request: ip)


async def _login(c, email, password):
    return (await c.post("/api/auth/login", json={"email": email, "password": password})).status_code


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failures_lock_the_address_from_that_ip_only(pg_session: AsyncSession, monkeypatch):
    monkeypatch.setattr(auth_router.auth_limiter, "check", _any_ip)
    await _seed_user(pg_session, email="cible@test.dev")
    await _seed_user(pg_session, email="autre@test.dev")
    async with _App(pg_session) as c:
        _from(monkeypatch, "203.0.113.9")
        for _ in range(10):
            assert await _login(c, "Cible@test.dev", "mauvais") == 401
        assert await _login(c, "cible@test.dev", _PW) == 429
        assert await _login(c, "autre@test.dev", _PW) == 200
        _from(monkeypatch, "198.51.100.7")
        assert await _login(c, "cible@test.dev", _PW) == 200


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
async def test_success_resets_the_account_counter(pg_session: AsyncSession, monkeypatch):
    monkeypatch.setattr(auth_router.auth_limiter, "check", _any_ip)
    await _seed_user(pg_session, email="cible@test.dev")
    async with _App(pg_session) as c:
        for _ in range(9):
            await _login(c, "cible@test.dev", "mauvais")
        assert await _login(c, "cible@test.dev", _PW) == 200
        for _ in range(9):
            assert await _login(c, "cible@test.dev", "mauvais") == 401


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
async def test_is_full_reads_without_counting(monkeypatch):
    monkeypatch.setattr(rate_limit, "_get_redis", lambda: None)
    limiter = rate_limit.RateLimiter("rl:test:", 2, 60)
    assert not await limiter.is_full("k")
    assert not await limiter.is_full("k")
    await limiter.check("k")
    assert not await limiter.is_full("k")
    await limiter.check("k")
    assert await limiter.is_full("k")
    await limiter.reset("k")
    assert not await limiter.is_full("k")
