"""Miniature d'une publication gardée en base (services/cm_post_preview.py) : WebP inscrit dans 480×854 et 60 Ko au
plus, source choisie selon la nature, `preview` des sorties de publication, GET /posts/{id}/preview (ETag, 304,
publication non visible), refaite après la réponse quand la couverture, l'instant ou la vidéo change et après une
création hors requête, résultat périmé refait, rattrapage idempotent.
Vraie base jetable ; Drive et plateforme simulés, aucun réseau."""
import asyncio
import io
import os
import random
import shutil
import subprocess
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest
from PIL import Image

from real_db import test_database_url as _test_db_url
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import (
    POST_KIND_AUDIO, POST_KIND_CAROUSEL, POST_KIND_IMAGE, POST_KIND_POLL, POST_KIND_VIDEO, POST_READY, T_PUBLISHED,
    T_SCHEDULED, CmPost, CmTarget, CmVideo, InstagramAccount,
)
from src.models.cm_podcast import CmPodcastEpisode, CmPodcastShow
from src.models.cm_post_preview import CmPostPreview
from src.models.user import User
from src.services import background
from src.services import cm_post_create as pc
from src.services import cm_post_preview as pp
from src.services import cm_service as cm
from src.services import gdrive_service as gd


def _image(size, color=(200, 30, 30), fmt="JPEG", noise=False) -> bytes:
    im = Image.new("RGB", size, color)
    if noise:
        rnd = random.Random(7)
        im = Image.frombytes("RGB", size, bytes(rnd.getrandbits(8) for _ in range(size[0] * size[1] * 3)))
    buf = io.BytesIO()
    im.save(buf, fmt, quality=95)
    return buf.getvalue()


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(gd, "is_enabled", lambda: True)
    drive: dict[str, bytes] = {}

    async def download(file_id, dest, max_bytes):
        if file_id not in drive:
            raise gd.DriveError("not_shared", "absent")
        with open(dest, "wb") as f:
            f.write(drive[file_id])
        return len(drive[file_id])
    monkeypatch.setattr(gd, "download", download)
    return drive


@asynccontextmanager
async def _client(db, user):
    async def _get_db():
        yield db
    app.dependency_overrides[get_db] = _get_db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     cookies={AUTH_COOKIE_NAME: create_dashboard_token(user.id)}) as h:
            yield h
    finally:
        app.dependency_overrides.pop(get_db, None)


async def _user(db, email="a@t.dev") -> User:
    u = User(email=email, hashed_password="x", is_active=True, email_verified=True, name=email.split("@")[0])
    db.add(u)
    await db.flush()
    return u


def _file(data: bytes, ext: str) -> str:
    path = cm.media_dir() / f"{uuid.uuid4().hex}.{ext}"
    path.write_bytes(data)
    return str(path)


async def _post(db, owner, *, kind=POST_KIND_VIDEO, platform="instagram", account_id=None, options=None,
                status=T_PUBLISHED, **fields):
    if account_id is None:
        acc = InstagramAccount(owner_user_id=owner.id, mode="routine", username="compte.test")
        db.add(acc)
        await db.flush()
        account_id = acc.id
    post = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Essai", kind=kind, status=POST_READY,
                  video_size=1000, received_bytes=0, **fields)
    db.add(post)
    await db.flush()
    target = CmTarget(post_id=post.id, platform=platform, account_id=account_id, status=status,
                      options=options or {}, scheduled_at=utcnow() + timedelta(hours=1))
    db.add(target)
    await db.commit()
    return post, target


