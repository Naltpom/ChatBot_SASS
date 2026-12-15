import uuid
import pytest_asyncio
from sqlalchemy import delete
from src.core.time import utcnow
from src.models.cm_admin import CmFeatureDefault
from src.cm.apps.community.flags import router as flags_router
from src.services.rate_limit import RateLimiter
from helpers.cm import _ig_routine, _service, cmenv  # noqa: F401  (fixture)


async def _flags_for_all(db, on):
    """Réglage global de la fonctionnalité « flags » (Administration → Utilisateurs) : vrai, faux, ou None (règle
    automatique : équipe Chapote seulement)."""
    await db.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
    if on is not None:
        db.add(CmFeatureDefault(key="flags", enabled=on, updated_at=utcnow()))
    await db.commit()


@pytest_asyncio.fixture
async def flagsenv(cmenv, pg_session, monkeypatch):
    """Étiquettes ouvertes à tous (la porte est testée à part) ; limiteur neuf à chaque test."""
    await _flags_for_all(pg_session, True)
    monkeypatch.setattr(flags_router, "batch_limiter", RateLimiter(f"rl:cmflags-test-{uuid.uuid4().hex}:", 600, 600))
    return cmenv
