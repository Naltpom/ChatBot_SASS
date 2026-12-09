"""Publication par une automatisation (`content.post.publish`, services/bricks/content_publish.py) : catalogue,
vidéo de la bibliothèque ou texte, refus du service et des adaptateurs, options identiques au Composer, Drive, limite
par 24 h, brouillon puis programmation, compte d'une autre plateforme ou retiré, TikTok direct, essai sur 7 jours,
anti-boucle, webhook en mode jeton, étape rejouée, miniature en tâche de fond. Vraie base jetable ; catalogue réel."""
import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from chain_helpers import block, make_user, runs_of
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmAsset, CmPost, CmSource, CmTarget, InstagramAccount, ThreadsAccount
from src.models.cm_chain import CmChainProduced
from src.models.tiktok import TikTokAccount
from src.models.user import User
from src.models.youtube import YouTubeAccount
from src.services import (
    cm_bricks, cm_chain, cm_chain_engine, cm_chain_hooks, cm_chain_trial, cm_events, cm_jobs, cm_post_ready, cm_posts,
    cm_storage, cm_tenant, facebook_service, platforms, threads_service, tiktok_service, youtube_service,
)
from src.services.cm_chain_vars import render
from src.services.cm_post_create import TargetSpec

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

KEY = "content.post.publish"
ADMIN = "admin@example.test"
SERVICE = "jeton-de-service-chain-publish"
LIBRARY_ONLY = "Une vidéo de la bibliothèque se publie en vidéo."


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", ADMIN)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(tiktok_service, "is_enabled", lambda: True)
    monkeypatch.setattr(youtube_service, "is_enabled", lambda: True)
    for service in (threads_service, facebook_service):
        monkeypatch.setattr(service, "is_enabled", lambda: True)
        monkeypatch.setattr(service, "can_publish", lambda acc: True)
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


class _Space:
    """Personne admin de CM, son tiroir, ses comptes et une vidéo de sa bibliothèque."""

    async def make(self, db, email=ADMIN):
        self.db = db
        self.user = await make_user(db, email)
        u = self.user.id
        self.ig = InstagramAccount(owner_user_id=u, mode="routine", username="ig.a")
        self.tt = TikTokAccount(owner_user_id=u, open_id=f"oid-{u}", display_name="tt.a",
                                scopes="video.publish,video.upload")
        self.yt = YouTubeAccount(owner_user_id=u, channel_id=f"UC{u}", title="Ghost",
                                 scopes=youtube_service.SCOPE_UPLOAD)
        self.thr = ThreadsAccount(owner_user_id=u, threads_user_id=f"th-{u}", username="ghost",
                                  scopes=threads_service.SCOPES)
        source = CmSource(owner_user_id=u, folder_id=f"f-{u}", provider="gdrive")
        db.add_all([self.ig, self.tt, self.yt, self.thr, source])
        await db.flush()
        self.asset = CmAsset(source_id=source.id, file_id=f"v-{u}", name="clip.mp4", size=10, mime_type="video/mp4",
                             duration_sec=10)
        db.add(self.asset)
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    def ctx(self, dry=False, rule_id=None, run_id=None, path=(), **trigger):
        return cm_bricks.RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=rule_id, run_id=run_id,
                                    vars={"trigger": trigger, "steps": []}, dry=dry, path=path)

    def video(self, **kw):
        return {"platform": "instagram", "kind": "video", "account": f"instagram:{self.ig.id}", "source": "asset",
                "asset": self.asset.id, "title": "Clair de lune", "caption": "Debussy", "when": "next_slot",
                "instagram_share_to_feed": True, **kw}

    def text(self, **kw):
        return {"platform": "threads", "kind": "text", "account": f"threads:{self.thr.id}", "source": "text",
                "title": "Annonce", "caption": "Nouveau morceau demain", "when": "delay", "delay_minutes": 60,
                "threads_reply_control": "everyone", **kw}


def _brick(key=KEY) -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == key)


async def _run(space, params, **ctx):
    return await _brick().run(space.ctx(**ctx), params)


async def _dry(space, params, **ctx):
    return await _brick().dry_run(space.ctx(dry=True, **ctx), params)


async def _count(db, model=CmPost) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def _targets(db, post_id) -> list[CmTarget]:
    return list((await db.execute(select(CmTarget).where(CmTarget.post_id == post_id)
                                  .execution_options(populate_existing=True))).scalars())


