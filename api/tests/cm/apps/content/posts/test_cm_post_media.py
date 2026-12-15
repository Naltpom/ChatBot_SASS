"""Fichiers d'une publication pour la fiche Publication : `mime_type`, `media_available` et `items` de GET /posts/{id},
diapos d'un carrousel (GET /posts/{id}/items/{i}, lien signé `kind=item`), fichier principal de toute nature avec sa
vraie extension, relus depuis l'archive du Drive quand ils ne sont plus sur le serveur, son d'un podcast effacé servi
par son épisode. Vraie base jetable ; Drive simulé (gdrive_service.download), aucun réseau."""
import io
import os
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlparse

import httpx
import pytest
from PIL import Image

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import (
    POST_KIND_AUDIO, POST_KIND_CAROUSEL, POST_KIND_IMAGE, POST_KIND_TEXT, POST_KIND_VIDEO, POST_READY, T_DRAFT,
    T_PUBLISHED, CmAsset, CmPost, CmSource, CmTarget, InstagramAccount,
)
from src.models.cm_podcast import CmPodcastEpisode, CmPodcastShow
from src.models.user import User
from src.services import cm_service as cm
from src.services import gdrive_service as gd


def _jpeg(size=(40, 50), color=(200, 30, 30), fmt="JPEG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt)
    return buf.getvalue()


class FakeDrive:
    """Fichiers de l'archive du Drive par id ; un id inconnu est refusé comme un fichier plus partagé."""

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.calls: list[str] = []

    async def download(self, file_id: str, dest: str, max_bytes: int) -> int:
        self.calls.append(file_id)
        if file_id not in self.files:
            raise gd.DriveError("not_shared", "absent")
        with open(dest, "wb") as f:
            f.write(self.files[file_id])
        return len(self.files[file_id])


@pytest.fixture
def drive(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    fake = FakeDrive()
    monkeypatch.setattr(gd, "is_enabled", lambda: True)
    monkeypatch.setattr(gd, "download", fake.download)
    return fake


@asynccontextmanager
async def _client(db, user=None):
    async def _get_db():
        yield db
    app.dependency_overrides[get_db] = _get_db
    cookies = {AUTH_COOKIE_NAME: create_dashboard_token(user.id)} if user else {}
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     cookies=cookies) as h:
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


async def _post(db, owner: User, *, kind: str, platform="instagram", account_id=None, status=T_PUBLISHED, **fields):
    if account_id is None:
        acc = InstagramAccount(owner_user_id=owner.id, mode="routine", username="compte.test")
        db.add(acc)
        await db.flush()
        account_id = acc.id
    post = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Essai", kind=kind, status=POST_READY,
                  video_size=fields.pop("video_size", 1000), received_bytes=0, **fields)
    db.add(post)
    await db.flush()
    target = CmTarget(post_id=post.id, platform=platform, account_id=account_id, status=status, options={},
                      scheduled_at=utcnow() - timedelta(hours=1))
    db.add(target)
    await db.commit()
    return post, target


