import asyncio
import json
import secrets
from typing import Optional
import httpx
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from src.core.config import settings
from src.core.database import get_db
from src.main import app
from src.models.user import User
from src.services import cm_ai_connections, cm_user_mcp, mcp_oauth, rate_limit
from src.cm.core import features as cm_features


BASE = "https://cm.chapote.fr"


P = "/api/cm/user-mcp"


CLAUDE = "https://claude.ai/api/mcp/auth_callback"


ALL_SCOPES = "content:read content:write community:read community:write"


LIMITERS = ("cm_user_mcp_limiter", "cm_user_mcp_anon_limiter")


@pytest_asyncio.fixture
async def env(pg_engine, pg_session, monkeypatch):
    await cm_ai_connections.set_global(pg_session, True, None, None)
    monkeypatch.setattr(settings, "CM_URL", BASE)
    monkeypatch.setattr(cm_user_mcp, "SessionFactory",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    for name in LIMITERS:
        async def ok(key, _name=name):
            return True
        monkeypatch.setattr(getattr(rate_limit, name), "check", ok)

    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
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


async def _user(db, email: str, mcp: bool = True) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, email_verified=True)
    db.add(u)
    await db.commit()
    if mcp:
        await cm_features.set_mcp_access(db, u.id, True, None)
    return u


async def _token(db, user: User, scope: str = ALL_SCOPES) -> str:
    """Jeton d'accès comme au bout du consentement (inscription, code PKCE, échange)."""
    oauth = cm_ai_connections.APP
    client, _ = await oauth.register_client(db, {"client_name": "Claude", "redirect_uris": [CLAUDE]}, None)
    verifier = secrets.token_urlsafe(48)
    code = await oauth.create_code(db, client, user.id, CLAUDE, mcp_oauth.pkce_s256(verifier), scope, None)
    tokens = await oauth.exchange_code(db, client, code, CLAUDE, verifier, None)
    await db.commit()
    return tokens["access_token"]


async def rpc(c, token: str, method: str, params: Optional[dict] = None) -> httpx.Response:
    return await c.post(P, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
                                 "Content-Type": "application/json"})


async def tool(c, token: str, name: str, **args) -> tuple[bool, object]:
    r = await rpc(c, token, "tools/call", {"name": name, "arguments": args})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    text = result["content"][0]["text"]
    return (False, text) if result.get("isError") else (True, json.loads(text))


async def ok(c, token: str, name: str, **args):
    done, data = await tool(c, token, name, **args)
    assert done, data
    return data


async def tool_names(c, token: str) -> set[str]:
    r = await rpc(c, token, "tools/list")
    assert r.status_code == 200, r.text
    return {t["name"] for t in r.json()["result"]["tools"]}
