"""Fichiers des publications dans le magasin de médias (CM_MEDIA_STORE=s3, faux client S3 en mémoire) : envoi du
Composer (vidéo, carrousel, couverture), Clip Maker, publication depuis une URL et vidéo de la bibliothèque versés en
`s3:` avec leur ligne de registre ; lien présigné donné à Meta (lien de l'API qui relaie l'objet avec
CM_MEDIA_PROXY) ; lecture du site et de l'app (session ou Authorization) relayée par l'API en honorant `Range`,
lien de téléchargement signé redirigé vers un lien présigné ; vidéo lue sans copie pour TikTok, YouTube et LinkedIn ;
couverture PNG convertie en un nouvel objet ; publication au chemin local inchangée ; tiroir avec Drive : objet gardé
jusqu'à l'archivage et la fin des cibles. Vraie base jetable ; Meta et Drive simulés, aucun réseau."""
import hashlib
import io
import struct
import uuid
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from botocore.exceptions import ClientError
from PIL import Image
from sqlalchemy import select, update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import (
    POST_KIND_VIDEO, POST_READY, T_PUBLISHED, CmAsset, CmDriveLink, CmPost, CmSource, CmTarget, InstagramAccount,
)
from src.models.cm_journey import CmProvisional
from src.models.cm_media import CmMediaEvent, CmMediaObject
from src.models.cm_mobile import CmUserIdentity
from src.models.cm_post_download import CmPostDownload
from src.models.user import User
from src.services import cm_jobs
from src.cm.apps.content.library import service as cm_library
from src.services import cm_media_direct
from src.services import cm_media_store as store
from src.cm.apps.content.posts import create as pc
from src.cm.apps.content.posts import ready
from src.services import cm_provisional
from src.cm.core import temp_storage as temp
from src.cm.apps.content.posts import receive
from src.cm.apps.content.posts import store as cm_post_store
from src.services import cm_service as cm
from src.services import gdrive_service as gd
from src.services import instagram_service as ig
from src.cm.core.tenant import Tenant
from src.services.crypto import encrypt_secret

ENDPOINT = "https://s3.gra.io.cloud.ovh.net"
BUCKET = "bucket-de-test"
IG_ID = "17841400000000001"


class FakeS3:
    """Client S3 en mémoire ; les liens présignés viennent d'un vrai client boto3 (calcul local, sans réseau)."""

    def __init__(self, presigner):
        self.objects: dict[str, bytes] = {}
        self.presigner = presigner

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(self.objects[Key])}

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        self.objects[key] = Path(path).read_bytes()

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def download_file(self, bucket, key, dest):
        Path(dest).write_bytes(self.objects[key])

    def get_object(self, Bucket, Key, Range=None):
        data = self.objects[Key]
        if Range:
            start, end = Range.removeprefix("bytes=").split("-")
            data = data[int(start):int(end) + 1 if end else None]

        class Body:
            def iter_chunks(self, size):
                for i in range(0, len(data), size):
                    yield data[i:i + size]

            def close(self):
                pass

        return {"Body": Body()}

    def generate_presigned_url(self, *args, **kwargs):
        return self.presigner.generate_presigned_url(*args, **kwargs)


class FakeIG:
    """Faux Instagram : un conteneur par POST /media (c1, c2…), paramètres envoyés gardés."""

    def __init__(self):
        self.containers: dict[str, dict] = {}

    def handler(self, req: httpx.Request) -> httpx.Response:
        v = f"/{settings.INSTAGRAM_API_VERSION}"
        if req.url.path == f"{v}/{IG_ID}/content_publishing_limit":
            return httpx.Response(200, json={"data": [{"quota_usage": 1, "config": {"quota_total": 100}}]})
        if req.url.path == f"{v}/{IG_ID}/media" and req.method == "POST":
            cid = f"c{len(self.containers) + 1}"
            self.containers[cid] = {k: x[0] for k, x in parse_qs(req.content.decode()).items()}
            return httpx.Response(200, json={"id": cid})
        return httpx.Response(200, json={"status_code": "IN_PROGRESS"})


