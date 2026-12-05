"""Publication par une automatisation, `source=post` de `content.post.publish` : une cible ajoutée à une publication
existante par `cm_posts.add_targets` (blocs chaînés dans une vraie exécution, TikTok en brouillon, refus de
l'adaptateur sans toucher à la publication, étape rejouée, publication hors d'atteinte, plateforme déjà présente,
essai à blanc), et le sujet `post.id` repris de la dernière étape jouée. Vraie base jetable ; catalogue réel."""
import pytest
from sqlalchemy import func, select

from chain_helpers import block, make_user, runs_of, steps_of
from src.core.config import settings
from src.models.cm import CmAsset, CmPost, CmSource, CmTarget, FacebookPage, InstagramAccount, ThreadsAccount
from src.models.cm_chain import CmChainProduced, CmChainRun
from src.models.tiktok import TikTokAccount
from src.services import (
    cm_bricks, cm_chain, cm_chain_engine, cm_events, cm_jobs, cm_tenant, facebook_service, threads_service,
    tiktok_service,
)
from src.services.bricks import content, content_publish
from src.services.cm_bricks import RunContext

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

KEY = "content.post.publish"
ADMIN = "admin@example.test"


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(tiktok_service, "is_enabled", lambda: True)
    for service in (threads_service, facebook_service):
        monkeypatch.setattr(service, "is_enabled", lambda: True)
        monkeypatch.setattr(service, "can_publish", lambda acc: True)
    return pg_session


class _Space:
    """Personne admin de CM, son tiroir, ses comptes Threads, Facebook, Instagram et TikTok, une vidéo de sa
    bibliothèque."""

    async def make(self, db, email=ADMIN):
        self.db = db
        self.user = await make_user(db, email)
        u = self.user.id
        self.thr = ThreadsAccount(owner_user_id=u, threads_user_id=f"th-{u}", username="ghost",
                                  scopes=threads_service.SCOPES)
        self.fb = FacebookPage(owner_user_id=u, page_id=f"p-{u}", name="Page")
        self.ig = InstagramAccount(owner_user_id=u, mode="routine", username="ig.a")
        self.tt = TikTokAccount(owner_user_id=u, open_id=f"oid-{u}", display_name="tt.a",
                                scopes="video.publish,video.upload")
        source = CmSource(owner_user_id=u, folder_id=f"f-{u}", provider="gdrive")
        db.add_all([self.thr, self.fb, self.ig, self.tt, source])
        await db.flush()
        self.asset = CmAsset(source_id=source.id, file_id=f"v-{u}", name="clip.mp4", size=10, mime_type="video/mp4",
                             duration_sec=10)
        db.add(self.asset)
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    def ctx(self, dry=False, run_id=None, path=(0,)):
        return RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=None, run_id=run_id,
                          vars={"trigger": {}, "steps": []}, dry=dry, path=path)

    def text(self, **kw):
        return {"platform": "threads", "kind": "text", "account": f"threads:{self.thr.id}", "source": "text",
                "title": "Annonce", "caption": "Nouveau morceau demain", "when": "draft",
                "threads_reply_control": "everyone", **kw}

    def video(self, **kw):
        return {"platform": "instagram", "kind": "video", "account": f"instagram:{self.ig.id}", "source": "asset",
                "asset": self.asset.id, "title": "Clair de lune", "caption": "Debussy", "when": "next_slot",
                "instagram_share_to_feed": True, **kw}

    def facebook(self, post, **kw):
        return {"platform": "facebook", "kind": "text", "account": f"facebook:{self.fb.id}", "source": "post",
                "post": post, "when": "draft", **kw}

    def tiktok(self, post, **kw):
        return {"platform": "tiktok", "kind": "video", "account": f"tiktok:{self.tt.id}", "source": "post",
                "post": post, "when": "next_slot", "tiktok_mode": "draft", **kw}


def _brick(key=KEY) -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == key)


async def _run(space, params, **ctx):
    return await _brick().run(space.ctx(**ctx), params)


async def _dry(space, params, **ctx):
    return await _brick().dry_run(space.ctx(dry=True, **ctx), params)


async def _count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def _targets(db, post_id) -> list[CmTarget]:
    return list((await db.execute(select(CmTarget).where(CmTarget.post_id == post_id).order_by(CmTarget.id)
                                  .execution_options(populate_existing=True))).scalars())


