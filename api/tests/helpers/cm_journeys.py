import uuid
from datetime import timedelta
import pytest
from sqlalchemy import select
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_journey import CmJourneyMilestone, CmProvisional
from src.models.user import User
from src.routers import cm_journeys as journeys_router
from src.cm.core import temp_storage as cm_temp_storage
from src.services.rate_limit import RateLimiter, auth_limiter
from helpers.cm import _ig_routine, _send, cmenv  # noqa: F401  (fixture)
from helpers.cm_archive import _linked, wdrive  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


@pytest.fixture
def parcours(monkeypatch, cmenv):
    """Limiteurs neufs (mémoire), bêta privée, petite zone temporaire (10 « Go » de 1 000 octets)."""
    tag = uuid.uuid4().hex[:8]
    monkeypatch.setattr(journeys_router, "start_limiter", RateLimiter(f"rl:t{tag}a:", 30, 3600))
    monkeypatch.setattr(journeys_router, "provisional_limiter", RateLimiter(f"rl:t{tag}b:", 5, 3600))

    async def _ok(_key):
        return True
    monkeypatch.setattr(auth_limiter, "check", _ok)
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "")
    monkeypatch.setattr(cm_temp_storage, "GB", 1000)
    monkeypatch.setattr(settings, "CM_TEMP_POOL_GB", 10)
    return cmenv


def _iso(dt) -> str:
    return dt.isoformat() + "Z"


async def _start(c, journey="planifier"):
    r = await c.http.post(f"/api/cm/journeys/{journey}/start")
    assert r.status_code == 200, r.text
    return r.json()


async def _prov_user(db) -> User:
    prov = (await db.execute(select(CmProvisional))).scalars().all()
    assert len(prov) == 1
    return await db.get(User, prov[0].user_id)


async def _video(c, data: bytes, when=None, title="Clair de lune"):
    r = await c.http.post("/api/cm/journeys/video", json={
        "file_name": "a.mp4", "video_size": len(data), "title": title, "caption": "Debussy #piano",
        "scheduled_at": _iso(when or utcnow() + timedelta(hours=1))})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    await _send(c.http, pid, data)
    return pid


async def _steps(db, journey):
    rows = (await db.execute(select(CmJourneyMilestone).where(CmJourneyMilestone.journey == journey))).scalars().all()
    return {r.step for r in rows}
