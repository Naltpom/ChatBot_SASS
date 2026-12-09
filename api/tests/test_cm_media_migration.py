"""Migration des fichiers existants vers le magasin des médias (scripts/cm_media_to_s3.py, faux client S3 en
mémoire) : à blanc rien n'est écrit ; deux passages donnent les mêmes objets sans ligne en double ; `--limit` ;
publication verrouillée laissée au passage suivant ; copie locale effacée seulement avec `--delete-local`, quand le
HEAD de l'objet rend la même taille ; une publication programmée migrée part ensuite normalement. Vraie base
jetable ; Meta simulé, aucun réseau."""
import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from botocore.exceptions import ClientError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from scripts import cm_media_to_s3 as mig
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import POST_READY, POST_RECEIVING, T_SCHEDULED, CmPost, CmTarget, InstagramAccount
from src.models.cm_media import CmMediaEvent, CmMediaObject
from src.models.user import User
from src.services import cm_jobs
from src.services import cm_media_store as store
from src.services import cm_service as cm
from src.services import cm_temp_storage as temp
from src.services import instagram_service as ig
from src.services.crypto import encrypt_secret

ENDPOINT = "https://s3.gra.io.cloud.ovh.net"
BUCKET = "bucket-de-test"
IG_ID = "17841400000000001"
JPEG = b"\xff\xd8\xff" + b"2" * 40


class FakeS3:
    """Client S3 en mémoire ; liens présignés d'un vrai client boto3 (calcul local, sans réseau)."""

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

    def generate_presigned_url(self, *args, **kwargs):
        return self.presigner.generate_presigned_url(*args, **kwargs)


class FakeIG:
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
    fake = FakeS3(store.s3_client())
    monkeypatch.setattr(store, "s3_client", lambda: fake)
    return fake


@pytest.fixture
def sessions(pg_engine):
    return async_sessionmaker(pg_engine, expire_on_commit=False)


def _file(data: bytes, ext: str, folder: Path = None) -> str:
    p = (folder or cm.media_dir()) / f"{uuid.uuid4().hex}.{ext}"
    p.write_bytes(data)
    return str(p)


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


async def _posts(db, u):
    """Vidéo avec couverture, carrousel, envoi en cours, publication de test d'un compte provisoire."""
    base = dict(owner_user_id=u.id, user_id=u.id, video_size=1)
    video = CmPost(**base, title="Vidéo", kind="video", status=POST_READY, mime_type="video/mp4",
                   media_path=_file(b"v" * 300, "mp4"), cover_path=_file(JPEG, "jpg"))
    carousel = CmPost(**base, title="Diapos", kind="carousel", status=POST_READY,
                      items=[{"path": _file(JPEG + b"a", "jpg"), "mime": "image/jpeg"},
                             {"path": _file(JPEG + b"bb", "jpg"), "mime": "image/jpeg"}])
    receiving = CmPost(**base, title="En cours", kind="video", status=POST_RECEIVING, mime_type="video/mp4",
                       media_path=_file(b"r" * 10, "mp4"))
    provisional = CmPost(**base, title="Parcours", kind="video", status=POST_READY, mime_type="video/mp4",
                         media_path=_file(b"p" * 10, "mp4", temp.area()))
    db.add_all([video, carousel, receiving, provisional])
    await db.commit()
    return video, carousel, receiving, provisional


async def _get(db, pid: int) -> CmPost:
    return await db.get(CmPost, pid, populate_existing=True)


