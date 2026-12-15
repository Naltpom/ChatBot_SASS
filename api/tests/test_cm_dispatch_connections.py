"""cm.chapote.fr — envois sans connexion tenue pendant les appels aux plateformes : 20 envois simultanés d'un même
adaptateur sur une réserve de 2 connexions (attente du pool d'1 s au plus) finissent tous ; la vidéo de la
bibliothèque est téléchargée sans connexion, une seule fois pour deux envois simultanés. Plateformes et Drive simulés :
aucun appel externe. La garde de toute la suite (conn_guard) vérifie aussi chaque appel. La réservation du
téléchargement reste à son détenteur tant qu'il la prolonge et expire s'il s'arrête.
"""
import asyncio
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_IMAGE,
    POST_KIND_TEXT,
    POST_KIND_VIDEO,
    POST_READY,
    T_PUBLISHED,
    T_PUBLISHING,
    T_SCHEDULED,
    CmPost,
    CmTarget,
)
from src.services import cm_jobs
from src.cm.apps.content.library import service as cm_library
from src.services import gdrive_service as gd
from src.services import meta_graph
from src.services.rate_limit import Reservation

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_linkedin_posts import UPLOAD, _account, linkedin  # noqa: F401  (fixture)
from helpers.cm_media_files import _mp4
from helpers.cm_meta import PAGE_A, _page, _threads_acc, metaenv  # noqa: F401  (fixture)
from helpers.tiktok import _user

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

LATENCY = 0.3
SENDS = 20


@pytest_asyncio.fixture
async def small_pool(pg_engine):
    engine = create_async_engine(pg_engine.url.render_as_string(hide_password=False), pool_size=2, max_overflow=0,
                                 pool_timeout=1)
    yield engine
    await engine.dispose()


@pytest.fixture
def slow_network(monkeypatch):
    send = httpx.AsyncClient.send

    async def slow(self, request, **kw):
        await asyncio.sleep(LATENCY)
        return await send(self, request, **kw)
    monkeypatch.setattr(httpx.AsyncClient, "send", slow)


async def _targets(db, platform: str, account_id: int, owner, options: dict, kind: str = POST_KIND_TEXT,
                   media_path=None, mime=None) -> list[int]:
    posts = [CmPost(title=f"p{i}", caption="Bonjour", video_size=0, kind=kind, status=POST_READY,
                    owner_user_id=owner.id, user_id=owner.id, media_path=media_path, mime_type=mime)
             for i in range(SENDS)]
    db.add_all(posts)
    await db.flush()
    targets = [CmTarget(post_id=p.id, platform=platform, account_id=account_id, options=dict(options),
                        status=T_SCHEDULED, scheduled_at=utcnow() - timedelta(seconds=1)) for p in posts]
    db.add_all(targets)
    await db.commit()
    return [t.id for t in targets]


async def _send_all(engine, ids: list[int]) -> None:
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    await asyncio.gather(*(cm_jobs.run_dispatch(i, factory) for i in ids))


async def _statuses(db, ids: list[int]) -> list[tuple]:
    rows = (await db.execute(select(CmTarget).where(CmTarget.id.in_(ids)).execution_options(populate_existing=True)))
    return sorted({(t.status, t.fail_reason) for t in rows.scalars()})


async def test_threads_sends_share_two_connections(pg_session, cmenv, metaenv, small_pool, slow_network):
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    ids = await _targets(pg_session, "threads", acc.id, u, {"text": "Bonjour"})

    await _send_all(small_pool, ids)

    assert await _statuses(pg_session, ids) == [(T_PUBLISHING, None)]
    assert len(metaenv.containers) == SENDS


async def test_facebook_sends_share_two_connections(pg_session, cmenv, metaenv, small_pool, slow_network,
                                                    monkeypatch):
    posted = iter(range(SENDS))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/{PAGE_A}/feed"):
            metaenv.handler(request)
            return httpx.Response(200, json={"id": f"{PAGE_A}_{next(posted)}"})
        if f"/{PAGE_A}_" in request.url.path:
            return httpx.Response(200, json={"permalink_url": f"https://www.facebook.com{request.url.path}"})
        return metaenv.handler(request)
    monkeypatch.setattr(meta_graph, "_transport", httpx.MockTransport(handler))
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    ids = await _targets(pg_session, "facebook", page.id, u, {"description": "Concert samedi"})

    await _send_all(small_pool, ids)

    assert await _statuses(pg_session, ids) == [(T_PUBLISHED, None)]
    assert [p["kind"] for p in metaenv.fb_posts] == ["feed"] * SENDS


