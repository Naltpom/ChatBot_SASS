import pytest_asyncio
from sqlalchemy import Boolean, Column, DateTime, Integer, String, text
from sqlalchemy.orm import DeclarativeBase
from src.core.time import utcnow
from src.services import platforms
from helpers.cm import _ig_api, _ig_routine, cmenv  # noqa: F401  (fixture)
from helpers.platforms_fake import FakeplatAdapter


class _KwBase(DeclarativeBase):
    pass


class KwfakeAccount(_KwBase):
    __tablename__ = "test_kwfake_accounts"

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, nullable=True, index=True)
    owner_user_id = Column(Integer, nullable=True, index=True)
    connected_by_user_id = Column(Integer, nullable=True)
    fake_id = Column(String, nullable=False)
    username = Column(String, nullable=True)
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class KwfakeAdapter(FakeplatAdapter):
    """Boîte de réception et réponse publique seulement, réponses de 10 caractères au plus."""
    name = "kwfake"
    label = "Kwfake"
    model = KwfakeAccount
    inbox_rank = 99
    reply_max = 10

    def __init__(self):
        self.calls: list[tuple] = []

    def inbox_capabilities(self, acc):
        return {"read": True, "reply": True, "hide": False, "private_reply": False, "messages": False,
                "source": "api", "notice": None}

    async def reply_comment(self, db, acc, c, text):
        self.calls.append((c.external_id, text))


@pytest_asyncio.fixture
async def kwfake(pg_engine, pg_session):
    async with pg_engine.begin() as conn:
        await conn.run_sync(_KwBase.metadata.drop_all)
        await conn.run_sync(_KwBase.metadata.create_all)
    adapter = KwfakeAdapter()
    try:
        with platforms.registered(adapter):
            yield adapter
    finally:
        await pg_session.close()
        async with pg_engine.begin() as conn:
            await conn.run_sync(_KwBase.metadata.drop_all)
