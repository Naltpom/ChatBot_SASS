"""Publication depuis l'adresse d'un fichier (`content.post.publish`, `source=url`), suite : étape en attente relue
au tick, délai dépassé, signe de vie arrêté (un seul nouveau départ, même pour deux reprises simultanées, et
seulement s'il reste le temps), étape rejouée, reprise d'une publication déjà programmée, anti-boucle, publication
annulée par la personne ou supprimée pendant l'attente, cible annulée pendant le téléchargement, `finish` qui annule
sa transaction, fichier refusé par l'adaptateur, envois simultanés, limite par 24 h et dossier plein, contrôles à
l'enregistrement, essai à blanc. Vraie base jetable ; catalogue réel ; téléchargement remplacé par un transfert
factice, aucun réseau."""
import asyncio
import os
import struct
from datetime import timedelta

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import block, make_user, runs_of, steps_of
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmPost, CmTarget, InstagramAccount
from src.models.cm_chain import CmChainProduced, CmChainRun
from src.models.cm_post_download import CmPostDownload
from src.services import cm_bricks, cm_events, cm_jobs, threads_service
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.content.posts import receive as cm_post_receive
from src.cm.core import storage as cm_storage
from src.cm.core import tenant as cm_tenant
from src.services.bricks import content_publish_url as by_url
from src.services.cm_bricks import RunContext
from src.cm.apps.chain.vars import iso

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

KEY = "content.post.publish"
ADMIN = "admin@example.test"
URL = "https://media.example.test/clip.mp4"
REEL_TOO_SHORT = "Instagram : un Reel dure de 3 s à 15 min."


def _mp4(duration_ms: int) -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_ms) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


class Starts:
    """Départs du téléchargement notés par la brique ; rien n'est téléchargé."""

    def __init__(self, monkeypatch):
        self.calls = []
        monkeypatch.setattr(by_url, "start", lambda *call: self.calls.append(call))


@pytest.fixture
def env(pg_session, pg_engine, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(by_url, "AsyncSessionLocal",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def starts(monkeypatch):
    return Starts(monkeypatch)


class _Space:
    """Personne admin de CM, son tiroir et un compte Instagram en routine."""

    async def make(self, db):
        self.db = db
        self.user = await make_user(db, ADMIN)
        self.ig = InstagramAccount(owner_user_id=self.user.id, mode="routine", username="ig.a")
        db.add(self.ig)
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    def url(self, **kw):
        return {"platform": "instagram", "kind": "video", "account": f"instagram:{self.ig.id}", "source": "url",
                "media_url": URL, "title": "Clair de lune", "caption": "Debussy", "when": "next_slot",
                "instagram_share_to_feed": True, **kw}

    def ctx(self, db=None, dry=False, rule_id=None, run_id=None, again=None):
        return RunContext(db=db or self.db, tenant=self.tenant, owner=self.user, rule_id=rule_id, run_id=run_id,
                          vars={"trigger": {}, "steps": []}, dry=dry, again=again, path=(0,))

    async def rule(self, steps):
        return await cm_chain.create_rule(self.db, self.user, self.tenant, title="r", enabled=True, definition={
            "trigger": block("content.target.scheduled"), "conditions": [], "steps": steps})

    async def fire(self, rule):
        await cm_events.emit(self.db, "content.target.scheduled", drawer=(None, self.user.id), subject=("target", 1),
                             data={"platform": "instagram", "account_id": self.ig.id, "post_id": 1})
        await self.db.commit()
        await cm_chain_engine.tick(self.db)
        (run,) = await runs_of(self.db, rule.id)
        return run

    async def run_row(self):
        rule = await self.rule([block(KEY, **self.url())])
        run = CmChainRun(rule_id=rule.id, rule_version=1, owner_user_id=self.user.id,
                         trigger_key="content.target.scheduled", source_key="test")
        self.db.add(run)
        await self.db.commit()
        return run


def _brick() -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == KEY)


async def _due(db, run) -> CmChainRun:
    await db.execute(update(CmChainRun).where(CmChainRun.id == run.id)
                     .values(resume_at=utcnow() - timedelta(seconds=1)))
    await db.commit()
    await cm_chain_engine.tick(db)
    (again,) = await runs_of(db, run.rule_id)
    return again


async def _download(db, post_id, **values) -> CmPostDownload:
    if values:
        await db.execute(update(CmPostDownload).where(CmPostDownload.post_id == post_id).values(**values))
        await db.commit()
    return await db.get(CmPostDownload, post_id, populate_existing=True)


async def _received(db, post_id, data) -> None:
    """Fichier écrit à la place de réception et téléchargement noté `done`, comme à la fin du transfert."""
    post = await db.get(CmPost, post_id, populate_existing=True)
    with open(post.media_path, "wb") as f:
        f.write(data)
    await _download(db, post_id, state="done")


async def _count(db, model=CmPost) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


def _media() -> list[str]:
    folder = settings.CM_MEDIA_DIR
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


async def test_cat_waiting_step_is_read_again_at_each_tick(env, starts):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    (post_id, url, accept, attempt), = starts.calls
    assert (run.status, url, attempt) == ("waiting", URL, 1) and accept == ("video/", *accept[1:])
    await cm_chain_engine.tick(env)
    assert (await runs_of(env, run.rule_id))[0].resume_at == run.resume_at
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.status) == ("waiting", "waiting") and len(starts.calls) == 1
    await _received(env, post_id, _mp4(30_000))
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    post = await env.get(CmPost, post_id, populate_existing=True)
    assert (run.status, step.status, post.status) == ("succeeded", "ok", "READY")
    assert step.output["post.id"] == post_id and step.output["target.platform"] == "instagram"
    assert step.output["post.ref"] == f"chain/{run.rule_id}/{run.id}/0" and step.attempts == 1


