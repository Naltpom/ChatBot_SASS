"""Publication depuis l'adresse d'un fichier (`content.post.publish`, `source=url`) dont plus aucune exécution
n'attend le fichier : supprimée en fin de tick Chain (`cm_post_receive.drop_orphans`) avec son fichier, sa place de
`MAX_RECEIVING` libérée ; celle d'une exécution encore en attente ou en cours (même avec un vieux signe de vie), un
envoi du Composer et une publication annulée restent ; une reprise due ou réservée prend le fichier reçu même avec un
vieux signe de vie ; un ménage en échec est journalisé sans arrêter le tick. Vraie base jetable ; catalogue réel ; aucun téléchargement."""
import logging
import os
import struct
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import block, make_user, runs_of, steps_of
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget, InstagramAccount
from src.models.cm_chain import CmChainRule, CmChainRun
from src.models.cm_post_download import CmPostDownload
from src.services import cm_events, cm_jobs
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.content.posts import receive as cm_post_receive
from src.cm.core import tenant as cm_tenant
from src.services.bricks import content_publish_url as by_url

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

KEY = "content.post.publish"
URL = "https://media.example.test/clip.mp4"
OLD = cm_post_receive.ORPHAN_AFTER + timedelta(minutes=1)


def _mp4(duration_ms: int) -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_ms) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


