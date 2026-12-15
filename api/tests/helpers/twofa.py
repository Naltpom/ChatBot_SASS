import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    AUTH_COOKIE_NAME,
    get_current_user,
    hash_password,
)
from src.main import app
from src.models.user import User
from src.services.crypto import encrypt_secret


def _session_cookie(resp) -> str | None:
    """En-tête Set-Cookie du cookie de session dashboard (ou None)."""
    for raw in resp.headers.get_list("set-cookie"):
        if raw.startswith(f"{AUTH_COOKIE_NAME}="):
            return raw
    return None


class _App:
    """Branche get_db -> session réelle (et, optionnellement, get_current_user ->
    `user` réel pour les endpoints d'enrôlement authentifiés). Fournit un client
    httpx ASGI ; restaure les overrides en sortie. Calque test_oauth_flow._RealApp.

    `ip` fixe l'adresse cliente vue côté serveur (`request.client.host`) — utile
    pour exercer le rate-limit 2FA porté par (user + IP)."""

    def __init__(self, session: AsyncSession, user: User | None = None,
                 ip: str | None = None):
        self._session = session
        self._user = user
        self._ip = ip

    async def __aenter__(self) -> httpx.AsyncClient:
        async def _get_db():
            yield self._session

        app.dependency_overrides[get_db] = _get_db
        if self._user is not None:
            async def _get_user():
                return self._user

            app.dependency_overrides[get_current_user] = _get_user
        transport = (
            httpx.ASGITransport(app=app, client=(self._ip, 12345))
            if self._ip is not None
            else httpx.ASGITransport(app=app)
        )
        self._client = httpx.AsyncClient(transport=transport, base_url="http://test")
        return self._client

    async def __aexit__(self, *exc):
        await self._client.aclose()
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


_PW = "Sup3rSecret!42"


async def _seed_user(session: AsyncSession, *, email: str, password: str = _PW,
                     totp_secret: str | None = None, totp_enabled: bool = False,
                     recovery: list | None = None) -> User:
    """Crée un User local (mdp hashé via le repo) avec un état 2FA paramétrable."""
    u = User(email=email, name="Test 2FA", hashed_password=hash_password(password),
             is_active=True, auth_source="local", totp_enabled=totp_enabled)
    if totp_secret is not None:
        u.totp_secret = encrypt_secret(totp_secret)  # chiffré comme en prod
    if recovery is not None:
        u.twofa_recovery = recovery
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


@pytest.fixture(autouse=True)
def _twofa_local_limits(monkeypatch):
    """Limiteurs/stores 2FA en backend MÉMOIRE déterministe, intégralement vidés
    avant ET après chaque test.

    `REDIS_URL=None` force le repli mémoire (pas de dépendance à un Redis : le job
    CI `pytest` n'en a pas, comme la CI). Le reset est GÉNÉRIQUE : on parcourt tous
    les objets du module rate_limit (RateLimiter throttle par-IP, FailureCounter cap
    par-challenge, SingleUseTokens anti-rejeu, etc.) et on remet à zéro leur structure
    mémoire interne. Indispensable car les tests réutilisent les mêmes user_id
    (TRUNCATE RESTART IDENTITY) et le throttle par-IP est porté par {user_id}:{ip} :
    sans reset complet, un compteur fuiterait d'un test à l'autre selon l'ordre
    d'exécution -> faux 429."""
    from src.services import rate_limit as rl

    monkeypatch.setattr(settings, "REDIS_URL", None, raising=False)

    def _clear():
        for obj in vars(rl).values():
            mem = getattr(obj, "_memory", None)
            if mem is None:
                continue
            if hasattr(mem, "_events"):   # RateLimiter (_MemoryWindow)
                mem._events.clear()
            if hasattr(mem, "_seen"):     # SingleUseTokens (_MemoryNonces)
                mem._seen.clear()
            if hasattr(mem, "_counts"):   # FailureCounter (_MemoryCounter)
                mem._counts.clear()

    _clear()
    yield
    _clear()