async def _rows(db) -> list[tuple]:
    return [(o.post_id, o.role, o.bytes, o.source, o.key) for o in (await db.execute(
        select(CmMediaObject).order_by(CmMediaObject.id))).scalars()]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dry_run_writes_nothing(pg_session, s3, sessions):
    u, _ = await _owner(pg_session)
    video, carousel, receiving, provisional = await _posts(pg_session, u)
    before = {p.id: (p.media_path, p.cover_path, p.items) for p in (video, carousel, receiving, provisional)}
    summary = await mig.run(dry_run=True, apply=False, delete=False, limit=None, session_factory=sessions)
    assert (summary.posts, summary.files, summary.bytes) == (2, 4, 300 + len(JPEG) * 3 + 3)
    assert await _rows(pg_session) == [] and s3.objects == {} and not mig.journal_path().exists()
    for pid, paths in before.items():
        p = await _get(pg_session, pid)
        assert (p.media_path, p.cover_path, p.items) == paths


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apply_twice_gives_the_same_objects_and_keeps_local_files(pg_session, s3, sessions):
    u, _ = await _owner(pg_session)
    video, carousel, receiving, provisional = await _posts(pg_session, u)
    locals_ = [video.media_path, video.cover_path, *[it["path"] for it in carousel.items]]

    first = await mig.run(dry_run=False, apply=True, delete=False, limit=None, session_factory=sessions)
    assert (first.posts, first.files, first.failed) == (2, 4, 0)
    rows = await _rows(pg_session)
    assert [(pid, role, n, src) for pid, role, n, src, _ in rows] == [
        (video.id, "main", 300, "migration"), (video.id, "cover", len(JPEG), "migration"),
        (carousel.id, "item0", len(JPEG) + 1, "migration"), (carousel.id, "item1", len(JPEG) + 2, "migration")]
    assert sorted(s3.objects) == sorted(k for *_, k in rows)
    v, c = await _get(pg_session, video.id), await _get(pg_session, carousel.id)
    assert store.key_of(v.media_path) == rows[0][4] and store.key_of(v.cover_path) == rows[1][4]
    assert [store.key_of(it["path"]) for it in c.items] == [rows[2][4], rows[3][4]]
    assert [it["mime"] for it in c.items] == ["image/jpeg", "image/jpeg"]
    assert (await _get(pg_session, receiving.id)).media_path == receiving.media_path
    assert (await _get(pg_session, provisional.id)).media_path == provisional.media_path
    kinds = (await pg_session.execute(select(CmMediaEvent.kind, func.count()).group_by(CmMediaEvent.kind))).all()
    assert kinds == [("migrate", 4)]
    assert all(Path(p).exists() for p in locals_)

    second = await mig.run(dry_run=False, apply=True, delete=False, limit=None, session_factory=sessions)
    assert (second.posts, second.files) == (0, 0)
    assert await _rows(pg_session) == rows and len(s3.objects) == 4


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_limit_and_locked_post_left_for_the_next_pass(pg_session, s3, sessions):
    u, _ = await _owner(pg_session)
    video, carousel, _, _ = await _posts(pg_session, u)
    summary = await mig.run(dry_run=False, apply=True, delete=False, limit=1, session_factory=sessions)
    assert summary.posts == 1 and (await _get(pg_session, carousel.id)).items[0]["path"].startswith("/")

    await pg_session.execute(select(CmPost).where(CmPost.id == carousel.id).with_for_update())
    summary = await mig.run(dry_run=False, apply=True, delete=False, limit=None, session_factory=sessions)
    assert (summary.posts, summary.skipped) == (0, 1)
    await pg_session.rollback()
    summary = await mig.run(dry_run=False, apply=True, delete=False, limit=None, session_factory=sessions)
    assert (summary.posts, summary.files) == (1, 2)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_local_copy_deleted_only_with_delete_local_after_a_matching_head(pg_session, s3, sessions,
                                                                                monkeypatch):
    u, _ = await _owner(pg_session)
    video, carousel, _, _ = await _posts(pg_session, u)
    locals_ = [video.media_path, video.cover_path, *[it["path"] for it in carousel.items]]
    await mig.run(dry_run=False, apply=True, delete=False, limit=None, session_factory=sessions)
    assert all(Path(p).exists() for p in locals_)

    rows = await _rows(pg_session)
    s3.objects[rows[0][4]] = b"tronque"                   # objet de la vidéo d'une autre taille : copie gardée
    summary = await mig.run(dry_run=False, apply=False, delete=True, limit=None, session_factory=sessions)
    assert (summary.deleted, summary.kept) == (3, 1)
    assert [Path(p).exists() for p in locals_] == [True, False, False, False]

    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "local")
    with pytest.raises(SystemExit):
        await mig.run(dry_run=False, apply=True, delete=False, limit=None, session_factory=sessions)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_migrated_scheduled_post_is_published_from_the_store(pg_session, s3, sessions, monkeypatch):
    fake = FakeIG()
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(fake.handler))
    u, acc = await _owner(pg_session)
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Photo", kind="image", status=POST_READY,
                  video_size=len(JPEG), received_bytes=len(JPEG), mime_type="image/jpeg", media_path=_file(JPEG, "jpg"))
    pg_session.add(post)
    await pg_session.flush()
    t = CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, status=T_SCHEDULED, options={},
                 scheduled_at=utcnow() - timedelta(seconds=1))
    pg_session.add(t)
    await pg_session.commit()
    await mig.run(dry_run=False, apply=True, delete=True, limit=None, session_factory=sessions)
    post = await _get(pg_session, post.id)
    assert store.is_stored(post.media_path)
    await cm_jobs.dispatch_target(pg_session, t.id)
    url = urlparse(fake.containers["c1"]["image_url"])
    assert url.hostname == f"{BUCKET}.s3.gra.io.cloud.ovh.net" and url.path == "/" + store.key_of(post.media_path)