@pytest.fixture
def env(pg_session, pg_engine, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(by_url, "AsyncSessionLocal",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    monkeypatch.setattr(by_url, "start", lambda *call: None)
    return pg_session


class _Space:
    """Personne admin de CM, son tiroir et un compte Instagram en routine."""

    async def make(self, db):
        self.db = db
        self.user = await make_user(db, "admin@example.test")
        self.ig = InstagramAccount(owner_user_id=self.user.id, mode="routine", username="ig.a")
        db.add(self.ig)
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    async def waiting(self, count: int = 1) -> list[tuple[CmChainRun, CmPost]]:
        """`count` règles d'un bloc `source=url` déclenchées par un même événement : exécutions en attente,
        publications en réception, fichiers partiels."""
        params = {"platform": "instagram", "kind": "video", "account": f"instagram:{self.ig.id}", "source": "url",
                  "media_url": URL, "title": "Clair de lune", "caption": "Debussy", "when": "draft"}
        rules = [await cm_chain.create_rule(self.db, self.user, self.tenant, title=f"r{i}", enabled=True, definition={
            "trigger": block("content.target.scheduled"), "conditions": [], "steps": [block(KEY, **params)]})
            for i in range(count)]
        await cm_events.emit(self.db, "content.target.scheduled", drawer=(None, self.user.id), subject=("target", 1),
                             data={"platform": "instagram", "account_id": self.ig.id, "post_id": 1})
        await self.db.commit()
        await cm_chain_engine.tick(self.db)
        found = []
        for rule in rules:
            (run,) = await runs_of(self.db, rule.id)
            post = (await self.db.execute(select(CmPost).where(CmPost.ref.like(f"chain/{rule.id}/%")))).scalar_one()
            with open(post.media_path, "wb") as f:
                f.write(b"transfert en cours")
            found.append((run, post))
        return found


async def _due(db, run_id) -> None:
    await db.execute(update(CmChainRun).where(CmChainRun.id == run_id)
                     .values(resume_at=utcnow() - timedelta(seconds=1)))
    await db.commit()
    await cm_chain_engine.tick(db)


async def _status(db, post_id):
    return (await db.execute(select(CmPost.status).where(CmPost.id == post_id))).scalar_one_or_none()


async def _downloads(db) -> int:
    return (await db.execute(select(func.count()).select_from(CmPostDownload))).scalar_one()


async def _download(db, post_id, **values) -> None:
    await db.execute(update(CmPostDownload).where(CmPostDownload.post_id == post_id).values(**values))
    await db.commit()


async def _received(db, post, **values) -> None:
    """Fichier entier écrit à la place de réception et téléchargement noté `done`."""
    with open(post.media_path, "wb") as f:
        f.write(_mp4(30_000))
    await _download(db, post.id, state="done", **values)


async def test_post_of_a_run_cancelled_during_the_download_is_removed_and_frees_its_place(env):
    space = await _Space().make(env)
    (cancelled, orphan), (alive, kept) = await space.waiting(2)
    orphan_id, orphan_path, kept_path = orphan.id, orphan.media_path, kept.media_path
    await env.execute(update(CmChainRule).where(CmChainRule.id == cancelled.rule_id).values(enabled=False))
    await env.commit()
    assert await cm_post_receive.receiving_count(env, space.tenant) == 2
    await _due(env, cancelled.id)
    assert (await env.get(CmChainRun, cancelled.id, populate_existing=True)).status == "cancelled"
    await cm_chain_engine.tick(env)
    assert await _status(env, orphan_id) is None and not os.path.exists(orphan_path)
    assert (await env.execute(select(func.count()).select_from(CmTarget)
                              .where(CmTarget.post_id == orphan_id))).scalar_one() == 0
    assert await cm_post_receive.receiving_count(env, space.tenant) == 1 and await _downloads(env) == 1
    assert (await env.get(CmChainRun, alive.id, populate_existing=True)).status == "waiting"
    assert await _status(env, kept.id) == "RECEIVING" and os.path.exists(kept_path)


@pytest.mark.parametrize("change", ["no_run", "heartbeat"])
async def test_post_without_a_run_or_with_a_long_dead_heartbeat_is_removed(env, change):
    space = await _Space().make(env)
    ((run, post),) = await space.waiting()
    post_id, path = post.id, post.media_path
    values = ({"run_id": None} if change == "no_run"
              else {"heartbeat_at": utcnow() - cm_post_receive.ORPHAN_AFTER - timedelta(seconds=1)})
    await env.execute(update(CmPostDownload).where(CmPostDownload.post_id == post_id).values(**values))
    await env.commit()
    assert await cm_post_receive.drop_orphans(env, utcnow()) == 1
    assert await _status(env, post_id) is None and not os.path.exists(path)
    assert (await env.get(CmChainRun, run.id, populate_existing=True)).status == "waiting"


async def test_composer_upload_and_cancelled_post_are_left_alone(env):
    space = await _Space().make(env)
    ((run, cancelled),) = await space.waiting()
    await env.execute(update(CmChainRun).where(CmChainRun.id == run.id).values(status="cancelled"))
    await env.execute(update(CmPost).where(CmPost.id == cancelled.id).values(status="CANCELLED"))
    composer = CmPost(owner_user_id=space.user.id, user_id=space.user.id, title="Composer", kind="video",
                      video_size=10, received_bytes=0, media_path=cancelled.media_path + ".composer",
                      status="RECEIVING")
    env.add(composer)
    await env.commit()
    assert await cm_post_receive.drop_orphans(env, utcnow()) == 0
    assert await _status(env, cancelled.id) == "CANCELLED" and await _status(env, composer.id) == "RECEIVING"


@pytest.mark.parametrize("state, reason, outcome", [
    ("done", None, ("succeeded", "ok", None)),
    ("failed", "download_failed:disk", ("failed", "failed", "download_failed:disk")),
])
async def test_due_resume_after_a_long_pause_reads_the_finished_download(env, state, reason, outcome):
    space = await _Space().make(env)
    ((run, post),) = await space.waiting()
    post_id = post.id
    if state == "done":
        await _received(env, post, heartbeat_at=utcnow() - OLD)
    else:
        await _download(env, post_id, state="failed", reason_code=reason, heartbeat_at=utcnow() - OLD)
    await _due(env, run.id)
    (step,) = await steps_of(env, run.id)
    run = await env.get(CmChainRun, run.id, populate_existing=True)
    assert (run.status, step.status, step.reason_code) == outcome
    if state == "done":
        post = await env.get(CmPost, post_id, populate_existing=True)
        assert post.status == "READY" and os.path.exists(post.media_path) and step.output["post.id"] == post_id
    else:
        assert await _status(env, post_id) is None


@pytest.mark.parametrize("status, due, age, dropped", [
    ("running", False, timedelta(0), False),
    ("running", False, OLD, False),
    ("waiting", True, OLD, False),
    ("waiting", False, OLD, True),
    ("failed", False, timedelta(0), True),
])
async def test_running_run_and_due_resume_are_kept_a_dead_or_failed_one_is_removed(env, status, due, age, dropped):
    space = await _Space().make(env)
    ((run, post),) = await space.waiting()
    post_id, path = post.id, post.media_path
    resume_at = utcnow() - timedelta(seconds=1) if due else run.resume_at
    await env.execute(update(CmChainRun).where(CmChainRun.id == run.id).values(status=status, resume_at=resume_at))
    await _download(env, post_id, heartbeat_at=utcnow() - age)
    assert await cm_post_receive.drop_orphans(env, utcnow()) == int(dropped)
    if dropped:
        assert await _status(env, post_id) is None and not os.path.exists(path)
    else:
        assert await _status(env, post_id) == "RECEIVING" and os.path.exists(path)


async def test_resume_reserved_this_instant_keeps_its_received_file_despite_an_old_heartbeat(env):
    space = await _Space().make(env)
    ((run, post),) = await space.waiting()
    post_id, path = post.id, post.media_path
    await _received(env, post, heartbeat_at=utcnow() - OLD)
    now = utcnow()
    await env.execute(update(CmChainRun).where(CmChainRun.id == run.id).values(status="running", resume_at=now))
    await env.commit()
    assert await cm_post_receive.drop_orphans(env, now) == 0
    assert await _status(env, post_id) == "RECEIVING" and os.path.exists(path) and await _downloads(env) == 1


async def test_failed_cleanup_is_logged_rolled_back_and_the_tick_goes_on(env, monkeypatch, caplog):
    space = await _Space().make(env)
    ((run, post),) = await space.waiting()
    run_id, post_id = run.id, post.id
    await _received(env, post)

    async def broken(db, now):
        await db.execute(delete(CmPost).where(CmPost.id == post_id))
        raise RuntimeError("panne")

    monkeypatch.setattr(cm_post_receive, "drop_orphans", broken)
    before = await cm_chain_engine._cursor(env, cm_chain_engine.EVENTS_CURSOR)
    with caplog.at_level(logging.ERROR, logger=cm_chain_engine.__name__):
        await _due(env, run_id)
    assert "ménage des téléchargements orphelins en échec" in caplog.text
    assert (await env.get(CmChainRun, run_id, populate_existing=True)).status == "succeeded"
    assert await _status(env, post_id) == "READY" and await _downloads(env) == 1
    assert await cm_chain_engine._cursor(env, cm_chain_engine.EVENTS_CURSOR) > before
