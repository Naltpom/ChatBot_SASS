import httpx
import pytest
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.cm import CmProfile
from src.models.user import User, UserApp
from src.cm.apps.admin.admin import levels as cm_admin_levels
from src.cm.core import notif_catalog as catalog


@pytest.fixture
def db_app(pg_session):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    catalog.set_level_loader(cm_admin_levels.load_levels)     # un autre test du catalogue peut l'avoir retiré
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email, *, superadmin=False, cm=True, created=None, lang=None, **kw) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize() + " Test",
             is_superadmin=superadmin, **{"is_active": True, **kw})
    if created:
        u.created_at = created
    db.add(u)
    await db.flush()
    if cm:
        db.add(UserApp(user_id=u.id, app="cm"))
    if lang:
        db.add(CmProfile(user_id=u.id, language=lang, prefs_rev=0))
    await db.flush()
    if superadmin:                 # ancien superadmin = admin de chaque app (tests/app_admins.py)
        from app_admins import make_admin
        await make_admin(db, u)
    return u


def _client(user: User, **token) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id, **token))
    return c
