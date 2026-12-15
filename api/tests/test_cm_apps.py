"""cm.chapote.fr : apps du lanceur (Content, Community, Clip, Chain) dans GET /api/cm/config → apps, réglées par les
clés app_* des apps du registre (src/cm/apps/), et préférences d'interface GET/PATCH /api/cm/profile/apps.
Vraie base jetable ; aucune API externe."""
import httpx
import pytest
from sqlalchemy import select

from app_admins import make_admin
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.models.cm import CmProfile
from src.models.user import User, UserApp
from src.cm.apps.admin.admin import levels as cm_admin_levels
from src.cm.core import features as cm_features
from src.cm.core import notif_catalog as catalog

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

APP_KEYS = {"app_content", "app_community", "app_clip", "app_chain"}
APPS_DEFAULT = {"open": "last", "last": None, "seen": [], "portal_new": True, "hide_unavailable_kinds": False}
MEMBER_FEATURES = {"flags": False, "references": True, "agent_status": True, "dm_routine": True, "stats_v2": True,
                   "copyright_check": True, "predictions": True, "youtube_long": True, "youtube_edit": True,
                   "youtube_captions": True, "youtube_playlists": True, "youtube_format": True,
                   "ig_trials_unlimited": False, "clip_relay": False,
                   **{key: name != "twitch" for name, key in cm_features.PLATFORM_FEATURES.items()}}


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
    assert got["features"] == {**MEMBER_FEATURES, "flags": True, "ig_trials_unlimited": True, "clip_relay": True}