def test_encode_fits_480x854_and_60kb_keeping_the_ratio(tmp_path):
    big = tmp_path / "big.jpg"
    big.write_bytes(_image((1200, 1500), noise=True))       # 4:5, bruit : la qualité seule ne suffit pas
    data, w, h = pp.encode(str(big))
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    assert len(data) <= pp.MAX_BYTES and w <= pp.MAX_WIDTH and h <= pp.MAX_HEIGHT
    assert abs(w / h - 1200 / 1500) < 0.02
    wide = tmp_path / "wide.png"
    wide.write_bytes(_image((1910, 1000), fmt="PNG"))
    _, w, h = pp.encode(str(wide))
    assert (w, h) == (480, 251)
    tall = tmp_path / "tall.jpg"
    tall.write_bytes(_image((1080, 1920)))
    assert pp.encode(str(tall))[1:] == (480, 853)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_source_by_kind(pg_session, env, monkeypatch):
    u = await _user(pg_session)
    cover, _ = await _post(pg_session, u, mime_type="video/mp4", cover_path=_file(_image((720, 1280)), "jpg"))
    image, _ = await _post(pg_session, u, kind=POST_KIND_IMAGE, mime_type="image/jpeg",
                           media_path=_file(_image((1080, 1350)), "jpg"))
    archived_image, _ = await _post(pg_session, u, kind=POST_KIND_IMAGE, mime_type="image/png",
                                    archive={"video_id": "img"})
    env["img"] = _image((1000, 1000), fmt="PNG")
    carousel, _ = await _post(pg_session, u, kind=POST_KIND_CAROUSEL, items=[
        {"path": None, "mime": "image/jpeg"}, {"path": None, "mime": "image/jpeg"}],
        archive={"items": [{"id": "slide0", "ours": True, "bytes": 1}, {}]})
    env["slide0"] = _image((1080, 566))
    drive_cover, _ = await _post(pg_session, u, mime_type="video/mp4", archive={"video_id": "v", "cover_id": "cov"})
    env["cov"] = _image((720, 1280))
    poll, _ = await _post(pg_session, u, kind=POST_KIND_POLL, caption="Question ?", platform="threads", account_id=1)
    nothing, _ = await _post(pg_session, u, mime_type="video/mp4")

    show = CmPodcastShow(owner_user_id=u.id, slug="emission", guid=str(uuid.uuid4()), title="Émission",
                         description="d", author="a", owner_email="a@t.dev", categories=[])
    pg_session.add(show)
    await pg_session.flush()
    sound, sound_target = await _post(pg_session, u, kind=POST_KIND_AUDIO, platform="podcast", account_id=show.id,
                                      mime_type="audio/mpeg")
    pg_session.add(CmPodcastEpisode(show_id=show.id, target_id=sound_target.id, guid=str(uuid.uuid4()), title="É1",
                                    description="d", image_path=_file(_image((1400, 1400)), "jpg")))
    published, published_target = await _post(pg_session, u, mime_type="video/mp4")
    pg_session.add(CmVideo(platform="instagram", account_id=published_target.account_id, external_id="ig1",
                           target_id=published_target.id, thumbnail_url="https://cdn.example.test/t.jpg"))
    await pg_session.commit()

    async def platform_download(url, dest, max_bytes, accept, **kw):
        assert url == "https://cdn.example.test/t.jpg" and tuple(accept) == ("image/",)
        with open(dest, "wb") as f:
            f.write(_image((640, 1138)))
    monkeypatch.setattr(pp, "download", platform_download)

    expected = {cover: "cover", image: "image", archived_image: "image", carousel: "item", drive_cover: "cover",
                sound: "episode", published: "platform", poll: None, nothing: None}
    for post, source in expected.items():
        assert await pp.refresh(pg_session, post.id) == source, post.id
    rows = {r.post_id: r for r in (await pg_session.execute(
        CmPostPreview.__table__.select())).all()}
    assert set(rows) == {p.id for p, s in expected.items() if s}
    assert (rows[image.id].width, rows[image.id].height) == (480, 600)
    assert (rows[carousel.id].width, rows[carousel.id].height) == (480, 252)
    assert all(len(r.data) <= pp.MAX_BYTES and r.mime == "image/webp" for r in rows.values())
    assert not [f for f in os.listdir(cm.media_dir()) if f.startswith("preview-")]   # copies de passage effacées


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
async def test_video_without_cover_uses_the_frame_at_the_chosen_instant(pg_session, env, tmp_path):
    src = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:size=360x640:rate=10", "-t", "2",
                    "-pix_fmt", "yuv420p", str(src)], check=True)
    u = await _user(pg_session)
    post, _ = await _post(pg_session, u, mime_type="video/mp4", media_path=_file(src.read_bytes(), "mp4"),
                          options={"thumb_offset_ms": 5000})          # au-delà de la fin : image du début
    assert await pp.refresh(pg_session, post.id) == "frame"
    row = await pg_session.get(CmPostPreview, post.id)
    assert (row.width, row.height) == (360, 640)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_preview_in_post_outputs_and_route(pg_session, env):
    u, other = await _user(pg_session), await _user(pg_session, "b@t.dev")
    post, _ = await _post(pg_session, u, kind=POST_KIND_IMAGE, mime_type="image/jpeg",
                          media_path=_file(_image((1080, 1350)), "jpg"))
    poll, _ = await _post(pg_session, u, kind=POST_KIND_POLL, caption="Question ?", platform="threads", account_id=1)
    async with _client(pg_session, u) as h:
        assert (await h.get(f"/api/cm/posts/{post.id}")).json()["preview"] is None
        # Première lecture : faite tout de suite depuis l'image du serveur.
        r = await h.get(f"/api/cm/posts/{post.id}/preview")
        assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
        assert r.headers["cache-control"] == "private, no-cache" and r.content[8:12] == b"WEBP"
        tag = r.headers["etag"]
        preview = (await h.get(f"/api/cm/posts/{post.id}")).json()["preview"]
        row = await pg_session.get(CmPostPreview, post.id)
        assert preview == {"url": f"/api/cm/posts/{post.id}/preview?v={pp.version(row.updated_at)}",
                           "width": 480, "height": 600}
        listed = (await h.get("/api/cm/posts")).json()
        assert {p["id"]: p["preview"] for p in listed} == {post.id: preview, poll.id: None}
        r = await h.get(preview["url"])
        assert r.status_code == 200 and r.headers["etag"] == tag
        assert r.headers["cache-control"] == "private, max-age=31536000, immutable"
        r = await h.get(preview["url"], headers={"If-None-Match": tag})
        assert r.status_code == 304 and not r.content
        assert (await h.get(f"/api/cm/posts/{poll.id}/preview")).status_code == 404
    async with _client(pg_session, other) as h:
        assert (await h.get(f"/api/cm/posts/{post.id}/preview")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_cover_redoes_the_preview_after_the_response(pg_session, env):
    u = await _user(pg_session)
    post, _ = await _post(pg_session, u, mime_type="video/mp4", status=T_SCHEDULED,
                          cover_path=_file(_image((720, 1280), color=(0, 0, 0)), "jpg"))
    assert await pp.refresh(pg_session, post.id) == "cover"
    before = await pg_session.get(CmPostPreview, post.id)
    first_data, first_at = before.data, before.updated_at
    async with _client(pg_session, u) as h:
        r = await h.put(f"/api/cm/posts/{post.id}/cover", content=_image((1080, 1080), color=(250, 250, 0)))
        assert r.status_code == 200, r.text            # refaite après la réponse, avant la fin de l'appel
    row = await pg_session.get(CmPostPreview, post.id, populate_existing=True)
    assert (row.width, row.height) == (480, 480) and row.data != first_data and row.updated_at > first_at


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_stale_result_never_overwrites_a_newer_cover(pg_session, env):
    u = await _user(pg_session)
    post, target = await _post(pg_session, u, mime_type="video/mp4", cover_path=_file(_image((720, 1280)), "jpg"))
    seen = pp._fingerprint(post, [target])
    post.cover_path = _file(_image((1080, 1080)), "jpg")
    await pg_session.commit()
    assert await pp._store(pg_session, post.id, seen, b"x", 1, 1, "cover") is None
    target.options = {"thumb_offset_ms": 1500}
    await pg_session.commit()
    seen = pp._fingerprint(post, [target])
    target.options = {"thumb_offset_ms": 3000}
    await pg_session.commit()
    assert await pp._store(pg_session, post.id, seen, b"x", 1, 1, "cover") is None
    assert await pg_session.get(CmPostPreview, post.id) is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_files_cleaned_or_copied_back_keep_the_result(pg_session, pg_engine, env, monkeypatch):
    """Fichier effacé du serveur pendant le calcul (ménage), couverture retirée ou fichier recopié ailleurs depuis
    le Drive : l'image calculée reste bonne et elle est écrite."""
    u = await _user(pg_session)
    post, target = await _post(pg_session, u, kind=POST_KIND_IMAGE, mime_type="image/jpeg",
                               media_path=_file(_image((1080, 1350)), "jpg"))
    pick = pp._pick

    async def cleaned_meanwhile(s, scratch):
        found = await pick(s, scratch)
        async with pp.async_sessionmaker(pg_engine, class_=pp.AsyncSession)() as other:
            row = await other.get(CmPost, post.id)
            row.media_path = None
            await other.commit()
        return found
    monkeypatch.setattr(pp, "_pick", cleaned_meanwhile)
    assert await pp.refresh(pg_session, post.id) == "image"
    assert (await pg_session.get(CmPostPreview, post.id)).width == 480
    covered, target = await _post(pg_session, u, mime_type="video/mp4", media_path="/srv/a.mp4",
                                  cover_path=_file(_image((720, 1280)), "jpg"))
    seen = pp._fingerprint(covered, [target])
    covered.media_path, covered.cover_path = "/srv/recopie.mp4", None
    await pg_session.commit()
    assert await pp._store(pg_session, covered.id, seen, _image((10, 10)), 10, 10, "cover") is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cover_changed_during_the_refresh_is_redone_from_the_new_one(pg_session, pg_engine, env, monkeypatch):
    u = await _user(pg_session)
    post, _ = await _post(pg_session, u, mime_type="video/mp4", cover_path=_file(_image((720, 1280)), "jpg"))
    new_cover, pick, calls = _file(_image((1080, 1080), color=(250, 250, 0)), "jpg"), pp._pick, []

    async def replaced_meanwhile(s, scratch):
        calls.append(s.cover)
        found = await pick(s, scratch)
        if len(calls) == 1:
            async with pp.async_sessionmaker(pg_engine, class_=pp.AsyncSession)() as other:
                row = await other.get(CmPost, post.id)
                row.cover_path = new_cover
                await other.commit()
        return found
    monkeypatch.setattr(pp, "_pick", replaced_meanwhile)
    assert await pp.refresh(pg_session, post.id) == "cover"
    assert calls[1] == new_cover
    row = await pg_session.get(CmPostPreview, post.id)
    assert (row.width, row.height) == (480, 480)


def test_encode_refuses_an_image_with_too_many_pixels(tmp_path, monkeypatch):
    path = tmp_path / "grande.png"
    path.write_bytes(_image((200, 100), fmt="PNG"))
    monkeypatch.setattr(pp, "MAX_PIXELS", 200 * 100 - 1)
    with pytest.raises(ValueError):
        pp.encode(str(path))
    monkeypatch.setattr(pp, "MAX_PIXELS", 200 * 100)
    assert pp.encode(str(path))[1:] == (200, 100)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_backfill_makes_missing_previews_once(pg_session, env):
    u = await _user(pg_session)
    done, _ = await _post(pg_session, u, kind=POST_KIND_IMAGE, mime_type="image/jpeg",
                          media_path=_file(_image((500, 500)), "jpg"))
    assert await pp.refresh(pg_session, done.id) == "image"
    await _post(pg_session, u, kind=POST_KIND_IMAGE, mime_type="image/jpeg", media_path=_file(_image((800, 600)), "jpg"))
    await _post(pg_session, u, mime_type="video/mp4")                                  # aucune source
    await _post(pg_session, u, kind=POST_KIND_POLL, caption="?", platform="threads", account_id=1)
    assert await pp.backfill(pg_session) == {"made": 1, "present": 1, "no_source": 1}
    assert await pp.backfill(pg_session) == {"made": 0, "present": 2, "no_source": 1}
    assert await pp._main(["autre"]) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
async def test_submitted_video_gets_its_preview_after_the_response(pg_session, env, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    src = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=green:size=360x640:rate=10", "-t", "4",
                    "-pix_fmt", "yuv420p", str(src)], check=True)
    data = src.read_bytes()
    u = await _user(pg_session)
    acc = InstagramAccount(owner_user_id=u.id, mode="routine", username="compte.test")
    pg_session.add(acc)
    await pg_session.commit()
    async with _client(pg_session, u) as h:
        r = await h.post("/api/cm/posts", json={
            "title": "Clip", "file_name": "v.mp4", "video_size": len(data), "draft": True,
            "targets": [{"platform": "instagram", "account_id": acc.id, "options": {},
                         "scheduled_at": (utcnow() + timedelta(days=1)).isoformat() + "Z"}]})
        assert r.status_code == 200, r.text
        pid = r.json()["post_id"]
        assert (await h.put(f"/api/cm/posts/{pid}/parts/0", content=data)).status_code == 200
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 200, r.text
        preview = (await h.get(f"/api/cm/posts/{pid}")).json()["preview"]
    assert (preview["width"], preview["height"]) == (360, 640)
    assert (await pg_session.get(CmPostPreview, pid)).source == "frame"


