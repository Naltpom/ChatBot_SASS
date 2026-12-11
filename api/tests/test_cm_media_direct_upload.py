"""Envoi direct des médias de cm dans le bucket (services/cm_media_direct.py) : envoi multipart présigné ouvert par
l'API (clé, extension, type et taille des parts imposés, quota sur la taille annoncée), liens de dépôt par lot,
complétion à partir des parts lues chez S3, abandon, refus en magasin local ou interrupteur éteint, lecture d'un objet
par plages, journaux sans secret ni lien, envois directs supprimés avec le compte."""
import io
import logging
import os
import re
from functools import partial
from urllib.parse import parse_qs, urlsplit

import pytest
from botocore.exceptions import ClientError
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from src.core.config import settings
from src.models.cm_media import (
    UPLOAD_ABORTED,
    UPLOAD_COMPLETED,
    UPLOAD_PENDING,
    CmMediaSettings,
    CmMediaUpload,
)
from src.models.user import Organization, User
from src.services import cm_media_direct as direct
from src.services import cm_media_quota
from src.services import cm_media_store as store

MIB = 1024 ** 2
GIB = 1024 ** 3
ENDPOINT = "https://s3.gra.io.cloud.ovh.net"
ACCESS_KEY = "TESTACCESSKEYID0000"
SECRET_KEY = "test-secret-key-never-logged-0000"
BUCKET = "bucket-de-test"
UPLOAD_ID = "upload-id-de-test-0000"


class FakeS3:
    """Client S3 en mémoire : objets, envois multipart, appels notés, octets servis par GetObject."""

    def __init__(self, presigner):
        self.presigner = presigner
        self.objects: dict[str, bytes] = {}
        self.uploads: dict[str, dict] = {}
        self.parts: dict[str, dict[int, int]] = {}
        self.calls: list[str] = []
        self.list_page = 1000
        self.bytes_served = 0

    def generate_presigned_url(self, *args, **kwargs):
        return self.presigner.generate_presigned_url(*args, **kwargs)

    def head_object(self, Bucket, Key):
        self.calls.append("head")
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(self.objects[Key])}

    def create_multipart_upload(self, Bucket, Key, **extra):
        self.calls.append("create")
        self.uploads[UPLOAD_ID] = {"key": Key, **extra}
        self.parts[UPLOAD_ID] = {}
        return {"UploadId": UPLOAD_ID}

    def list_parts(self, Bucket, Key, UploadId, PartNumberMarker=0):
        self.calls.append("list")
        numbers = sorted(n for n in self.parts[UploadId] if n > PartNumberMarker)
        page = numbers[:self.list_page]
        truncated = len(numbers) > self.list_page
        return {"Parts": [{"PartNumber": n, "Size": self.parts[UploadId][n], "ETag": f'"etag-{n}"'} for n in page],
                "IsTruncated": truncated, **({"NextPartNumberMarker": page[-1]} if truncated else {})}

    def complete_multipart_upload(self, Bucket, Key, UploadId, MultipartUpload):
        self.calls.append("complete")
        self.completed_parts = MultipartUpload["Parts"]
        self.objects[Key] = b"\0" * sum(self.parts[UploadId].values())
        del self.uploads[UploadId]

    def abort_multipart_upload(self, Bucket, Key, UploadId):
        self.calls.append("abort")
        if UploadId not in self.uploads:
            raise ClientError({"Error": {"Code": "NoSuchUpload"}}, "AbortMultipartUpload")
        del self.uploads[UploadId]

    def get_object(self, Bucket, Key, Range=None):
        self.calls.append("get")
        data = self.objects[Key]
        if Range:
            start, _, end = Range.removeprefix("bytes=").partition("-")
            data = data[int(start):int(end) + 1 if end else None]
        fake = self

        class Body:
            def iter_chunks(self, size):
                for i in range(0, len(data), size):
                    fake.bytes_served += len(data[i:i + size])
                    yield data[i:i + size]

            def close(self):
                pass

        return {"Body": Body()}


class FakeDb:
    def __init__(self):
        self.added: list = []
        self.flushes = 0

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        self.flushes += 1


