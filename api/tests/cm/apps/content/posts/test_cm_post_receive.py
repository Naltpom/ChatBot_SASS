"""Publication reçue depuis l'URL d'un fichier, côté base (cm/apps/content/posts/receive.py) : création en réception,
fin une fois le fichier téléchargé (mêmes contrôles que l'envoi du Composer), retrait, limite des envois simultanés
partagée avec POST /posts, import direct (origine « direct ») hors du ménage de Chain et annulé avec sa raison. Vraie base jetable ; aucun appel réseau."""
import os
import struct
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmPost, CmTarget, InstagramAccount
from src.models.cm_post_download import ORIGIN_CHAIN, ORIGIN_DIRECT, CmPostDownload
from src.models.tiktok import TikTokAccount
from src.models.user import User, UserApp
from src.services import cm_jobs, memberships
from src.cm.apps.content.posts import download as dl
from src.cm.apps.content.posts import ready
from src.cm.apps.content.posts import receive
from src.services import instagram_service as ig
from src.services import tiktok_service as tt
from src.cm.apps.content.posts.create import DailyLimit, StorageFull, TargetSpec
from src.cm.core.tenant import Tenant
from src.services.crypto import encrypt_secret

EMAIL = "a@t.dev"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "TIKTOK_CLIENT_KEY", "ck_test")
    monkeypatch.setattr(settings, "TIKTOK_CLIENT_SECRET", "cs_test")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_ID", "990001")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", "ig-secret")
    launched: list[int] = []
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: launched.append(target_id))
    return launched


def _mp4(duration_ms: int) -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_ms) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


