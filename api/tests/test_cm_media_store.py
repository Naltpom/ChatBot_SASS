"""Magasin des médias de cm (services/cm_media_store.py) : backends local et S3 derrière la même interface, copie
locale temporaire, lien présigné, registre et journal des mouvements, quotas lus en base, journaux sans secret."""
import hashlib
import logging
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from botocore.exceptions import ClientError
from sqlalchemy import select

from src.core.config import settings
from src.models.cm_media import (
    KIND_DELETE,
    KIND_ROTATE,
    KIND_UPLOAD,
    CmMediaEvent,
    CmMediaObject,
    CmMediaSettings,
    CmMediaUserQuota,
)
from src.models.user import Organization, User
from src.services import cm_media_store as store

GB = 1024 ** 3
ENDPOINT = "https://s3.gra.io.cloud.ovh.net"
ACCESS_KEY = "TESTACCESSKEYID0000"
SECRET_KEY = "test-secret-key-never-logged-0000"
BUCKET = "bucket-de-test"


class FakeS3:
    """Client S3 minimal en mémoire : objets, appels notés."""

    def __init__(self, presigner=None):
        self.objects: dict[str, tuple[bytes, dict]] = {}
        self.calls: list[str] = []
        self.presigner = presigner

    def generate_presigned_url(self, *args, **kwargs):
        return self.presigner.generate_presigned_url(*args, **kwargs)

    def head_object(self, Bucket, Key):
        self.calls.append(f"head:{Key}")
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(self.objects[Key][0])}

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        self.calls.append(f"put:{key}")
        self.objects[key] = (Path(path).read_bytes(), dict(ExtraArgs or {}))

    def delete_object(self, Bucket, Key):
        self.calls.append(f"delete:{Key}")
        self.objects.pop(Key, None)

    def download_file(self, bucket, key, dest):
        Path(dest).write_bytes(self.objects[key][0])

    def get_object(self, Bucket, Key):
        data = self.objects[Key][0]

        class Body:
            def iter_chunks(self, size):
                for i in range(0, len(data), size):
                    yield data[i:i + size]

            def close(self):
                pass

        return {"Body": Body()}


@pytest.fixture
def media_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm_media"))
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "local")
    monkeypatch.setattr(store, "_backends", {})
    return tmp_path / "cm_media"


@pytest.fixture
def s3_settings(monkeypatch, media_dir):
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "s3")
    monkeypatch.setattr(settings, "S3_ENDPOINT", ENDPOINT)
    monkeypatch.setattr(settings, "S3_REGION", "gra")
    monkeypatch.setattr(settings, "S3_BUCKET_MEDIA", BUCKET)
    monkeypatch.setattr(settings, "S3_MEDIA_ACCESS_KEY_ID", ACCESS_KEY)
    monkeypatch.setattr(settings, "S3_MEDIA_SECRET_ACCESS_KEY", SECRET_KEY)


@pytest.fixture
def fake_s3(monkeypatch, s3_settings):
    client = FakeS3(presigner=store.s3_client())
    monkeypatch.setattr(store, "s3_client", lambda: client)
    return client


def _file(tmp_path, name="video.mp4", data=b"0123456789" * 1000) -> Path:
    p = tmp_path / name
    p.write_bytes(data)
    return p


def _sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_object_key_and_paths():
    key = store.object_key(None, 7, 42, "main", ".MP4")
    assert key.startswith("media/u7/42/main-") and key.endswith(".mp4")
    assert store.object_key(3, 7, 42, "cover", "jpg").startswith("media/o3/42/cover-")
    assert store.object_key(None, 7, 42, "main", "mp4") != store.object_key(None, 7, 42, "main", "mp4")
    path = store.stored_path(key)
    assert path == "s3:" + key and store.is_stored(path) and store.key_of(path) == key
    assert not store.is_stored("/app/cm_media/abc.mp4") and store.key_of("/app/cm_media/abc.mp4") is None
    assert [store.media_type(m) for m in ("video/mp4", "image/png", "audio/mpeg", "application/pdf", None)] == \
        ["video", "image", "audio", "other", "other"]


