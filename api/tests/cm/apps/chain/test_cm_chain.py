"""Chain Maker : accès, catalogue de la personne, règles et versions (cm/apps/chain/service.py). Vraie base jetable ;
registre de briques de test."""
import dataclasses

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app_admins import make_admin
from src.models.cm_chain import CmChainRuleVersion
from src.models.user import User, UserApp
from src.services import cm_bricks
from src.cm.apps.chain import service as cm_chain
from src.cm.core import features as cm_features
from src.cm.core import tenant as cm_tenant

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


async def _noop(*args):
    return cm_bricks.Outcome("ok")


TRIGGER = cm_bricks.Brick(
    key="test.video.age", kind="trigger", version=1, provider="test", label="Vidéo", label_en="Video",
    summary="quand une vidéo a {hours} h", summary_en="when a video is {hours} h old",
    params={"type": "object", "required": ["hours"], "properties": {"hours": {"type": "integer", "minimum": 1}}},
    outputs={"video.views": "number", "video.account": "account"}, source=cm_bricks.Outbox())
ACTION = cm_bricks.Brick(
    key="test.post.add", kind="action", version=1, provider="test", label="Ajouter", label_en="Add",
    summary="ajouter sur {account}", summary_en="add on {account}",
    params={"type": "object", "required": ["account"], "properties": {
        "account": {"type": "integer", "x-source": "accounts"}}},
    outputs={"post.id": "post"}, effect="write", run=_noop, dry_run=_noop)
UNUSABLE = dataclasses.replace(ACTION, key="test.post.publish", run=None, dry_run=None)
DEFINITION = {"trigger": {"key": "test.video.age", "version": 1, "params": {"hours": 48}},
              "steps": [{"key": "test.post.add", "version": 1, "params": {"account": "{{trigger.video.account}}"}}]}


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_SOURCES", {})
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [cm_bricks._declared])
    monkeypatch.setattr(cm_bricks, "_discovered", True)
    monkeypatch.setattr(cm_bricks, "_feature_index", ((), {}))
    bricks = [TRIGGER, ACTION, UNUSABLE]
    cm_bricks.producer(lambda: list(bricks))
    cm_bricks.source("accounts", lambda db, tenant: [{"value": 7, "label": "@ghost"}])
    return bricks