async def test_cat_too_long_a_download_fails_and_removes_post_and_file(env, starts):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    post_id = starts.calls[0][0]
    post = await env.get(CmPost, post_id)
    with open(post.media_path, "wb") as f:
        f.write(b"transfert en cours")
    waiting = await env.get(CmChainRun, run.id, populate_existing=True)
    late = utcnow() - by_url.MAX_WAIT - by_url.STALE - timedelta(seconds=1)
    waiting.resume_on = {**waiting.resume_on, "again": {**waiting.resume_on["again"], "started_at": iso(late)}}
    await env.commit()
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.reason_code) == ("failed", "download_failed:timeout")
    assert await _count(env) == 0 and await _count(env, CmPostDownload) == 0 and _media() == []


async def test_cat_stalled_heartbeat_restarts_once_then_times_out(env, starts):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    post_id = starts.calls[0][0]
    await _download(env, post_id, heartbeat_at=utcnow() - timedelta(minutes=3))
    run = await _due(env, run)
    row = await _download(env, post_id)
    assert run.status == "waiting" and [c[3] for c in starts.calls] == [1, 2] and starts.calls[1][1] == URL
    assert row.attempts == 2 and row.state == "running" and utcnow() - row.started_at < timedelta(minutes=1)
    run = await _due(env, run)
    assert run.status == "waiting" and len(starts.calls) == 2
    await _download(env, post_id, heartbeat_at=utcnow() - timedelta(minutes=3))
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.reason_code) == ("failed", "download_failed:timeout") and len(starts.calls) == 2
    assert await _count(env) == 0


@pytest.mark.parametrize("age, restarted", [
    (by_url.MAX_WAIT - by_url.STALE - timedelta(seconds=30), True),
    (by_url.MAX_WAIT - by_url.STALE, False),
])
async def test_cat_restart_only_with_enough_time_left(env, starts, age, restarted):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    post_id = starts.calls[0][0]
    await _download(env, post_id, heartbeat_at=utcnow() - timedelta(minutes=3))
    waiting = await env.get(CmChainRun, run.id, populate_existing=True)
    waiting.resume_on = {**waiting.resume_on, "again": {**waiting.resume_on["again"],
                                                        "started_at": iso(utcnow() - age)}}
    await env.commit()
    run = await _due(env, run)
    if restarted:
        assert run.status == "waiting" and [c[3] for c in starts.calls] == [1, 2]
        left = (by_url.MAX_WAIT + by_url.STALE - age).total_seconds()
        assert len(starts.calls[0]) == 4 and left - 5 < starts.calls[1][4] <= left
        return
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.reason_code) == ("failed", "download_failed:timeout") and len(starts.calls) == 1
    assert await _count(env) == 0 and await _count(env, CmPostDownload) == 0