async def test_linkedin_image_sends_share_two_connections(pg_session, cmenv, linkedin, small_pool, slow_network,
                                                          tmp_path):
    linkedin.on("POST", "/rest/images", (200, {"value": {"uploadUrl": UPLOAD, "image": "urn:li:image:1"}}),
                action="initializeUpload")
    linkedin.on("PUT", "/dms-uploads/sp/up", (201, {}))
    linkedin.on("POST", "/rest/posts", *((201, {}, {"x-restli-id": f"urn:li:share:{i}"}) for i in range(SENDS)))
    u = await _user(pg_session, "a@t.dev")
    acc = _account(id=None, owner_user_id=u.id)
    pg_session.add(acc)
    await pg_session.flush()
    image = tmp_path / "a.png"
    image.write_bytes(b"\x89PNG")
    ids = await _targets(pg_session, "linkedin", acc.id, u, {"text": "Bonjour", "visibility": "PUBLIC"},
                         kind=POST_KIND_IMAGE, media_path=str(image), mime="image/png")

    await _send_all(small_pool, ids)

    assert await _statuses(pg_session, ids) == [(T_PUBLISHED, None)]
    assert linkedin.count("PUT", "/dms-uploads") == SENDS and linkedin.count("POST", "/rest/posts") == SENDS


@pytest.fixture
def slow_drive(monkeypatch, small_pool):
    downloads: list[int] = []

    async def download(file_id, dest, max_bytes):
        downloads.append(small_pool.pool.checkedout())
        await asyncio.sleep(LATENCY)
        Path(dest).write_bytes(_mp4())
        return len(_mp4())
    monkeypatch.setattr(gd, "is_enabled", lambda: True)
    monkeypatch.setattr(gd, "download", download)
    return downloads


async def _archived_post(db) -> CmPost:
    u = await _user(db, "a@t.dev")
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Archivée", kind=POST_KIND_VIDEO, status=POST_READY,
                  video_size=len(_mp4()), archive={"video_id": "drive-video"})
    db.add(post)
    await db.commit()
    return post


async def test_library_video_downloaded_without_a_connection(pg_session, cmenv, small_pool, slow_drive):
    post = await _archived_post(pg_session)

    async with async_sessionmaker(small_pool, class_=AsyncSession, expire_on_commit=False)() as db:
        got = await cm_library.ensure_media(db, post.id)

    assert slow_drive == [0]
    assert Path(got.media_path).read_bytes() == _mp4() and round(got.duration_sec) == 20


async def test_library_video_downloaded_once_for_two_sends(pg_session, cmenv, small_pool, slow_drive, monkeypatch):
    monkeypatch.setattr(cm_library, "FETCH_WAIT_SECONDS", 0.05)
    post = await _archived_post(pg_session)
    factory = async_sessionmaker(small_pool, class_=AsyncSession, expire_on_commit=False)

    async def fetch():
        async with factory() as db:
            return (await cm_library.ensure_media(db, post.id)).media_path

    first, second = await asyncio.gather(fetch(), fetch())

    assert len(slow_drive) == 1 and first == second
    await pg_session.refresh(post)
    assert post.media_path == first


async def test_reservation_kept_by_its_owner_and_expired_when_it_stops():
    r = Reservation("t:", 1)
    assert await r.claim("post", "a") and not await r.claim("post", "b")
    await r.release("post", "b")
    assert await r.is_held("post")
    await asyncio.sleep(0.6)
    await r.renew("post", "a")
    await asyncio.sleep(0.6)
    assert await r.is_held("post")
    await asyncio.sleep(0.5)
    assert not await r.is_held("post") and await r.claim("post", "b")
    await r.release("post", "b")
    assert not await r.is_held("post")