async def _user(db, email: str, admin: bool = True) -> User:
    u = User(email=email, hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        await make_admin(db, u, ("cm",))
    return u


async def _admin(db):
    u = await _user(db, "admin@example.test")
    return u, await cm_tenant.tenant(db, u, None)


async def test_non_admin_with_app_chain_forced_is_refused(pg_session, registry):
    u = await _user(pg_session, "member@example.test", admin=False)
    await cm_features.set_user(pg_session, u.id, "app_chain", True)
    assert await cm_features.has(pg_session, u, "app_chain")
    with pytest.raises(HTTPException) as e:
        await cm_chain.require_access(pg_session, u)
    assert e.value.status_code == 403 and e.value.detail["code"] == "chain_forbidden"
    admin, _ = await _admin(pg_session)
    await cm_chain.require_access(pg_session, admin)


async def test_update_adds_a_version(pg_session, registry):
    u, t = await _admin(pg_session)
    rule = await cm_chain.create_rule(pg_session, u, t, title="Rattrapage", definition=DEFINITION)
    assert rule.version == 1 and rule.definition["schema_version"] == cm_chain.SCHEMA_VERSION
    changed = {**DEFINITION, "trigger": {**DEFINITION["trigger"], "params": {"hours": 72}}}
    rule = await cm_chain.update_rule(pg_session, u, t, rule.id, definition=changed)
    assert rule.version == 2
    rule = await cm_chain.update_rule(pg_session, u, t, rule.id, title="Autre titre", definition=changed)
    assert rule.version == 2 and rule.title == "Autre titre"
    rows = await cm_chain.versions(pg_session, t, rule.id)
    assert [(v.version, v.definition["trigger"]["params"]["hours"]) for v in rows] == [(2, 72), (1, 48)]
    assert all(v.by_user_id == u.id for v in rows)


async def test_rule_refuses_unusable_or_mistyped_bricks(pg_session, registry):
    u, t = await _admin(pg_session)
    unusable = {**DEFINITION, "steps": [{"key": "test.post.publish", "version": 1, "params": {"account": 7}}]}
    with pytest.raises(HTTPException) as e:
        await cm_chain.create_rule(pg_session, u, t, title="x", definition=unusable)
    assert e.value.status_code == 422 and e.value.detail["code"] == "brick_unavailable"
    mistyped = {**DEFINITION, "steps": [{"key": "test.post.add", "version": 1,
                                         "params": {"account": "{{trigger.video.views}}"}}]}
    with pytest.raises(HTTPException) as e:
        await cm_chain.create_rule(pg_session, u, t, title="x", definition=mistyped)
    assert e.value.detail["code"] == "variable_type" and e.value.detail["path"] == "steps.1.params.account"
    assert (await pg_session.execute(select(CmChainRuleVersion))).first() is None


async def test_cut_brick_is_absent_from_catalog(pg_session, registry):
    u, t = await _admin(pg_session)
    cat = await cm_chain.catalog_for(pg_session, u, t, "en")
    assert [b["key"] for b in cat["bricks"]] == ["test.video.age", "test.post.add"]
    assert cat["bricks"][1]["label"] == "Add" and cat["choices"] == {"accounts": [{"value": 7, "label": "@ghost"}]}
    await cm_features.set_default(pg_session, "brick.test.post.add", False, None)
    cat = await cm_chain.catalog_for(pg_session, u, t)
    assert [b["key"] for b in cat["bricks"]] == ["test.video.age"] and cat["choices"] == {}


async def test_template_with_missing_bricks_gives_reason(pg_session, registry):
    u, t = await _admin(pg_session)
    cm_bricks.announce("test.video.threshold", "condition", "test", "relevé à brancher")
    cm_bricks.template("test.catch_up", provider="test", jobs=("video_creator",), title="Rattrapage",
                       title_en="Catch-up", description="d", description_en="d", gain="g", gain_en="g",
                       definition={"trigger": {"key": "test.video.age", "version": 1, "params": {"hours": 48}},
                                   "conditions": [{"key": "test.video.threshold", "version": 1, "params": {}}],
                                   "steps": [{"key": "test.post.add", "version": 1,
                                              "params": {"account": cm_bricks.to_fill()}},
                                             {"key": "test.post.publish", "version": 1, "params": {}}]})
    await cm_features.set_default(pg_session, "brick.test.post.add", False, None)
    (tpl,) = (await cm_chain.catalog_for(pg_session, u, t))["templates"]
    assert tpl["title"] == "Rattrapage"
    assert tpl["missing"] == [{"key": "test.video.threshold", "reason": "announced"},
                              {"key": "test.post.add", "reason": "cut"},
                              {"key": "test.post.publish", "reason": "absent"}]


async def test_rule_from_routine_is_inactive(pg_session, registry):
    u, t = await _admin(pg_session)
    rule = await cm_chain.create_rule(pg_session, u, t, title="r", definition=DEFINITION, enabled=True, via="routine")
    assert rule.enabled is False and rule.created_via == "routine"
    site = await cm_chain.create_rule(pg_session, u, t, title="s", definition=DEFINITION, enabled=True)
    assert site.enabled is True


async def test_activation_needs_filled_params(pg_session, registry):
    u, t = await _admin(pg_session)
    draft = {**DEFINITION, "steps": [{"key": "test.post.add", "version": 1, "params": {"account": {"x-fill": True}}}]}
    rule = await cm_chain.create_rule(pg_session, u, t, title="brouillon", definition=draft)
    with pytest.raises(HTTPException) as e:
        await cm_chain.set_enabled(pg_session, u, t, rule.id, True)
    assert e.value.detail["code"] == "to_fill"
    assert (await cm_chain.set_enabled(pg_session, u, t, rule.id, False)).enabled is False


async def test_reactivate_refused_while_a_brick_is_missing(pg_session, registry):
    u, t = await _admin(pg_session)
    rule = await cm_chain.create_rule(pg_session, u, t, title="r", definition=DEFINITION, enabled=True)
    rule.status, rule.blocked_reason = "blocked", "brick_missing:test.post.add"
    await pg_session.commit()
    registry.remove(ACTION)
    with pytest.raises(HTTPException) as e:
        await cm_chain.reactivate(pg_session, u, t, rule.id)
    assert e.value.status_code == 422 and e.value.detail["code"] == "brick_unavailable"
    assert rule.status == "blocked"
    registry.append(ACTION)
    rule = await cm_chain.reactivate(pg_session, u, t, rule.id)
    assert (rule.status, rule.blocked_reason, rule.enabled) == ("active", None, True)


async def test_rules_stay_in_their_drawer(pg_session, registry):
    u, t = await _admin(pg_session)
    rule = await cm_chain.create_rule(pg_session, u, t, title="r", definition=DEFINITION)
    other = await _user(pg_session, "other@example.test")
    other_t = await cm_tenant.tenant(pg_session, other, None)
    assert await cm_chain.list_rules(pg_session, other_t) == []
    with pytest.raises(HTTPException) as e:
        await cm_chain.get_rule(pg_session, other_t, rule.id)
    assert e.value.status_code == 404
    await cm_chain.delete_rule(pg_session, t, rule.id)
    assert await cm_chain.list_rules(pg_session, t) == []


async def test_loop_children_see_item_and_index():
    loop = dataclasses.replace(ACTION, key="test.loop", params={"type": "object", "properties": {}},
                               outputs={"items": "json", "item": "json", "index": "integer"})
    note = dataclasses.replace(ACTION, key="test.note", params={"type": "object", "properties": {
        "text": {"type": "string"}, "n": {"type": "integer"}, "data": {"type": "object"}}}, outputs={})
    bricks = {b.key: b for b in (TRIGGER, loop, note)}

    def definition(params):
        return {**DEFINITION, "steps": [{"key": "test.loop", "version": 1, "params": {},
                                         "steps": [{"key": "test.note", "version": 1, "params": params}]}]}
    checked = cm_chain.check_definition(
        definition({"text": "n° {{steps.1.index}}", "n": "{{steps.1.index}}", "data": "{{steps.1.item}}"}), bricks,
        activating=True)
    assert checked["steps"][0]["steps"][0]["params"]["n"] == "{{steps.1.index}}"
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(definition({"n": "{{steps.2.index}}"}), bricks, activating=True)
    assert e.value.detail["code"] == "unknown_variable" and e.value.detail["path"] == "steps.1.steps.0.params.n"


def test_definition_size_is_bounded():
    note = dataclasses.replace(ACTION, key="test.note", params={"type": "object", "properties": {}}, outputs={})
    bricks = {b.key: b for b in (TRIGGER, note)}
    step = {"key": "test.note", "version": 1, "params": {}}
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition({**DEFINITION, "steps": [step] * (cm_chain.MAX_BLOCKS + 1)}, bricks, activating=True)
    assert e.value.detail["code"] == "too_big"
    deep = step
    for _ in range(cm_chain.MAX_DEPTH):
        deep = {**step, "steps": [deep]}
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition({**DEFINITION, "steps": [deep]}, bricks, activating=True)
    assert e.value.detail["code"] == "too_big"
