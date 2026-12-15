"""Plans de cm (services/cm_plans.py) et droit d'une brique (cm/core/features.py) : ordre de décision, validation,
attribution, lecture du plan une fois par requête. Vraie base jetable ; registre de briques de test."""
import pytest
from sqlalchemy import delete, event

from app_admins import make_admin
from src.models.cm_plans import CmPlan, CmUserPlan
from src.models.user import User, UserApp
from src.services import cm_bricks, cm_plans
from src.cm.apps.chain import service as cm_chain
from src.cm.core import features as cm_features

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

A, B = "brick.test.video.age", "brick.test.post.add"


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


async def _user(db, email: str) -> User:
    u = User(email=email, hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    await make_admin(db, u, ("cm",))
    return u


async def _on(db, user, key: str) -> bool:
    return await cm_features.has(db, user, key, {})


async def test_brick_order_exception_then_global_off_then_plan_then_global_on_then_auto(pg_session, registry):
    db = pg_session
    u = await _user(db, "titulaire@example.test")
    assert await _on(db, u, A) and await _on(db, u, B)                      # sans plan : règle auto (admins de CM)
    plan = await cm_plans.create(db, code="dix", label="10 €", price_cents=1000, features=[A])
    await cm_plans.assign(db, u.id, plan.id)
    assert await _on(db, u, A) and not await _on(db, u, B)                  # plan : hors plan fermée
    await cm_features.set_default(db, B, True, None)
    assert not await _on(db, u, B)                                          # « activée » globale : après le plan
    await cm_features.set_default(db, A, False, None)
    assert not await _on(db, u, A)                                          # coupure globale : avant le plan
    await cm_features.set_user(db, u.id, A, True, "essai")
    await cm_features.set_user(db, u.id, B, True)
    assert await _on(db, u, A) and await _on(db, u, B)                      # exception : avant tout
    await cm_features.set_user(db, u.id, A, None)
    await cm_features.set_user(db, u.id, B, False)
    assert not await _on(db, u, A) and not await _on(db, u, B)
    await cm_features.set_user(db, u.id, B, None)
    await cm_features.set_default(db, A, None, None)
    await cm_plans.assign(db, u.id, None)
    assert await _on(db, u, A) and await _on(db, u, B)                      # plan retiré : défaut


async def test_brick_outside_plan_is_closed_for_the_holder_only(pg_session, registry):
    db = pg_session
    holder, other = await _user(db, "h@example.test"), await _user(db, "o@example.test")
    plan = await cm_plans.create(db, code="dix", label="10 €", features=[A], limits={"chain_rules": 5})
    await cm_plans.assign(db, holder.id, plan.id)
    assert set(await cm_chain.open_bricks(db, holder)) == {"test.video.age"}
    assert set(await cm_chain.open_bricks(db, other)) == {"test.video.age", "test.post.add"}
    await cm_features.set_user(db, holder.id, B, True)
    assert set(await cm_chain.open_bricks(db, holder)) == {"test.video.age", "test.post.add"}


async def test_plan_never_decides_registry_keys(pg_session, registry):
    db = pg_session
    u = await _user(db, "h@example.test")
    plan = await cm_plans.create(db, code="vide", label="Vide")
    await cm_plans.assign(db, u.id, plan.id)
    assert await _on(db, u, "app_chain") and await _on(db, u, "app_clip")
    assert not await _on(db, u, A)
    with pytest.raises(cm_plans.PlanError) as e:
        await cm_plans.update(db, plan.id, features=["app_chain"])
    assert (e.value.status, e.value.code) == (422, "plan_feature_invalid")


async def test_plan_validation_and_conflicts(pg_session, registry):
    db = pg_session
    u = await _user(db, "h@example.test")

    async def refused(coro, status, code):
        with pytest.raises(cm_plans.PlanError) as e:
            await coro
        assert (e.value.status, e.value.code) == (status, code)
        assert e.value.detail["code"] == code and e.value.detail["message"]

    await refused(cm_plans.create(db, code="x", label="X", features=["brick.test.nope"]), 422, "plan_feature_unknown")
    await refused(cm_plans.create(db, code="x", label="X", features=["flags"]), 422, "plan_feature_invalid")
    await refused(cm_plans.create(db, code="x", label="X", features="brick.test.video.age"), 422,
                  "plan_feature_invalid")
    await refused(cm_plans.create(db, code="x", label="X", limits={"hooks_max": 3}), 422, "plan_limit_unknown")
    await refused(cm_plans.create(db, code="x", label="X", limits={"chain_rules": -1}), 422, "plan_limit_invalid")
    await refused(cm_plans.create(db, code="x", label="X", limits={"chain_rules": True}), 422, "plan_limit_invalid")
    await refused(cm_plans.create(db, code="Dix €", label="X"), 422, "plan_code_invalid")
    await refused(cm_plans.create(db, code="x", label=" "), 422, "plan_label_invalid")
    await refused(cm_plans.create(db, code="x", label="X", price_cents=-5), 422, "plan_price_invalid")

    plan = await cm_plans.create(db, code="dix", label="10 €", price_cents=1000, features=[B, A, A],
                                 limits={"chain_rules": 5, "chain_runs_month": 300})
    assert plan.features == [B, A]
    assert plan.limits == {"chain_rules": 5, "chain_runs_month": 300, "clip_jobs_month": None}
    other = await cm_plans.create(db, code="vingt", label="20 €")
    await refused(cm_plans.create(db, code="dix", label="Autre"), 409, "plan_code_taken")
    await refused(cm_plans.update(db, other.id, code="dix"), 409, "plan_code_taken")
    await refused(cm_plans.update(db, 999999, label="X"), 404, "plan_not_found")
    updated = await cm_plans.update(db, plan.id, label="Dix", limits={"clip_jobs_month": 2})
    assert updated.code == "dix" and updated.price_cents == 1000
    assert updated.limits == {"chain_rules": None, "chain_runs_month": None, "clip_jobs_month": 2}

    await refused(cm_plans.assign(db, u.id, 999999), 404, "plan_not_found")
    await refused(cm_plans.assign(db, 999999, plan.id), 404, "user_not_found")
    await cm_plans.assign(db, u.id, plan.id)
    await refused(cm_plans.delete(db, plan.id), 409, "plan_in_use")
    await cm_plans.assign(db, u.id, other.id)
    assert (await cm_features.user_plan(db, u.id)).code == "vingt"
    await cm_plans.delete(db, plan.id)
    await refused(cm_plans.delete(db, plan.id), 404, "plan_not_found")


async def test_plan_is_read_once_per_request_cache(pg_session, registry):
    db = pg_session
    u = await _user(db, "h@example.test")
    plan = await cm_plans.create(db, code="dix", label="10 €", features=[A], limits={"chain_runs_month": 300})
    await cm_plans.assign(db, u.id, plan.id)

    reads = []
    engine = db.bind.sync_engine

    def count(conn, cursor, statement, *args):
        if "cm_user_plans" in statement:
            reads.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        assert set(await cm_chain.open_bricks(db, u)) == {"test.video.age"}
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(reads) == 1

    cache: dict = {}
    assert not await cm_features.has(db, u, B, cache)
    await db.execute(delete(CmUserPlan).where(CmUserPlan.user_id == u.id))
    await db.commit()
    assert not await cm_features.has(db, u, B, cache)                      # même requête : plan déjà lu
    assert await cm_plans.limit_of(db, u.id, "chain_runs_month", cache) == 300
    assert (await cm_features.user_plan(db, u.id, cache)).features == frozenset({A})
    assert await cm_features.has(db, u, B, {})                             # nouvelle requête : relu, sans plan
    assert await cm_plans.limit_of(db, u.id, "chain_runs_month") is None
    with pytest.raises(ValueError):
        await cm_plans.limit_of(db, u.id, "hooks_max")


async def test_user_exception_accepts_known_brick_keys_only(pg_session, registry):
    db = pg_session
    u = await _user(db, "h@example.test")
    await cm_features.set_user(db, u.id, B, False, "coupée pour elle")
    assert not await _on(db, u, B)
    assert (await cm_features.overrides(db, [u.id]))[u.id][B].note == "coupée pour elle"
    for key in ("brick.test.nope", "nope"):
        with pytest.raises(cm_features.UnknownFeature):
            await cm_features.set_user(db, u.id, key, False)


async def test_plan_with_a_brick_gone_from_the_catalog_stays_editable(pg_session, registry, monkeypatch):
    db = pg_session
    plan = await cm_plans.create(db, code="dix", label="10 €", features=[A, B])
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [cm_bricks._declared])
    monkeypatch.setattr(cm_bricks, "_feature_index", ((), {}))
    cm_bricks.producer(lambda: [TRIGGER])
    assert (await cm_plans.update(db, plan.id, label="Dix", features=[A, B])).features == [B, A]
    with pytest.raises(cm_plans.PlanError) as e:
        await cm_plans.update(db, plan.id, features=[A, B, "brick.test.nope"])
    assert (e.value.status, e.value.code, e.value.detail["key"]) == (422, "plan_feature_unknown", "brick.test.nope")
    assert (await cm_plans.update(db, plan.id, features=[A])).features == [A]
    with pytest.raises(cm_plans.PlanError) as e:
        await cm_plans.update(db, plan.id, features=[A, B])
    assert (e.value.code, e.value.detail["key"]) == ("plan_feature_unknown", B)


async def test_assigning_a_plan_deleted_meanwhile_answers_not_found(pg_session, registry, monkeypatch):
    db = pg_session
    uid = (await _user(db, "h@example.test")).id
    await db.commit()
    real_get = db.get

    async def get(model, ident, **kw):              # le plan existait encore au moment de la vérification
        return CmPlan(id=ident, code="parti", label="Parti") if model is CmPlan else await real_get(model, ident, **kw)
    monkeypatch.setattr(db, "get", get)
    with pytest.raises(cm_plans.PlanError) as e:
        await cm_plans.assign(db, uid, 999999)
    assert (e.value.status, e.value.code) == (404, "plan_not_found")
    monkeypatch.setattr(db, "get", real_get)
    assert await db.get(CmUserPlan, uid) is None