@pytest.fixture
def s3_settings(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm_media"))
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "s3")
    monkeypatch.setattr(settings, "CM_DIRECT_UPLOAD", True)
    monkeypatch.setattr(settings, "CM_DIRECT_MAX_UPLOAD_MB", 262144)
    monkeypatch.setattr(settings, "S3_ENDPOINT", ENDPOINT)
    monkeypatch.setattr(settings, "S3_REGION", "gra")
    monkeypatch.setattr(settings, "S3_BUCKET_MEDIA", BUCKET)
    monkeypatch.setattr(settings, "S3_MEDIA_ACCESS_KEY_ID", ACCESS_KEY)
    monkeypatch.setattr(settings, "S3_MEDIA_SECRET_ACCESS_KEY", SECRET_KEY)
    monkeypatch.setattr(store, "_backends", {})


@pytest.fixture
def fake_s3(monkeypatch, s3_settings):
    client = FakeS3(presigner=store.s3_client())
    monkeypatch.setattr(store, "s3_client", lambda: client)
    return client


class Space:
    """Contrôle de place noté : tailles demandées, refus éventuel."""

    def __init__(self, refuse: bool = False):
        self.sizes: list[int] = []
        self.refuse = refuse

    async def __call__(self, size: int) -> None:
        self.sizes.append(size)
        if self.refuse:
            raise HTTPException(409, {"code": "storage_full", "reason": "file_too_large"})


async def _create(db, size: int, space=None, **kw) -> CmMediaUpload:
    params = {"org_id": None, "owner_id": 7, "post_id": 42, "ext": ".MP4", "mime": "video/mp4"} | kw
    return await direct.create_upload(db, size=size, check_space=space or Space(), **params)


def _deposit(fake: FakeS3, upload: CmMediaUpload, numbers=None) -> None:
    for n in numbers or range(1, upload.part_count + 1):
        fake.parts[UPLOAD_ID][n] = direct.part_bytes(upload, n)


@pytest.mark.parametrize("size,part_size", [
    (1, 16 * MIB),
    (3 * GIB, 16 * MIB),
    (10_000 * 16 * MIB, 16 * MIB),
    (10_000 * 16 * MIB + 1, 17 * MIB),
    (256 * GIB, 27 * MIB),
])
def test_part_size(size, part_size):
    assert direct.part_size_for(size) == part_size
    assert part_size % MIB == 0 and -(-size // part_size) <= direct.DIRECT_MAX_PARTS


@pytest.mark.asyncio
async def test_create_upload_of_3gb_video(fake_s3):
    db, space = FakeDb(), Space()
    upload = await _create(db, 3 * GIB, space)

    assert space.sizes == [3 * GIB]
    assert re.fullmatch(r"media/u7/42/main-[0-9a-f]{32}\.mp4", upload.key)
    assert fake_s3.uploads[UPLOAD_ID] == {"key": upload.key, "ContentType": "video/mp4"}
    assert fake_s3.calls == ["head", "create"]
    assert db.added == [upload] and db.flushes == 1
    assert (upload.upload_id, upload.bytes, upload.part_size, upload.part_count) == (UPLOAD_ID, 3 * GIB, 16 * MIB, 192)
    assert (upload.owner_user_id, upload.organization_id, upload.post_id, upload.role) == (7, None, 42, "main")
    assert upload.state == UPLOAD_PENDING and upload.active_at == upload.created_at


@pytest.mark.asyncio
async def test_create_upload_in_org_drawer(fake_s3):
    upload = await _create(FakeDb(), 5 * MIB, org_id=3, owner_id=7)
    assert upload.key.startswith("media/o3/42/main-")
    assert (upload.organization_id, upload.owner_user_id, upload.part_count) == (3, None, 1)


@pytest.mark.asyncio
async def test_quota_refusal_writes_nothing(fake_s3):
    db = FakeDb()
    with pytest.raises(HTTPException) as e:
        await _create(db, 3 * GIB, Space(refuse=True))
    assert e.value.status_code == 409
    assert fake_s3.calls == [] and db.added == []


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [{"CM_MEDIA_STORE": "local"}, {"CM_DIRECT_UPLOAD": False}])
async def test_direct_upload_refused_when_unavailable(fake_s3, monkeypatch, change):
    for name, value in change.items():
        monkeypatch.setattr(settings, name, value)
    db, space = FakeDb(), Space()
    with pytest.raises(HTTPException) as e:
        await _create(db, 3 * GIB, space)
    assert e.value.status_code == 409 and e.value.detail["code"] == "direct_upload_unavailable"
    assert e.value.detail["message"]
    assert not direct.direct_upload_enabled()
    assert space.sizes == [] and fake_s3.calls == [] and db.added == []