@pytest.fixture
def s3(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_ID", "990001")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", "ig-secret")
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "s3")
    monkeypatch.setattr(settings, "CM_MEDIA_PROXY", False)
    monkeypatch.setattr(settings, "S3_ENDPOINT", ENDPOINT)
    monkeypatch.setattr(settings, "S3_REGION", "gra")
    monkeypatch.setattr(settings, "S3_BUCKET_MEDIA", BUCKET)
    monkeypatch.setattr(settings, "S3_MEDIA_ACCESS_KEY_ID", "TESTKEYID")
    monkeypatch.setattr(settings, "S3_MEDIA_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setattr(store, "_backends", {})
    monkeypatch.setattr(cm, "PART_SIZE", 1024)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    fake = FakeS3(store.s3_client())
    monkeypatch.setattr(store, "s3_client", lambda: fake)
    return fake


@pytest.fixture
def meta(monkeypatch):
    fake = FakeIG()
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(fake.handler))
    return fake


@pytest.fixture
def drive(monkeypatch):
    files: dict[str, bytes] = {}

    async def download(file_id, dest, max_bytes):
        if file_id not in files:
            raise gd.DriveError("not_shared", "absent")
        Path(dest).write_bytes(files[file_id])
        return len(files[file_id])
    monkeypatch.setattr(gd, "is_enabled", lambda: True)
    monkeypatch.setattr(gd, "download", download)
    return files


def _mp4(duration_ms: int = 20_000) -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_ms) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


def _image(fmt: str, color=(200, 30, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 80), color).save(buf, fmt)
    return buf.getvalue()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


