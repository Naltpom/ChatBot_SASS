import uuid
import pytest
from src.routers import cm_journeys_discussion as discussion_router
from src.services import instagram_service as ig
from src.services.rate_limit import RateLimiter
from helpers.cm import IG_ID, _ig_api, _ig_routine, cmenv  # noqa: F401  (fixture)
from helpers.cm_journeys import _iso, _prov_user, _start, _steps, _video, parcours  # noqa: F401  (fixture)
from helpers.tiktok import Client, mp4_bytes, tiktok  # noqa: F401  (fixture)


@pytest.fixture
def disc(monkeypatch, parcours):
    tag = uuid.uuid4().hex[:8]
    monkeypatch.setattr(discussion_router, "caption_limiter", RateLimiter(f"rl:t{tag}c:", 12, 3600))
    monkeypatch.setattr(discussion_router, "comments_limiter", RateLimiter(f"rl:t{tag}d:", 40, 900))
    monkeypatch.setattr(ig, "is_enabled", lambda: True)          # comptes Instagram par l'API (faux jetons)
    return parcours