@pytest.mark.asyncio
@pytest.mark.parametrize("ext", ["", ".", "mp4/../x", "m p4", "mpeg-4", "verylongext", "mp4\n", "é"])
async def test_invalid_extension_refused(fake_s3, ext):
    db, space = FakeDb(), Space()
    with pytest.raises(HTTPException) as e:
        await _create(db, 3 * GIB, space, ext=ext)
    assert e.value.status_code == 400 and e.value.detail["code"] == "invalid_ext"
    assert space.sizes == [] and fake_s3.calls == [] and db.added == []


@pytest.mark.asyncio
async def test_size_limits(fake_s3, monkeypatch):
    with pytest.raises(HTTPException) as e:
        await _create(FakeDb(), 0)
    assert e.value.status_code == 400 and e.value.detail["code"] == "invalid_size"

    monkeypatch.setattr(settings, "CM_DIRECT_MAX_UPLOAD_MB", 2048)
    with pytest.raises(HTTPException) as e:
        await _create(FakeDb(), 2 * GIB + 1)
    assert e.value.status_code == 413
    assert e.value.detail["code"] == "file_too_large" and e.value.detail["max_bytes"] == 2 * GIB
    assert "2 Go" in e.value.detail["message"]
    assert fake_s3.calls == []


@pytest.mark.asyncio
async def test_presigned_part_links(fake_s3):
    upload = await _create(FakeDb(), 3 * GIB + 5 * MIB)
    upload.active_at = upload.created_at.replace(year=2000)

    links = direct.presign_parts(upload, [3, 1, 2, 193, 1])

    assert [link["part_number"] for link in links] == [1, 2, 3, 193]
    assert [link["bytes"] for link in links] == [16 * MIB] * 3 + [5 * MIB]
    for link in links:
        parts = urlsplit(link["url"])
        query = parse_qs(parts.query)
        assert parts.scheme == "https" and parts.hostname == f"{BUCKET}.s3.gra.io.cloud.ovh.net"
        assert parts.path == "/" + upload.key
        assert query["X-Amz-Expires"] == ["3600"]
        assert query["uploadId"] == [UPLOAD_ID] and query["partNumber"] == [str(link["part_number"])]
        assert "content-length" in query["X-Amz-SignedHeaders"][0].split(";")
        assert SECRET_KEY not in link["url"]
    assert upload.active_at.year != 2000


@pytest.mark.asyncio
@pytest.mark.parametrize("numbers", [[], [0], [194], list(range(1, direct.PART_URLS_PER_BATCH + 2))])
async def test_invalid_part_numbers(fake_s3, numbers):
    upload = await _create(FakeDb(), 3 * GIB + 5 * MIB)
    with pytest.raises(HTTPException) as e:
        direct.presign_parts(upload, numbers)
    assert e.value.status_code == 400 and e.value.detail["code"] == "invalid_parts"


@pytest.mark.asyncio
async def test_list_parts_follows_pages(fake_s3):
    upload = await _create(FakeDb(), 3 * GIB)
    fake_s3.list_page = 50
    _deposit(fake_s3, upload)
    parts = await direct.list_parts(upload)
    assert [n for n, _, _ in parts] == list(range(1, 193))
    assert fake_s3.calls.count("list") == 4


@pytest.mark.asyncio
async def test_complete_from_listed_parts(fake_s3):
    size = 40 * MIB + 3
    upload = await _create(FakeDb(), size)
    _deposit(fake_s3, upload)

    assert await direct.complete_upload(upload) == size

    assert fake_s3.completed_parts == [{"PartNumber": n, "ETag": f'"etag-{n}"'} for n in (1, 2, 3)]
    assert upload.state == UPLOAD_COMPLETED and upload.finished_at is not None
    with pytest.raises(HTTPException) as e:
        direct.presign_parts(upload, [1])
    assert e.value.detail["code"] == "upload_finished"