async def _owner(db):
    u = User(email=EMAIL, name="a", hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    now = utcnow()
    tk = TikTokAccount(owner_user_id=u.id, connected_by_user_id=u.id, open_id="oid-url", display_name="studio.demo",
                       scopes=tt.SCOPES, access_token_enc=encrypt_secret("act.1"),
                       refresh_token_enc=encrypt_secret("rft.1"), access_token_expires_at=now + timedelta(hours=10),
                       refresh_token_expires_at=now + timedelta(days=300))
    iacc = InstagramAccount(owner_user_id=u.id, mode="api", ig_user_id="17841400000000001",
                            username="ghosthands.music", scopes=ig.SCOPES, access_token_enc=encrypt_secret("IGlong"),
                            access_token_expires_at=now + timedelta(days=50))
    db.add_all([tk, iacc])
    await db.commit()
    return u, Tenant(None, u.id, None), tk, iacc


def _instagram(acc_id, when=None) -> TargetSpec:
    return TargetSpec(platform="instagram", account_id=acc_id, scheduled_at=when,
                      options={"caption": "Clair de lune #piano"})


def _tiktok(acc_id, when=None) -> TargetSpec:
    return TargetSpec(platform="tiktok", account_id=acc_id, scheduled_at=when,
                      options={"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True})


async def _receiving(db, u, tenant, targets, kind="video", run_id=None, **kw) -> CmPost:
    plan = await ready.plan(db, tenant, u, title="Clair de lune", caption="Debussy", targets=targets, kind=kind,
                            ref=kw.pop("ref", None))
    return await receive.create_receiving(db, tenant, u, plan, kind, "Debussy", run_id=run_id, **kw)


async def _downloaded(db, post, data=None) -> None:
    """Fichier écrit à la place de réception (si `data`) et téléchargement noté `done`, comme à la fin du transfert."""
    if data is not None:
        with open(post.media_path, "wb") as f:
            f.write(data)
    await db.execute(update(CmPostDownload).where(CmPostDownload.post_id == post.id).values(state="done"))
    await db.commit()


def _media_files() -> list[str]:
    folder = settings.CM_MEDIA_DIR
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


async def _targets(db, post_id) -> list[CmTarget]:
    return list((await db.execute(select(CmTarget).where(CmTarget.post_id == post_id)
                                  .order_by(CmTarget.id).execution_options(populate_existing=True))).scalars().all())


@asynccontextmanager
async def _client(db, user):
    async def _get_db():
        yield db
    app.dependency_overrides[get_db] = _get_db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as h:
            h.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
            yield h
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_create_receiving_writes_post_targets_and_download_state(pg_session, env):
    u, tenant, tk, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id), _tiktok(tk.id)], ref="chain/1/2/0",
                            run_id=None, file_name="dir/clip.mp4")
    assert post.status == "RECEIVING" and post.video_size == 0 and post.received_bytes == 0
    assert post.media_path.endswith(".part") and os.path.dirname(post.media_path) == settings.CM_MEDIA_DIR
    assert post.ref == "chain/1/2/0" and post.archive_state == "pending" and post.file_name == "clip.mp4"
    assert post.draft_at is None and _media_files() == []
    assert [t.status for t in await _targets(pg_session, post.id)] == ["DRAFT", "DRAFT"]
    row = await pg_session.get(CmPostDownload, post.id)
    assert row.state == "running" and row.attempts == 1 and row.reason_code is None
    assert row.started_at == row.heartbeat_at and abs(utcnow() - row.started_at) < timedelta(minutes=1)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_create_receiving_refuses_daily_limit_and_space_without_writing(pg_session, env, monkeypatch):
    u, tenant, _, iacc = await _owner(pg_session)
    monkeypatch.setattr(settings, "CM_DAILY_POSTS", 0)
    with pytest.raises(DailyLimit):
        await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    monkeypatch.setattr(settings, "CM_DAILY_POSTS", 150)
    monkeypatch.setattr(settings, "CM_MAX_UPLOAD_MB", settings.CM_MEDIA_MAX_GB * 1024 + 1)
    with pytest.raises(StorageFull):
        await receive.create_receiving(pg_session, tenant, u, ready.Plan("Clair de lune", None, []), "video", "",
                                       run_id=None)
    assert (await pg_session.execute(select(func.count()).select_from(CmPost))).scalar() == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_finish_video_schedules_and_a_past_time_becomes_now(pg_session, env):
    u, tenant, tk, iacc = await _owner(pg_session)
    when = utcnow() + timedelta(hours=1)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id, when), _tiktok(tk.id, when)])
    data = _mp4(30_000)
    await _downloaded(pg_session, post, data)
    past = utcnow() - timedelta(minutes=5)
    await pg_session.execute(update(CmTarget).where(CmTarget.post_id == post.id).values(scheduled_at=past))
    await pg_session.commit()
    done, targets = await receive.finish(pg_session, tenant, u, post)
    assert done.status == "READY" and done.mime_type == "video/mp4" and done.duration_sec == 30.0
    assert done.video_size == done.received_bytes == len(data)
    assert done.media_path.endswith(".mp4") and os.path.exists(done.media_path)
    assert _media_files() == [os.path.basename(done.media_path)]
    rows = await _targets(pg_session, post.id)
    assert [t.status for t in rows] == ["SCHEDULED", "SCHEDULED"] and all(t.scheduled_at > past for t in rows)
    assert sorted(env) == sorted(t.id for t in rows) == sorted(t.id for t in targets)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_finish_draft_sends_nothing(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)], draft=True)
    assert post.draft_at is not None
    await _downloaded(pg_session, post, _mp4(30_000))
    done, _ = await receive.finish(pg_session, tenant, u, post)
    assert done.status == "READY" and done.draft_at is not None
    assert [t.status for t in await _targets(pg_session, post.id)] == ["DRAFT"]
    assert env == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_finish_image_and_story(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    image = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)], kind="image")
    assert image.archive_state is None
    await _downloaded(pg_session, image, JPEG)
    done, _ = await receive.finish(pg_session, tenant, u, image)
    assert done.status == "READY" and done.mime_type == "image/jpeg" and done.media_path.endswith(".jpg")
    assert done.video_size == len(JPEG) and done.duration_sec is None
    story = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)], kind="story")
    await _downloaded(pg_session, story, _mp4(10_000))
    done, _ = await receive.finish(pg_session, tenant, u, story)
    assert done.status == "READY" and done.kind == "story" and done.mime_type == "video/mp4"
    assert done.media_path.endswith(".mp4") and done.duration_sec == 10.0
    assert [t.status for t in await _targets(pg_session, story.id)] == ["SCHEDULED"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_file_gives_the_adapter_message_and_cancels(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    await _downloaded(pg_session, post, _mp4(1_000))
    with pytest.raises(receive.FileRefused) as refused:
        await receive.finish(pg_session, tenant, u, post)
    assert refused.value.message == "Instagram : un Reel dure de 3 s à 15 min."
    refreshed = await pg_session.get(CmPost, post.id, populate_existing=True)
    assert refreshed.status == "CANCELLED" and _media_files() == []
    rows = await _targets(pg_session, post.id)
    assert [t.status for t in rows] == ["FAILED"] and rows[0].error_message == refused.value.message
    assert env == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_missing_file_is_refused_and_a_cancelled_post_is_not_finished(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    await _downloaded(pg_session, post)
    with pytest.raises(receive.FileRefused) as refused:
        await receive.finish(pg_session, tenant, u, post)
    assert refused.value.message == receive.NOT_RECEIVED
    with pytest.raises(receive.NotReceiving):
        await receive.finish(pg_session, tenant, u, post)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_on_done_runs_in_the_transaction(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    post_id, part = post.id, post.media_path
    await _downloaded(pg_session, post, _mp4(30_000))
    seen = []

    async def failing(db, p):
        p.caption = "écrit par on_done"
        seen.append(p.status)
        raise RuntimeError("anti-boucle")
    with pytest.raises(RuntimeError):
        await receive.finish(pg_session, tenant, u, post, on_done=failing)
    assert seen == ["READY"]
    kept = await pg_session.get(CmPost, post_id, populate_existing=True)
    assert kept.status == "RECEIVING" and kept.caption == "Debussy" and kept.media_path == part
    assert _media_files() == [os.path.basename(part)]
    assert [t.status for t in await _targets(pg_session, post_id)] == ["DRAFT"] and env == []

    async def noting(db, p):
        p.caption = "écrit par on_done"
    done, _ = await receive.finish(pg_session, tenant, u, kept, on_done=noting)
    await pg_session.rollback()
    assert (await pg_session.get(CmPost, post_id, populate_existing=True)).caption == "écrit par on_done"
    assert done.status == "READY"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drop_removes_post_targets_state_and_file(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    with open(post.media_path, "wb") as f:
        f.write(b"partiel")
    await receive.drop(pg_session, post)
    await pg_session.commit()
    assert _media_files() == []
    assert (await pg_session.execute(select(func.count()).select_from(CmPost))).scalar() == 0
    assert (await pg_session.execute(select(func.count()).select_from(CmTarget))).scalar() == 0
    assert (await pg_session.execute(select(func.count()).select_from(CmPostDownload))).scalar() == 0
    finished = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    await _downloaded(pg_session, finished, _mp4(30_000))
    done, _ = await receive.finish(pg_session, tenant, u, finished)
    await receive.drop(pg_session, done)
    await pg_session.commit()
    assert _media_files() == []
    assert (await pg_session.execute(select(func.count()).select_from(CmPost))).scalar() == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_concurrent_receiving_limit_is_shared_with_the_composer(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    body = {"title": "Clair de lune", "caption": "Debussy", "file_name": "clip.mp4", "video_size": 30_000,
            "targets": [{"platform": "instagram", "account_id": iacc.id, "options": {"caption": "Clair de lune"}}]}
    async with _client(pg_session, u) as h:
        r = await h.post("/api/cm/posts", json=body)
        assert r.status_code == 200, r.text
        for _ in range(receive.MAX_RECEIVING - 1):
            await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
        with pytest.raises(receive.ReceivingBusy) as busy:
            await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
        r = await h.post("/api/cm/posts", json=body)
    assert r.status_code == 429 and r.json()["detail"] == busy.value.message == receive.RECEIVING_BUSY
    assert busy.value.status == 429
    assert await receive.receiving_count(pg_session, tenant) == receive.MAX_RECEIVING


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("role,allowed", [("admin", True), ("member", False), ("service", False)])
async def test_receiving_limit_is_lifted_for_cm_admins_only(pg_session, env, role, allowed):
    u, tenant, _, iacc = await _owner(pg_session)
    for _ in range(receive.MAX_RECEIVING):
        await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    await pg_session.execute(delete(UserApp).where(UserApp.user_id == u.id, UserApp.app == "cm"))
    pg_session.add(UserApp(user_id=u.id, app="cm", status="active", role=role))
    await pg_session.commit()
    await memberships.load(pg_session, u, refresh=True)
    body = {"title": "Clair de lune", "caption": "Debussy", "file_name": "clip.mp4", "video_size": 30_000,
            "targets": [{"platform": "instagram", "account_id": iacc.id, "options": {"caption": "Clair de lune"}}]}
    async with _client(pg_session, u) as h:
        r = await h.post("/api/cm/posts", json=body)
    assert r.status_code == (200 if allowed else 429), r.text
    if allowed:
        await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    else:
        with pytest.raises(receive.ReceivingBusy):
            await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_finish_waits_for_the_download_to_be_done(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    post_id, part = post.id, post.media_path
    with open(part, "wb") as f:
        f.write(b"transfert en cours")
    with pytest.raises(receive.NotReceiving):
        await receive.finish(pg_session, tenant, u, post)
    kept = await pg_session.get(CmPost, post_id, populate_existing=True)
    assert kept.status == "RECEIVING" and _media_files() == [os.path.basename(part)]
    assert [t.status for t in await _targets(pg_session, post_id)] == ["DRAFT"] and env == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_second_finish_changes_nothing(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    await _downloaded(pg_session, post, _mp4(30_000))
    done, _ = await receive.finish(pg_session, tenant, u, post)
    post_id, final, launched = done.id, done.media_path, list(env)
    with pytest.raises(receive.NotReceiving):
        await receive.finish(pg_session, tenant, u, done)
    again = await pg_session.get(CmPost, post_id, populate_existing=True)
    assert again.status == "READY" and again.media_path == final and _media_files() == [os.path.basename(final)]
    assert [t.status for t in await _targets(pg_session, post_id)] == ["SCHEDULED"] and env == launched


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_on_done_failure_is_kept_when_the_file_cannot_be_renamed_back(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    post_id = post.id
    await _downloaded(pg_session, post, _mp4(30_000))

    async def losing_the_file(db, p):
        os.unlink(p.media_path)
        raise RuntimeError("anti-boucle")
    with pytest.raises(RuntimeError):
        await receive.finish(pg_session, tenant, u, post, on_done=losing_the_file)
    assert (await pg_session.get(CmPost, post_id, populate_existing=True)).status == "RECEIVING"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drop_rereads_the_post_and_ignores_one_already_gone(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    await _downloaded(pg_session, post, _mp4(30_000))
    stale = CmPost(id=post.id, media_path=None)
    done, _ = await receive.finish(pg_session, tenant, u, post)
    final = done.media_path
    assert _media_files() == [os.path.basename(final)]
    await receive.drop(pg_session, stale)
    await pg_session.commit()
    assert _media_files() == [] and not os.path.exists(final)
    await receive.drop(pg_session, stale)
    await pg_session.commit()
    assert (await pg_session.execute(select(func.count()).select_from(CmPost))).scalar() == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drop_leaves_a_post_cancelled_meanwhile_cancelled(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    post_id = post.id
    async with _client(pg_session, u) as h:
        assert (await h.delete(f"/api/cm/posts/{post_id}")).json() == {"ok": True, "deleted": True}
    await receive.drop(pg_session, CmPost(id=post_id))
    await pg_session.commit()
    kept = await pg_session.get(CmPost, post_id, populate_existing=True)
    assert kept is not None and kept.status == "CANCELLED"
    assert [t.status for t in await _targets(pg_session, post_id)] == ["CANCELLED"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_submit_refuses_a_post_fed_from_an_address(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    await _downloaded(pg_session, post, _mp4(30_000))
    async with _client(pg_session, u) as h:
        r = await h.post(f"/api/cm/posts/{post.id}/submit")
    assert r.status_code == 409 and r.json()["detail"] == "Cette publication reçoit son fichier depuis une adresse."
    kept = await pg_session.get(CmPost, post.id, populate_existing=True)
    assert kept.status == "RECEIVING" and kept.media_path.endswith(".part") and env == []
    await receive.finish(pg_session, tenant, u, kept)
    async with _client(pg_session, u) as h:
        r = await h.post(f"/api/cm/posts/{post.id}/submit")
    assert r.status_code == 409 and r.json()["detail"] == "Cette publication a déjà été validée."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_deleted_by_the_composer_during_the_download_loses_its_file(pg_session, pg_engine, env,
                                                                                monkeypatch):
    u, tenant, _, iacc = await _owner(pg_session)
    post = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    post_id, part = post.id, post.media_path
    answers = []

    async def deleted_meanwhile(url, dest, **kw):
        async with _client(pg_session, u) as h:
            answers.append((await h.delete(f"/api/cm/posts/{post_id}")).json())
        with open(dest, "wb") as f:
            f.write(_mp4(30_000))
    monkeypatch.setattr(dl, "download", deleted_meanwhile)
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    await dl.run(post_id, "https://media.example.test/clip.mp4", dl.accept_for("video"), 1, session_factory=factory)
    assert answers == [{"ok": True, "deleted": True}]
    assert _media_files() == [] and not os.path.exists(part)
    assert (await pg_session.get(CmPost, post_id, populate_existing=True)).status == "CANCELLED"
    row = await pg_session.get(CmPostDownload, post_id, populate_existing=True)
    assert row.state == "running" and row.reason_code is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_direct_import_is_never_an_orphan_of_the_chain_cleanup(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    chain = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    direct = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)], origin=ORIGIN_DIRECT)
    rows = {p.id: await pg_session.get(CmPostDownload, p.id, populate_existing=True) for p in (chain, direct)}
    assert (rows[chain.id].origin, rows[direct.id].origin) == (ORIGIN_CHAIN, ORIGIN_DIRECT)
    assert await receive.drop_orphans(pg_session, utcnow() + timedelta(hours=1)) == 1
    assert await pg_session.get(CmPost, chain.id, populate_existing=True) is None
    assert (await pg_session.get(CmPost, direct.id, populate_existing=True)).status == "RECEIVING"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cancel_direct_touches_only_a_direct_import_still_receiving(pg_session, env):
    u, tenant, _, iacc = await _owner(pg_session)
    chain = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)])
    direct = await _receiving(pg_session, u, tenant, [_instagram(iacc.id)], origin=ORIGIN_DIRECT)
    chain_id, direct_id, now = chain.id, direct.id, utcnow()
    assert not await receive.cancel_direct(pg_session, chain_id, receive.TIMEOUT, now)
    assert not await receive.cancel_direct(pg_session, direct_id, receive.TIMEOUT, now, stuck_only=True)
    assert await receive.settle_direct(pg_session, now) == 0
    assert await receive.cancel_direct(pg_session, direct_id, "url_refused:redirect", now)
    post = await pg_session.get(CmPost, direct_id, populate_existing=True)
    assert post.status == "CANCELLED" and post.media_path is None
    [t] = await _targets(pg_session, direct_id)
    assert (t.status, t.fail_reason) == ("FAILED", "url_refused:redirect")
    assert t.error_message == receive.DOWNLOAD_FAILED.format("url_refused:redirect")
    assert not await receive.cancel_direct(pg_session, direct_id, receive.TIMEOUT, now)
    assert (await pg_session.get(CmPost, chain_id, populate_existing=True)).status == "RECEIVING"