def _carousel_fields(first: bytes) -> dict:
    return {"items": [{"name": "a.jpg", "size": len(first), "received": len(first), "path": _file(first, "jpg"),
                       "mime": "image/jpeg", "duration": None},
                      {"name": "b.jpg", "size": 10, "received": 10, "path": None, "mime": "image/jpeg", "duration": None},
                      {"name": "c.mp4", "size": 10, "received": 10, "path": None, "mime": "video/mp4", "duration": 3.5}],
            "archive": {"items": [{"id": "d0", "ours": True, "bytes": len(first)},
                                  {"id": "d1", "ours": True, "bytes": 10}, {}]}}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_carousel_items_listed_and_served_from_server_or_drive(pg_session, drive):
    u, other = await _user(pg_session), await _user(pg_session, "b@t.dev")
    first, second = _jpeg(), _jpeg(color=(0, 90, 200))
    post, _ = await _post(pg_session, u, kind=POST_KIND_CAROUSEL, **_carousel_fields(first))
    drive.files["d1"] = second
    async with _client(pg_session, u) as h:
        r = await h.get(f"/api/cm/posts/{post.id}")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["items"] == [
            {"index": 0, "mime": "image/jpeg", "duration_sec": None, "available": True},
            {"index": 1, "mime": "image/jpeg", "duration_sec": None, "available": True},
            {"index": 2, "mime": "video/mp4", "duration_sec": 3.5, "available": False},
        ]
        assert body["media_available"] is True and body["mime_type"] is None
        assert str(cm.media_dir()) not in r.text            # jamais de chemin serveur

        r = await h.get(f"/api/cm/posts/{post.id}/items/0")
        assert r.status_code == 200 and r.content == first
        assert r.headers["content-type"] == "image/jpeg" and r.headers["cache-control"].startswith("private")
        # Diapo effacée du serveur : relue depuis le Drive, puis gardée pour la suite.
        r = await h.get(f"/api/cm/posts/{post.id}/items/1")
        assert r.status_code == 200 and r.content == second
        await pg_session.refresh(post)
        assert os.path.exists(post.items[1]["path"])
        assert (await h.get(f"/api/cm/posts/{post.id}/items/1")).content == second and drive.calls == ["d1"]
        # Perdue partout, hors bornes.
        assert (await h.get(f"/api/cm/posts/{post.id}/items/2")).status_code == 404
        assert (await h.get(f"/api/cm/posts/{post.id}/items/3")).status_code == 404
        assert (await h.get(f"/api/cm/posts/{post.id}/items/-1")).status_code == 404
    async with _client(pg_session, other) as h:
        assert (await h.get(f"/api/cm/posts/{post.id}/items/0")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_item_download_link_carries_its_index(pg_session, drive):
    u = await _user(pg_session)
    first = _jpeg()
    post, _ = await _post(pg_session, u, kind=POST_KIND_CAROUSEL, **_carousel_fields(first))
    drive.files["d1"] = _jpeg(color=(0, 90, 200))
    async with _client(pg_session, u) as h:
        r = await h.post(f"/api/cm/posts/{post.id}/download-link", params={"kind": "item", "index": 1})
        assert r.status_code == 200, r.text
        url = r.json()["url"]
        assert url.startswith(f"https://cm.chapote.test/api/cm/dl/{post.id}/item-1/")
        assert (await h.post(f"/api/cm/posts/{post.id}/download-link", params={"kind": "item"})).status_code == 400
        assert (await h.post(f"/api/cm/posts/{post.id}/download-link",
                             params={"kind": "item", "index": 3})).status_code == 404
    path = urlparse(url).path
    async with _client(pg_session) as anonymous:
        r = await anonymous.get(path)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
        assert f'cm-{post.id}-02.jpg' in r.headers["content-disposition"]
        # L'index fait partie de la signature : un autre élément avec la même signature est refusé.
        assert (await anonymous.get(path.replace("/item-1/", "/item-0/"))).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_image_served_with_its_extension_and_read_back_from_drive(pg_session, drive, monkeypatch):
    u = await _user(pg_session)
    png = _jpeg(fmt="PNG")
    on_disk, _ = await _post(pg_session, u, kind=POST_KIND_IMAGE, mime_type="image/png", media_path=_file(png, "png"))
    gone, _ = await _post(pg_session, u, kind=POST_KIND_IMAGE, mime_type="image/png", archive={"video_id": "img1"})
    drive.files["img1"] = png
    async with _client(pg_session, u) as h:
        for post in (on_disk, gone):
            assert (await h.get(f"/api/cm/posts/{post.id}")).json()["media_available"] is True
            r = await h.get(f"/api/cm/posts/{post.id}/video")
            assert r.status_code == 200 and r.content == png and r.headers["content-type"] == "image/png"
            assert f"cm-{post.id}.png" in r.headers["content-disposition"]
        link = (await h.post(f"/api/cm/posts/{gone.id}/download-link", params={"kind": "video"})).json()["url"]
        r = await h.get(urlparse(link).path)
        assert r.status_code == 200 and f"cm-{gone.id}.png" in r.headers["content-disposition"]
        # Archive illisible (Drive non configuré) et plus sur le serveur : indisponible, sans erreur.
        cm.unlink_quiet((await pg_session.get(CmPost, gone.id)).media_path)
        monkeypatch.setattr(gd, "is_enabled", lambda: False)
        r = await h.get(f"/api/cm/posts/{gone.id}")
        assert r.json()["media_available"] is False and r.json()["mime_type"] == "image/png"
        assert (await h.get(f"/api/cm/posts/{gone.id}/video")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erased_podcast_sound_served_from_its_episode(pg_session, drive):
    u = await _user(pg_session)
    show = CmPodcastShow(owner_user_id=u.id, slug="emission", guid=str(uuid.uuid4()), title="Émission",
                         description="d", author="a", owner_email="a@t.dev", categories=[])
    pg_session.add(show)
    await pg_session.flush()
    post, target = await _post(pg_session, u, kind=POST_KIND_AUDIO, platform="podcast", account_id=show.id,
                               mime_type="audio/mpeg")
    sound = b"ID3" + bytes(400)
    pg_session.add(CmPodcastEpisode(show_id=show.id, target_id=target.id, guid=str(uuid.uuid4()), title="É1",
                                    description="d", audio_state="ready", audio_path=_file(sound, "mp3"),
                                    audio_mime="audio/mpeg"))
    await pg_session.commit()
    async with _client(pg_session, u) as h:
        assert (await h.get(f"/api/cm/posts/{post.id}")).json()["media_available"] is True
        r = await h.get(f"/api/cm/posts/{post.id}/video")
        assert r.status_code == 200 and r.content == sound and r.headers["content-type"] == "audio/mpeg"
        assert f"cm-{post.id}.mp3" in r.headers["content-disposition"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_text_and_lost_library_video_have_no_readable_file(pg_session, drive):
    u = await _user(pg_session)
    text, _ = await _post(pg_session, u, kind=POST_KIND_TEXT, caption="Bonjour", video_size=0)
    src = CmSource(owner_user_id=u.id, folder_id="dossier", provider="gdrive", revoked_at=utcnow())
    pg_session.add(src)
    await pg_session.flush()
    asset = CmAsset(source_id=src.id, file_id="vid", name="clip.mp4")
    pg_session.add(asset)
    await pg_session.flush()
    lost, _ = await _post(pg_session, u, kind=POST_KIND_VIDEO, asset_id=asset.id, status=T_DRAFT,
                          draft_at=utcnow(), mime_type="video/mp4")
    async with _client(pg_session, u) as h:
        body = (await h.get(f"/api/cm/posts/{text.id}")).json()
        assert body["media_available"] is False and body["items"] == [] and body["preview"] is None
        assert (await h.get(f"/api/cm/posts/{text.id}/video")).status_code == 404
        # Dossier de la bibliothèque retiré de Chapote : la vidéo n'est plus lisible (fiche et liste des brouillons).
        assert (await h.get(f"/api/cm/posts/{lost.id}")).json()["media_available"] is False
        drafts = (await h.get("/api/cm/drafts")).json()["items"]
        assert [(d["id"], d["media_available"]) for d in drafts] == [(lost.id, False)]
