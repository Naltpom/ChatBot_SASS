"""cm.chapote.fr — envois à l'heure (services/cm_jobs.dispatch_due, dispatch_pass) : en parallèle, dans l'ordre pour
un même compte, notification aussitôt, et test de charge (1000 publications à la même minute, plateformes simulées :
aucun appel externe).
"""
import asyncio
import time
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.config import settings
from src.core.time import utcnow
from src.models.user import User
from src.models.cm import POST_KIND_TEXT, POST_READY, T_PUBLISHED, T_SCHEDULED, CmPost, CmTarget
from src.services import cm_jobs
from src.cm.apps.admin.changelog import diffusion as cm_diffusion
from src.cm.apps.content.library import service as cm_library
from src.cm.core import push as cm_push
from src.cm.platforms.base import release_connection

from helpers.cm import _tt_target, cmenv  # noqa: F401  (fixture)
from helpers.cm_mobile import _device
from helpers.cm_review import _ready
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


class FakePlatform:
    """Envoi simulé comme un adaptateur : transaction close, attente de `latency` secondes (appel réseau) sans
    connexion, puis écriture courte du résultat ; note la concurrence."""

    def __init__(self, latency: float):
        self.latency = latency
        self.calls: list[int] = []
        self.running = 0
        self.peak = 0
        self.running_by: dict = {}
        self.peak_by: dict = {}

    def key(self, t, post):
        return t.account_id

    async def dispatch(self, db, t, post) -> None:
        k = self.key(t, post)
        self.running += 1
        self.running_by[k] = self.running_by.get(k, 0) + 1
        self.peak = max(self.peak, self.running)
        self.peak_by[k] = max(self.peak_by.get(k, 0), self.running_by[k])
        await release_connection(db)
        try:
            await asyncio.sleep(self.latency)
        finally:
            self.running -= 1
            self.running_by[k] -= 1
        self.calls.append(t.id)
        t.status, t.published_at = T_PUBLISHED, utcnow()
        await db.commit()


async def _seed(db: AsyncSession, platform: str, accounts: int, per_account: int, tenants: int = 0) -> list[int]:
    """`accounts` comptes de `per_account` publications chacun ; un tenant (personne) par compte, ou `tenants`."""
    due = utcnow() - timedelta(seconds=1)
    users = [User(email=f"u{n}@t.dev", name=f"u{n}", hashed_password="x", is_active=True) for n in range(tenants or accounts)]
    db.add_all(users)
    await db.flush()
    posts = [CmPost(title=f"p{a}-{i}", video_size=0, kind=POST_KIND_TEXT, status=POST_READY,
                    owner_user_id=users[a % len(users)].id) for a in range(accounts) for i in range(per_account)]
    db.add_all(posts)
    await db.flush()
    targets = [CmTarget(post_id=p.id, platform=platform, account_id=1000 + n // per_account, options={},
                        status=T_SCHEDULED, scheduled_at=due + timedelta(milliseconds=n % per_account))
               for n, p in enumerate(posts)]
    db.add_all(targets)
    await db.commit()
    return [t.id for t in targets]


@pytest.fixture
def factory(pg_engine):
    return async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)


async def test_load_1000_publications_at_the_same_minute(pg_session, factory, monkeypatch):
    fake = FakePlatform(latency=0.05)
    monkeypatch.setitem(cm_jobs._DISPATCH, "threads", fake.dispatch)
    ids = await _seed(pg_session, "threads", accounts=250, per_account=4)

    started = time.monotonic()
    done = await cm_jobs.dispatch_due(pg_session, factory)
    elapsed = time.monotonic() - started
    print(f"\n1000 publications : {elapsed:.1f} s ({fake.peak} envois simultanés au plus)")

    assert sorted(done) == sorted(ids)
    assert sorted(fake.calls) == sorted(ids)                       # chacune une fois
    rows = (await pg_session.execute(select(CmTarget).order_by(CmTarget.id))).scalars().all()
    assert {t.status for t in rows} == {T_PUBLISHED}
    assert fake.peak == cm_jobs.DISPATCH_CONCURRENCY
    assert max(fake.peak_by.values()) == 1                         # un compte : une à la fois
    for acc in {t.account_id for t in rows}:
        mine = [t for t in rows if t.account_id == acc]
        assert [t.id for t in sorted(mine, key=lambda t: t.published_at)] == [t.id for t in mine]
    # Une à une, la seule attente simulée prendrait 1000 × 0,05 = 50 s.
    assert elapsed < 1000 * fake.latency / 2


async def test_load_with_the_worker_reserve(pg_session, pg_engine, monkeypatch):
    """Worker (src/worker.py) : CM_WORKER_DISPATCH_CONCURRENCY envois à la fois (200), sur sa propre réserve de
    CM_WORKER_DB_POOL connexions (20)."""
    n = settings.CM_WORKER_DISPATCH_CONCURRENCY
    engine = create_async_engine(pg_engine.url.render_as_string(hide_password=False),
                                 pool_size=settings.CM_WORKER_DB_POOL + 2, max_overflow=0)
    monkeypatch.setattr(cm_jobs, "DISPATCH_CONCURRENCY", cm_jobs.DISPATCH_CONCURRENCY)
    monkeypatch.setattr(cm_jobs, "_dispatch_sessions", cm_jobs._dispatch_sessions)
    cm_jobs.configure_dispatch(n, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False))
    # Appel réseau de 3 s, de l'ordre d'un Reel Instagram : le temps de Python et de la base par envoi (~10 ms) laisse
    # alors les 200 envois partir ensemble.
    fake = FakePlatform(latency=3)
    monkeypatch.setitem(cm_jobs._DISPATCH, "instagram", fake.dispatch)
    ids = await _seed(pg_session, "instagram", accounts=250, per_account=4)
    try:
        started = time.monotonic()
        done = await cm_jobs.dispatch_pass(cm_jobs._dispatch_sessions)
        elapsed = time.monotonic() - started
    finally:
        await engine.dispose()
    print(f"\n1000 publications, worker ({n} à la fois) : {elapsed:.1f} s")

    assert sorted(done) == sorted(ids) and sorted(fake.calls) == sorted(ids)
    assert fake.peak == n and max(fake.peak_by.values()) == 1
    # 200 à la fois : 1000 × 3 / 200 = 15 s d'attente simulée.
    assert elapsed < 1000 * fake.latency / 100


