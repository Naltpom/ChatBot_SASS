"""Ajout de plateformes par une automatisation (content.post.add_platforms) : réglages repris de la dernière cible
du compte (`reusable_options`) et ramenés à `unattended_options`, plateforme refusée ignorée sans bloquer les autres,
essai d'accord avec l'exécution, coût déclaré des actions."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import (
    POST_READY, T_PUBLISHED, T_SCHEDULED, CmPost, CmTarget, FacebookPage, InstagramAccount, ThreadsAccount,
)
from src.models.tiktok import TikTokAccount
from src.models.user import User
from src.models.youtube import YouTubeAccount
from src.services import cm_bricks, cm_jobs, facebook_service, threads_service, tiktok_service, youtube_service
from src.cm.apps.content.posts import service as cm_posts
from src.cm.core import tenant as cm_tenant
from src.services.cm_bricks_check import check

cm_bricks.discover()
PUBLISH_ACTIONS = ("content.post.add_platforms", "content.post.schedule_draft", "content.target.retry")


@pytest.fixture(autouse=True)
def platforms_on(monkeypatch):
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(tiktok_service, "is_enabled", lambda: True)
    monkeypatch.setattr(youtube_service, "is_enabled", lambda: True)
    for service in (threads_service, facebook_service):
        monkeypatch.setattr(service, "is_enabled", lambda: True)
        monkeypatch.setattr(service, "can_publish", lambda acc: True)


def _brick(key: str) -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == key)


async def _accounts(db) -> tuple[User, InstagramAccount, TikTokAccount, YouTubeAccount]:
    u = User(email="a@t.dev", name="a", hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    ig = InstagramAccount(owner_user_id=u.id, mode="routine", username="ig.a")
    tt = TikTokAccount(owner_user_id=u.id, open_id="oid", display_name="tt.a", scopes="video.publish,video.upload")
    yt = YouTubeAccount(owner_user_id=u.id, channel_id="UC1", title="Ghost", scopes=youtube_service.SCOPE_UPLOAD)
    db.add_all([ig, tt, yt])
    await db.flush()
    return u, ig, tt, yt


async def _post(db, owner: User, title: str, *targets: dict, **kw) -> CmPost:
    p = CmPost(owner_user_id=owner.id, user_id=owner.id, title=title, video_size=1, status=POST_READY,
               media_path="/tmp/clip.mp4", **kw)
    db.add(p)
    await db.flush()
    for t in targets:
        db.add(CmTarget(post_id=p.id, scheduled_at=utcnow() - timedelta(days=1), **{"status": T_PUBLISHED, **t}))
    await db.commit()
    return p


async def _add(db, owner: User, post: CmPost, *accounts: str) -> tuple[cm_bricks.Outcome, cm_bricks.Outcome]:
    tenant = await cm_tenant.drawer(db, owner, owner.id)
    params = {"accounts": list(accounts), "when": "delay", "delay_minutes": 30}

    def ctx(dry: bool) -> cm_bricks.RunContext:
        return cm_bricks.RunContext(db=db, tenant=tenant, owner=owner, rule_id=None, run_id=None,
                                    vars={"trigger": {"post.id": post.id}}, dry=dry)

    brick = _brick("content.post.add_platforms")
    return await brick.dry_run(ctx(True), params), await brick.run(ctx(False), params)


async def _added(db, post: CmPost, platform: str) -> CmTarget:
    return (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id,
                                                    CmTarget.platform == platform))).scalar_one()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tiktok_is_added_as_a_draft_even_after_a_direct_target(pg_session):
    db = pg_session
    u, ig, tt, _ = await _accounts(db)
    first = await _post(db, u, "Premier", {"platform": "instagram", "account_id": ig.id})
    dry, run = await _add(db, u, first, f"tiktok:{tt.id}")
    assert dry.status == run.status == "ok"
    assert (await _added(db, first, "tiktok")).options["mode"] == "draft"

    await _post(db, u, "Ancien", {"platform": "tiktok", "account_id": tt.id, "options": {
        "mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True, "allow_duet": True,
        "allow_stitch": True, "fallback_draft": True, "title": "Ancien #vieux", "cover_timestamp_ms": 1200}})
    post = await _post(db, u, "Nouveau", {"platform": "instagram", "account_id": ig.id})
    dry, run = await _add(db, u, post, f"tiktok:{tt.id}")
    assert dry.status == run.status == "ok"
    added = await _added(db, post, "tiktok")
    assert added.status == T_SCHEDULED
    assert (added.options["mode"], added.options["privacy_level"]) == ("draft", None)
    assert not any(added.options[k] for k in ("allow_comment", "allow_duet", "allow_stitch", "fallback_draft"))
    assert (added.options["title"], added.options["cover_timestamp_ms"]) == ("Nouveau", None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_takes_made_for_kids_but_not_the_texts(pg_session):
    db = pg_session
    u, ig, _, yt = await _accounts(db)
    post = await _post(db, u, "Nouveau", {"platform": "instagram", "account_id": ig.id})
    dry, run = await _add(db, u, post, f"youtube:{yt.id}")
    assert dry.reason == run.reason == "options_missing"

    await _post(db, u, "Ancien", {"platform": "youtube", "account_id": yt.id, "options": {
        "made_for_kids": False, "privacy_status": "unlisted", "title": "Ancien", "description": "vieux",
        "tags": ["vieux"]}})
    dry, run = await _add(db, u, post, f"youtube:{yt.id}")
    assert dry.status == run.status == "ok"
    o = (await _added(db, post, "youtube")).options
    assert (o["made_for_kids"], o["privacy_status"]) == (False, "unlisted")
    assert (o["title"], o["description"], o["tags"]) == ("Nouveau", "", [])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_mixed_batch_adds_what_it_can(pg_session):
    db = pg_session
    u, ig, tt, yt = await _accounts(db)
    tt.scopes = "video.publish"
    await _post(db, u, "Ancien", {"platform": "youtube", "account_id": yt.id, "options": {"made_for_kids": False}})
    post = await _post(db, u, "Nouveau", {"platform": "instagram", "account_id": ig.id, "status": T_SCHEDULED})

    dry, run = await _add(db, u, post, f"tiktok:{tt.id}", f"youtube:{yt.id}")
    for out in (dry, run):
        assert out.status == "ok"
        assert [a["platform"] for a in out.output["added"]] == ["youtube"]
        assert [(s["platform"], s["reason"], s["message"]) for s in out.output["skipped"]] == [
            ("tiktok", "options_refused", tiktok_service.ERROR_MESSAGES["scope_not_authorized"])]
    assert dry.output["added"][0]["scheduled_at"].endswith("Z")
    assert run.produced == (("target", (await _added(db, post, "youtube")).id),)
    targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
    assert "tiktok" not in [t.platform for t in targets]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_options_and_account_to_reconnect_are_named(pg_session):
    db = pg_session
    u, ig, tt, yt = await _accounts(db)
    await _post(db, u, "Ancien", {"platform": "youtube", "account_id": yt.id,
                                  "options": {"made_for_kids": False, "privacy_status": "secret"}})
    tt.needs_reconnect = True
    post = await _post(db, u, "Nouveau", {"platform": "instagram", "account_id": ig.id})

    dry, run = await _add(db, u, post, f"youtube:{yt.id}", f"tiktok:{tt.id}")
    for out in (dry, run):
        assert out.status == "skipped"
        assert [(s["platform"], s["reason"], s["message"]) for s in out.output["skipped"]] == [
            ("youtube", "options_refused", "YouTube : visibilité inconnue."),
            ("tiktok", "cannot_publish", "Compte à reconnecter ou module indisponible.")]
    assert (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()[0].platform \
        == "instagram"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_meta_platforms_take_their_settings_only(pg_session):
    db = pg_session
    u, ig, tt, _ = await _accounts(db)
    th = ThreadsAccount(owner_user_id=u.id, threads_user_id="th1", username="th.a")
    fb = FacebookPage(owner_user_id=u.id, page_id="p1", name="Page A")
    db.add_all([th, fb])
    await db.flush()
    await _post(db, u, "Ancien",
                {"platform": "threads", "account_id": th.id, "options": {
                    "text": "Ancien", "link": "https://a.fr/x", "alt_text": "alt", "topic_tag": "vieux",
                    "reply_control": "mentioned_only", "crossreshare_to_ig": True}},
                {"platform": "facebook", "account_id": fb.id, "options": {
                    "description": "vieux", "title": "Ancien", "link": "https://a.fr/x", "format": "reel"}},
                {"platform": "instagram", "account_id": ig.id, "options": {
                    "caption": "vieux", "thumb_offset_ms": 1500, "share_to_feed": False, "collaborators": ["ami"],
                    "trial": "manual"}})
    post = await _post(db, u, "Nouveau", {"platform": "tiktok", "account_id": tt.id}, caption="Nouveau texte")

    dry, run = await _add(db, u, post, f"threads:{th.id}", f"facebook:{fb.id}", f"instagram:{ig.id}")
    assert dry.status == run.status == "ok" and dry.output["skipped"] == run.output["skipped"] == []
    o = (await _added(db, post, "threads")).options
    assert (o["text"], o["link"], o["alt_text"], o["topic_tag"]) == ("Nouveau texte", None, None, None)
    assert (o["reply_control"], o["crossreshare_to_ig"]) == ("mentioned_only", True)
    o = (await _added(db, post, "facebook")).options
    assert (o["description"], o["title"], o["link"], o["format"]) == ("Nouveau texte", "Nouveau", None, "reel")
    o = (await _added(db, post, "instagram")).options
    assert (o["caption"], o["thumb_offset_ms"], o["collaborators"]) == ("Nouveau texte", None, [])
    assert o["share_to_feed"] is False and "trial" not in o


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_refused_by_the_video_is_skipped_in_dry_run_and_run(pg_session):
    db = pg_session
    u, ig, tt, yt = await _accounts(db)
    yt.long_uploads = "eligible"
    await _post(db, u, "Ancien", {"platform": "youtube", "account_id": yt.id, "options": {"made_for_kids": False}},
                {"platform": "tiktok", "account_id": tt.id, "options": {"privacy_level": "PUBLIC_TO_EVERYONE"}})
    post = await _post(db, u, "Nouveau", {"platform": "instagram", "account_id": ig.id},
                       mime_type="video/mp4", duration_sec=700)

    dry, run = await _add(db, u, post, f"youtube:{yt.id}", f"tiktok:{tt.id}")
    for out in (dry, run):
        assert out.status == "ok"
        assert [a["platform"] for a in out.output["added"]] == ["youtube"]
        assert out.output["skipped"] == [{"platform": "tiktok", "reason": "target_refused", "message":
                                          "TikTok : vidéo trop longue (700 s pour 600 s maximum)."}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_too_many_targets_is_a_named_refusal(pg_session, monkeypatch):
    db = pg_session
    monkeypatch.setattr(cm_posts, "MAX_TARGETS", 1)
    u, ig, _, yt = await _accounts(db)
    await _post(db, u, "Ancien", {"platform": "youtube", "account_id": yt.id, "options": {"made_for_kids": False}})
    post = await _post(db, u, "Nouveau", {"platform": "instagram", "account_id": ig.id})

    dry, run = await _add(db, u, post, f"youtube:{yt.id}")
    for out in (dry, run):
        assert (out.status, out.reason) == ("skipped", "target_refused")
        assert out.output["skipped"][0]["message"] == "1 comptes au plus par publication."


@pytest.mark.parametrize("key", PUBLISH_ACTIONS)
def test_publish_actions_declare_their_cost(key):
    brick = _brick(key)
    assert brick.effect == "publish" and brick.cost.units == {"ig_publish": 1, "youtube_upload": 1}
    assert check(brick) == []
