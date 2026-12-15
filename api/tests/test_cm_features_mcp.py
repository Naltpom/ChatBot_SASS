"""Canal mcp des fonctionnalités (cm/core/features.py) : héritage de l'app, exception, réglage global, jamais plus
ouvert que l'app (MCP ≤ App), briques et plan ; canal app inchangé ; interrupteur « MCP disponible ». Vraie base
jetable ; registre de briques de test."""
import pytest
from sqlalchemy import select

from app_admins import make_admin
from src.models.cm_admin import CmFeatureDefault, CmMcpAccess, CmUserFeature, CmUserFeatureMcp
from src.models.user import User, UserApp
from src.services import cm_bricks, cm_plans, cm_waitlist_purge
from src.cm.core import features as cm_features

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

A, B = "brick.test.video.age", "brick.test.post.add"
MCP = cm_features.MCP


async def _noop(*args):
    return cm_bricks.Outcome("ok")


TRIGGER = cm_bricks.Brick(
    key="test.video.age", kind="trigger", version=1, provider="test", label="Vidéo", label_en="Video",
    summary="quand une vidéo a {hours} h", summary_en="when a video is {hours} h old",
    params={"type": "object", "properties": {"hours": {"type": "integer", "minimum": 1}}},
    outputs={"video.views": "number"}, source=cm_bricks.Outbox())
ACTION = cm_bricks.Brick(
    key="test.post.add", kind="action", version=1, provider="test", label="Ajouter", label_en="Add",
    summary="ajouter", summary_en="add", params={"type": "object", "properties": {}},
    outputs={"post.id": "post"}, effect="write", run=_noop, dry_run=_noop)


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_SOURCES", {})
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [cm_bricks._declared])
    monkeypatch.setattr(cm_bricks, "_discovered", True)
    monkeypatch.setattr(cm_bricks, "_feature_index", ((), {}))
    cm_bricks.producer(lambda: [TRIGGER, ACTION])


