import asyncio
import base64
import hashlib
import html
import re
import secrets
from typing import Optional
from urllib.parse import parse_qs, urlparse
import httpx
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.user import User
from src.services import cm_ai_connections, cm_user_mcp, rate_limit
from src.cm.core import features as cm_features


BASE = "https://cm.chapote.fr"


P = "/api/cm/user-mcp"


CLAUDE = "https://claude.ai/api/mcp/auth_callback"


ALL_SCOPES = "content:read content:write community:read community:write"


LIMITERS = ("cm_user_mcp_register_limiter", "cm_user_mcp_authorize_limiter", "cm_user_mcp_token_limiter",
            "cm_user_mcp_limiter", "cm_user_mcp_anon_limiter")


@pytest_asyncio.fixture
async def env(pg_engine, pg_session, monkeypatch):
    await cm_ai_connections.set_global(pg_session, True, None, None)
    monkeypatch.setattr(settings, "CM_URL", BASE)
    monkeypatch.setattr(cm_user_mcp, "SessionFactory",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    # Limiteurs en mémoire partagés par toute la suite : neutralisés (un test dédié vérifie la limite par connexion).
    for name in LIMITERS:
        async def ok(key, _name=name):
            return True
        monkeypatch.setattr(getattr(rate_limit, name), "check", ok)

    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    # Le gestionnaire MCP ouvre un groupe de tâches anyio : il naît et finit dans la même tâche.
    started, stop = asyncio.Event(), asyncio.Event()

    async def serve():
        async with cm_user_mcp.running():
            started.set()
            await stop.wait()
    task = asyncio.create_task(serve())
    await started.wait()
    try:
        yield pg_session
    finally:
        stop.set()
        await task
        app.dependency_overrides.pop(get_db, None)
        cm_ai_connections.clear_global_cache()


def http() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)


async def _user(db, email: str, mcp: bool = True, **kw) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, email_verified=True, **kw)
    db.add(u)
    await db.commit()
    if mcp:
        await cm_features.set_mcp_access(db, u.id, True, None)
    return u


def as_(c: httpx.AsyncClient, user: Optional[User]) -> httpx.AsyncClient:
    c.cookies.clear()
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


async def _register(c, uris: list[str], name: str = "Claude") -> httpx.Response:
    return await c.post(f"{P}/oauth/register", json={"client_name": name, "redirect_uris": uris,
                                                      "token_endpoint_auth_method": "none"})


async def _authorize(c, client_id: str, challenge: str, redirect: str = CLAUDE, scope: str = ALL_SCOPES,
                     **extra) -> httpx.Response:
    return await c.get(f"{P}/oauth/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect, "code_challenge": challenge,
        "code_challenge_method": "S256", "state": "etat-1", "scope": scope, "resource": f"{BASE}/mcp", **extra})


def _req(page: str) -> str:
    return html.unescape(re.search(r'name="req" value="([^"]+)"', page).group(1))


async def _consent(c, page: str, decision: str = "allow", apps=("content", "community"), level: str = "write",
                   origin: Optional[str] = BASE) -> httpx.Response:
    headers = {"Origin": origin} if origin else {}
    return await c.post(f"{P}/oauth/consent", data={"req": _req(page), "decision": decision, "apps": list(apps),
                                                     "level": level}, headers=headers)


def _back(page: str) -> dict:
    url = html.unescape(re.search(r'http-equiv="refresh" content="0;url=([^"]+)"', page).group(1))
    p = urlparse(url)
    return {"base": f"{p.scheme}://{p.netloc}{p.path}", **{k: v[0] for k, v in parse_qs(p.query).items()}}