async def _run_row(space) -> CmChainRun:
    rule = await cm_chain.create_rule(space.db, space.user, space.tenant, title="r", definition={
        "trigger": block("content.target.scheduled"), "conditions": [], "steps": [block(KEY, **space.text())]})
    run = CmChainRun(rule_id=rule.id, rule_version=1, owner_user_id=space.user.id,
                     trigger_key="content.target.scheduled", source_key="test")
    space.db.add(run)
    await space.db.commit()
    return run


async def _tick(space, steps):
    """Automatisation active déclenchée par une cible programmée d'une publication qui n'existe pas : seules les
    étapes créent ou complètent une publication."""
    rule = await cm_chain.create_rule(space.db, space.user, space.tenant, title="r", enabled=True, definition={
        "trigger": block("content.target.scheduled"), "conditions": [], "steps": steps})
    await cm_events.emit(space.db, "content.target.scheduled", drawer=(None, space.user.id), subject=("target", 0),
                         data={"platform": "threads", "account_id": space.thr.id, "post_id": 0})
    await space.db.commit()
    await cm_chain_engine.tick(space.db)
    (run,) = await runs_of(space.db, rule.id)
    return run


async def test_three_chained_blocks_make_one_post_with_two_targets(env):
    space = await _Space().make(env)
    run = await _tick(space, [block(KEY, **space.text()), block(KEY, **space.facebook("{{steps.1.post.id}}")),
                              block("content.post.schedule_draft")])
    assert run.status == "succeeded", run.error
    (post,) = (await env.execute(select(CmPost).execution_options(populate_existing=True))).scalars()
    targets = await _targets(env, post.id)
    assert [(t.platform, t.status) for t in targets] == [("threads", "SCHEDULED"), ("facebook", "SCHEDULED")]
    assert post.draft_at is None and post.ref == f"chain/{run.rule_id}/{run.id}/0"
    added = (await steps_of(env, run.id))[1]
    assert (added.status, added.output["post.id"], added.output["target.id"]) == ("ok", post.id, targets[1].id)
    made = set((await env.execute(select(CmChainProduced.object_kind, CmChainProduced.object_id)
                                  .where(CmChainProduced.run_id == run.id))).all())
    assert made == {("post", post.id), ("target", targets[0].id), ("target", targets[1].id)}


async def test_tiktok_added_as_a_draft_in_the_tiktok_app(env):
    space = await _Space().make(env)
    first = await _run(space, space.video())
    assert first.status == "ok", first
    out = await _run(space, space.tiktok(first.output["post.id"]))
    assert out.status == "ok", out
    reel, tiktok = await _targets(env, first.output["post.id"])
    assert (tiktok.id, tiktok.platform, tiktok.status, tiktok.options["mode"]) == \
        (out.output["target.id"], "tiktok", "SCHEDULED", "draft")
    assert out.output["post.ref"] is None and out.output["target.account"] == f"tiktok:{space.tt.id}"
    assert out.produced == (("target", tiktok.id),) and reel.platform == "instagram"


async def test_tiktok_without_upload_fails_and_the_first_post_stays(env):
    space = await _Space().make(env)
    space.tt.scopes = "video.publish"
    await env.commit()
    run = await _tick(space, [block(KEY, **space.video()), block(KEY, **space.tiktok("{{steps.1.post.id}}"))])
    message = tiktok_service.ERROR_MESSAGES["scope_not_authorized"]
    assert (run.status, run.error) == ("failed", message)
    (post,) = (await env.execute(select(CmPost))).scalars()
    assert [(t.platform, t.status) for t in await _targets(env, post.id)] == [("instagram", "SCHEDULED")]
    first, failed = await steps_of(env, run.id)
    assert (first.status, failed.status, failed.output["message"]) == ("ok", "failed", message)


async def test_replayed_step_adds_no_second_target(env):
    space = await _Space().make(env)
    post_id = (await _run(space, space.text())).output["post.id"]
    run = await _run_row(space)
    first = await _run(space, space.facebook(post_id), run_id=run.id, path=(1,))
    interrupted = await _run(space, space.facebook(post_id), run_id=run.id, path=(1,))
    env.add(CmChainProduced(object_kind="target", object_id=first.output["target.id"], run_id=run.id,
                            rule_id=run.rule_id))
    await env.commit()
    noted = await _run(space, space.facebook(post_id), run_id=run.id, path=(1,))
    assert first.status == interrupted.status == noted.status == "ok"
    assert first.output["target.id"] == interrupted.output["target.id"] == noted.output["target.id"]
    assert interrupted.produced == (("target", first.output["target.id"]),) and noted.produced == ()
    assert [t.platform for t in await _targets(env, post_id)] == ["threads", "facebook"]
    other_run = await _run(space, space.facebook(post_id), run_id=run.id + 1000, path=(1,))
    assert (other_run.status, other_run.reason) == ("skipped", "already_present")