async def _drain():
    """Attend les tâches de fond lancées par `refresh_later`."""
    while background._background_tasks:
        await asyncio.gather(*list(background._background_tasks), return_exceptions=True)


def _video(tmp_path, color="blue", seconds=2, name="v.mp4") -> bytes:
    src = tmp_path / name
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={color}:size=360x640:rate=10",
                    "-t", str(seconds), "-pix_fmt", "yuv420p", str(src)], check=True)
    return src.read_bytes()


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
async def test_post_created_outside_a_request_gets_its_preview(pg_session, env, monkeypatch, tmp_path):
    """Publication créée par Clip Maker (`create_video_post`) : miniature en tâche de fond depuis la couverture."""
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    source = tmp_path / "clip.mp4"
    source.write_bytes(_video(tmp_path, seconds=4))
    cover = tmp_path / "cover.jpg"
    cover.write_bytes(_image((1080, 1080), color=(0, 120, 0)))
    u = await _user(pg_session)
    acc = InstagramAccount(owner_user_id=u.id, mode="routine", username="compte.test")
    pg_session.add(acc)
    await pg_session.commit()
    spec = pc.TargetSpec(platform="instagram", account_id=acc.id, options={},
                         scheduled_at=utcnow() + timedelta(days=1))
    post, _ = await pc.create_video_post(pg_session, u, str(source), title="Clip", targets=[spec],
                                         cover=str(cover), launch=False)
    await _drain()
    row = await pg_session.get(CmPostPreview, post.id)
    assert row.source == "cover" and (row.width, row.height) == (480, 480)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
