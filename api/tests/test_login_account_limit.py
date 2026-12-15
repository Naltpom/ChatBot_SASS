"""Connexion par mot de passe : limite par compte en plus de la limite par IP, temps de réponse identique pour une
adresse inconnue."""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.routers import auth as auth_router
from src.services import auth_service
from helpers.twofa import _PW, _App, _seed_user


async def _any_ip(key):
    return True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_account_limit_survives_ip_changes(pg_session: AsyncSession, monkeypatch):
    monkeypatch.setattr(auth_router.auth_limiter, "check", _any_ip)
    await _seed_user(pg_session, email="cible@test.dev")
    await _seed_user(pg_session, email="autre@test.dev")
    async with _App(pg_session) as c:
        for _ in range(10):
            r = await c.post("/api/auth/login", json={"email": "Cible@test.dev", "password": "mauvais"})
            assert r.status_code == 401
        assert (await c.post("/api/auth/login", json={"email": "cible@test.dev", "password": _PW})).status_code == 429
        assert (await c.post("/api/auth/login", json={"email": "autre@test.dev", "password": _PW})).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_success_resets_the_account_counter(pg_session: AsyncSession, monkeypatch):
    monkeypatch.setattr(auth_router.auth_limiter, "check", _any_ip)
    await _seed_user(pg_session, email="cible@test.dev")
    async with _App(pg_session) as c:
        for _ in range(9):
            await c.post("/api/auth/login", json={"email": "cible@test.dev", "password": "mauvais"})
        assert (await c.post("/api/auth/login", json={"email": "cible@test.dev", "password": _PW})).status_code == 200
        for _ in range(9):
            assert (await c.post("/api/auth/login", json={"email": "cible@test.dev", "password": "mauvais"})).status_code == 401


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