async def test_admin_features_lists_the_four_app_keys(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        feats = {f["key"]: f for f in (await c.get("/api/cm/admin/features")).json()["features"]}
        rows = (await c.get("/api/cm/admin/users", params={"q": "t.dev"})).json()
    assert APP_KEYS <= set(feats)
    assert {feats[k]["auto"] for k in ("app_content", "app_community")} == {"Tout le monde"}
    assert {feats[k]["auto"] for k in ("app_clip", "app_chain", "clip_relay")} == {"Admins de CM"}
    assert feats["clip_relay"]["label"] == "Clip Maker : recherche et liens"
    assert "clip_relay" in rows["items"][0]["features"]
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


async def test_app_clip_given_to_a_member_opens_clip_only(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        for key in ("app_clip", "app_chain"):
            r = await c.put(f"/api/cm/admin/users/{anna.id}/features/{key}", json={"enabled": True})
            assert r.status_code == 200 and r.json()["features"][key]["on"] is True
    got = await _config(anna)
    assert got["apps"] == {"content": True, "community": True, "clip": True, "chain": False}
    assert got["features"]["clip_relay"] is False


async def test_app_clip_turned_off_for_a_cm_admin(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    other = await _cm_admin(db_app, "other@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        assert (await c.put(f"/api/cm/admin/users/{other.id}/features/app_clip", json={"enabled": False})).status_code == 200
    got = await _config(other)
    assert got["apps"]["clip"] is False and got["features"]["clip_relay"] is False


async def test_clip_relay_needs_app_clip(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/clip_relay", json={"enabled": True})
        assert r.status_code == 200 and r.json()["features"]["clip_relay"] == {
            "on": True, "source": "user", "override": True, "note": None}
        got = await _config(anna)
        assert got["apps"]["clip"] is False and got["features"]["clip_relay"] is False
        assert (await c.put(f"/api/cm/admin/users/{anna.id}/features/app_clip", json={"enabled": True})).status_code == 200
        got = await _config(anna)
        assert got["apps"]["clip"] is True and got["features"]["clip_relay"] is True
        assert (await c.put(f"/api/cm/admin/users/{anna.id}/features/clip_relay", json={"enabled": False})).status_code == 200
    got = await _config(anna)
    assert got["apps"]["clip"] is True and got["features"]["clip_relay"] is False


async def test_app_chain_given_to_a_member_stays_closed(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/app_chain", json={"enabled": True})
        assert r.status_code == 200 and r.json()["features"]["app_chain"]["on"] is True
    assert (await _config(anna))["apps"]["chain"] is False


async def test_app_chain_closed_for_cm_admin_without_the_feature(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    other = await _cm_admin(db_app, "other@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        r = await c.put(f"/api/cm/admin/users/{other.id}/features/app_chain", json={"enabled": False})
        assert r.status_code == 200 and r.json()["features"]["app_chain"]["on"] is False
    assert (await _config(other))["apps"]["chain"] is False


async def test_app_chain_open_for_cm_admin(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    await db_app.commit()
    assert (await _config(boss))["apps"]["chain"] is True


async def test_global_default_off_closes_the_app_for_everyone_without_override(db_app):
    boss = await _cm_admin(db_app, "boss@t.dev")
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(boss) as c:
        assert (await c.put("/api/cm/admin/features/app_community", json={"default": False})).status_code == 200
    assert (await _config(anna))["apps"]["community"] is False
    assert (await _config(boss))["apps"]["community"] is False


async def test_apps_prefs_default_without_profile(db_app):
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(anna) as c:
        r = await c.get("/api/cm/profile/apps")
    assert r.status_code == 200 and r.json() == APPS_DEFAULT
    assert await db_app.get(CmProfile, anna.id) is None


async def test_apps_prefs_patch_creates_profile_and_is_read_back(db_app):
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(anna) as c:
        r = await c.patch("/api/cm/profile/apps", json={"open": "community"})
        assert r.status_code == 200 and r.json() == {**APPS_DEFAULT, "open": "community"}
        assert (await c.get("/api/cm/profile/apps")).json() == {**APPS_DEFAULT, "open": "community"}
    prefs_rev = (await db_app.execute(select(CmProfile.prefs_rev).where(CmProfile.user_id == anna.id))).scalar_one()
    assert prefs_rev == 0


async def test_apps_prefs_partial_patch_keeps_other_fields(db_app):
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(anna) as c:
        await c.patch("/api/cm/profile/apps", json={"open": "portal", "last": "clip"})
        r = await c.patch("/api/cm/profile/apps", json={"seen": ["content", "chain", "content"]})
        assert r.json() == {**APPS_DEFAULT, "open": "portal", "last": "clip", "seen": ["content", "chain"]}
        r = await c.patch("/api/cm/profile/apps", json={"last": None, "portal_new": False})
        assert r.json() == {**APPS_DEFAULT, "open": "portal", "seen": ["content", "chain"], "portal_new": False}
        assert (await c.get("/api/cm/profile/apps")).json() == r.json()


@pytest.mark.parametrize("body", [
    {"open": "foo"}, {"last": "foo"}, {"seen": ["foo"]}, {"seen": "content"}, {"portal_new": "maybe"},
    {"open": None}, {"seen": None}, {"portal_new": None}, {"pinned": "content"},
    {"hide_unavailable_kinds": "yes"}, {"hide_unavailable_kinds": None},
])
async def test_apps_prefs_rejects_unknown_values(db_app, body):
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(anna) as c:
        await c.patch("/api/cm/profile/apps", json={"open": "chain"})
        assert (await c.patch("/api/cm/profile/apps", json=body)).status_code == 422
        assert (await c.get("/api/cm/profile/apps")).json() == {**APPS_DEFAULT, "open": "chain"}


async def test_hide_unavailable_kinds_is_kept_per_person(db_app):
    anna = await _user(db_app, "anna@t.dev")
    bob = await _user(db_app, "bob@t.dev")
    await db_app.commit()
    async with _client(anna) as c:
        await c.patch("/api/cm/profile/apps", json={"open": "community"})
        r = await c.patch("/api/cm/profile/apps", json={"hide_unavailable_kinds": True})
        assert r.status_code == 200 and r.json() == {**APPS_DEFAULT, "open": "community", "hide_unavailable_kinds": True}
        r = await c.patch("/api/cm/profile/apps", json={"seen": ["content"]})
        assert r.json()["hide_unavailable_kinds"] is True
        assert (await c.get("/api/cm/profile/apps")).json()["hide_unavailable_kinds"] is True
        r = await c.patch("/api/cm/profile/apps", json={"hide_unavailable_kinds": False})
        assert r.json()["hide_unavailable_kinds"] is False
        await c.patch("/api/cm/profile/apps", json={"hide_unavailable_kinds": True})
    async with _client(bob) as c:
        assert (await c.get("/api/cm/profile/apps")).json() == APPS_DEFAULT


async def test_apps_prefs_leave_profile_untouched(db_app):
    anna = await _user(db_app, "anna@t.dev")
    await db_app.commit()
    async with _client(anna) as c:
        assert (await c.patch("/api/cm/profile", json={"theme": "dark"})).json()["prefs_rev"] == 1
        before = (await c.get("/api/cm/profile")).json()
        await c.patch("/api/cm/profile/apps", json={"open": "community", "seen": ["content", "community"]})
        after = (await c.get("/api/cm/profile")).json()
    assert after == before
    assert set(after) == {"perso_name", "display_name", "palette", "theme", "language", "prefs_rev"}
    assert after["prefs_rev"] == 1 and "apps_prefs" not in after