async def test_detached_creation_waits_for_its_preview(pg_session, env, monkeypatch, tmp_path):
    """Programmation automatique de Proto Cut (`create_video_post_detached`, boucle qui va se fermer) : miniature
    faite avant le retour, sans tâche de fond."""
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    monkeypatch.setattr(settings, "DATABASE_URL", _test_db_url())
    source = tmp_path / "clip.mp4"
    source.write_bytes(_video(tmp_path, seconds=4))
    u = await _user(pg_session)
    acc = InstagramAccount(owner_user_id=u.id, mode="routine", username="compte.test")
    pg_session.add(acc)
    await pg_session.commit()
    spec = pc.TargetSpec(platform="instagram", account_id=acc.id, options={},
                         scheduled_at=utcnow() + timedelta(days=1))
    post, _ = await asyncio.to_thread(lambda: asyncio.run(pc.create_video_post_detached(
        u.id, str(source), title="Clip", targets=[spec], ref="proto-cut/1/1")))
    row = await pg_session.get(CmPostPreview, post.id)
    assert row.source == "frame" and (row.width, row.height) == (360, 640)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
async def test_new_instant_redoes_the_preview_after_the_response(pg_session, env, tmp_path):
    """Instant de la miniature changé sur une vidéo sans couverture : image refaite à ce moment de la vidéo."""
    first, second = tmp_path / "a.mp4", tmp_path / "b.mp4"
    first.write_bytes(_video(tmp_path, "red", 1, "r.mp4"))
    second.write_bytes(_video(tmp_path, "blue", 1, "b0.mp4"))
    joined = tmp_path / "joined.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(first), "-i", str(second), "-filter_complex",
                    "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-pix_fmt", "yuv420p", str(joined)], check=True)
    u = await _user(pg_session)
    post, target = await _post(pg_session, u, mime_type="video/mp4", status=T_SCHEDULED,
                               media_path=_file(joined.read_bytes(), "mp4"))
    assert await pp.refresh(pg_session, post.id) == "frame"
    before = await pg_session.get(CmPostPreview, post.id)
    red, at = before.data, before.updated_at
    async with _client(pg_session, u) as h:
        r = await h.patch(f"/api/cm/targets/{target.id}", json={"options": {"thumb_offset_ms": 1500}})
        assert r.status_code == 200, r.text
    row = await pg_session.get(CmPostPreview, post.id, populate_existing=True)
    assert row.updated_at > at and row.data != red
    with Image.open(io.BytesIO(row.data)) as im:
        r_, g_, b_ = im.convert("RGB").getpixel((im.width // 2, im.height // 2))
    assert b_ > 150 and r_ < 100


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
async def test_video_sent_again_redoes_the_preview_after_the_response(pg_session, env, monkeypatch, tmp_path):
    """Vidéo effacée du serveur puis renvoyée (PUT /posts/{id}/video, …/complete) : miniature faite depuis elle."""
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    data = _video(tmp_path, "green")
    u = await _user(pg_session)
    post, _ = await _post(pg_session, u, mime_type="video/mp4", status=T_SCHEDULED)
    assert await pp.refresh(pg_session, post.id) is None
    async with _client(pg_session, u) as h:
        r = await h.put(f"/api/cm/posts/{post.id}/video", json={"video_size": len(data)})
        assert r.status_code == 200, r.text
        assert (await h.put(f"/api/cm/posts/{post.id}/video/parts/0", content=data)).status_code == 200
        r = await h.post(f"/api/cm/posts/{post.id}/video/complete")
        assert r.status_code == 200, r.text
    row = await pg_session.get(CmPostPreview, post.id)
    assert row.source == "frame" and (row.width, row.height) == (360, 640)