def _client(user=None, *, token=None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": "cm", **({"Authorization": f"Bearer {token}"} if token else {})}
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def test_ca2_catalog_offers_the_brick_to_cm_admins_only(env):
    space = await _Space().make(env)
    async with _client(space.user) as c:
        r = await c.get("/api/cm/chain/catalog")
    assert r.status_code == 200, r.text
    publish = next(b for b in r.json()["bricks"] if b["key"] == KEY)
    props = publish["params"]["properties"]
    assert publish["version"] == 1
    assert {"account", "source", "asset", "post", "media_url", "title", "caption", "when", "delay_minutes",
            "scheduled_at"} <= set(props)
    assert props["account"]["x-filter"] == "platform" and props["asset"]["x-var"] == "file"
    assert props["post"]["x-var"] == "post" and props["source"]["enum"] == ["asset", "text", "post", "url"]
    assert props["when"]["enum"] == ["draft", "next_slot", "delay", "at"] and props["when"]["default"] == "draft"
    assert (props["title"]["maxLength"], props["caption"]["maxLength"]) == (200, 5000)
    member = User(email="member@example.test", hashed_password="x", name="m", is_active=True)
    env.add(member)
    await env.commit()
    assert KEY not in await cm_chain.open_bricks(env, member)


async def test_library_video_at_the_next_slot_and_replayed_step(env):
    space = await _Space().make(env)
    slot = await cm_posts.next_free_slot(env, "instagram", space.ig.id, after=utcnow())
    first = await _run(space, space.video(), rule_id=7, run_id=9, path=(0,))
    assert first.status == "ok", first
    post = await env.get(CmPost, first.output["post.id"])
    (target,) = await _targets(env, post.id)
    assert (post.asset_id, post.ref, post.draft_at) == (space.asset.id, "chain/7/9/0", None)
    assert (target.status, target.scheduled_at) == ("SCHEDULED", slot)
    assert first.output == {"post.id": post.id, "post.ref": "chain/7/9/0", "target.id": target.id,
                            "target.platform": "instagram", "target.account": f"instagram:{space.ig.id}",
                            "target.scheduled_at": target.scheduled_at.isoformat() + "Z",
                            "target.options": target.options}
    assert first.produced == (("post", post.id), ("target", target.id))
    again = await _run(space, space.video(), rule_id=7, run_id=9, path=(0,))
    assert again.status == "ok" and again.output == first.output and again.produced == first.produced
    assert await _count(env) == 1
    other = await _run(space, space.video(), rule_id=7, run_id=9, path=(2, "then", 0))
    assert other.output["post.ref"] == "chain/7/9/2.then.0" and await _count(env) == 2


async def test_ca5_text_from_variables_then_too_long_for_threads(env):
    space = await _Space().make(env)
    params = render(space.text(title="{{trigger.post.title}}", caption="{{trigger.post.title}} : bientôt"),
                    {"trigger.post.title": "Nocturne"})
    out = await _run(space, params)
    assert out.status == "ok", out
    post = await env.get(CmPost, out.output["post.id"])
    (target,) = await _targets(env, post.id)
    assert (post.kind, post.title, post.caption) == ("text", "Nocturne", "Nocturne : bientôt")
    assert (target.platform, target.status, target.options["text"]) == ("threads", "SCHEDULED", "Nocturne : bientôt")
    out = await _run(space, space.text(caption="x" * 600))
    assert out.status == "failed" and out.reason.startswith("Threads : texte trop long")
    assert out.output["message"] == out.reason and await _count(env) == 1


async def test_ca6_refusals_of_the_service_and_the_adapters(env):
    space = await _Space().make(env)
    story = await _run(space, space.text(platform="instagram", kind="story", account=f"instagram:{space.ig.id}"))
    assert (story.status, story.reason) == ("failed", platforms.get("instagram").kind_refused(space.ig, "story", {}))
    image = await _run(space, space.video(kind="image"))
    assert (image.status, image.reason) == ("failed", LIBRARY_ONLY)
    space.tt.scopes = "video.publish"
    await env.commit()
    tiktok = await _run(space, space.video(platform="tiktok", account=f"tiktok:{space.tt.id}", tiktok_mode="draft"))
    assert (tiktok.status, tiktok.reason) == ("failed", tiktok_service.ERROR_MESSAGES["scope_not_authorized"])
    assert await _count(env) == 0


async def test_ca7_same_options_and_messages_as_the_composer(env):
    space = await _Space().make(env)
    flat = {"platform": "youtube", "account": f"youtube:{space.yt.id}", "youtube_made_for_kids": "no",
            "youtube_privacy_status": "unlisted", "youtube_title": "Mon Short", "youtube_tags": ["piano"]}
    composer = {"made_for_kids": False, "privacy_status": "unlisted", "title": "Mon Short", "tags": ["piano"]}
    out = await _run(space, space.video(**flat))
    assert out.status == "ok", out
    planned = await cm_post_ready.plan(env, space.tenant, space.user, title="Clair de lune", caption="Debussy",
                                       targets=[TargetSpec("youtube", space.yt.id, options=composer)],
                                       asset=space.asset)
    assert (await _targets(env, out.output["post.id"]))[0].options == planned.planned[0][1]
    with pytest.raises(HTTPException) as e:
        await cm_post_ready.plan(env, space.tenant, space.user, title="Clair de lune", caption="Debussy",
                                 targets=[TargetSpec("youtube", space.yt.id, options={**composer, "title": "x" * 101})],
                                 asset=space.asset)
    refused = await _run(space, space.video(**{**flat, "youtube_title": "x" * 101}))
    assert (refused.status, refused.reason) == ("failed", e.value.detail)
    assert await _count(env) == 1


async def test_ca8_drawer_without_drive_publishes(env):
    space = await _Space().make(env)
    for out in (await _dry(space, space.video()), await _run(space, space.video())):
        assert out.status == "ok" and out.reason != "storage_required"
    assert await _count(env) == 1


async def test_ca8_storage_full_is_the_service_message(env, monkeypatch):
    async def full(*a, **k):
        raise HTTPException(409, {"code": "storage_full", "message": "Stockage Chapote plein."})
    monkeypatch.setattr(cm_storage, "check_create", full)
    space = await _Space().make(env)
    for out in (await _dry(space, space.video()), await _run(space, space.video())):
        assert (out.status, out.reason) == ("failed", "Stockage Chapote plein.")
    assert await _count(env) == 0


async def test_ca9_daily_limit_of_the_drawer(env, monkeypatch):
    space = await _Space().make(env)
    monkeypatch.setattr(settings, "CM_DAILY_POSTS", 1)
    assert (await _run(space, space.text())).status == "ok"
    for out in (await _dry(space, space.video()), await _run(space, space.video())):
        assert (out.status, out.reason) == ("skipped", "quota")
    assert await _count(env) == 1


async def test_ca10_draft_by_default_then_scheduled(env):
    space = await _Space().make(env)
    params = space.video()
    del params["when"]
    out = await _run(space, params)
    post = await env.get(CmPost, out.output["post.id"])
    (target,) = await _targets(env, post.id)
    assert post.draft_at is not None and target.status == "DRAFT" and target.scheduled_at > utcnow()
    scheduled = await _brick("content.post.schedule_draft").run(space.ctx(**{"post.id": post.id}), {})
    assert scheduled.status == "ok", scheduled
    assert [t.status for t in await _targets(env, post.id)] == ["SCHEDULED"]


async def test_ca11_account_of_another_platform_or_removed(env):
    space = await _Space().make(env)
    definition = {"trigger": block("content.target.published"), "conditions": [],
                  "steps": [block(KEY, **space.video(account=f"tiktok:{space.tt.id}"))]}
    with pytest.raises(HTTPException) as e:
        await cm_chain.create_rule(env, space.user, space.tenant, title="r", definition=definition)
    assert (e.value.status_code, e.value.detail["code"], e.value.detail["path"]) == \
        (422, "invalid", "steps.1.params.account")
    other = await _Space().make(env, "other@example.test")
    stranger = await _run(space, space.video(account=f"instagram:{other.ig.id}"))
    space.ig.revoked_at = utcnow()
    await env.commit()
    revoked = await _run(space, space.video())
    for out in (stranger, revoked):
        assert (out.status, out.reason) == ("skipped", "access_removed")
    assert await _count(env) == 0


async def test_ca13_direct_tiktok_refused_at_save_and_at_run(env):
    space = await _Space().make(env)
    direct = space.video(platform="tiktok", account=f"tiktok:{space.tt.id}", tiktok_mode="direct")
    definition = {"trigger": block("content.target.published"), "conditions": [], "steps": [block(KEY, **direct)]}
    async with _client(token=SERVICE) as c:
        r = await c.post("/api/cm/routine/automations", json={"title": "r", "definition": definition})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "enum", r.text
    assert r.json()["detail"]["path"] == "steps.1.params.tiktok_mode"
    for out in (await _dry(space, direct), await _run(space, direct)):
        assert (out.status, out.reason) == ("failed", "options_refused")
    assert await _count(env) == 0


async def test_ca14_trial_creates_nothing_and_shows_the_target(env):
    space = await _Space().make(env)
    rule = await cm_chain.create_rule(env, space.user, space.tenant, title="r", definition={
        "trigger": block("content.target.published"), "conditions": [],
        "steps": [block(KEY, **space.video()), block(KEY, **space.video(account=f"instagram:{space.ig.id + 999}"))]})
    await cm_events.emit(env, "content.target.published", drawer=(None, space.user.id), subject=("target", 1),
                         data={"platform": "instagram", "account_id": space.ig.id, "post_id": 1})
    await env.commit()
    trial = await cm_chain_trial.trial(env, space.user, space.tenant, rule.id)
    (example,) = trial["examples"]
    ok, refused = example["steps"]
    assert ok["status"] == "ok" and ok["output"]["post.id"] is None and ok["output"]["target.platform"] == "instagram"
    assert ok["output"]["target.account"] == f"instagram:{space.ig.id}" and ok["output"]["target.scheduled_at"]
    assert ok["output"]["target.options"]["share_to_feed"] is True
    assert (refused["status"], refused["reason"]) == ("skipped", "access_removed")
    assert await _count(env) == 0 and await _count(env, CmTarget) == 0


async def test_ca15_published_target_does_not_trigger_its_rule_again(env):
    space = await _Space().make(env)
    rule = await cm_chain.create_rule(env, space.user, space.tenant, title="r", enabled=True, definition={
        "trigger": block("content.target.scheduled"), "conditions": [], "steps": [block(KEY, **space.text())]})
    await cm_events.emit(env, "content.target.scheduled", drawer=(None, space.user.id), subject=("target", 1),
                         data={"platform": "threads", "account_id": space.thr.id, "post_id": 1})
    await env.commit()
    for _ in range(3):
        await cm_chain_engine.tick(env)
    (run,) = await runs_of(env, rule.id)
    post = (await env.execute(select(CmPost))).scalar_one()
    (target,) = await _targets(env, post.id)
    assert run.status == "succeeded" and post.ref == f"chain/{rule.id}/{run.id}/0"
    made = set((await env.execute(select(CmChainProduced.object_kind, CmChainProduced.object_id)
                                  .where(CmChainProduced.rule_id == rule.id))).all())
    assert made == {("post", post.id), ("target", target.id)}


async def test_ca19_token_webhook_refused_on_a_publishing_rule(env):
    space = await _Space().make(env)
    rule = await cm_chain.create_rule(env, space.user, space.tenant, title="r", definition={
        "trigger": block("chain.hook.received"), "conditions": [], "steps": [block(KEY, **space.text())]})
    with pytest.raises(HTTPException) as e:
        await cm_chain_hooks.create(env, space.tenant, rule.id, "token")
    assert (e.value.status_code, e.value.detail["code"]) == (422, "signed_required")


async def test_library_video_gets_its_preview_from_the_drive_cover(env, monkeypatch):
    """Vidéo de la bibliothèque publiée par l'étape : miniature faite en tâche de fond depuis l'image de son
    dossier, sans que l'étape l'attende."""
    import asyncio
    import io

    from PIL import Image

    from src.models.cm_post_preview import CmPostPreview
    from src.services import background
    from src.services import gdrive_service as gd

    space = await _Space().make(env)
    space.asset.cover_file_id = "cov"
    await env.commit()
    buf = io.BytesIO()
    Image.new("RGB", (720, 1280), (10, 20, 200)).save(buf, "JPEG")

    async def download(file_id, dest, max_bytes):
        assert file_id == "cov"
        with open(dest, "wb") as f:
            f.write(buf.getvalue())
        return buf.tell()
    monkeypatch.setattr(gd, "is_enabled", lambda: True)
    monkeypatch.setattr(gd, "download", download)
    out = await _run(space, space.video())
    assert out.status == "ok", out
    while background._background_tasks:
        await asyncio.gather(*list(background._background_tasks), return_exceptions=True)
    row = await env.get(CmPostPreview, out.output["post.id"])
    assert row.source == "cover" and (row.width, row.height) == (480, 853)