async def test_tenant_limited_platform_goes_one_at_a_time_per_tenant(pg_session, factory, monkeypatch):
    fake = FakePlatform(latency=0.02)
    fake.key = lambda t, post: post.owner_user_id
    monkeypatch.setitem(cm_jobs._DISPATCH, "tiktok", fake.dispatch)
    ids = await _seed(pg_session, "tiktok", accounts=6, per_account=3, tenants=2)

    await cm_jobs.dispatch_due(pg_session, factory)

    assert sorted(fake.calls) == sorted(ids)
    assert len(fake.peak_by) == 2 and set(fake.peak_by.values()) == {1}
    assert fake.peak == 2


async def test_postponed_target_is_not_retried_in_the_same_pass(pg_session, factory, monkeypatch):
    calls = []

    async def later(db, t, post):
        calls.append(t.id)
        raise cm_jobs._Later()
    monkeypatch.setitem(cm_jobs._DISPATCH, "threads", later)
    ids = await _seed(pg_session, "threads", accounts=1, per_account=2)

    assert sorted(await cm_jobs.dispatch_due(pg_session, factory)) == sorted(ids)
    assert sorted(calls) == sorted(ids)
    statuses = (await pg_session.execute(select(CmTarget.status))).scalars().all()
    assert statuses == [T_SCHEDULED, T_SCHEDULED]


async def _manual_target(db, monkeypatch, sent: list):
    async def send(db, messages):
        sent.extend(messages)
        return len(messages)

    async def send_web(db, messages):
        return 0

    async def no_fetch(db, post_id):
        raise AssertionError("vidéo téléchargée pour une publication à faire à la main")
    monkeypatch.setattr(cm_push, "send", send)
    monkeypatch.setattr(cm_push, "send_web", send_web)
    monkeypatch.setattr(cm_library, "ensure_media", no_fetch)

    u = await _user(db, "a@t.dev")
    tk = await _account(db, owner=u, open_id="dl1")
    await cm_diffusion.set_scheduled(db, "tiktok", False, None)
    await db.commit()
    dev = await _device(db, u, "ExponentPushToken[eeeeeeeeeeee]")
    await db.commit()
    async with Client(db) as c:
        pid = await _ready(c.as_(u), [_tt_target(tk.id, scheduled_at=(utcnow() + timedelta(minutes=5)).isoformat() + "Z")])
    t = (await db.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
    t.scheduled_at = utcnow() - timedelta(seconds=1)
    await db.commit()
    return t, await db.get(CmPost, pid), dev


async def test_manual_target_notified_at_once_without_fetching_the_video(pg_session, cmenv, tiktok, monkeypatch):
    sent: list[dict] = []
    t, post, dev = await _manual_target(pg_session, monkeypatch, sent)
    post.media_path, post.archive = None, {"video_id": "drive-video"}   # plus sur le serveur, téléchargeable
    await pg_session.commit()

    factory = async_sessionmaker(pg_session.bind, class_=AsyncSession, expire_on_commit=False)
    assert await cm_jobs.dispatch_pass(factory) == [t.id]

    await pg_session.refresh(t)
    assert t.status == "MANUAL"
    assert [(m["to"], m["title"], m["data"]["type"]) for m in sent] == [
        (dev.push_token, "C'est l'heure pour TikTok", "manual")]
    # Le passage suivant des notifications ne la renvoie pas.
    assert [m for m in await cm_push.collect(pg_session) if m["data"]["type"] == "manual"] == []


async def test_manual_target_fails_when_the_video_is_gone(pg_session, cmenv, tiktok, monkeypatch):
    sent: list[dict] = []
    t, post, _ = await _manual_target(pg_session, monkeypatch, sent)
    post.media_path = None
    await pg_session.commit()

    factory = async_sessionmaker(pg_session.bind, class_=AsyncSession, expire_on_commit=False)
    await cm_jobs.dispatch_pass(factory)

    await pg_session.refresh(t)
    assert (t.status, t.fail_reason) == ("FAILED", "media_missing")
    assert [m["data"]["type"] for m in sent] == ["failed"]


async def test_one_pass_at_a_time(pg_session, factory, monkeypatch):
    fake = FakePlatform(latency=0)
    monkeypatch.setitem(cm_jobs._DISPATCH, "threads", fake.dispatch)
    ids = await _seed(pg_session, "threads", accounts=1, per_account=1)
    async with factory() as other:
        conn = await other.connection()
        await conn.execute(select(func.pg_advisory_lock(cm_jobs.DISPATCH_LOCK_KEY)))
        assert await cm_jobs.dispatch_pass(factory) == []           # passage d'un autre worker en cours
        await conn.execute(select(func.pg_advisory_unlock(cm_jobs.DISPATCH_LOCK_KEY)))
    assert await cm_jobs.dispatch_pass(factory) == ids
