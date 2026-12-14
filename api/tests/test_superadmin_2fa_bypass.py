import httpx
import pytest
import pytest_asyncio

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.user import Organization, User

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def staff_db(pg_session, monkeypatch):
    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "TWOFA_ENFORCE_ADMIN", True)
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _setup(db):
    owner = User(email="owner@test.dev", hashed_password="x", name="Owner", is_active=True)
    staff = User(email="staff@test.dev", hashed_password="x", name="Staff", is_active=True, is_superadmin=True)
    db.add_all([owner, staff])
    await db.flush()
    org = Organization(name="Client", owner_user_id=owner.id)
    db.add(org)
    await db.commit()
    return staff, org


async def _get(user_id: int, org_id: int, mfa: bool) -> int:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user_id, mfa=mfa))
        return (await c.get(f"/api/orgs/{org_id}/bots")).status_code


async def test_superadmin_needs_second_factor_session_for_other_teams(staff_db, monkeypatch):
    staff, org = await _setup(staff_db)
    monkeypatch.setattr(settings, "ENV", "production")
    assert await _get(staff.id, org.id, mfa=False) == 404
    assert await _get(staff.id, org.id, mfa=True) == 200


async def test_superadmin_unchanged_without_enforcement(staff_db):
    staff, org = await _setup(staff_db)
    assert await _get(staff.id, org.id, mfa=False) == 200