async def _user(db, email: str, *, admin: bool = False) -> User:
    u = User(email=email, hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        await make_admin(db, u, ("cm",))
    await db.commit()
    return u


async def _app(db, user, key: str) -> bool:
    return await cm_features.has(db, user, key, {})


async def _mcp(db, user, key: str) -> bool:
    return await cm_features.has(db, user, key, {}, channel=MCP)


async def test_mcp_inherits_app_then_exception_then_global(pg_session):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    assert await _mcp(db, anna, "kind_story") is True                       # aucun réglage mcp : état de l'app
    assert await _mcp(db, anna, "flags") is False                           # auto de l'app (équipe) : fermée

    await cm_features.set_default(db, "kind_story", False, None, MCP)
    assert await _mcp(db, anna, "kind_story") is False and await _app(db, anna, "kind_story") is True
    await cm_features.set_user(db, anna.id, "kind_story", True, "essai", channel=MCP)
    assert await _mcp(db, anna, "kind_story") is True                       # exception avant le réglage global
    await cm_features.set_user(db, anna.id, "kind_story", False, channel=MCP)
    await cm_features.set_default(db, "kind_story", True, None, MCP)
    assert await _mcp(db, anna, "kind_story") is False
    await cm_features.set_user(db, anna.id, "kind_story", None, channel=MCP)
    assert await _mcp(db, anna, "kind_story") is True
    await cm_features.set_default(db, "kind_story", None, None, MCP)
    assert await _mcp(db, anna, "kind_story") is True

    assert (await db.execute(select(CmUserFeature))).scalars().all() == []
    assert (await db.execute(select(CmFeatureDefault))).scalars().all() == []


async def test_mcp_never_opens_what_the_app_closes(pg_session):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    await cm_features.set_user(db, anna.id, "kind_story", False, "coupée")
    await cm_features.set_user(db, anna.id, "kind_story", True, channel=MCP)
    await cm_features.set_default(db, "kind_text", False, None)
    await cm_features.set_default(db, "kind_text", True, None, MCP)
    assert not await _mcp(db, anna, "kind_story") and not await _mcp(db, anna, "kind_text")
    assert not await _mcp(db, anna, "flags")
    await cm_features.set_user(db, anna.id, "flags", True, channel=MCP)
    assert not await _mcp(db, anna, "flags")                                # auto de l'app fermée : reste fermée

    app_state = {"on": False, "source": "user", "override": False, "note": "coupée"}
    ov = CmUserFeatureMcp(user_id=anna.id, key="kind_story", enabled=True, note="pour l'IA")
    assert cm_features.decide_mcp(app_state, ov, True) == {"on": False, "source": "app", "override": True,
                                                           "note": "pour l'IA"}
    assert cm_features.decide_mcp({"on": True}, None, None) == {"on": True, "source": "app", "override": None,
                                                                "note": None}
    assert cm_features.decide_mcp({"on": True}, None, False)["source"] == "default"
    assert cm_features.decide_mcp({"on": True}, ov, False) == {"on": True, "source": "user", "override": True,
                                                               "note": "pour l'IA"}


async def test_app_channel_ignores_mcp_settings(pg_session):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    for key in ("kind_story", "platform_tiktok", "app_community"):
        await cm_features.set_default(db, key, False, None, MCP)
        await cm_features.set_user(db, anna.id, key, False, channel=MCP)
        assert await _app(db, anna, key) is True
        assert await cm_features.has(db, anna, key) is True
        assert await cm_features.has(db, anna, key, channel=cm_features.APP) is True
    states = (await cm_features.states_for(db, [anna]))[anna.id]
    assert states["kind_story"] == {"on": True, "source": "auto", "override": None, "note": None}
    assert await cm_features.has(db, None, "kind_story", channel=MCP) is False
    with pytest.raises(ValueError):
        await cm_features.has(db, anna, "kind_story", channel="web")


async def test_mcp_cache_is_separate_from_app(pg_session):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    await cm_features.set_user(db, anna.id, "kind_image", False, channel=MCP)
    cache: dict = {}
    assert await cm_features.has(db, anna, "kind_image", cache) is True
    assert await cm_features.has(db, anna, "kind_image", cache, channel=MCP) is False
    assert await cm_features.has(db, anna, "kind_image", cache) is True


async def test_mcp_bricks_follow_the_plan_through_the_app(pg_session, registry):
    db = pg_session
    u = await _user(db, "titulaire@t.dev", admin=True)
    assert await _mcp(db, u, A) and await _mcp(db, u, B)                   # règle auto de l'app (admins de CM)
    plan = await cm_plans.create(db, code="dix", label="10 €", price_cents=1000, features=[A])
    await cm_plans.assign(db, u.id, plan.id)
    assert await _mcp(db, u, A) and not await _mcp(db, u, B)               # hors plan : fermée dans l'app
    await cm_features.set_user(db, u.id, B, True, channel=MCP)
    assert not await _mcp(db, u, B)
    await cm_features.set_default(db, A, False, None, MCP)
    assert not await _mcp(db, u, A) and await _app(db, u, A)
    with pytest.raises(cm_features.UnknownFeature):
        await cm_features.set_user(db, u.id, "brick.inconnue", True, channel=MCP)
    with pytest.raises(cm_features.UnknownFeature):
        await cm_features.set_default(db, "inconnue", True, None, MCP)


async def test_feature_out_and_default_map_per_channel(pg_session, registry):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    await cm_features.set_default(db, "flags", False, None, MCP)
    await cm_features.set_user(db, anna.id, "flags", True, channel=MCP)
    await cm_features.set_default(db, A, False, None, MCP)
    app_flags = (await cm_features.feature_out(db, "flags"))[0]
    mcp_flags = (await cm_features.feature_out(db, "flags", channel=MCP))[0]
    assert (app_flags["default"], app_flags["users_on"]) == (None, 0)
    assert (mcp_flags["default"], mcp_flags["users_on"], mcp_flags["users_off"]) == (False, 1, 0)
    assert set(app_flags) == set(mcp_flags)
    found = await cm_features.mcp_default_map(db)
    assert found["flags"] is False and found[A] is False and found[B] is None and found["kind_story"] is None
    assert set(found) == {f.key for f in cm_features.REGISTRY} | {A, B}


async def test_mcp_access_switch(pg_session):
    db = pg_session
    boss = await _user(db, "boss@t.dev", admin=True)
    anna = await _user(db, "anna@t.dev")
    assert await cm_features.mcp_enabled(db, anna) is False
    assert await cm_features.mcp_enabled(db, None) is False
    assert await cm_features.mcp_access(db, anna.id) == {"enabled": False, "set_by_id": None, "updated_at": None}
    await cm_features.set_mcp_access(db, anna.id, True, boss.id)
    assert await cm_features.mcp_enabled(db, anna) is True
    got = await cm_features.mcp_access(db, anna.id)
    assert got["enabled"] is True and got["set_by_id"] == boss.id and got["updated_at"].endswith("Z")
    assert await cm_features.mcp_enabled_ids(db, [anna.id, boss.id]) == {anna.id}
    await cm_features.set_mcp_access(db, anna.id, False, boss.id)
    assert await cm_features.mcp_enabled(db, anna) is False
    assert (await cm_features.mcp_access(db, anna.id))["set_by_id"] == boss.id
    assert await cm_features.mcp_enabled_ids(db, []) == set()


@pytest.mark.parametrize("row", ["mcp_access", "mcp_feature"])
async def test_mcp_rows_count_as_activity_for_the_waitlist_purge(pg_session, row):
    db = pg_session
    anna = await _user(db, "anna@t.dev")
    quiet = await _user(db, "quiet@t.dev")
    db.add(CmMcpAccess(user_id=anna.id, enabled=False) if row == "mcp_access"
           else CmUserFeatureMcp(user_id=anna.id, key="kind_story", enabled=False))
    await db.commit()
    idle = set((await db.execute(select(User.id).where(
        *[~e for e in cm_waitlist_purge._activity_sql()]))).scalars())
    assert quiet.id in idle and anna.id not in idle
