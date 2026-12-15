"""Publication par une automatisation (`content.post.publish`), suite : étape rejouée (cible annulée, autre personne,
compte non modifiable, production notée une fois et commitée aussitôt), refus de la bibliothèque et des droits,
heures de publication, contrôles à l'enregistrement, chemin de l'étape dans une vraie exécution. Vraie base jetable ;
catalogue réel."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from chain_helpers import block, make_user, runs_of
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import T_CANCELLED, CmAsset, CmGroup, CmPost, CmSource, CmTarget, ThreadsAccount
from src.models.cm_chain import CmChainProduced, CmChainRun
from src.models.user import User
from src.services import cm_bricks, cm_events, cm_jobs, threads_service
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import runner as cm_chain_runner
from src.cm.apps.content.posts import ready as cm_post_ready
from src.cm.apps.content.posts import service as cm_posts
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.services.bricks import content_publish
from src.services.cm_bricks import Emitted, RunContext

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

KEY = "content.post.publish"
ADMIN = "admin@example.test"
NOT_IN_LIBRARY = "Vidéo introuvable dans la bibliothèque."


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(threads_service, "is_enabled", lambda: True)
    monkeypatch.setattr(threads_service, "can_publish", lambda acc: True)
    return pg_session


class _Space:
    """Personne admin de CM, son tiroir, un compte Threads et une vidéo de sa bibliothèque."""

    async def make(self, db, email=ADMIN):
        self.db = db
        self.user = await make_user(db, email)
        u = self.user.id
        self.thr = ThreadsAccount(owner_user_id=u, threads_user_id=f"th-{u}", username="ghost",
                                  scopes=threads_service.SCOPES)
        self.source = CmSource(owner_user_id=u, folder_id=f"f-{u}", provider="gdrive")
        db.add_all([self.thr, self.source])
        await db.flush()
        self.asset = CmAsset(source_id=self.source.id, file_id=f"v-{u}", name="clip.mp4", size=10,
                             mime_type="video/mp4", duration_sec=10)
        db.add(self.asset)
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    def ctx(self, dry=False, rule_id=None, run_id=None, path=()):
        return RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=rule_id, run_id=run_id,
                          vars={"trigger": {}, "steps": []}, dry=dry, path=path)

    def text(self, **kw):
        return {"platform": "threads", "kind": "text", "account": f"threads:{self.thr.id}", "source": "text",
                "title": "Annonce", "caption": "Nouveau morceau demain", "when": "delay", "delay_minutes": 60,
                "threads_reply_control": "everyone", **kw}

    def video(self, **kw):
        return self.text(**{"kind": "video", "source": "asset", "asset": self.asset.id, **kw})


def _brick() -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == KEY)


async def _run(space, params, **ctx):
    return await _brick().run(space.ctx(**ctx), params)


async def _count(db, model=CmPost) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def _target(db, post_id) -> CmTarget:
    return (await db.execute(select(CmTarget).where(CmTarget.post_id == post_id)
                             .execution_options(populate_existing=True))).scalar_one()


async def _made(db, run_id) -> set:
    return set((await db.execute(select(CmChainProduced.object_kind, CmChainProduced.object_id)
                                 .where(CmChainProduced.run_id == run_id))).all())


async def _rule_and_run(space, steps):
    rule = await cm_chain.create_rule(space.db, space.user, space.tenant, title="r", enabled=True, definition={
        "trigger": block("content.target.scheduled"), "conditions": [], "steps": steps})
    run = CmChainRun(rule_id=rule.id, rule_version=1, owner_user_id=space.user.id,
                     trigger_key="content.target.scheduled", source_key="test")
    space.db.add(run)
    await space.db.commit()
    return rule, run


async def _emit(space):
    await cm_events.emit(space.db, "content.target.scheduled", drawer=(None, space.user.id), subject=("target", 1),
                         data={"platform": "threads", "account_id": space.thr.id, "post_id": 1})
    await space.db.commit()


async def test_replayed_step_without_a_live_target_on_its_platform(env):
    space = await _Space().make(env)
    first = await _run(space, space.text(), rule_id=7, run_id=9, path=(0,))
    target = await _target(env, first.output["post.id"])
    target.status, target.removed_at = T_CANCELLED, utcnow()
    await env.commit()
    again = await _run(space, space.text(), rule_id=7, run_id=9, path=(0,))
    assert (again.status, again.reason, again.produced) == ("failed", "no_target", ())
    assert await _count(env) == 1


async def test_replayed_step_of_another_person_or_on_a_read_only_account(env):
    space = await _Space().make(env)
    first = await _run(space, space.text(), rule_id=7, run_id=9, path=(0,))
    post = await env.get(CmPost, first.output["post.id"])
    other = User(email="other@example.test", hashed_password="x", name="o", is_active=True)
    env.add(other)
    await env.flush()
    post.user_id = other.id
    await env.commit()
    stranger = await _run(space, space.text(), rule_id=7, run_id=9, path=(0,))
    post.user_id = space.user.id
    await env.commit()
    space.tenant.account_roles = {("threads", space.thr.id): "viewer"}
    read_only = await _run(space, space.text(), rule_id=7, run_id=9, path=(0,))
    for out in (stranger, read_only):
        assert (out.status, out.reason, out.produced) == ("skipped", "access_removed", ())
    assert await _count(env) == 1


async def test_replayed_step_notes_its_production_once_and_commits_it_at_once(env):
    space = await _Space().make(env)
    node = block(KEY, **space.text())
    rule, run = await _rule_and_run(space, [node])
    run_id = run.id
    interrupted = await _run(space, space.text(), rule_id=rule.id, run_id=run_id, path=(0,))
    assert await _made(env, run_id) == set()
    catalog = {b.key: b for b in cm_bricks.catalog()}
    ctx = RunContext(db=env, tenant=space.tenant, owner=space.user, rule_id=rule.id, run_id=run_id,
                     vars={"trigger": {}, "steps": []})
    play = cm_chain_runner._Play(env, run, ctx, catalog, catalog, Emitted(key="test", drawer=(None, space.user.id)))
    assert await play.block(node, [0], None) is None
    await env.rollback()
    made = {("post", interrupted.output["post.id"]), ("target", interrupted.output["target.id"])}
    assert await _made(env, run_id) == made and await _count(env) == 1
    again = await _run(space, space.text(), rule_id=rule.id, run_id=run_id, path=(0,))
    assert again.status == "ok" and again.produced == ()


async def _forbidden_asset(space, case):
    if case == "other_space":
        other = await _Space().make(space.db, "other@example.test")
        return other.asset.id
    if case == "group":
        mine, other = CmGroup(owner_user_id=space.user.id, name="Clips"), \
            CmGroup(owner_user_id=space.user.id, name="Autres")
        space.db.add_all([mine, other])
        await space.db.flush()
        space.source.group_id = mine.id
        space.tenant.group_ids = [other.id]
    if case == "removed":
        space.asset.removed_at = utcnow()
    await space.db.commit()
    return space.asset.id


@pytest.mark.parametrize("case, message", [("other_space", NOT_IN_LIBRARY), ("group", NOT_IN_LIBRARY),
                                           ("removed", "Cette vidéo n'est plus dans le dossier Drive.")])
async def test_library_video_out_of_reach_fails_with_its_message(env, case, message):
    space = await _Space().make(env)
    asset_id = await _forbidden_asset(space, case)
    out = await _run(space, space.video(asset=asset_id))
    assert (out.status, out.reason, out.output["message"]) == ("failed", message, message)
    assert await _count(env) == 0


@pytest.mark.parametrize("case", ["group", "viewer"])
async def test_account_out_of_the_allowed_groups_or_read_only(env, case):
    space = await _Space().make(env)
    if case == "group":
        space.tenant.allowed = set()
    else:
        space.tenant.cm_role = "viewer"
    out = await _run(space, space.text())
    assert (out.status, out.reason) == ("skipped", "access_removed")
    assert await _count(env) == 0


async def test_when_at_a_date_after_a_delay_or_without_a_free_slot(env, monkeypatch):
    space = await _Space().make(env)
    later = utcnow().replace(microsecond=0) + timedelta(hours=3)
    at = await _run(space, space.text(when="at", scheduled_at=later.isoformat() + "Z"))
    assert at.status == "ok", at
    assert (await _target(env, at.output["post.id"])).scheduled_at == later
    past = await _run(space, space.text(when="at", scheduled_at=(utcnow() - timedelta(hours=1)).isoformat() + "Z"))
    assert (past.status, past.reason) == ("failed", "L'heure de publication est déjà passée.")
    before = utcnow()
    delayed = await _run(space, space.text(when="delay", delay_minutes=90))
    scheduled = (await _target(env, delayed.output["post.id"])).scheduled_at
    assert before + timedelta(minutes=90) <= scheduled <= utcnow() + timedelta(minutes=90)
    monkeypatch.setattr(cm_posts, "next_free_slot", _no_slot)
    full = await _run(space, space.text(when="next_slot"))
    assert (full.status, full.reason) == ("skipped", "no_free_slot")
    assert await _count(env) == 2


async def _no_slot(*args, **kwargs):
    return None


async def test_text_in_another_format_or_an_account_that_is_not_one(env):
    space = await _Space().make(env)
    definition = {"trigger": block("content.target.published"), "conditions": [],
                  "steps": [block(KEY, **space.text(kind="video"))]}
    with pytest.raises(HTTPException) as e:
        await cm_chain.create_rule(env, space.user, space.tenant, title="r", definition=definition)
    assert (e.value.status_code, e.value.detail["code"], e.value.detail["path"]) == \
        (422, "invalid", "steps.1.params.kind")
    assert e.value.detail["message"] == content_publish.TEXT_ONLY
    out = await _run(space, space.text(kind="video"))
    assert (out.status, out.reason, out.output["message"]) == ("failed", "invalid", content_publish.TEXT_ONLY)
    label = f"Choisissez un compte {platforms.get('threads').label}."
    assert content_publish.validate(space.text(account=5)) == ("account", label)
    assert content_publish.validate(space.text(account=cm_bricks.to_fill())) is None
    assert content_publish.validate(space.text(account=None)) is None
    assert content_publish.validate(space.text()) is None
    assert await _count(env) == 0


async def test_step_path_inside_a_loop_and_a_condition(env):
    space = await _Space().make(env)
    rule = await cm_chain.create_rule(env, space.user, space.tenant, title="r", enabled=True, definition={
        "trigger": block("content.target.scheduled"), "conditions": [], "steps": [
            block(KEY, **space.text()),
            {**block("chain.flow.for_each", items=[{"n": 1}, {"n": 2}]), "steps": [block(KEY, **space.text())]},
            {**block("chain.flow.if", value="3", op=">=", than="2"), "then": [block(KEY, **space.text())]}]})
    await _emit(space)
    await cm_chain_engine.tick(env)
    (run,) = await runs_of(env, rule.id)
    assert run.status == "succeeded", run.error
    refs = set((await env.execute(select(CmPost.ref))).scalars())
    base = f"chain/{rule.id}/{run.id}"
    assert refs == {f"{base}/0", f"{base}/1.steps.0.0", f"{base}/1.steps.1.0", f"{base}/2.then.0"}


async def test_step_path_is_cleared_after_a_brick_that_raises(env, monkeypatch):
    space = await _Space().make(env)
    rule = await cm_chain.create_rule(env, space.user, space.tenant, title="r", enabled=True, definition={
        "trigger": block("content.target.scheduled"), "conditions": [], "steps": [block(KEY, **space.text())]})
    refs, after = [], []

    async def _boom(*args, ref=None, **kwargs):
        refs.append(ref)
        raise RuntimeError("boom")

    call = cm_chain_runner._Play.call

    async def _spy(self, *args):
        try:
            return await call(self, *args)
        finally:
            after.append(self.ctx.path)

    monkeypatch.setattr(cm_post_ready, "create_text", _boom)
    monkeypatch.setattr(cm_chain_runner._Play, "call", _spy)
    await _emit(space)
    await cm_chain_engine.tick(env)
    (run,) = await runs_of(env, rule.id)
    assert (run.status, run.error) == ("failed", "RuntimeError")
    assert refs == [f"chain/{rule.id}/{run.id}/0"] and after == [()]
    assert await _count(env) == 0