async def test_cat_two_simultaneous_resumes_restart_only_once(env, starts, pg_engine, monkeypatch):
    space = await _Space().make(env)
    run = await space.run_row()
    first = await _brick().run(space.ctx(rule_id=run.rule_id, run_id=run.id), space.url())
    await _download(env, first.again["post_id"], heartbeat_at=utcnow() - timedelta(minutes=3))
    real, arrived, both, won = by_url._restarted, [], asyncio.Event(), []

    async def together(post_id, now):
        arrived.append(post_id)
        if len(arrived) == 2:
            both.set()
        await both.wait()
        won.append(await real(post_id, now))
        return won[-1]
    monkeypatch.setattr(by_url, "_restarted", together)
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as a, factory() as b:
        outs = await asyncio.gather(*(_brick().run(space.ctx(db, rule_id=run.rule_id, run_id=run.id,
                                                             again=first.again), space.url()) for db in (a, b)))
    assert [o.status for o in outs] == ["waiting", "waiting"] and [c[3] for c in starts.calls] == [1, 2]
    assert sorted(o.attempts for o in outs) == [0, 1] and sorted(won) == [False, True]
    assert (await _download(env, first.again["post_id"])).attempts == 2


async def test_replayed_step_never_creates_a_second_post(env, starts):
    space = await _Space().make(env)
    run = await space.run_row()
    ctx = {"rule_id": run.rule_id, "run_id": run.id}
    first = await _brick().run(space.ctx(**ctx), space.url())
    replayed = await _brick().run(space.ctx(**ctx), space.url())
    assert (first.status, replayed.status, replayed.again) == ("waiting", "waiting", first.again)
    assert len(starts.calls) == 1 and await _count(env) == 1
    await _received(env, first.again["post_id"], _mp4(30_000))
    done = await _brick().run(space.ctx(**ctx), space.url())
    again = await _brick().run(space.ctx(**ctx), space.url())
    assert done.status == again.status == "ok" and done.output == again.output
    assert (done.produced, again.produced) == ((), ())
    assert await _count(env) == 1 and len(starts.calls) == 1


async def test_resume_on_a_post_already_scheduled_takes_its_output_back(env, starts):
    space = await _Space().make(env)
    run = await space.run_row()
    ctx = {"rule_id": run.rule_id, "run_id": run.id}
    first = await _brick().run(space.ctx(**ctx), space.url())
    post_id = first.again["post_id"]
    await _received(env, post_id, _mp4(30_000))
    done = await _brick().run(space.ctx(**ctx, again=first.again), space.url())
    again = await _brick().run(space.ctx(**ctx, again=first.again), space.url())
    post = await env.get(CmPost, post_id, populate_existing=True)
    assert done.status == again.status == "ok" and again.output == done.output
    assert (done.produced, again.produced) == ((), ()) and post.status == "READY"
    assert await _count(env) == 1 and _media() == [os.path.basename(post.media_path)] and len(starts.calls) == 1


async def _cancel_target(db, post_id) -> None:
    await db.execute(update(CmTarget).where(CmTarget.post_id == post_id).values(status="CANCELLED"))
    await db.commit()


@pytest.mark.parametrize("raced", [False, True])
async def test_target_cancelled_during_the_download_removes_the_post(env, starts, monkeypatch, raced):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    post_id = starts.calls[0][0]
    await _cancel_target(env, post_id)
    await _received(env, post_id, _mp4(30_000))
    if raced:
        async def still_a_draft(ctx, post_id):
            return True
        monkeypatch.setattr(by_url, "_has_draft", still_a_draft)
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    assert (run.status, run.error, step.status, step.reason_code) == ("failed", "removed", "failed", "removed")
    assert await _count(env) == 0 and await _count(env, CmPostDownload) == 0 and _media() == []


async def test_finish_that_rolls_back_its_transaction_leaves_the_run_intact(env, starts, monkeypatch):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    post_id = starts.calls[0][0]
    await _received(env, post_id, _mp4(30_000))

    async def rolled_back(db, *a, **k):
        await db.execute(select(CmPost.id).where(CmPost.id == post_id))
        await db.rollback()
        raise cm_post_receive.NotReceiving()
    monkeypatch.setattr(cm_post_receive, "finish", rolled_back)
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    assert (run.status, run.error, step.status, step.reason_code) == ("failed", "removed", "failed", "removed")
    assert await _count(env) == 0 and _media() == []