@pytest.mark.asyncio
async def test_complete_without_head_takes_the_size_of_the_listed_parts(fake_s3, monkeypatch):
    size = 40 * MIB + 3
    upload = await _create(FakeDb(), size)
    _deposit(fake_s3, upload)
    complete = fake_s3.complete_multipart_upload

    def complete_not_yet_visible(Bucket, Key, UploadId, MultipartUpload):
        complete(Bucket, Key, UploadId, MultipartUpload)
        del fake_s3.objects[Key]
    monkeypatch.setattr(fake_s3, "complete_multipart_upload", complete_not_yet_visible)

    assert await direct.complete_upload(upload) == size
    assert fake_s3.calls[-2:] == ["complete", "head"]
    assert upload.state == UPLOAD_COMPLETED and upload.bytes == size and upload.finished_at is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", ["missing", "size"])
async def test_complete_refused_when_parts_differ(fake_s3, broken):
    upload = await _create(FakeDb(), 40 * MIB + 3)
    _deposit(fake_s3, upload, [1, 3] if broken == "missing" else None)
    if broken == "size":
        fake_s3.parts[UPLOAD_ID][3] += 1

    with pytest.raises(direct.IncompleteUpload) as e:
        await direct.complete_upload(upload)

    assert e.value.received_parts == (2 if broken == "missing" else 3)
    assert "complete" not in fake_s3.calls and upload.key not in fake_s3.objects
    assert upload.state == UPLOAD_PENDING


@pytest.mark.asyncio
async def test_abort(fake_s3):
    upload = await _create(FakeDb(), 3 * GIB)
    await direct.abort_upload(upload)
    assert UPLOAD_ID not in fake_s3.uploads
    assert upload.state == UPLOAD_ABORTED and upload.finished_at is not None

    await direct.abort_upload(upload)
    assert fake_s3.calls.count("abort") == 1

    upload.state = UPLOAD_PENDING
    await direct.abort_upload(upload)
    assert upload.state == UPLOAD_ABORTED


@pytest.mark.asyncio
async def test_logs_hold_no_secret_key_nor_link(fake_s3, caplog):
    caplog.set_level(logging.DEBUG)
    upload = await _create(FakeDb(), 40 * MIB + 3)
    links = direct.presign_parts(upload, [1, 2, 3])
    _deposit(fake_s3, upload)
    await direct.complete_upload(upload)
    other = await _create(FakeDb(), 3 * GIB, post_id=43)
    await direct.abort_upload(other)

    logs = caplog.text
    assert "envoi direct ouvert" in logs and "envoi direct assemblé" in logs and "envoi direct abandonné" in logs
    for secret in (SECRET_KEY, ACCESS_KEY, UPLOAD_ID, upload.key, other.key, "X-Amz-", ENDPOINT,
                   *(link["url"] for link in links)):
        assert secret not in logs


def _stored(fake: FakeS3, size: int) -> tuple[str, bytes]:
    data = os.urandom(size)
    key = "media/u7/42/main-lecture.mp4"
    fake.objects[key] = data
    return key, data


def test_range_reader_reads_few_bytes(fake_s3):
    size = 64 * MIB
    key, data = _stored(fake_s3, size)

    with direct.open_range(key, buffer_size=64 * 1024) as f:
        assert f.seek(0, io.SEEK_END) == size and f.tell() == size
        f.seek(0)
        assert f.read(12) == data[:12]
        assert f.read(8) == data[12:20]
        f.seek(size - 100)
        assert f.read(8) == data[size - 100:size - 92]
        f.seek(-8, io.SEEK_CUR)
        assert f.read(200) == data[size - 100:]
        assert f.read(10) == b""
        f.seek(30 * MIB)
        assert f.read(70_000) == data[30 * MIB:30 * MIB + 70_000]
        assert f.tell() == 30 * MIB + 70_000
        raw = f.raw

    assert fake_s3.calls.count("head") == 1
    assert raw.bytes_fetched == fake_s3.bytes_served
    assert raw.bytes_fetched < 400 * 1024 and raw.requests <= 5