@pytest.mark.parametrize("kind", ["local", "s3"])
def test_backend_put_head_delete_download(kind, tmp_path, request):
    request.getfixturevalue("media_dir" if kind == "local" else "fake_s3")
    b = store.backend()
    assert isinstance(b, store.LocalBackend if kind == "local" else store.S3Backend)
    src = _file(tmp_path)
    key = store.object_key(None, 1, 9, "main", "mp4")
    assert b.head(key) is None
    b.put_file(str(src), key, "video/mp4")
    assert b.head(key) == src.stat().st_size
    with pytest.raises(store.ObjectExists):
        b.put_file(str(src), key, "video/mp4")
    dest = tmp_path / "copie.mp4"
    b.download(key, str(dest))
    assert _sha(dest) == _sha(src)
    assert b"".join(b.iter_bytes(key, 4096)) == src.read_bytes()
    b.delete(key)
    assert b.head(key) is None
    b.delete(key)


def test_s3_put_checks_before_writing(fake_s3, tmp_path):
    key = store.object_key(None, 1, 9, "main", "mp4")
    store.backend().put_file(str(_file(tmp_path)), key, "video/mp4")
    assert fake_s3.calls == [f"head:{key}", f"put:{key}"]
    assert fake_s3.objects[key][1] == {"ContentType": "video/mp4"}


def test_local_rejects_key_outside_store(media_dir):
    with pytest.raises(ValueError):
        store.backend().head("../secret.txt")


def test_local_has_no_presigned_link(media_dir):
    assert store.backend().presign_get("media/u1/1/main-x.mp4", "video/mp4") is None


def test_presign_get_on_endpoint(s3_settings):
    url = store.backend().presign_get("media/u1/9/main-abc.mp4", "video/mp4")
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert parts.scheme == "https" and parts.hostname == f"{BUCKET}.s3.gra.io.cloud.ovh.net"
    assert parts.path == "/media/u1/9/main-abc.mp4"
    assert query["X-Amz-Expires"] == ["7200"]
    assert query["response-content-type"] == ["video/mp4"]
    assert SECRET_KEY not in url


def test_incomplete_s3_settings_refused(s3_settings, monkeypatch):
    monkeypatch.setattr(settings, "S3_BUCKET_MEDIA", "")
    with pytest.raises(RuntimeError) as e:
        store.backend()
    assert SECRET_KEY not in str(e.value) and ACCESS_KEY not in str(e.value)


@pytest.mark.parametrize("kind", ["local", "s3"])
def test_local_copy_removed_after_use(kind, tmp_path, request):
    request.getfixturevalue("media_dir" if kind == "local" else "fake_s3")
    src = _file(tmp_path)
    key = store.object_key(None, 1, 9, "main", "mp4")
    store.backend().put_file(str(src), key, "video/mp4")
    with store.local_copy(store.stored_path(key)) as copy:
        assert Path(copy).is_file() and copy != str(src) and _sha(copy) == _sha(src)
        assert copy.endswith(".mp4")
    assert not Path(copy).exists()
    with pytest.raises(OSError), store.local_copy(store.stored_path(key)) as copy2:
        raise OSError("échec pendant l'usage")
    assert not Path(copy2).exists()


def test_local_copy_of_local_path_kept(media_dir, tmp_path):
    src = _file(tmp_path)
    with store.local_copy(str(src)) as path:
        assert path == str(src)
    assert src.exists()


def test_global_max(monkeypatch):
    monkeypatch.setattr(settings, "CM_MEDIA_GLOBAL_MAX_GB", 0)
    assert store.global_max_bytes() is None
    monkeypatch.setattr(settings, "CM_MEDIA_GLOBAL_MAX_GB", 100)
    assert store.global_max_bytes() == 100 * GB


# --------------------------------------------------------------------------
# Registre, journal, quotas (base réelle)
# --------------------------------------------------------------------------