async def test_produced_target_does_not_trigger_its_rule_again(env, starts):
    space = await _Space().make(env)
    rule = await space.rule([block(KEY, **space.url())])
    run = await space.fire(rule)
    post_id = starts.calls[0][0]
    await _received(env, post_id, _mp4(30_000))
    run = await _due(env, run)
    (target,) = (await env.execute(select(CmTarget).where(CmTarget.post_id == post_id))).scalars()
    assert run.status == "succeeded" and target.status == "SCHEDULED"
    made = set((await env.execute(select(CmChainProduced.object_kind, CmChainProduced.object_id)
                                  .where(CmChainProduced.rule_id == rule.id))).all())
    assert made == {("post", post_id), ("target", target.id)}
    for _ in range(2):
        await cm_chain_engine.tick(env)
    assert [r.id for r in await runs_of(env, rule.id)] == [run.id]


async def test_post_cancelled_by_the_person_fails_without_waiting_and_stays_cancelled(env, starts):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    post_id = starts.calls[0][0]
    post = await env.get(CmPost, post_id)
    with open(post.media_path, "wb") as f:
        f.write(b"transfert en cours")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(space.user.id))
        assert (await c.delete(f"/api/cm/posts/{post_id}")).status_code == 200
    assert (await _download(env, post_id)).state == "running" and _media() == []
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    post = await env.get(CmPost, post_id, populate_existing=True)
    (target,) = (await env.execute(select(CmTarget).where(CmTarget.post_id == post_id)
                                   .execution_options(populate_existing=True))).scalars()
    assert (run.status, step.reason_code) == ("failed", "removed")
    assert (post.status, post.media_path, target.status) == ("CANCELLED", None, "CANCELLED")
    assert target.removed_at is not None and _media() == []


async def test_post_deleted_during_the_download_fails_as_removed(env, starts):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    await env.execute(delete(CmPost).where(CmPost.id == starts.calls[0][0]))
    await env.commit()
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.reason_code) == ("failed", "removed") and await _count(env) == 0


