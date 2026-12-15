"""Publication vidéo programmée depuis un fichier du serveur (cm/apps/content/posts/create.py) : mêmes contrôles et mêmes
réponses que POST /posts + submit, rien d'écrit après un refus, appel hors requête. Vraie base jetable ; TikTok,
Google et Meta simulés."""
import asyncio
import os
from datetime import timedelta
from urllib.parse import urlparse

import pytest
from sqlalchemy import func, select

from real_db import test_database_url as _test_db_url
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget
from src.services import cm_jobs
from src.cm.apps.content.posts import create as svc
from src.cm.apps.content.posts.create import TargetSpec

from helpers.cm import _ig_api, _ig_target, _send, _tt_target, _yt_target, cmenv, meta  # noqa: F401  (fixtures)
from helpers.tiktok import Client, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)
from helpers.tiktok import _account as _tt_account
from helpers.youtube import _account as _yt_account
from helpers.youtube import google  # noqa: F401  (fixture)

TITLE = "Clair de lune"
CAPTION = "Debussy au piano #piano"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200


def _source(tmp_path, data: bytes, name: str = "clip.mp4") -> str:
    folder = tmp_path / "clips"
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(data)
    return str(path)


def _spec(target: dict, when=None) -> TargetSpec:
    return TargetSpec(platform=target["platform"], account_id=target["account_id"],
                      options=dict(target["options"]), scheduled_at=when)


def _media_files() -> list[str]:
    folder = settings.CM_MEDIA_DIR
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


async def _counts(db) -> tuple[int, int]:
    posts = (await db.execute(select(func.count()).select_from(CmPost))).scalar()
    targets = (await db.execute(select(func.count()).select_from(CmTarget))).scalar()
    return posts, targets


async def _create(db, u, source, targets, **kw):
    return await svc.create_video_post(db, u, source, title=TITLE, caption=CAPTION, targets=targets, **kw)


