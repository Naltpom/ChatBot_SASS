"""cm.chapote.fr : apps du lanceur (Content, Community, Clip, Chain) dans GET /api/cm/config → apps, réglées par les
clés app_* de services/cm_features.py. Vraie base jetable ; aucune API externe."""
import httpx
import pytest

from app_admins import make_admin
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.user import User, UserApp
from src.services import cm_admin_levels
from src.services import cm_notif_catalog as catalog

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

APP_KEYS = {"app_content", "app_community", "app_clip", "app_chain"}
MEMBER_FEATURES = {"flags": False, "references": True, "agent_status": True, "dm_routine": True, "stats_v2": True,
                   "copyright_check": True, "predictions": True, "ig_trials_unlimited": False}


@pytest.fixture
def db_app(pg_session):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    catalog.set_level_loader(cm_admin_levels.load_levels)     # les routes /admin lisent les niveaux du catalogue
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize() + " Test", is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    return u


def _client(user: User) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _cm_admin(db, email):
    u = await _user(db, email)
    await make_admin(db, u, ("cm",))
    return u


async def _config(user) -> dict:
    async with _client(user) as c:
        r = await c.get("/api/cm/config")
    assert r.status_code == 200
    return r.json()


async def test_member_gets_content_and_community_only(db_app):
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    got = await _config(anna)
    assert got["apps"] == {"content": True, "community": True, "clip": False, "chain": False}
    assert got["features"] == MEMBER_FEATURES
    assert "apps" not in got["features"]


async def test_cm_admin_gets_every_app_and_same_features(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    await db_app.commit()
    got = await _config(boss)
    assert got["apps"] == {"content": True, "community": True, "clip": True, "chain": True}
    assert got["features"] == {**MEMBER_FEATURES, "flags": True, "ig_trials_unlimited": True}


async def test_admin_features_lists_the_four_app_keys(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        feats = {f["key"]: f for f in (await c.get("/api/cm/admin/features")).json()["features"]}
        rows = (await c.get("/api/cm/admin/users", params={"q": "t.dev"})).json()
    assert APP_KEYS <= set(feats)
    assert {feats[k]["auto"] for k in ("app_content", "app_community")} == {"Tout le monde"}
    assert {feats[k]["auto"] for k in ("app_clip", "app_chain")} == {"Admins de CM"}
    assert APP_KEYS <= {f["key"] for f in rows["features"]}
    assert APP_KEYS <= set(rows["items"][0]["features"])


async def test_app_chain_turned_off_for_one_person(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    other = await _cm_admin(db_app, "other@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        r = await c.put(f"/api/cm/admin/users/{other.id}/features/app_chain", json={"enabled": False})
        assert r.status_code == 200 and r.json()["features"]["app_chain"]["on"] is False
    assert (await _config(other))["apps"] == {"content": True, "community": True, "clip": True, "chain": False}
    assert (await _config(boss))["apps"]["chain"] is True


async def test_app_clip_given_to_a_member_stays_closed(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        for key in ("app_clip", "app_chain"):
            r = await c.put(f"/api/cm/admin/users/{anna.id}/features/{key}", json={"enabled": True})
            assert r.status_code == 200 and r.json()["features"][key]["on"] is True
    assert (await _config(anna))["apps"] == {"content": True, "community": True, "clip": False, "chain": True}


async def test_global_default_off_closes_the_app_for_everyone_without_override(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        assert (await c.put("/api/cm/admin/features/app_community", json={"default": False})).status_code == 200
    assert (await _config(anna))["apps"]["community"] is False
    assert (await _config(boss))["apps"]["community"] is False