async def _owner(db):
    u = User(email="a@t.dev", name="a", hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    acc = InstagramAccount(owner_user_id=u.id, mode="api", ig_user_id=IG_ID, username="ghosthands.music",
                           scopes=ig.SCOPES, access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.commit()
    return u, acc


async def _upload(h, acc_id: int, data: bytes, **body):
    r = await h.post("/api/cm/posts", json={"title": "Clair de lune", "file_name": "f.bin", "video_size": len(data),
                                            "targets": [{"platform": "instagram", "account_id": acc_id,
                                                         "options": {}}], **body})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    for i in range(0, len(data), 1024):
        assert (await h.put(f"/api/cm/posts/{pid}/parts/{i // 1024}", content=data[i:i + 1024])).status_code == 200
    r = await h.post(f"/api/cm/posts/{pid}/submit")
    assert r.status_code == 200, r.text
    return pid, r.json()["targets"][0]["id"]


async def _post(db, pid: int) -> CmPost:
    return await db.get(CmPost, pid, populate_existing=True)


async def _objects(db) -> list[CmMediaObject]:
    return list((await db.execute(select(CmMediaObject).order_by(CmMediaObject.id)
                                  .execution_options(populate_existing=True))).scalars())


async def _events(db) -> list[tuple]:
    rows = (await db.execute(select(CmMediaEvent).order_by(CmMediaEvent.id))).scalars()
    return [(e.kind, e.bytes, e.object_id) for e in rows]


def _local_files() -> list[str]:
    """Fichiers à la racine du dossier des médias (les sous-dossiers de travail ne comptent pas)."""
    folder = Path(settings.CM_MEDIA_DIR)
    return sorted(f.name for f in folder.iterdir() if f.is_file()) if folder.is_dir() else []


def _stored(s3: FakeS3, path: str) -> bytes:
    assert store.is_stored(path), path
    return s3.objects[store.key_of(path)]


# --------------------------------------------------------------------------
# Dépôts
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_composer_video_goes_to_the_store_with_its_registry_row(pg_session, s3):
    u, acc = await _owner(pg_session)
    data = _mp4()
    async with _client(pg_session, u) as h:
        pid, _ = await _upload(h, acc.id, data, draft=True)
    post = await _post(pg_session, pid)
    assert post.media_path.startswith(f"s3:media/u{u.id}/{pid}/main-") and post.media_path.endswith(".mp4")
    assert _stored(s3, post.media_path) == data
    [obj] = await _objects(pg_session)
    assert (obj.post_id, obj.role, obj.bytes, obj.owner_user_id, obj.source) == (pid, "main", len(data), u.id, "composer")
    assert await _events(pg_session) == [("upload", len(data), obj.id)]
    assert _local_files() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_carousel_and_cover_go_to_the_store(pg_session, s3):
    u, acc = await _owner(pg_session)
    files = [_image("JPEG"), _image("JPEG", (0, 90, 200))]
    async with _client(pg_session, u) as h:
        r = await h.post("/api/cm/posts", json={
            "title": "Diapos", "kind": "carousel", "draft": True,
            "items": [{"file_name": f"e{i}.jpg", "size": len(d)} for i, d in enumerate(files)],
            "targets": [{"platform": "instagram", "account_id": acc.id, "options": {}}]})
        assert r.status_code == 200, r.text
        pid = r.json()["post_id"]
        for idx, data in enumerate(files):
            assert (await h.put(f"/api/cm/posts/{pid}/items/{idx}/parts/0", content=data)).status_code == 200
        assert (await h.post(f"/api/cm/posts/{pid}/submit")).status_code == 200
        first_cover, second_cover = _image("PNG"), _image("JPEG", (10, 200, 10))
        assert (await h.put(f"/api/cm/posts/{pid}/cover", content=first_cover)).status_code == 200
        old = (await _post(pg_session, pid)).cover_path
        assert (await h.put(f"/api/cm/posts/{pid}/cover", content=second_cover)).status_code == 200
        r = await h.get(f"/api/cm/posts/{pid}/items/1")
        assert r.status_code == 200 and r.content == files[1]
        r = await h.get(f"/api/cm/posts/{pid}/cover")
        assert r.status_code == 200 and r.content == second_cover
    post = await _post(pg_session, pid)
    assert [_stored(s3, it["path"]) for it in post.items] == files
    assert _stored(s3, post.cover_path) == second_cover and store.key_of(old) not in s3.objects
    objs = await _objects(pg_session)
    assert [(o.role, o.deleted_reason) for o in objs] == [("item0", None), ("item1", None), ("cover", "replaced"),
                                                         ("cover", None)]
    assert [k for k, _, _ in await _events(pg_session)] == ["upload", "upload", "upload", "delete", "upload"]
    assert _local_files() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_clip_maker_post_goes_to_the_store(pg_session, s3, tmp_path):
    u, acc = await _owner(pg_session)
    source, cover = tmp_path / "clip.mp4", tmp_path / "cover.jpg"
    source.write_bytes(_mp4())
    cover.write_bytes(_image("JPEG"))
    post, _ = await pc.create_video_post(
        pg_session, u, str(source), title="Clip", cover=str(cover),
        targets=[pc.TargetSpec(platform="instagram", account_id=acc.id, scheduled_at=utcnow() + timedelta(days=1),
                               options={})])
    post = await _post(pg_session, post.id)
    assert _stored(s3, post.media_path) == source.read_bytes() and _stored(s3, post.cover_path) == cover.read_bytes()
    assert sorted((o.role, o.source) for o in await _objects(pg_session)) == [("cover", "clip"), ("main", "clip")]
    assert source.exists() and _local_files() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_received_from_an_url_goes_to_the_store(pg_session, s3):
    u, acc = await _owner(pg_session)
    tenant = Tenant(None, u.id, None)
    plan = await ready.plan(pg_session, tenant, u, title="Clair de lune", caption="Debussy", kind="video", ref=None,
                            targets=[pc.TargetSpec(platform="instagram", account_id=acc.id, scheduled_at=None,
                                                   options={})])
    post = await receive.create_receiving(pg_session, tenant, u, plan, "video", "Debussy", run_id=None)
    data = _mp4(30_000)
    Path(post.media_path).write_bytes(data)
    await pg_session.execute(update(CmPostDownload).where(CmPostDownload.post_id == post.id).values(state="done"))
    await pg_session.commit()
    done, _ = await receive.finish(pg_session, tenant, u, post)
    post = await _post(pg_session, done.id)
    assert _stored(s3, post.media_path) == data
    [obj] = await _objects(pg_session)
    assert (obj.source, obj.bytes) == ("url", len(data)) and _local_files() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_library_video_downloaded_at_publish_time_goes_to_the_store(pg_session, s3, drive):
    u, acc = await _owner(pg_session)
    src = CmSource(owner_user_id=u.id, folder_id="dossier", provider="gdrive")
    pg_session.add(src)
    await pg_session.flush()
    asset = CmAsset(source_id=src.id, file_id="vid", name="clip.mp4", size=len(_mp4()))
    pg_session.add(asset)
    await pg_session.flush()
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Bibliothèque", kind=POST_KIND_VIDEO, status=POST_READY,
                  video_size=asset.size, received_bytes=0, asset_id=asset.id)
    pg_session.add(post)
    await pg_session.commit()
    drive["vid"] = _mp4()
    await cm_library.ensure_media(pg_session, post.id)
    post = await _post(pg_session, post.id)
    assert _stored(s3, post.media_path) == drive["vid"]
    [obj] = await _objects(pg_session)
    assert obj.source == "library" and _local_files() == []


# --------------------------------------------------------------------------
# Lecture
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_meta_gets_a_presigned_link_or_the_api_relay(pg_session, s3, meta, monkeypatch):
    u, acc = await _owner(pg_session)
    data = _image("JPEG")
    async with _client(pg_session, u) as h:
        pid, tid = await _upload(h, acc.id, data, kind="image")
        await cm_jobs.dispatch_target(pg_session, tid)
        url = urlparse(meta.containers["c1"]["image_url"])
        query = parse_qs(url.query)
        assert url.hostname == f"{BUCKET}.s3.gra.io.cloud.ovh.net"
        assert url.path == "/" + store.key_of((await _post(pg_session, pid)).media_path)
        assert query["X-Amz-Expires"] == ["7200"] and query["response-content-type"] == ["image/jpeg"]

        monkeypatch.setattr(settings, "CM_MEDIA_PROXY", True)
        pid, tid = await _upload(h, acc.id, data, kind="image")
        await cm_jobs.dispatch_target(pg_session, tid)
        link = meta.containers["c2"]["image_url"]
        assert link.startswith("https://cm.chapote.test/api/cm/media/")
        h.cookies.clear()
        got = await h.get(urlparse(link).path)
        assert got.status_code == 200 and got.content == data and got.headers["content-type"] == "image/jpeg"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_signed_download_link_redirects_to_a_presigned_link(pg_session, s3):
    u, acc = await _owner(pg_session)
    data = _mp4()
    async with _client(pg_session, u) as h:
        pid, _ = await _upload(h, acc.id, data, draft=True)
        link = (await h.post(f"/api/cm/posts/{pid}/download-link", params={"kind": "video"})).json()["url"]
        h.cookies.clear()
        dl = await h.get(urlparse(link).path)
    key = store.key_of((await _post(pg_session, pid)).media_path)
    url = urlparse(dl.headers["location"])
    query = parse_qs(url.query)
    assert dl.status_code == 302 and not dl.content
    assert url.hostname == f"{BUCKET}.s3.gra.io.cloud.ovh.net" and url.path == "/" + key
    assert query["X-Amz-Expires"] == ["7200"] and query["response-content-type"] == ["video/mp4"]
    assert query["response-content-disposition"] == [f'attachment; filename="cm-{pid}.mp4"']


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_authenticated_read_is_relayed_and_honours_the_range_header(pg_session, s3, monkeypatch):
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", "jeton-de-service-test")
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "a@t.dev")
    u, acc = await _owner(pg_session)
    data = _mp4()
    async with _client(pg_session, u) as h:
        pid, _ = await _upload(h, acc.id, data, draft=True)
        part = await h.get(f"/api/cm/posts/{pid}/video", headers={"Range": "bytes=0-99"})
        tail = await h.get(f"/api/cm/posts/{pid}/video", headers={"Range": "bytes=-10"})
        whole = await h.get(f"/api/cm/posts/{pid}/video")
        beyond = await h.get(f"/api/cm/posts/{pid}/video", headers={"Range": f"bytes={len(data)}-"})
        inverted = await h.get(f"/api/cm/posts/{pid}/video", headers={"Range": "bytes=5-3"})
        h.cookies.clear()
        bearer = await h.get(f"/api/cm/posts/{pid}/video", headers={"Authorization": "Bearer jeton-de-service-test",
                                                                   "Range": "bytes=0-99"})
    for r in (part, tail, whole, bearer):
        assert "location" not in r.headers and r.headers["accept-ranges"] == "bytes"
    assert part.status_code == 206 and part.content == data[:100]
    assert part.headers["content-range"] == f"bytes 0-99/{len(data)}" and part.headers["content-length"] == "100"
    assert bearer.status_code == 206 and bearer.content == data[:100]
    assert tail.status_code == 206 and tail.content == data[-10:]
    assert whole.status_code == 200 and whole.content == data and whole.headers["content-length"] == str(len(data))
    assert beyond.status_code == 416 and beyond.headers["content-range"] == f"bytes */{len(data)}"
    assert inverted.status_code == 200 and inverted.content == data and "content-range" not in inverted.headers


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_proxy_relays_the_signed_download_link_too(pg_session, s3, monkeypatch):
    monkeypatch.setattr(settings, "CM_MEDIA_PROXY", True)
    u, acc = await _owner(pg_session)
    data = _mp4()
    async with _client(pg_session, u) as h:
        pid, _ = await _upload(h, acc.id, data, draft=True)
        link = (await h.post(f"/api/cm/posts/{pid}/download-link", params={"kind": "video"})).json()["url"]
        h.cookies.clear()
        dl = await h.get(urlparse(link).path, headers={"Range": "bytes=0-99"})
    assert dl.status_code == 206 and dl.content == data[:100] and "location" not in dl.headers


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_local_store_files_are_served_by_the_api(pg_session, s3, monkeypatch):
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "local")
    u, acc = await _owner(pg_session)
    data = _mp4()
    async with _client(pg_session, u) as h:
        pid, _ = await _upload(h, acc.id, data, draft=True)
        read = await h.get(f"/api/cm/posts/{pid}/video")
        link = (await h.post(f"/api/cm/posts/{pid}/download-link", params={"kind": "video"})).json()["url"]
        h.cookies.clear()
        dl = await h.get(urlparse(link).path)
    assert not store.is_stored((await _post(pg_session, pid)).media_path) and s3.objects == {}
    assert read.status_code == 200 and read.content == data and "location" not in read.headers
    assert dl.status_code == 200 and dl.content == data


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tiktok_youtube_and_linkedin_read_the_video_without_a_copy(pg_session, s3, tmp_path, monkeypatch):
    u, acc = await _owner(pg_session)
    data = _mp4()
    async with _client(pg_session, u) as h:
        pid, _ = await _upload(h, acc.id, data, draft=True)
    post = await _post(pg_session, pid)
    monkeypatch.setattr(s3, "download_file", lambda *a, **k: pytest.fail("copie complète de l'objet"))
    with cm_media_direct.open_media(post.media_path) as f:
        f.seek(len(data) - 10)
        assert f.read() == data[-10:]
        f.seek(0)
        assert _sha(f.read()) == _sha(data)
    assert not (Path(settings.CM_MEDIA_DIR) / store.TRANSIT_SUBDIR).exists()
    local = tmp_path / "ancienne.mp4"
    local.write_bytes(data)
    with cm_media_direct.open_media(str(local)) as f:
        assert f.name == str(local) and f.read() == data


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_png_cover_converted_to_a_new_object_and_the_old_one_deleted(pg_session, s3):
    u, acc = await _owner(pg_session)
    async with _client(pg_session, u) as h:
        pid, _ = await _upload(h, acc.id, _mp4(), draft=True)
        assert (await h.put(f"/api/cm/posts/{pid}/cover", content=_image("PNG"))).status_code == 200
    post = await _post(pg_session, pid)
    old = post.cover_path
    await cm_post_store.ensure_jpeg_cover(pg_session, post)
    post = await _post(pg_session, pid)
    assert post.cover_path != old and post.cover_path.endswith(".jpg")
    assert _stored(s3, post.cover_path)[:3] == b"\xff\xd8\xff" and store.key_of(old) not in s3.objects
    covers = [(o.key, o.deleted_reason, o.source) for o in await _objects(pg_session) if o.role == "cover"]
    assert covers == [(store.key_of(old), "converted", "composer"),
                      (store.key_of(post.cover_path), None, "conversion")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_with_a_local_path_works_as_before(pg_session, s3, meta):
    u, acc = await _owner(pg_session)
    data = _image("JPEG")
    local = Path(cm.media_dir()) / "avant.jpg"
    local.write_bytes(data)
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Avant", kind="image", status=POST_READY,
                  video_size=len(data), received_bytes=len(data), media_path=str(local), mime_type="image/jpeg")
    pg_session.add(post)
    await pg_session.flush()
    t = CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, status="SCHEDULED", options={},
                 scheduled_at=utcnow() - timedelta(seconds=1))
    pg_session.add(t)
    await pg_session.commit()
    await cm_jobs.dispatch_target(pg_session, t.id)
    link = meta.containers["c1"]["image_url"]
    assert link.startswith("https://cm.chapote.test/api/cm/media/")
    async with _client(pg_session, u) as h:
        got = await h.get(f"/api/cm/posts/{post.id}/video")
        assert got.status_code == 200 and got.content == data
        h.cookies.clear()
        assert (await h.get(urlparse(link).path)).content == data
    await pg_session.execute(update(CmTarget).where(CmTarget.id == t.id).values(
        status=T_PUBLISHED, updated_at=utcnow() - timedelta(days=1)))
    await pg_session.commit()
    await cm_jobs.cleanup(pg_session)
    assert (await _post(pg_session, post.id)).media_path is None and not local.exists()
    assert await _objects(pg_session) == [] and s3.objects == {}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_object_leaves_the_bucket_only_after_its_row_is_committed(pg_session, s3, monkeypatch):
    u, acc = await _owner(pg_session)
    async with _client(pg_session, u) as h:
        pid, _ = await _upload(h, acc.id, _mp4(), draft=True)
        other, _ = await _upload(h, acc.id, _mp4(), draft=True)
    post = await _post(pg_session, pid)
    key = store.key_of(post.media_path)
    await cm_post_store.release_media(pg_session, post, "cancelled")
    assert key in s3.objects
    await pg_session.rollback()
    assert [o.deleted_at for o in await _objects(pg_session)] == [None, None] and key in s3.objects

    post = await _post(pg_session, pid)
    await cm_post_store.release_media(pg_session, post, "cancelled")
    await pg_session.commit()
    assert key not in s3.objects and [o.deleted_reason for o in await _objects(pg_session)] == ["cancelled", None]

    post = await _post(pg_session, other)
    key = store.key_of(post.media_path)

    def refuse(Bucket, Key):
        raise ClientError({"Error": {"Code": "503"}}, "DeleteObject")
    monkeypatch.setattr(s3, "delete_object", refuse)
    await cm_post_store.release_media(pg_session, post, "cancelled")
    await pg_session.commit()
    assert key in s3.objects and [o.deleted_reason for o in await _objects(pg_session)] == ["cancelled", "cancelled"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_history_purge_releases_store_objects_before_deleting_the_post(pg_session, s3):
    u, acc = await _owner(pg_session)
    async with _client(pg_session, u) as h:
        old, _ = await _upload(h, acc.id, _mp4(), draft=True)
        assert (await h.put(f"/api/cm/posts/{old}/cover", content=_image("JPEG"))).status_code == 200
        recent, _ = await _upload(h, acc.id, _mp4(), draft=True)
    await pg_session.execute(update(CmPost).where(CmPost.id == old).values(
        created_at=utcnow() - cm_jobs.HISTORY_RETENTION - timedelta(days=1)))
    await pg_session.commit()
    await cm_jobs.cleanup(pg_session)
    assert await _post(pg_session, old) is None and await _post(pg_session, recent) is not None
    objs = await _objects(pg_session)
    assert sorted((o.role, o.deleted_reason or "", o.post_id or 0) for o in objs) == [
        ("cover", "history", 0), ("main", "", recent), ("main", "history", 0)]
    assert sorted(s3.objects) == [o.key for o in objs if o.deleted_at is None]
    assert [k for k, _, _ in await _events(pg_session)].count("delete") == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drive_tenant_object_kept_until_archived_and_targets_done(pg_session, s3):
    u, acc = await _owner(pg_session)
    pg_session.add(CmDriveLink(owner_user_id=u.id, refresh_token_enc=encrypt_secret("1//refresh"),
                               root_folder_id="racine", email="a@gmail.test"))
    await pg_session.commit()
    async with _client(pg_session, u) as h:
        pid, tid = await _upload(h, acc.id, _mp4(), draft=True)
    post = await _post(pg_session, pid)
    key = store.key_of(post.media_path)
    post.archive_state, post.archive = "pending", {"kept_since": cm.iso(utcnow())}
    await pg_session.execute(update(CmTarget).where(CmTarget.id == tid).values(status=T_PUBLISHED))
    await pg_session.commit()
    await cm_jobs.cleanup(pg_session)
    assert key in s3.objects and (await _post(pg_session, pid)).media_path is not None

    post = await _post(pg_session, pid)
    post.archive_state, post.archive = "ok", {"video_id": "drive-video", "video_ours": True}
    await pg_session.execute(update(CmTarget).where(CmTarget.id == tid).values(status="SCHEDULED"))
    await pg_session.commit()
    await cm_jobs.cleanup(pg_session)
    assert key in s3.objects

    await pg_session.execute(update(CmTarget).where(CmTarget.id == tid).values(status=T_PUBLISHED))
    await pg_session.commit()
    await cm_jobs.cleanup(pg_session)
    assert key not in s3.objects and (await _post(pg_session, pid)).media_path is None
    [obj] = await _objects(pg_session)
    assert obj.deleted_reason == "done"
    assert [k for k, _, _ in await _events(pg_session)] == ["upload", "delete"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reel_video_and_cover_links_are_presigned(pg_session, s3, meta):
    u, acc = await _owner(pg_session)
    data = _mp4()
    async with _client(pg_session, u) as h:
        r = await h.post("/api/cm/posts", json={"title": "Reel", "file_name": "r.mp4", "video_size": len(data),
                                                "targets": [{"platform": "instagram", "account_id": acc.id,
                                                             "options": {}}]})
        pid = r.json()["post_id"]
        for i in range(0, len(data), 1024):
            assert (await h.put(f"/api/cm/posts/{pid}/parts/{i // 1024}", content=data[i:i + 1024])).status_code == 200
        assert (await h.put(f"/api/cm/posts/{pid}/cover", content=_image("JPEG"))).status_code == 200
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 200, r.text
        await cm_jobs.dispatch_target(pg_session, r.json()["targets"][0]["id"])
    post = await _post(pg_session, pid)
    sent = meta.containers["c1"]
    video, cover = urlparse(sent["video_url"]), urlparse(sent["cover_url"])
    assert video.hostname == cover.hostname == f"{BUCKET}.s3.gra.io.cloud.ovh.net"
    assert (video.path, cover.path) == ("/" + store.key_of(post.media_path), "/" + store.key_of(post.cover_path))
    assert parse_qs(cover.query)["response-content-type"] == ["image/jpeg"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_provisional_account_video_goes_to_the_store_at_finalisation(pg_session, s3):
    u, acc = await _owner(pg_session)
    now = utcnow()
    pg_session.add_all([
        CmUserIdentity(user_id=u.id, first_name="A", last_name="B", birth_date=date(1990, 1, 1), terms_version="1",
                       terms_accepted_at=now),
        CmDriveLink(owner_user_id=u.id, refresh_token_enc=encrypt_secret("1//refresh"), root_folder_id="racine",
                    email="a@gmail.test"),
        CmProvisional(user_id=u.id, journey="planifier", visitor="v-prov", expires_at=now + timedelta(hours=1))])
    data = _mp4()
    local = temp.area() / f"{uuid.uuid4().hex}.mp4"
    local.write_bytes(data)
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Parcours", kind=POST_KIND_VIDEO, status=POST_READY,
                  video_size=len(data), received_bytes=len(data), media_path=str(local), mime_type="video/mp4")
    pg_session.add(post)
    await pg_session.flush()
    pg_session.add(CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, status="SCHEDULED", options={},
                            scheduled_at=now + timedelta(days=1)))
    await pg_session.commit()
    assert await cm_provisional.finalise(pg_session, u, None, None) is True
    post = await _post(pg_session, post.id)
    assert _stored(s3, post.media_path) == data and post.archive_state == "pending"
    [obj] = await _objects(pg_session)
    assert (obj.role, obj.source, obj.bytes) == ("main", "journey", len(data))
    assert await _events(pg_session) == [("upload", len(data), obj.id)]
    assert _local_files() == [] and not any(temp.area().iterdir())