def test_range_reader_with_known_size_and_missing_object(fake_s3):
    key, data = _stored(fake_s3, 1000)
    with direct.open_range(key, size=1000) as f:
        f.seek(990)
        assert f.read() == data[990:]
    assert "head" not in fake_s3.calls
    with pytest.raises(FileNotFoundError):
        direct.open_range("media/u7/42/absent.mp4")
    with pytest.raises(ValueError):
        direct.open_range(key, size=1000).seek(-1)


def test_range_reader_on_local_store(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm_media"))
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "local")
    monkeypatch.setattr(store, "_backends", {})
    key = "media/u7/42/main-local.webm"
    data = os.urandom(300_000)
    path = tmp_path / "cm_media" / store.LOCAL_SUBDIR / key
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    with direct.open_range(key, buffer_size=4096) as f:
        f.seek(150_000)
        assert f.read(16) == data[150_000:150_016]
        assert f.raw.bytes_fetched == 4096


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_quota_checked_on_announced_size(pg_session, fake_s3):
    db = pg_session
    user = User(email="direct@test.dev", name="direct", hashed_password="x", is_active=True, email_verified=True)
    db.add(user)
    db.add(CmMediaSettings(id=1, default_quota_bytes=1 * GIB))
    await db.commit()
    space = partial(cm_media_quota.check_deposit, db, None, user.id)

    with pytest.raises(HTTPException) as e:
        await direct.create_upload(db, org_id=None, owner_id=user.id, post_id=None, ext="mp4", mime="video/mp4",
                                  size=3 * GIB, check_space=space)
    assert e.value.status_code == 409 and e.value.detail["reason"] == "file_too_large"
    assert "create" not in fake_s3.calls

    settings_row = await db.get(CmMediaSettings, 1)
    settings_row.default_quota_bytes = 20 * GIB
    await db.commit()
    upload = await direct.create_upload(db, org_id=None, owner_id=user.id, post_id=None, ext="mp4",
                                       mime="video/mp4", size=3 * GIB, check_space=space)
    await db.commit()

    rows = list((await db.execute(select(CmMediaUpload))).scalars())
    assert [(r.id, r.key, r.bytes, r.part_count, r.state) for r in rows] == [
        (upload.id, upload.key, 3 * GIB, 192, UPLOAD_PENDING)]


class RecordingDb:
    def __init__(self):
        self.statements: list[str] = []

    async def execute(self, statement):
        self.statements.append(str(statement.compile(dialect=postgresql.dialect(),
                                                     compile_kwargs={"literal_binds": True})))


@pytest.mark.asyncio
async def test_forget_person_deletes_uploads_of_its_drawers():
    db = RecordingDb()
    await store.forget_person(db, 5, [3, 4])
    deletes = [s for s in db.statements if s.startswith("DELETE FROM cm_media_uploads")]
    assert len(deletes) == 1
    assert "cm_media_uploads.owner_user_id = 5" in deletes[0]
    assert "cm_media_uploads.organization_id IN (3, 4)" in deletes[0]

    db = RecordingDb()
    await store.forget_person(db, 5, [])
    deletes = [s for s in db.statements if s.startswith("DELETE FROM cm_media_uploads")]
    assert len(deletes) == 1 and "organization_id" not in deletes[0]


def _upload_row(n: int, **tenant) -> CmMediaUpload:
    return CmMediaUpload(upload_id=f"id-{n}", key=f"media/x/0/main-{n}.mp4", role="main", mime="video/mp4",
                         bytes=MIB, part_size=16 * MIB, part_count=1, **tenant)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_forget_person_removes_uploads_from_database(pg_session):
    db = pg_session
    users = [User(email=f"{name}@test.dev", name=name, hashed_password="x", is_active=True, email_verified=True)
             for name in ("parti", "reste")]
    db.add_all(users)
    await db.flush()
    gone, kept = users
    org = Organization(name="Équipe", owner_user_id=gone.id)
    db.add(org)
    await db.flush()
    db.add_all([_upload_row(1, owner_user_id=gone.id), _upload_row(2, organization_id=org.id),
                _upload_row(3, owner_user_id=kept.id)])
    await db.commit()

    await store.forget_person(db, gone.id, [org.id])
    await db.commit()

    rows = list((await db.execute(select(CmMediaUpload))).scalars())
    assert [(r.upload_id, r.owner_user_id) for r in rows] == [("id-3", kept.id)]
