"""Briques de Content (services/bricks/content*.py) : déclencheurs des cibles, conditions, ajout de plateformes,
brouillon, relance, références, sources de choix et modèle « rattrapage », sur une vraie base."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select

from app_admins import make_admin

from src.core.time import utcnow
from src.models.cm import (
    POST_READY, T_CANCELLED, T_DRAFT, T_FAILED, T_SCHEDULED,
    CmGroup, CmGroupAccount, CmGroupShare, CmPost, CmRefKey, CmRefValue, CmTarget, InstagramAccount,
)
from src.models.cm_events import CmEvent
from src.models.user import User
from src.services import cm_bricks, cm_jobs
from src.cm.apps.chain import service as cm_chain
from src.cm.core import features as cm_features
from src.cm.core import tenant as cm_tenant
from src.services.cm_bricks_check import check_template

cm_bricks.discover()
TIKTOK = 7


@pytest.fixture(autouse=True)
def no_launch(monkeypatch):
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)


def _brick(key: str) -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == key)


async def _user(db, email: str) -> User:
    u = User(email=email, name=email.split("@")[0], hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    return u


async def _ig(db, owner: User) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id, mode="routine", username=f"ig.{owner.id}")
    db.add(acc)
    await db.flush()
    return acc


async def _post(db, owner: User, *targets: dict, **kw) -> CmPost:
    p = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Clair de lune", video_size=1, status=POST_READY,
               media_path="/tmp/clip.mp4", ref="kiwi/1", **kw)
    db.add(p)
    await db.flush()
    for t in targets:
        db.add(CmTarget(post_id=p.id, scheduled_at=utcnow() + timedelta(hours=2), **t))
    await db.commit()
    return p


def _tt(status=T_SCHEDULED, **kw) -> dict:
    return {"platform": "tiktok", "account_id": TIKTOK, "status": status, **kw}


async def _ctx(db, owner: User, viewer: User = None, **trigger) -> cm_bricks.RunContext:
    tenant = await cm_tenant.drawer(db, viewer or owner, owner.id)
    return cm_bricks.RunContext(db=db, tenant=tenant, owner=viewer or owner, rule_id=None, run_id=None,
                                vars={"trigger": trigger})


async def _count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def _events(db, key: str) -> list[CmEvent]:
    return list((await db.execute(select(CmEvent).where(CmEvent.key == key).order_by(CmEvent.id))).scalars())


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_present_or_removed_platform_is_skipped_and_no_post_is_created(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    p = await _post(db, u, _tt(), {"platform": "instagram", "account_id": ig.id, "status": T_CANCELLED,
                                   "removed_at": utcnow()})
    posts, targets = await _count(db, CmPost), await _count(db, CmTarget)
    out = await _brick("content.post.add_platforms").run(
        await _ctx(db, u, **{"post.id": p.id}), {"accounts": [f"tiktok:{TIKTOK}", f"instagram:{ig.id}"]})
    assert (out.status, out.reason) == ("skipped", "already_present")
    assert out.output["skipped"] == [{"platform": "tiktok", "reason": "already_present"},
                                     {"platform": "instagram", "reason": "removed"}]
    assert (await _count(db, CmPost), await _count(db, CmTarget)) == (posts, targets)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dry_run_writes_nothing_then_run_adds_the_platform(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    p = await _post(db, u, _tt())
    brick = _brick("content.post.add_platforms")
    params = {"accounts": [f"instagram:{ig.id}"], "when": "delay", "delay_minutes": 30}
    ctx = await _ctx(db, u, **{"post.id": p.id})
    ctx.dry = True
    dry = await brick.dry_run(ctx, params)
    assert dry.status == "ok" and dry.produced == ()
    assert [(a["platform"], a["target_id"]) for a in dry.output["added"]] == [("instagram", None)]
    assert await _count(db, CmTarget) == 1 and await _events(db, "content.target.scheduled") == []

    out = await brick.run(await _ctx(db, u, **{"post.id": p.id}), params)
    added = (await db.execute(select(CmTarget).where(CmTarget.platform == "instagram"))).scalar_one()
    assert (out.status, out.produced) == ("ok", (("target", added.id),))
    assert added.status == T_SCHEDULED and added.post_id == p.id
    assert timedelta(minutes=29) < added.scheduled_at - utcnow() <= timedelta(minutes=30)
    assert await _count(db, CmPost) == 1
    assert [e.subject_id for e in await _events(db, "content.target.scheduled")] == [added.id]
    again = await brick.run(await _ctx(db, u, **{"post.id": p.id}), params)
    assert (again.status, again.reason) == ("skipped", "already_present")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_next_free_slot_is_used_by_default(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    p = await _post(db, u, _tt())
    out = await _brick("content.post.add_platforms").run(
        await _ctx(db, u, **{"post.id": p.id}), {"accounts": [f"instagram:{ig.id}"]})
    added = (await db.execute(select(CmTarget).where(CmTarget.platform == "instagram"))).scalar_one()
    assert out.status == "ok" and added.scheduled_at >= utcnow() + timedelta(minutes=14)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_no_longer_shared_gives_access_removed(pg_session):
    db = pg_session
    owner, guest = await _user(db, "o@t.dev"), await _user(db, "g@t.dev")
    ig = await _ig(db, owner)
    shares = []
    for name, platform, account_id in (("TikTok", "tiktok", TIKTOK), ("Instagram", "instagram", ig.id)):
        g = CmGroup(owner_user_id=owner.id, name=name)
        db.add(g)
        await db.flush()
        db.add(CmGroupAccount(group_id=g.id, platform=platform, account_id=account_id))
        share = CmGroupShare(group_id=g.id, email=guest.email, user_id=guest.id, role="editor", status="accepted",
                             invited_by_user_id=owner.id)
        db.add(share)
        shares.append(share)
    p = await _post(db, owner, _tt())
    brick, params = _brick("content.post.add_platforms"), {"accounts": [f"instagram:{ig.id}"]}
    ctx = await _ctx(db, owner, guest, **{"post.id": p.id})
    ctx.dry = True
    assert (await brick.dry_run(ctx, params)).status == "ok"

    await db.execute(delete(CmGroupShare).where(CmGroupShare.id == shares[1].id))
    await db.commit()
    out = await brick.run(await _ctx(db, owner, guest, **{"post.id": p.id}), params)
    assert (out.status, out.reason) == ("skipped", "access_removed")
    assert await _count(db, CmTarget) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retry_once_and_second_failure_triggers_again(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    await _post(db, u, {"platform": "instagram", "account_id": ig.id, "status": T_SCHEDULED})
    t = (await db.execute(select(CmTarget))).scalar_one()
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")
    await db.commit()
    retry = _brick("content.target.retry")

    out = await retry.run(await _ctx(db, u, **{"target.id": t.id}), {})
    assert out.status == "ok" and t.status == T_SCHEDULED
    second = await retry.run(await _ctx(db, u, **{"target.id": t.id}), {})
    assert (second.status, second.reason) == ("skipped", "not_failed")

    t.attempts = 1
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")
    await db.commit()
    failures = await _events(db, "content.target.failed")
    assert len(failures) == 2
    trigger = _brick("content.target.failed")
    assert await trigger.evaluate(await _ctx(db, u), {}, cm_bricks.Emitted.from_row(failures[1]))
    third = await retry.run(await _ctx(db, u, **{"target.id": t.id}), {})
    assert (third.status, third.reason) == ("skipped", "already_retried") and t.status == T_FAILED
    assert (await retry.dry_run(await _ctx(db, u, **{"target.id": t.id}), {})).reason == "already_retried"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retry_on_a_revoked_account_of_the_drawer_cannot_publish(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    await _post(db, u, {"platform": "instagram", "account_id": ig.id, "status": T_FAILED})
    t = (await db.execute(select(CmTarget))).scalar_one()
    ig.revoked_at = utcnow()
    await db.commit()
    retry = _brick("content.target.retry")
    for out in (await retry.dry_run(await _ctx(db, u, **{"target.id": t.id}), {}),
                await retry.run(await _ctx(db, u, **{"target.id": t.id}), {})):
        assert (out.status, out.reason) == ("skipped", "cannot_publish")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trigger_variables_read_from_a_cm_events_row(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    g = CmGroup(owner_user_id=u.id, name="Ghost Hands")
    db.add(g)
    await db.flush()
    db.add(CmGroupAccount(group_id=g.id, platform="instagram", account_id=ig.id))
    p = await _post(db, u, {"platform": "instagram", "account_id": ig.id, "status": T_SCHEDULED})
    t = (await db.execute(select(CmTarget))).scalar_one()
    cm_jobs.fail_target(t, "upload_failed", "Envoi refusé")
    await db.commit()
    row = (await _events(db, "content.target.failed"))[0]
    out = await _brick("content.target.failed").run(await _ctx(db, u), {}, cm_bricks.Emitted.from_row(row))
    assert out == {
        "post.id": p.id, "post.ref": "kiwi/1", "post.title": "Clair de lune", "post.kind": "video",
        "target.id": t.id, "target.platform": "instagram", "target.account": f"instagram:{ig.id}",
        "target.status": T_FAILED, "target.url": None, "target.error_message": "Envoi refusé",
        "target.fail_reason": "upload_failed", "target.scheduled_at": t.scheduled_at.isoformat() + "Z",
        "group": g.id,
    }


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trigger_filters_platforms_accounts_groups(pg_session):
    db = pg_session
    u, other = await _user(db, "a@t.dev"), await _user(db, "b@t.dev")
    ig = await _ig(db, u)
    mine, empty = CmGroup(owner_user_id=u.id, name="Ghost Hands"), CmGroup(owner_user_id=u.id, name="Vide")
    db.add_all([mine, empty])
    await db.flush()
    db.add(CmGroupAccount(group_id=mine.id, platform="instagram", account_id=ig.id))
    await db.commit()
    event = cm_bricks.Emitted(key="content.target.failed", drawer=(None, u.id), subject=("target", 1),
                              data={"platform": "instagram", "account_id": ig.id, "post_id": 1})
    trigger, ctx = _brick("content.target.failed"), await _ctx(db, u)
    for params, expected in (
            ({}, True), ({"platforms": ["tiktok"]}, False), ({"platforms": ["instagram", "tiktok"]}, True),
            ({"accounts": [f"instagram:{ig.id}"]}, True), ({"accounts": [f"instagram:{ig.id + 1}"]}, False),
            ({"groups": [mine.id]}, True), ({"groups": [empty.id]}, False),
            ({"platforms": ["instagram"], "groups": [empty.id]}, False)):
        assert await trigger.evaluate(ctx, params, event) is expected, params
    g = CmGroup(owner_user_id=other.id, name="Autre")
    db.add(g)
    await db.flush()
    db.add(CmGroupAccount(group_id=g.id, platform="instagram", account_id=ig.id))
    await db.commit()
    assert not await trigger.evaluate(ctx, {"groups": [g.id]}, event)
    elsewhere = cm_bricks.Emitted(key=event.key, drawer=(None, other.id), subject=event.subject, data=event.data)
    assert not await trigger.evaluate(ctx, {}, elsewhere)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_variables_of_a_target_of_another_drawer_are_not_read(pg_session):
    db = pg_session
    u, other = await _user(db, "a@t.dev"), await _user(db, "b@t.dev")
    p = await _post(db, other, _tt(T_FAILED, error_message="Envoi refusé"))
    t = (await db.execute(select(CmTarget))).scalar_one()
    event = cm_bricks.Emitted(key="content.target.failed", drawer=(None, other.id), subject=("target", t.id),
                              data={"platform": "tiktok", "account_id": TIKTOK, "post_id": p.id})
    out = await _brick("content.target.failed").run(await _ctx(db, u), {}, event)
    assert (out["post.title"], out["target.status"], out["target.error_message"]) == (None, None, None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_conditions_on_platform_and_target_status(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    p = await _post(db, u, _tt(T_FAILED), {"platform": "youtube", "account_id": 3, "status": T_CANCELLED})
    t = (await db.execute(select(CmTarget).where(CmTarget.platform == "tiktok"))).scalar_one()
    ctx = await _ctx(db, u, **{"post.id": p.id, "target.id": t.id})
    on_platform, status = _brick("content.post.on_platform"), _brick("content.target.status")
    assert await on_platform.evaluate(ctx, {"platform": "tiktok"})
    assert not await on_platform.evaluate(ctx, {"platform": "youtube"})
    assert await on_platform.evaluate(ctx, {"platform": "youtube", "present": False})
    assert await status.evaluate(ctx, {"status": "failed"})
    no_post = await _ctx(db, u)
    assert not await on_platform.evaluate(no_post, {"platform": "youtube", "present": False})
    assert not await status.evaluate(ctx, {"status": "pending"})
    stranger = await _user(db, "b@t.dev")
    assert not await status.evaluate(await _ctx(db, stranger, **{"target.id": t.id}), {"status": "failed"})


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_schedule_draft_once(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    p = await _post(db, u, {"platform": "instagram", "account_id": ig.id, "status": T_DRAFT}, draft_at=utcnow())
    brick = _brick("content.post.schedule_draft")
    out = await brick.run(await _ctx(db, u, **{"post.id": p.id}), {})
    t = (await db.execute(select(CmTarget))).scalar_one()
    assert out.status == "ok" and t.status == T_SCHEDULED and p.draft_at is None
    again = await brick.run(await _ctx(db, u, **{"post.id": p.id}), {})
    assert (again.status, again.reason) == ("skipped", "not_draft")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_schedule_draft_refusals_are_named(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    brick = _brick("content.post.schedule_draft")
    empty = await _post(db, u, {"platform": "instagram", "account_id": ig.id, "status": T_CANCELLED},
                        draft_at=utcnow())
    out = await brick.dry_run(await _ctx(db, u, **{"post.id": empty.id}), {})
    assert (out.status, out.reason) == ("skipped", "nothing_to_schedule")

    late = await _post(db, u, draft_at=utcnow())
    db.add(CmTarget(post_id=late.id, platform="instagram", account_id=ig.id, status=T_DRAFT,
                    scheduled_at=utcnow() - timedelta(minutes=5)))
    await db.commit()
    ctx = await _ctx(db, u, **{"post.id": late.id})
    assert (await brick.dry_run(ctx, {})).reason == "schedule_passed"
    assert (await brick.run(ctx, {})).reason == "schedule_passed"
    assert (await brick.dry_run(ctx, {"when": "now"})).status == "ok"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_actions_without_a_subject_are_skipped(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    ctx = await _ctx(db, u, **{"video.id": 4})
    for key, params, reason in (
            ("content.post.add_platforms", {"accounts": [f"instagram:{ig.id}"]}, "no_post"),
            ("content.post.schedule_draft", {}, "no_post"),
            ("content.post.clear_reference", {"key": "url_music"}, "no_post"),
            ("content.target.retry", {}, "no_target")):
        brick = _brick(key)
        for fn in (brick.dry_run, brick.run):
            out = await fn(ctx, params)
            assert (out.status, out.reason) == ("skipped", reason), key
    assert await _count(db, CmTarget) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_set_then_clear_reference(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    db.add(CmRefKey(owner_user_id=u.id, key="url_music", label="Partition", kind="url"))
    p = await _post(db, u, _tt())
    set_ref, clear_ref = _brick("content.post.set_reference"), _brick("content.post.clear_reference")
    bad = await set_ref.dry_run(await _ctx(db, u, **{"post.id": p.id}), {"key": "url_music", "value": "pas un lien"})
    assert (bad.status, bad.reason) == ("failed", "invalid")
    out = await set_ref.run(await _ctx(db, u, **{"post.id": p.id}),
                            {"key": "url_music", "value": "https://music.chapote.fr/clair"})
    row = (await db.execute(select(CmRefValue))).scalar_one()
    assert out.status == "ok" and (row.post_id, row.value, row.set_by) == (p.id, "https://music.chapote.fr/clair",
                                                                           "chain")
    assert (await clear_ref.run(await _ctx(db, u, **{"post.id": p.id}), {"key": "url_music"})).status == "ok"
    assert await _count(db, CmRefValue) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sources_list_the_choices_of_the_drawer(pg_session):
    db = pg_session
    u, other = await _user(db, "a@t.dev"), await _user(db, "b@t.dev")
    ig = await _ig(db, u)
    await _ig(db, other)
    db.add_all([CmGroup(owner_user_id=u.id, name="Ghost Hands"), CmGroup(owner_user_id=other.id, name="Autre"),
                CmRefKey(owner_user_id=u.id, key="url_music", label="Partition", kind="url")])
    await db.commit()
    tenant = (await _ctx(db, u)).tenant
    assert {"value": "instagram", "label": "Instagram"} in await cm_bricks.choices_for("platforms", db, tenant)
    assert [c["value"] for c in await cm_bricks.choices_for("accounts", db, tenant)] == [f"instagram:{ig.id}"]
    assert [c["label"] for c in await cm_bricks.choices_for("groups", db, tenant)] == ["Ghost Hands"]
    assert await cm_bricks.choices_for("ref_keys", db, tenant) == [{"value": "url_music", "label": "Partition"}]


def _catch_up() -> cm_bricks.Template:
    return next(t for t in cm_bricks.templates() if t.key == "content.catch_up")


def test_catch_up_template_passes_check_and_its_values_fit_the_bricks():
    t = _catch_up()
    assert check_template(t) == [] and t.jobs == ("video_creator",)
    assert cm_bricks.template_bricks(t) == ["content.video.age", "content.video.metric", "content.post.on_platform",
                                           "chain.runs.daily_max", "content.post.add_platforms"]
    bricks = {b.key: b for b in cm_bricks.catalog()}
    cm_chain.check_definition(t.definition, bricks, activating=False)
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(t.definition, bricks, activating=True)
    assert e.value.detail["code"] == "to_fill" and e.value.detail["path"] == "trigger.params.accounts"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_catch_up_template_is_usable_by_a_cm_admin_unless_a_brick_is_cut(pg_session):
    db = pg_session
    u = await _user(db, "admin@t.dev")
    await make_admin(db, u, ("cm",))
    tenant = await cm_tenant.tenant(db, u, None)
    tpl = next(x for x in (await cm_chain.catalog_for(db, u, tenant))["templates"] if x["key"] == "content.catch_up")
    assert tpl["missing"] == [] and tpl["title"] == "Rattrapage"
    await cm_features.set_default(db, "brick.content.video.age", False, None)
    tpl = next(x for x in (await cm_chain.catalog_for(db, u, tenant, "en"))["templates"]
               if x["key"] == "content.catch_up")
    assert tpl["missing"] == [{"key": "content.video.age", "reason": "cut"}] and tpl["title"] == "Catch-up"
