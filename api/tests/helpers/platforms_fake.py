from __future__ import annotations
import types
from sqlalchemy import Boolean, Column, DateTime, Integer, String, text
from sqlalchemy.orm import DeclarativeBase
from src.core.time import utcnow
from src.services.platforms import base
from helpers.cm import cmenv  # noqa: F401  (fixture)


NAME = "fakeplat"


class _FakeBase(DeclarativeBase):
    pass


class FakeplatAccount(_FakeBase):
    __tablename__ = "test_fakeplat_accounts"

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


# Module client factice (l'adaptateur l'appelle par attribut, comme les vrais clients).
_service = types.ModuleType("fakeplat_service")


class _FakeplatError(Exception):
    code = "fake"


class _ReconnectRequired(_FakeplatError):
    pass


_service.FakeplatError = _FakeplatError


_service.ReconnectRequired = _ReconnectRequired


_service.is_enabled = lambda: True


_service.clear_tokens = lambda acc: None


class FakeplatAdapter(base.PlatformAdapter):
    name = NAME
    label = "Fakeplat"
    account_label = "Compte Fakeplat"
    access_label = "Ce compte Fakeplat"
    ext_key = "fake_id"
    name_cols = ("username", "fake_id")
    model = FakeplatAccount
    service = _service
    kinds = ("video",)
    error_name = "FakeplatError"
    oauth_state_scope = "fakeplat_oauth"

    def account_name(self, acc):
        return f"@{acc.username}" if acc.username else acc.fake_id

    def slug_handle(self, acc):
        return acc.username or acc.fake_id

    def avatar(self, acc):
        return None

    def stats_available(self, acc):
        return False

    def can_publish(self, acc):
        return True

    def view_extras(self, acc):
        return {"username": acc.username}

    def normalize_options(self, acc, options, post_title, post_caption):
        o = options or {}
        return {"caption": str(o.get("caption") or post_caption or post_title or "")}

    def check_video(self, acc, mime, duration, size):
        return None

    async def dispatch(self, db, t, post):
        raise base.Fail("fake", "Fakeplat : envoi factice.")

    async def follow(self, db, t, post, now):
        return None

    async def sync_stats(self, db, acc, full=False):
        return None

    async def valid_token(self, db, acc):
        return "jeton-factice"

    def inbox_capabilities(self, acc):
        return {}