async def test_composer_upload_with_the_step_ref_is_neither_followed_nor_removed(env, starts):
    space = await _Space().make(env)
    run = await space.run_row()
    ctx = {"rule_id": run.rule_id, "run_id": run.id}
    os.makedirs(settings.CM_MEDIA_DIR, exist_ok=True)
    part = os.path.join(settings.CM_MEDIA_DIR, "composer.part")
    open(part, "wb").close()
    post = CmPost(owner_user_id=space.user.id, user_id=space.user.id, title="Composer", kind="video", video_size=10,
                  received_bytes=0, media_path=part, status="RECEIVING", ref=f"chain/{run.rule_id}/{run.id}/0")
    env.add(post)
    await env.flush()
    env.add(CmTarget(post_id=post.id, platform="instagram", account_id=space.ig.id, status="DRAFT", options={},
                     scheduled_at=utcnow() + timedelta(hours=1)))
    await env.commit()
    first = await _brick().run(space.ctx(**ctx), space.url())
    gone = await _brick().run(space.ctx(**ctx, again={"post_id": post.id, "started_at": iso(utcnow())}), space.url())
    kept = await env.get(CmPost, post.id, populate_existing=True)
    (target,) = (await env.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars()
    assert (first.status, first.reason, first.again) == ("ok", None, None)
    assert (first.output["post.id"], first.output["target.id"], first.produced) == (
        post.id, target.id, (("post", post.id), ("target", target.id)))
    assert (gone.status, gone.reason) == ("failed", "removed")
    assert kept.status == "RECEIVING" and _media() == ["composer.part"] and await _count(env, CmTarget) == 1
    assert starts.calls == []


async def test_file_refused_by_the_adapter_gives_its_message(env, starts):
    space = await _Space().make(env)
    run = await space.fire(await space.rule([block(KEY, **space.url())]))
    post_id = starts.calls[0][0]
    await _received(env, post_id, _mp4(1_000))
    run = await _due(env, run)
    (step,) = await steps_of(env, run.id)
    post = await env.get(CmPost, post_id, populate_existing=True)
    assert (run.status, step.reason_code, step.output["message"]) == ("failed", REEL_TOO_SHORT, REEL_TOO_SHORT)
    assert post.status == "CANCELLED" and _media() == []


async def _not_admin(db, user, app) -> bool:
    return False


async def test_busy_drawer_waits_then_gives_up_and_daily_limit_is_a_quota(env, starts, monkeypatch):
    space = await _Space().make(env)
    run = await space.run_row()
    monkeypatch.setattr(cm_post_receive, "MAX_RECEIVING", 0)
    monkeypatch.setattr(cm_post_receive.memberships, "is_admin_db", _not_admin)
    busy = await _brick().run(space.ctx(rule_id=run.rule_id, run_id=run.id), space.url())
    assert busy.status == "waiting" and "busy_since" in busy.again and "until" in busy.output
    late = {"busy_since": iso(utcnow() - by_url.MAX_WAIT)}
    out = await _brick().run(space.ctx(rule_id=run.rule_id, run_id=run.id, again=late), space.url())
    assert (out.status, out.reason) == ("skipped", "quota")
    monkeypatch.setattr(cm_post_receive, "MAX_RECEIVING", 3)
    monkeypatch.setattr(settings, "CM_DAILY_POSTS", 0)
    out = await _brick().run(space.ctx(rule_id=run.rule_id, run_id=run.id), space.url())
    assert (out.status, out.reason) == ("skipped", "quota")
    assert starts.calls == [] and await _count(env) == 0


async def test_full_media_folder_fails_with_its_message_and_creates_nothing(env, starts, monkeypatch):
    space = await _Space().make(env)
    run = await space.run_row()
    monkeypatch.setattr(settings, "CM_MEDIA_MAX_GB", 0)
    out = await _brick().run(space.ctx(rule_id=run.rule_id, run_id=run.id), space.url())
    assert out.status == "failed" and out.reason == out.output["message"]
    assert out.output["message"].startswith("L'espace réservé aux vidéos programmées est plein")
    assert starts.calls == [] and await _count(env) == 0 and await _count(env, CmPostDownload) == 0
    assert await _count(env, CmTarget) == 0 and _media() == []


@pytest.mark.parametrize("platform, kind", [("threads", "text"), ("instagram", "carousel")])
async def test_validate_refuses_text_and_carousel(env, monkeypatch, platform, kind):
    monkeypatch.setattr(threads_service, "is_enabled", lambda: True)
    space = await _Space().make(env)
    params = space.url(platform=platform, kind=kind, account=f"{platform}:{space.ig.id}")
    params.pop("instagram_share_to_feed")
    assert by_url.validate(params) == ("kind", by_url.NOT_A_FILE)
    with pytest.raises(HTTPException) as e:
        await space.rule([block(KEY, **params)])
    assert (e.value.status_code, e.value.detail["code"], e.value.detail["path"]) == \
        (422, "invalid", "steps.1.params.kind")
    assert by_url.validate(space.url(account="tiktok:1"))[0] == "account" and by_url.validate(space.url()) is None


async def test_dry_run_checks_without_network_and_creates_nothing(env, starts, monkeypatch):
    space = await _Space().make(env)

    async def no_dns(*a, **k):
        raise AssertionError("aucune résolution DNS pendant l'essai")
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", no_dns)
    ok = await _brick().dry_run(space.ctx(dry=True), space.url())
    assert ok.status == "ok" and ok.output["post.id"] is None and ok.output["target.platform"] == "instagram"
    assert ok.output["target.scheduled_at"] and ok.output["target.options"]["share_to_feed"] is True
    private = await _brick().dry_run(space.ctx(dry=True), space.url(media_url="https://127.0.0.1/clip.mp4"))
    assert (private.status, private.reason) == ("failed", "url_refused:not_public")
    async def full(*a, **k):
        raise HTTPException(409, {"code": "storage_full", "message": "Stockage Chapote plein."})
    monkeypatch.setattr(cm_storage, "check_create", full)
    refused = await _brick().dry_run(space.ctx(dry=True), space.url())
    assert (refused.status, refused.reason) == ("failed", "Stockage Chapote plein.")
    assert starts.calls == [] and await _count(env) == 0 and await _count(env, CmPostDownload) == 0