async def _two_accounts(db):
    u = await _user(db, "a@t.dev")
    tacc = await _tt_account(db, owner=u)
    iacc = await _ig_api(db, u)
    await db.commit()
    return u, tacc, iacc


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_scheduled_on_two_accounts_from_a_local_file(pg_session, cmenv, tiktok, meta, tmp_path):
    u, tacc, iacc = await _two_accounts(pg_session)
    data = mp4_bytes(30_000)
    source = _source(tmp_path, data)
    when = utcnow().replace(microsecond=0) + timedelta(hours=2)
    post, targets = await _create(pg_session, u, source, [_spec(_tt_target(tacc.id), when),
                                                          _spec(_ig_target(iacc.id), when)], ref="kiwi/clip-1")
    await pg_session.refresh(post)
    assert post.status == "READY" and post.ref == "kiwi/clip-1" and post.archive_state == "pending"
    assert post.mime_type == "video/mp4" and post.duration_sec == 30.0 and post.video_size == len(data)
    assert post.title == TITLE and post.caption == CAPTION and post.file_name == "clip.mp4"
    assert os.path.dirname(post.media_path) == settings.CM_MEDIA_DIR and post.media_path.endswith(".mp4")
    with open(post.media_path, "rb") as f:
        assert f.read() == data
    assert _media_files() == [os.path.basename(post.media_path)]
    assert os.path.exists(source)                       # le fichier d'origine reste en place
    rows = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
    assert sorted(t.platform for t in rows) == ["instagram", "tiktok"]
    assert all(t.status == "SCHEDULED" and t.scheduled_at == when for t in rows)
    assert {t.id for t in targets} == {t.id for t in rows}
    assert cmenv == []                                  # rien ne part avant l'heure

    async with Client(pg_session) as c:                 # même publication que celles du site
        got = (await c.as_(u).get(f"/api/cm/posts/{post.id}")).json()
        assert got["ref"] == "kiwi/clip-1" and got["status"] == "READY" and got["has_media"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_same_ref_twice_is_refused_with_the_first_post(pg_session, cmenv, tiktok, tmp_path):
    u = await _user(pg_session, "a@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    source = _source(tmp_path, mp4_bytes(20_000))
    first, _ = await _create(pg_session, u, source, [_spec(_tt_target(tacc.id))], ref="kiwi/clip-2")
    files = _media_files()
    with pytest.raises(svc.DuplicateRef) as e:
        await _create(pg_session, u, source, [_spec(_tt_target(tacc.id))], ref=" kiwi/clip-2 ")
    assert e.value.post_id == first.id and e.value.status == 409
    assert e.value.detail == {"code": "duplicate_ref", "post_id": first.id,
                              "message": "Une publication active porte déjà la référence « kiwi/clip-2 »."}
    assert await _counts(pg_session) == (1, 1) and _media_files() == files

    async with Client(pg_session) as c:                 # même refus que POST /posts
        r = await c.as_(u).post("/api/cm/posts", json={"title": TITLE, "video_size": 1000, "ref": "kiwi/clip-2",
                                                       "targets": [_tt_target(tacc.id)]})
        assert r.status_code == e.value.status and r.json()["detail"] == e.value.detail


async def _reconnect(db, u, monkeypatch):
    acc = await _tt_account(db, owner=u, needs_reconnect=True)
    return [_tt_target(acc.id)], mp4_bytes(20_000)


async def _too_long(db, u, monkeypatch):
    acc = await _yt_account(db, owner=u, long_uploads="eligible")
    return [_yt_target(acc.id)], mp4_bytes(1_000_000)


async def _daily_limit(db, u, monkeypatch):
    acc = await _tt_account(db, owner=u)
    monkeypatch.setattr(settings, "CM_DAILY_POSTS", 0)
    return [_tt_target(acc.id)], mp4_bytes(20_000)


async def _media_full(db, u, monkeypatch):
    acc = await _tt_account(db, owner=u)
    monkeypatch.setattr(settings, "CM_MEDIA_MAX_GB", 0)
    return [_tt_target(acc.id)], mp4_bytes(20_000)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("setup, error, fragment", [
    (_reconnect, svc.TargetRefused, "compte à reconnecter"),
    (_too_long, svc.VideoRefused, "chaîne non vérifiée"),
    (_daily_limit, svc.DailyLimit, "publications créées par 24 h"),
    (_media_full, svc.StorageFull, "est plein"),
])
async def test_refusals_match_post_posts_and_write_nothing(pg_session, cmenv, tiktok, google, tmp_path, monkeypatch,
                                                           setup, error, fragment):
    u = await _user(pg_session, "a@t.dev")
    targets, data = await setup(pg_session, u, monkeypatch)
    await pg_session.commit()
    source = _source(tmp_path, data)
    with pytest.raises(error) as e:
        await _create(pg_session, u, source, [_spec(t) for t in targets], ref="kiwi/refus",
                      cover=_source(tmp_path, JPEG, "cover.jpg"))
    assert fragment in e.value.message
    assert await _counts(pg_session) == (0, 0) and _media_files() == [] and cmenv == []
    assert os.path.exists(source)

    async with Client(pg_session) as c:                 # même statut, même détail que le site (création ou validation)
        h = c.as_(u)
        r = await h.post("/api/cm/posts", json={"title": TITLE, "caption": CAPTION, "file_name": "clip.mp4",
                                                "video_size": len(data), "targets": targets})
        if r.status_code == 200:
            pid = r.json()["post_id"]
            await _send(h, pid, data)
            r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == e.value.status and r.json()["detail"] == e.value.detail


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_drive_needed(pg_session, cmenv, tiktok, tmp_path):
    u = await _user(pg_session, "a@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    post, targets = await _create(pg_session, u, _source(tmp_path, mp4_bytes(20_000)), [_spec(_tt_target(tacc.id))])
    await pg_session.refresh(post)
    assert post.status == "READY" and [t.status for t in targets] == ["SCHEDULED"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unreadable_file_and_past_hour_write_nothing(pg_session, cmenv, tiktok, tmp_path):
    u = await _user(pg_session, "a@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    with pytest.raises(svc.VideoRefused) as e:
        await _create(pg_session, u, _source(tmp_path, b"pas une video" * 100), [_spec(_tt_target(tacc.id))])
    assert e.value.status == 400 and e.value.message.startswith("Vidéo refusée")
    with pytest.raises(svc.TargetRefused) as e:
        await _create(pg_session, u, _source(tmp_path, mp4_bytes(20_000)),
                      [_spec(_tt_target(tacc.id), utcnow() - timedelta(minutes=5))])
    assert "déjà passée" in e.value.message
    with pytest.raises(svc.CoverRefused):
        await _create(pg_session, u, _source(tmp_path, mp4_bytes(20_000)), [_spec(_tt_target(tacc.id))],
                      cover=_source(tmp_path, b"GIF89a" + b"\x00" * 50, "cover.gif"))
    assert await _counts(pg_session) == (0, 0) and _media_files() == [] and cmenv == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failure_while_writing_leaves_no_row_and_no_file(pg_session, cmenv, tiktok, tmp_path, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()

    def boom(post, targets):
        raise RuntimeError("base indisponible")
    monkeypatch.setattr(svc, "mark_scheduled", boom)
    with pytest.raises(RuntimeError):
        await _create(pg_session, u, _source(tmp_path, mp4_bytes(20_000)), [_spec(_tt_target(tacc.id))],
                      ref="kiwi/panne", cover=_source(tmp_path, JPEG, "cover.jpg"))
    assert await _counts(pg_session) == (0, 0) and _media_files() == [] and cmenv == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cover_served_to_instagram_like_an_uploaded_one(pg_session, cmenv, meta, tmp_path):
    u = await _user(pg_session, "a@t.dev")
    iacc = await _ig_api(pg_session, u)
    await pg_session.commit()
    post, targets = await _create(pg_session, u, _source(tmp_path, mp4_bytes(30_000)), [_spec(_ig_target(iacc.id))],
                                  cover=_source(tmp_path, JPEG, "cover.jpg"))
    assert post.cover_path and os.path.dirname(post.cover_path) == settings.CM_MEDIA_DIR
    with open(post.cover_path, "rb") as f:
        assert f.read() == JPEG
    assert cmenv == [targets[0].id]
    await cm_jobs.dispatch_target(pg_session, targets[0].id)
    cover = meta.created[0]["cover_url"][0]
    assert cover.startswith("https://cm.chapote.test/api/cm/cover/")
    async with Client(pg_session) as c:
        got = await c.http.get(urlparse(cover).path)
        assert got.status_code == 200 and got.content == JPEG and got.headers["content-type"] == "image/jpeg"
        assert (await c.as_(u).get(f"/api/cm/posts/{post.id}")).json()["has_cover"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("ago", [None, timedelta(seconds=30)])
async def test_due_hour_is_scheduled_now_and_launched(pg_session, cmenv, tiktok, tmp_path, ago):
    u = await _user(pg_session, "a@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    before = utcnow()
    when = before - ago if ago else None
    _, targets = await _create(pg_session, u, _source(tmp_path, mp4_bytes(20_000)), [_spec(_tt_target(tacc.id), when)])
    t = targets[0]
    assert t.status == "SCHEDULED" and before <= t.scheduled_at <= utcnow()
    assert cmenv == [t.id]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_detached_process_with_its_own_loop_and_engine(pg_session, cmenv, tiktok, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", _test_db_url())
    u = await _user(pg_session, "a@t.dev")
    tacc = await _tt_account(pg_session, owner=u)
    await pg_session.commit()
    source = _source(tmp_path, mp4_bytes(20_000))

    def worker():
        return asyncio.run(svc.create_video_post_detached(
            u.id, source, title=TITLE, caption=CAPTION, targets=[_spec(_tt_target(tacc.id))], ref="kiwi/detache"))
    post, targets = await asyncio.to_thread(worker)
    assert post.status == "READY" and cmenv == []       # pas de départ depuis une boucle qui va se fermer
    row = await pg_session.get(CmTarget, targets[0].id)
    await pg_session.refresh(row)
    assert row.status == "SCHEDULED" and row.scheduled_at <= utcnow()
    await cm_jobs.dispatch_due(pg_session)              # tâche planifiée de l'API
    await pg_session.refresh(row)
    assert row.status == "PUBLISHING" and len(tiktok.launched) == 1

    with pytest.raises(svc.AccessRefused):
        await asyncio.to_thread(lambda: asyncio.run(svc.create_video_post_detached(
            u.id + 1000, source, title=TITLE, targets=[_spec(_tt_target(tacc.id))])))