async def _user(db, email) -> User:
    u = User(email=email, name=email.split("@")[0], hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    return u


async def _events(db) -> list[CmMediaEvent]:
    return list((await db.execute(select(CmMediaEvent).order_by(CmMediaEvent.id))).scalars())


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["local", "s3"])
async def test_store_then_delete_records_registry_and_events(pg_session, tmp_path, request, kind, caplog):
    request.getfixturevalue("media_dir" if kind == "local" else "fake_s3")
    caplog.set_level(logging.DEBUG)
    db = pg_session
    user = await _user(db, "media@test.dev")
    src = _file(tmp_path)
    size = src.stat().st_size

    obj = await store.store_file(db, str(src), org_id=None, owner_id=user.id, post_id=None, role="main",
                                 mime="video/mp4", source="publication", user_id=user.id)
    await db.commit()
    assert store.backend().head(obj.key) == size
    assert obj.bytes == size and obj.owner_user_id == user.id and obj.organization_id is None
    assert src.exists()
    assert await store.used_bytes(db, None, user.id) == size
    assert await store.total_used_bytes(db) == size

    await store.delete_object(db, obj, reason="cancelled", user_id=user.id)
    await db.commit()
    await store.delete_object(db, obj, reason="cancelled")
    await db.commit()
    assert store.backend().head(obj.key) is None
    row = (await db.execute(select(CmMediaObject))).scalar_one()
    assert row.deleted_at is not None and row.deleted_reason == "cancelled"
    assert await store.used_bytes(db, None, user.id) == 0

    events = await _events(db)
    assert [e.kind for e in events] == [KIND_UPLOAD, KIND_DELETE]
    assert [e.bytes for e in events] == [size, -size] and sum(e.bytes for e in events) == 0
    for e in events:
        assert e.object_id == obj.id and e.owner_user_id == user.id and e.user_id == user.id
        assert e.media_type == "video" and e.mime == "video/mp4" and e.source == "publication"
        assert e.created_at.microsecond == 0

    other = await store.store_file(db, str(src), org_id=None, owner_id=user.id, post_id=None, role="main",
                                   mime="video/mp4", source="publication")
    await db.commit()
    with store.local_copy(store.stored_path(other.key)):
        pass
    link = store.backend().presign_get(other.key, "video/mp4")
    logs = caplog.text
    if link:
        assert link not in logs
    for secret in (SECRET_KEY, ACCESS_KEY, obj.key, "X-Amz-Signature", "Signature="):
        assert secret not in logs


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rotation_event_for_org_tenant(pg_session, tmp_path, media_dir):
    db = pg_session
    owner = await _user(db, "owner@test.dev")
    org = Organization(name="Équipe", owner_user_id=owner.id)
    db.add(org)
    await db.flush()
    obj = await store.store_file(db, str(_file(tmp_path, "image.png", b"png")), org_id=org.id, owner_id=owner.id,
                                 post_id=None, role="cover", mime="image/png", source="publication")
    await store.delete_object(db, obj, reason="rotation", kind=KIND_ROTATE)
    await db.commit()
    assert obj.key.startswith(f"media/o{org.id}/0/cover-")
    assert obj.organization_id == org.id and obj.owner_user_id is None
    events = await _events(db)
    assert [(e.kind, e.bytes, e.media_type, e.organization_id, e.user_id) for e in events] == [
        (KIND_UPLOAD, 3, "image", org.id, None), (KIND_ROTATE, -3, "image", org.id, None)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_quota_read_from_database_each_call(pg_session):
    db = pg_session
    user = await _user(db, "quota@test.dev")
    other = await _user(db, "autre@test.dev")
    org = Organization(name="Équipe", owner_user_id=user.id)
    db.add(org)
    await db.commit()

    assert await store.default_quota_bytes(db) is None
    assert await store.quota_bytes(db, None, user.id) is None

    db.add(CmMediaSettings(id=1, default_quota_bytes=20 * GB))
    await db.commit()
    assert await store.quota_bytes(db, None, user.id) == 20 * GB
    assert await store.quota_bytes(db, org.id, None) == 20 * GB

    db.add(CmMediaUserQuota(user_id=user.id, quota_bytes=50 * GB))
    await db.commit()
    assert await store.quota_bytes(db, None, user.id) == 50 * GB
    assert await store.quota_bytes(db, org.id, None) == 50 * GB
    assert await store.quota_bytes(db, None, other.id) == 20 * GB

    exception = await db.get(CmMediaUserQuota, user.id)
    exception.quota_bytes = 0
    await db.commit()
    assert await store.quota_bytes(db, None, user.id) is None

    defaults = await db.get(CmMediaSettings, 1)
    defaults.default_quota_bytes = 0
    await db.commit()
    assert await store.quota_bytes(db, None, other.id) is None