async def test_post_of_another_person_unknown_or_out_of_reach(env):
    space = await _Space().make(env)
    other = await _Space().make(env, "other@example.test")
    theirs = (await _run(other, other.text())).output["post.id"]
    for post_id in (theirs, theirs + 1000):
        out = await _run(space, space.facebook(post_id))
        assert (out.status, out.reason) == ("failed", "not_found")
    mine = (await _run(space, space.text())).output["post.id"]
    space.tenant.account_roles = {("threads", space.thr.id): "viewer"}
    read_only = await _run(space, space.facebook(mine))
    assert (read_only.status, read_only.reason) == ("skipped", "access_removed")
    missing = await _run(space, space.facebook(None))
    assert (missing.status, missing.reason) == ("skipped", "no_post")
    assert await _count(env, CmTarget) == 2


async def test_platform_already_there_format_or_draft_refused(env):
    space = await _Space().make(env)
    text = (await _run(space, space.text())).output
    present = await _run(space, space.text(source="post", post=text["post.id"]))
    assert (present.status, present.reason, present.output["target.id"]) == \
        ("skipped", "already_present", text["target.id"])
    video = (await _run(space, space.video())).output["post.id"]
    wrong_kind = await _run(space, space.facebook(video))
    assert (wrong_kind.status, wrong_kind.reason, wrong_kind.output["message"]) == \
        ("failed", "invalid", content_publish.SAME_KIND)
    scheduled = await _run(space, space.tiktok(video, when="draft"))
    assert (scheduled.status, scheduled.reason, scheduled.output["message"]) == \
        ("failed", "not_draft", content_publish.ALREADY_SCHEDULED)
    assert await _count(env, CmTarget) == 2


async def test_dry_run_checks_without_writing(env):
    space = await _Space().make(env)
    text = (await _run(space, space.text())).output
    dry = await _dry(space, space.facebook(text["post.id"]))
    assert dry.status == "ok", dry
    assert (dry.output["post.id"], dry.output["target.id"], dry.output["target.platform"]) == \
        (text["post.id"], None, "facebook")
    present = await _dry(space, space.text(source="post", post=text["post.id"]))
    assert (present.status, present.reason) == ("skipped", "already_present")
    space.tt.scopes = "video.publish"
    await env.commit()
    video = (await _run(space, space.video())).output["post.id"]
    refused = await _dry(space, space.tiktok(video))
    assert (refused.status, refused.reason) == ("failed", tiktok_service.ERROR_MESSAGES["scope_not_authorized"])
    before_creation = await _dry(space, space.facebook(None))
    assert (before_creation.status, before_creation.output["post.id"], before_creation.output["target.account"]) == \
        ("ok", None, f"facebook:{space.fb.id}")
    assert await _count(env, CmTarget) == 2


def test_subject_post_comes_from_the_last_step_played():
    def ctx(steps):
        return RunContext(db=None, tenant=None, owner=None, rule_id=None, run_id=None,
                          vars={"trigger": {"post.id": 1, "target.id": 2}, "steps": steps})

    assert content.subject(ctx([]), "post.id") == 1
    assert content.subject(ctx([{"post.id": 5}, {"text": "x"}]), "post.id") == 5
    assert content.subject(ctx([{"post.id": 5}, {"post.id": 7}]), "post.id") == 7
    assert content.subject(ctx([{"post.id": None}]), "post.id") is None
    assert content.subject(ctx([{"post.id": 5, "target.id": 9}]), "target.id") == 2


async def test_catalog_offers_the_existing_post_source(env):
    params = _brick().params["properties"]
    assert params["source"]["enum"] == ["asset", "text", "post"]
    assert params["post"]["x-show-if"] == {"source": "post"} and params["post"]["x-var"] == "post"
    assert params["title"]["x-show-if"] == {"source": ["asset", "text"]}
