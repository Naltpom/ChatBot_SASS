import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from src.core.config import settings
from src.models.bot import Bot
from src.cm.apps.espace.assistant import service as ca
from src.services import rate_limit
from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _org, _user, tiktok  # noqa: F401  (fixture)


KEY = "k" * 48


BOT_KEY = "pk_assistant_test_000000000000"


@pytest_asyncio.fixture
async def assistant(pg_engine, pg_session, monkeypatch, cmenv):
    monkeypatch.setattr(settings, "CM_MCP_ENABLED", True)
    monkeypatch.setattr(settings, "CM_ASSISTANT_TOKEN_KEY", KEY)
    monkeypatch.setattr(settings, "CM_ASSISTANT_BOT_KEY", BOT_KEY)
    monkeypatch.setattr(ca, "SessionFactory", async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    for lim in (rate_limit.cm_assistant_limiter, rate_limit.cm_assistant_day_limiter):
        async def ok(key):
            return True
        monkeypatch.setattr(lim, "check", ok)
    admin = await _user(pg_session, "nathan@t.dev")
    bot = Bot(owner_user_id=admin.id, name="Assistant Chapote CM", public_key=BOT_KEY, mode="ai",
              ai_provider="anthropic", allowed_domains=["cm.chapote.test"],
              mcp_servers_json=[{"name": "cm-data", "url": ca.mcp_url()}])
    pg_session.add(bot)
    await pg_session.commit()
    return bot


async def _consent(http, **change):
    r = await http.put("/api/cm/assistant/consent", json={"enabled": True, **change})
    assert r.status_code == 200, r.text
    return r.json()


async def _token(http) -> str:
    r = await http.get("/api/cm/assistant/token")
    assert r.status_code == 200, r.text
    return r.json()["token"]
