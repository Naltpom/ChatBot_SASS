"""Ajout de plateformes par une automatisation (content.post.add_platforms) : options reprises de la dernière cible
du compte sans ses textes, plateforme refusée ignorée sans bloquer les autres, coût déclaré des actions."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import POST_READY, T_PUBLISHED, T_SCHEDULED, CmPost, CmTarget, InstagramAccount
from src.models.tiktok import TikTokAccount
from src.models.user import User
from src.models.youtube import YouTubeAccount
from src.services import cm_bricks, cm_jobs, cm_tenant, tiktok_service, youtube_service
from src.services.cm_bricks_check import check

cm_bricks.discover()
PUBLISH_ACTIONS = ("content.post.add_platforms", "content.post.schedule_draft", "content.target.retry")


@pytest.fixture(autouse=True)
def platforms_on(monkeypatch):
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(tiktok_service, "is_enabled", lambda: True)
    monkeypatch.setattr(youtube_service, "is_enabled", lambda: True)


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


async def _post(db, owner: User, title: str, *targets: dict) -> CmPost:
    p = CmPost(owner_user_id=owner.id, user_id=owner.id, title=title, video_size=1, status=POST_READY,
               media_path="/tmp/clip.mp4")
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
async def test_tiktok_direct_takes_the_privacy_of_the_last_target(pg_session):
    db = pg_session
    u, ig, tt, _ = await _accounts(db)
    post = await _post(db, u, "Nouveau", {"platform": "instagram", "account_id": ig.id})

    dry, run = await _add(db, u, post, f"tiktok:{tt.id}")
    for out in (dry, run):
        assert (out.status, out.reason) == ("skipped", "options_missing")
        assert out.output["skipped"] == [{"platform": "tiktok", "reason": "options_missing",
                                          "message": "TikTok : choisissez qui peut voir cette vidéo."}]

    await _post(db, u, "Ancien", {"platform": "tiktok", "account_id": tt.id, "options": {
        "mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "allow_duet": True, "title": "Ancien #vieux",
        "cover_timestamp_ms": 1200}})
    dry, run = await _add(db, u, post, f"tiktok:{tt.id}")
    assert dry.status == run.status == "ok"
    added = await _added(db, post, "tiktok")
    assert added.status == T_SCHEDULED
    assert (added.options["privacy_level"], added.options["allow_duet"]) == ("PUBLIC_TO_EVERYONE", True)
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
    await _post(db, u, "Ancien", {"platform": "youtube", "account_id": yt.id, "options": {"made_for_kids": False}})
    post = await _post(db, u, "Nouveau", {"platform": "instagram", "account_id": ig.id, "status": T_SCHEDULED})

    dry, run = await _add(db, u, post, f"tiktok:{tt.id}", f"youtube:{yt.id}")
    for out in (dry, run):
        assert out.status == "ok"
        assert [a["platform"] for a in out.output["added"]] == ["youtube"]
        assert [(s["platform"], s["reason"]) for s in out.output["skipped"]] == [("tiktok", "options_missing")]
    assert dry.output["added"][0]["scheduled_at"].endswith("Z")
    assert run.produced == (("target", (await _added(db, post, "youtube")).id),)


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


@pytest.mark.parametrize("key", PUBLISH_ACTIONS)
def test_publish_actions_declare_their_cost(key):
    brick = _brick(key)
    assert brick.effect == "publish" and brick.cost.units == {"ig_publish": 1, "youtube_upload": 1}
    assert check(brick) == []
