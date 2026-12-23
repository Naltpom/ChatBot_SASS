"""Quota, rotation, plafond global et ménage du magasin des médias (services/cm_media_quota.py, CM_MEDIA_STORE=s3,
faux client S3 en mémoire) : objets sans publication effacés après 24 h et contrôle quotidien du bucket ; état
presque plein avec une seule alerte (push) ; rotation des médias publiés les plus anciens à un dépôt qui ne tient
pas, sans jamais toucher un brouillon, une cible programmée, une cible relançable ni une publication de moins de
72 h, sinon 409 storage_full ; plafond global (e-mail aux admins une fois, 507 au-delà, cible programmée qui part
quand même) ; octets d'un membre d'un groupe partagé comptés chez le propriétaire ; tiroir sans Drive qui garde ses
médias après publication ; compte déplacé écrit au journal ; espace total dans le bilan d'audience. Vraie base
jetable ; Meta simulé, aucun réseau."""
import importlib.util
import struct
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from botocore.exceptions import ClientError
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import (
    POST_READY, T_CANCELLED, T_DRAFT, T_FAILED, T_PUBLISHED, T_SCHEDULED, CmGroup, CmGroupAccount, CmGroupShare, CmPost,
    CmTarget, InstagramAccount,
)
from src.models.cm_events import CmEvent
from src.models.cm_media import CmMediaEvent, CmMediaObject, CmMediaStorage, CmMediaUserQuota
from src.models.cm_notifications import CmNotification
from src.models.user import User, UserApp
from src.cm.core import access as cm_access
from src.cm.apps.admin.analytics import service as ca
from src.services import cm_jobs
from src.services import cm_media_quota as quota
from src.services import cm_media_store as store
from src.cm.core import notif_email as cm_notif_email
from src.cm.core import push as cm_push
from src.services import cm_service as cm
from src.services import email_service
from src.services import instagram_service as ig
from src.services.crypto import encrypt_secret

from app_admins import make_admin

ENDPOINT = "https://s3.gra.io.cloud.ovh.net"
BUCKET = "bucket-de-test"
IG_ID = "17841400000000001"
GB = 1024 ** 3


class FakeS3:
    """Client S3 en mémoire, listage par pages de deux objets ; liens présignés d'un vrai client boto3 (sans
    réseau)."""

    def __init__(self, presigner):
        self.objects: dict[str, bytes] = {}
        self.modified: dict[str, datetime] = {}
        self.presigner = presigner
        self.listings = 0

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(self.objects[Key])}

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        self.objects[key] = Path(path).read_bytes()
        self.modified[key] = datetime.now(timezone.utc)

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)
        self.modified.pop(Key, None)

    def download_file(self, bucket, key, dest):
        Path(dest).write_bytes(self.objects[key])

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        if ContinuationToken is None:
            self.listings += 1
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = keys[start:start + 2]
        out = {"Contents": [{"Key": k, "Size": len(self.objects[k]), "LastModified": self.modified[k]}
                            for k in page], "IsTruncated": start + 2 < len(keys)}
        if out["IsTruncated"]:
            out["NextContinuationToken"] = str(start + 2)
        return out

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
def s3(monkeypatch, tmp_path, pg_engine):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_ID", "990001")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", "ig-secret")
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "s3")
    monkeypatch.setattr(settings, "CM_MEDIA_PROXY", False)
    monkeypatch.setattr(settings, "CM_MEDIA_GLOBAL_MAX_GB", 0)
    monkeypatch.setattr(settings, "S3_ENDPOINT", ENDPOINT)
    monkeypatch.setattr(settings, "S3_REGION", "gra")
    monkeypatch.setattr(settings, "S3_BUCKET_MEDIA", BUCKET)
    monkeypatch.setattr(settings, "S3_MEDIA_ACCESS_KEY_ID", "TESTKEYID")
    monkeypatch.setattr(settings, "S3_MEDIA_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setattr(store, "_backends", {})
    monkeypatch.setattr(cm, "PART_SIZE", 1024)
    # Les quotas se mesurent en Go : la limite d'Instagram ne doit pas refuser l'envoi avant eux.
    monkeypatch.setattr(ig, "MAX_VIDEO_SIZE", 64 * GB)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    factory = async_sessionmaker(pg_engine, expire_on_commit=False)
    monkeypatch.setattr(quota, "session_factory", factory)
    monkeypatch.setattr(ca, "session_factory", factory)
    fake = FakeS3(store.s3_client())
    monkeypatch.setattr(store, "s3_client", lambda: fake)
    return fake


@pytest.fixture
def meta(monkeypatch):
    fake = FakeIG()
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(fake.handler))
    return fake


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple] = []

    async def send_email(to, subject, body, **kw):
        sent.append((tuple(to), subject, body))
        return True
    monkeypatch.setattr(email_service, "send_email", send_email)
    monkeypatch.setattr(cm_notif_email, "send_account_email", lambda *a, **kw: None)
    return sent


def _mp4() -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, 20_000) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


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


async def _user(db, email: str, **kw) -> User:
    u = User(email=email, name=email.split("@")[0], hashed_password="x", is_active=True, email_verified=True, **kw)
    db.add(u)
    await db.flush()
    return u


async def _owner(db, email: str = "a@t.dev"):
    u = await _user(db, email)
    acc = InstagramAccount(owner_user_id=u.id, mode="api", ig_user_id=IG_ID, username="ghosthands.music",
                           scopes=ig.SCOPES, access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.commit()
    return u, acc


async def _quota(db, user: User, size: int) -> None:
    db.add(CmMediaUserQuota(user_id=user.id, quota_bytes=size))
    await db.commit()


async def _stored_post(db, tmp: Path, user: User, acc, title: str, size: int, status: str, ago: timedelta,
                       published: bool = False, cover: bool = True, data: bytes = b"0123456789",
                       mime: str = "video/mp4", kind: str = "video") -> CmPost:
    """Publication rangée dans le magasin ; la ligne de registre du fichier principal compte `size` octets."""
    when = utcnow() - ago
    post = CmPost(owner_user_id=user.id, user_id=user.id, title=title, caption=f"Légende {title}", kind=kind,
                  status=POST_READY, video_size=len(data), received_bytes=len(data), mime_type=mime)
    db.add(post)
    await db.flush()
    src = tmp / f"{title}.bin"
    src.write_bytes(data)
    obj = await store.store_file(db, str(src), org_id=None, owner_id=user.id, post_id=post.id, role="main",
                                 mime=mime, source="composer")
    obj.bytes = size
    post.media_path = store.stored_path(obj.key)
    if cover:
        jpg = tmp / f"{title}.jpg"
        jpg.write_bytes(b"\xff\xd8\xff" + b"0" * 20)
        c = await store.store_file(db, str(jpg), org_id=None, owner_id=user.id, post_id=post.id, role="cover",
                                   mime="image/jpeg", source="composer")
        post.cover_path = store.stored_path(c.key)
    db.add(CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, status=status, options={},
                    scheduled_at=when, updated_at=when, published_at=when if published else None,
                    url=f"https://www.instagram.com/reel/{title}/" if published else None,
                    external_id=f"m-{title}" if published else None))
    await db.commit()
    return post


async def _post(db, pid: int) -> CmPost:
    return await db.get(CmPost, pid, populate_existing=True)


async def _live(db, post_id: int) -> list[str]:
    return [o.role for o in (await db.execute(select(CmMediaObject).where(
        CmMediaObject.post_id == post_id, CmMediaObject.deleted_at.is_(None)).order_by(CmMediaObject.id)
        .execution_options(populate_existing=True))).scalars()]


async def _create(h, acc_id: int, size: int, **body):
    return await h.post("/api/cm/posts", json={"title": "Nouveau", "file_name": "n.mp4", "video_size": size,
                                               "targets": [{"platform": "instagram", "account_id": acc_id,
                                                            "options": {}}], **body})


# --------------------------------------------------------------------------
# Ménage
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rows_without_post_cleaned_after_24h_and_bucket_checked_daily(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    kept = await _stored_post(db, tmp_path, u, acc, "garde", 100, T_SCHEDULED, timedelta(hours=1), cover=False)
    gone = await _stored_post(db, tmp_path, u, acc, "supprimee", 100, T_PUBLISHED, timedelta(days=3), cover=False)
    young = await _stored_post(db, tmp_path, u, acc, "recente", 100, T_PUBLISHED, timedelta(hours=1), cover=False)
    keys = {p.title: store.key_of(p.media_path) for p in (kept, gone, young)}
    await db.execute(update(CmMediaObject).where(CmMediaObject.post_id == gone.id)
                     .values(created_at=utcnow() - timedelta(days=3)))
    await db.execute(delete(CmPost).where(CmPost.id.in_([gone.id, young.id])))
    await db.commit()
    stray_old, stray_new = "media/u999/1/main-ancien.mp4", "media/u999/1/main-neuf.mp4"
    for k, age in ((stray_old, timedelta(days=2)), (stray_new, timedelta(hours=2))):
        s3.objects[k] = b"x"
        s3.modified[k] = datetime.now(timezone.utc) - age

    await quota.housekeeping(db)
    rows = {o.key: o for o in (await db.execute(select(CmMediaObject).execution_options(
        populate_existing=True))).scalars()}
    assert (rows[keys["supprimee"]].deleted_reason, rows[keys["supprimee"]].post_id) == ("orphan", None)
    assert rows[keys["recente"]].deleted_at is None and rows[keys["garde"]].deleted_at is None
    assert sorted(s3.objects) == sorted([keys["garde"], keys["recente"], stray_new])
    events = (await db.execute(select(CmMediaEvent.kind, CmMediaEvent.bytes).where(
        CmMediaEvent.kind == "orphan_cleanup"))).all()
    assert events == [("orphan_cleanup", -100)]
    assert s3.listings == 1

    s3.objects[stray_old] = b"x"
    s3.modified[stray_old] = datetime.now(timezone.utc) - timedelta(days=2)
    await quota.housekeeping(db)
    assert s3.listings == 1 and stray_old in s3.objects
    await quota.housekeeping(db, utcnow() + timedelta(days=1, minutes=1))
    assert s3.listings == 2 and stray_old not in s3.objects
    assert (await db.execute(select(func.count()).select_from(CmMediaEvent).where(
        CmMediaEvent.kind == "orphan_cleanup"))).scalar() == 2      # la ligne « recente » à son tour, pas le bucket


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_orphans_cleaned_batch_after_batch_within_the_time_budget(pg_session, s3, monkeypatch):
    db = pg_session
    u, _ = await _owner(db)
    old = utcnow() - timedelta(days=2)
    keys = [f"media/u{u.id}/1/main-{i}.mp4" for i in range(5)]
    for k in keys:
        s3.objects[k] = b"x"
        db.add(CmMediaObject(owner_user_id=u.id, role="main", key=k, bytes=1, created_at=old))
    await db.commit()
    monkeypatch.setattr(quota, "ORPHAN_BATCH", 2)
    monkeypatch.setattr(quota, "ORPHAN_BUDGET", timedelta(0))
    assert await quota.clean_orphans(db) == 2
    assert sorted(s3.objects) == keys[2:]
    monkeypatch.setattr(quota, "ORPHAN_BUDGET", timedelta(minutes=5))
    assert await quota.clean_orphans(db) == 3
    assert s3.objects == {} and await quota.clean_orphans(db) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_forgotten_orphan_leaves_the_bucket_under_its_real_key(pg_session, s3):
    db = pg_session
    u, _ = await _owner(db)
    key = f"media/u{u.id}/1/main-oublie.mp4"
    s3.objects[key] = b"x"
    obj = CmMediaObject(owner_user_id=u.id, role="main", key=key, bytes=1, created_at=utcnow() - timedelta(days=2))
    db.add(obj)
    await db.commit()
    oid = obj.id
    await store.forget_person(db, u.id, [])
    await db.commit()
    db.expire_all()
    assert await quota.clean_orphans(db) == 1
    row = (await db.execute(select(CmMediaObject).where(CmMediaObject.id == oid)
                            .execution_options(populate_existing=True))).scalar_one()
    assert key not in s3.objects and row.key == f"forgotten/{oid}" and row.deleted_reason == "orphan"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_lowering_a_quota_restarts_the_notice_of_full_drawers(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    uid = u.id
    boss = await _user(db, "boss@t.dev")
    await make_admin(db, boss, ("cm",))
    old = await _stored_post(db, tmp_path, u, acc, "ancienne", int(0.6 * GB), T_PUBLISHED, timedelta(days=50),
                             published=True, cover=False)
    old_id = old.id
    long_ago = utcnow() - timedelta(days=40)
    db.add(CmMediaUserQuota(user_id=uid, quota_bytes=int(0.5 * GB)))
    db.add(CmMediaStorage(owner_user_id=uid, state="full", state_changed_at=long_ago, alerted_state="full"))
    await db.commit()

    async def check(start):
        row = (await db.execute(select(CmMediaStorage).execution_options(populate_existing=True))).scalar_one()
        assert row.state_changed_at >= start and row.alerted_state is None
        await quota.housekeeping(db, utcnow())
        assert await _live(db, old_id) == ["main"]
        due = (await quota.drawer_storage(db, None, uid))["rotation_after"]
        assert due == (row.state_changed_at + quota.FULL_NOTICE).isoformat() + "Z"
        await db.execute(update(CmMediaStorage).values(state_changed_at=long_ago))
        await db.commit()

    async with _client(db, boss) as h:
        start = utcnow()
        r = await h.put(f"/api/cm/admin/storage/quotas/{uid}", json={"quota_bytes": int(0.4 * GB)})
        assert r.status_code == 200, r.text
        await check(start)
        r = await h.put("/api/cm/admin/storage/default-quota", json={"quota_bytes": int(0.3 * GB)})
        assert r.status_code == 200, r.text
        row = (await db.execute(select(CmMediaStorage).execution_options(populate_existing=True))).scalar_one()
        assert row.state_changed_at == long_ago          # exception de la personne : le défaut ne la touche pas
        start = utcnow()
        assert (await h.delete(f"/api/cm/admin/storage/quotas/{uid}")).status_code == 200
        await check(start)
        assert (await h.put("/api/cm/admin/storage/default-quota", json={"quota_bytes": GB})).status_code == 200
        row = (await db.execute(select(CmMediaStorage).execution_options(populate_existing=True))).scalar_one()
        assert row.state_changed_at == long_ago          # hausse : préavis inchangé


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drawer_without_drive_keeps_its_media_after_publication(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    post = await _stored_post(db, tmp_path, u, acc, "publiee", 100, T_PUBLISHED, timedelta(days=1), published=True)
    await cm_jobs.cleanup(db)
    post = await _post(db, post.id)
    assert post.media_path and post.cover_path and await _live(db, post.id) == ["main", "cover"]
    assert store.key_of(post.media_path) in s3.objects


# --------------------------------------------------------------------------
# Quota et rotation
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_almost_full_drawer_alerts_once(pg_session, s3, tmp_path, mails):
    db = pg_session
    u, acc = await _owner(db)
    await _quota(db, u, GB)
    await _stored_post(db, tmp_path, u, acc, "lourde", int(0.95 * GB), T_PUBLISHED, timedelta(hours=1),
                       published=True, cover=False)
    for _ in range(2):
        await quota.housekeeping(db)
        await cm_push.collect(db)
    row = (await db.execute(select(CmMediaStorage).execution_options(populate_existing=True))).scalar_one()
    assert (row.owner_user_id, row.state, row.alerted_state) == (u.id, "almost_full", "almost_full")
    assert (await quota.drawer_storage(db, None, u.id))["rotation_after"] is None
    events = (await db.execute(select(CmEvent.key, CmEvent.owner_user_id, CmEvent.data))).all()
    assert [(k, o, d["state"]) for k, o, d in events] == [("storage.media.almost_full", u.id, "almost_full")]
    bell = (await db.execute(select(CmNotification.user_id, CmNotification.title, CmNotification.data))).all()
    assert [(uid, t, d["link"]) for uid, t, d in bell] == [(u.id, "Stockage Chapote presque plein",
                                                           "/reglages/stockage")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_upload_that_does_not_fit_asks_then_rotates_the_oldest_published_media(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    await _quota(db, u, GB)
    mk = lambda *a, **kw: _stored_post(db, tmp_path, u, acc, *a, **kw)  # noqa: E731
    oldest = await mk("ancienne", int(0.4 * GB), T_PUBLISHED, timedelta(days=10), published=True)
    older = await mk("moins-ancienne", int(0.2 * GB), T_PUBLISHED, timedelta(days=5), published=True)
    draft = await mk("brouillon", int(0.1 * GB), T_DRAFT, timedelta(days=40))
    scheduled = await mk("programmee", int(0.1 * GB), T_SCHEDULED, timedelta(days=40))
    retryable = await mk("en-echec", int(0.05 * GB), T_FAILED, timedelta(days=10))
    recent = await mk("recente", int(0.1 * GB), T_PUBLISHED, timedelta(hours=24), published=True)
    untouched = [draft, scheduled, retryable, recent]
    cover_key = store.key_of(oldest.cover_path)

    async with _client(db, u) as h:
        used = await store.used_bytes(db, None, u.id)
        r = await _create(h, acc.id, int(0.5 * GB), confirm_rotation=False)
        assert r.status_code == 409, r.text
        detail = r.json()["detail"]
        assert (detail["code"], detail["needed_bytes"], detail["free_bytes"], detail["freed_bytes"]) == (
            "rotation_required", int(0.5 * GB), GB - used, int(0.4 * GB) + int(0.2 * GB))
        assert (detail["candidates_count"], detail["candidate_ids"]) == (2, [oldest.id, older.id])
        assert [(c["post_id"], c["title"], c["kind"], c["size_bytes"]) for c in detail["candidates"]] == [
            (oldest.id, "ancienne", "video", int(0.4 * GB)), (older.id, "moins-ancienne", "video", int(0.2 * GB))]
        assert all(c["published_at"].endswith("Z") for c in detail["candidates"])
        r = await _create(h, acc.id, int(0.2 * GB), confirm_rotation=False)
        assert r.status_code == 409 and [c["post_id"] for c in r.json()["detail"]["candidates"]] == [oldest.id]
        r = await _create(h, acc.id, int(0.2 * GB), confirm_rotation=True)
        assert r.status_code == 409 and r.json()["detail"]["candidate_ids"] == [oldest.id]
        assert (await _post(db, oldest.id)).media_removed_at is None
        assert await _live(db, oldest.id) == ["main", "cover"] and await _live(db, older.id) == ["main", "cover"]
        assert (await db.execute(select(func.count()).select_from(CmMediaEvent).where(
            CmMediaEvent.kind == "rotate"))).scalar() == 0

        r = await _create(h, acc.id, int(0.2 * GB), confirm_rotation=[oldest.id])
        assert r.status_code == 200, r.text
        post = await _post(db, oldest.id)
        assert post.media_removed_reason == "rotation" and post.media_removed_at is not None
        assert post.media_path is None and post.cover_path == oldest.cover_path and cover_key in s3.objects
        assert post.caption == "Légende ancienne" and await _live(db, oldest.id) == ["cover"]
        t = (await db.execute(select(CmTarget).where(CmTarget.post_id == oldest.id)
                              .execution_options(populate_existing=True))).scalar_one()
        assert (t.status, t.url, t.external_id) == (T_PUBLISHED, "https://www.instagram.com/reel/ancienne/",
                                                    "m-ancienne")
        assert await _live(db, older.id) == ["main", "cover"]
        rotated = (await db.execute(select(CmMediaEvent.kind, CmMediaEvent.bytes).where(
            CmMediaEvent.kind == "rotate"))).all()
        assert rotated == [("rotate", -int(0.4 * GB))]

        r = await _create(h, acc.id, int(0.5 * GB), confirm_rotation=[older.id])
        assert r.status_code == 200, r.text
        assert (await _post(db, older.id)).media_removed_reason == "rotation"

        r = await _create(h, acc.id, int(0.7 * GB), confirm_rotation=False)
        assert r.status_code == 409
        detail = r.json()["detail"]
        used = await store.used_bytes(db, None, u.id)
        assert detail == {"code": "storage_full", "reason": "scheduled", "needed_bytes": int(0.7 * GB),
                          "free_bytes": GB - used, "message": quota.STORAGE_FULL_MESSAGE}
        assert detail["message"].startswith("Quota de stockage atteint : ce qui reste est programmé, en cours")
        r = await _create(h, acc.id, int(0.7 * GB))
        assert r.json()["detail"]["code"] == "storage_full" and "candidates" not in r.json()["detail"]
        h.headers["X-Chapote-Lang"] = "en"
        r = await _create(h, acc.id, int(0.7 * GB))
        assert r.json()["detail"]["message"].startswith("Storage quota reached: what is left is scheduled")
    for p in untouched:
        assert (await _post(db, p.id)).media_removed_at is None and await _live(db, p.id) == ["main", "cover"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_lowered_quota_rotates_only_after_30_days_full(pg_session, s3, tmp_path, mails):
    db = pg_session
    u, acc = await _owner(db)
    uid = u.id
    old = await _stored_post(db, tmp_path, u, acc, "ancienne", int(0.6 * GB), T_PUBLISHED, timedelta(days=10),
                             published=True, cover=False)
    newer = await _stored_post(db, tmp_path, u, acc, "recente", int(0.3 * GB), T_PUBLISHED, timedelta(days=5),
                               published=True, cover=False)
    old_id, newer_id = old.id, newer.id
    await _quota(db, u, int(0.5 * GB))
    start = utcnow()
    await quota.housekeeping(db, start)
    row = (await db.execute(select(CmMediaStorage).execution_options(populate_existing=True))).scalar_one()
    assert (row.state, row.alerted_state) == ("full", "full")
    [data] = (await db.execute(select(CmEvent.data).where(CmEvent.key == "storage.media.full"))).scalars()
    due = (row.state_changed_at + quota.FULL_NOTICE).isoformat() + "Z"
    assert data["rotation_after"] == due
    assert (await quota.drawer_storage(db, None, uid))["rotation_after"] == due
    async with _client(db, SimpleNamespace(id=uid)) as h:
        assert (await h.get("/api/cm/spaces")).json()[0]["storage"]["rotation_after"] == due
        assert (await h.get("/api/cm/drive/storage")).json()["rotation_after"] == due
    await quota.housekeeping(db, start + quota.FULL_NOTICE - timedelta(hours=1))
    assert await _live(db, old_id) == ["main"] and await _live(db, newer_id) == ["main"]
    assert (await _post(db, old_id)).media_removed_at is None

    await quota.housekeeping(db, start + quota.FULL_NOTICE + timedelta(hours=1))
    assert (await _post(db, old_id)).media_removed_reason == "rotation" and await _live(db, old_id) == []
    assert await _live(db, newer_id) == ["main"]
    row = (await db.execute(select(CmMediaStorage).execution_options(populate_existing=True))).scalar_one()
    assert row.state == "ok" and row.alerted_state is None
    assert (await quota.drawer_storage(db, None, uid))["rotation_after"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_member_of_a_shared_group_uploads_into_the_owner_drawer(pg_session, s3):
    db = pg_session
    owner, acc = await _owner(db)
    member = await _user(db, "b@t.dev")
    group = CmGroup(owner_user_id=owner.id, name="Ghost Hands")
    db.add(group)
    await db.flush()
    db.add_all([CmGroupAccount(group_id=group.id, platform="instagram", account_id=acc.id),
                CmGroupShare(group_id=group.id, email=member.email, user_id=member.id, role="editor",
                             status="accepted")])
    await db.commit()
    data = _mp4()
    async with _client(db, member) as h:
        r = await _create(h, acc.id, len(data), org_id=-owner.id, draft=True)
        assert r.status_code == 200, r.text
        pid = r.json()["post_id"]
        for i in range(0, len(data), 1024):
            assert (await h.put(f"/api/cm/posts/{pid}/parts/{i // 1024}", content=data[i:i + 1024])).status_code == 200
        assert (await h.post(f"/api/cm/posts/{pid}/submit")).status_code == 200
        [obj] = (await db.execute(select(CmMediaObject))).scalars().all()
        assert (obj.owner_user_id, obj.organization_id, obj.bytes) == (owner.id, None, len(data))
        assert await store.used_bytes(db, None, owner.id) == len(data)
        assert await store.used_bytes(db, None, member.id) == 0
        [ev] = (await db.execute(select(CmMediaEvent))).scalars().all()
        assert (ev.owner_user_id, ev.user_id, ev.bytes) == (owner.id, member.id, len(data))

        await _quota(db, owner, len(data) + 10)                 # le quota du propriétaire s'applique au membre
        r = await _create(h, acc.id, len(data), org_id=-owner.id)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "storage_full"


# --------------------------------------------------------------------------
# Plafond global
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_global_ceiling_mails_admins_once_then_refuses_new_uploads(pg_session, s3, tmp_path, meta, mails,
                                                                         monkeypatch):
    db = pg_session
    monkeypatch.setattr(settings, "CM_MEDIA_GLOBAL_MAX_GB", 1)
    u, acc = await _owner(db)
    for email in ("admin1@t.dev", "admin2@t.dev"):
        admin = await _user(db, email)
        db.add(UserApp(user_id=admin.id, app="cm", role="admin", status="active"))
    await db.commit()
    image = b"\xff\xd8\xff" + b"1" * 50
    post = await _stored_post(db, tmp_path, u, acc, "programmee", int(0.85 * GB), T_SCHEDULED, timedelta(seconds=1),
                              cover=False, data=image, mime="image/jpeg", kind="image")

    await quota.housekeeping(db)
    await quota.housekeeping(db)
    assert sorted(to for to, _, _ in mails) == [("admin1@t.dev",), ("admin2@t.dev",)]
    assert mails[0][1] == "Magasin des médias de cm : 85 % du plafond"

    await db.execute(update(CmMediaObject).where(CmMediaObject.post_id == post.id).values(bytes=GB))
    await db.commit()
    async with _client(db, u) as h:
        r = await _create(h, acc.id, 1000)
        assert r.status_code == 507
        assert r.json()["detail"] == {"code": "storage_unavailable",
                                      "message": "Capacité de stockage temporairement atteinte : réessayez plus tard."}
    t = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
    await cm_jobs.dispatch_target(db, t.id)
    assert meta.containers["c1"]["image_url"].startswith(f"https://{BUCKET}.s3.gra.io.cloud.ovh.net/")


# --------------------------------------------------------------------------
# Compte déplacé, bilan d'audience
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_moved_account_is_written_to_the_journal(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    dest = await _user(db, "b@t.dev")
    await db.commit()
    await _stored_post(db, tmp_path, u, acc, "a-venir", 10, T_SCHEDULED, timedelta(hours=-5))
    await cm_access.move_account(db, "instagram", acc, SimpleNamespace(owner_user_id=dest.id), u.id)
    cover = len(b"\xff\xd8\xff" + b"0" * 20)
    moves = (await db.execute(select(CmMediaEvent.owner_user_id, CmMediaEvent.bytes, CmMediaEvent.source,
                                     CmMediaEvent.user_id).where(CmMediaEvent.kind == "move"))).all()
    assert sorted(moves) == sorted([(u.id, -10, "move", u.id), (dest.id, 10, "move", u.id),
                                    (u.id, -cover, "move", u.id), (dest.id, cover, "move", u.id)])
    for who, used in ((u, 0), (dest, 10 + cover)):
        journal = (await db.execute(select(func.coalesce(func.sum(CmMediaEvent.bytes), 0)).where(
            CmMediaEvent.owner_user_id == who.id))).scalar()
        assert journal == await store.used_bytes(db, None, who.id) == used


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_analytics_reports_the_media_storage(pg_session, s3, tmp_path, monkeypatch):
    db = pg_session
    monkeypatch.setattr(settings, "CM_MEDIA_GLOBAL_MAX_GB", 1)
    u, acc = await _owner(db)
    await _stored_post(db, tmp_path, u, acc, "une", GB // 4, T_SCHEDULED, timedelta(hours=-5), cover=False)
    res = await ca.collect(1)
    assert res["media_storage"] == {"used_bytes": GB // 4, "objects": 1, "ceiling_bytes": GB, "percent": 25.0}
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "local")
    assert (await ca.collect_storage())["used_bytes"] == 0


# --------------------------------------------------------------------------
# Rotation confirmée, jeton de service, renvoi d'une vidéo
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_token_rotates_without_asking(pg_session, s3, tmp_path, monkeypatch):
    db = pg_session
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", "jeton-de-service")
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "a@t.dev")
    u, acc = await _owner(db)
    await _quota(db, u, GB)
    old = await _stored_post(db, tmp_path, u, acc, "ancienne", int(0.9 * GB), T_PUBLISHED, timedelta(days=10),
                             published=True, cover=False)
    async with _client(db, u) as h:
        h.cookies.clear()
        h.headers["Authorization"] = "Bearer jeton-de-service"
        r = await _create(h, acc.id, int(0.3 * GB))
        assert r.status_code == 200, r.text
    post = await _post(db, old.id)
    assert post.media_removed_reason == "rotation" and await _live(db, old.id) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_file_larger_than_the_whole_quota_is_refused_without_rotation(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    await _quota(db, u, GB // 2)
    old = await _stored_post(db, tmp_path, u, acc, "ancienne", GB // 4, T_PUBLISHED, timedelta(days=10),
                             published=True, cover=False)
    async with _client(db, u) as h:
        r = await _create(h, acc.id, int(0.8 * GB), confirm_rotation=[old.id])
        assert r.status_code == 409
        assert r.json()["detail"] == {
            "code": "storage_full", "reason": "file_too_large", "needed_bytes": int(0.8 * GB), "quota_bytes": GB // 2,
            "free_bytes": GB // 4,
            "message": "Ce fichier fait 0,8 Go, plus que tout votre espace de stockage (0,5 Go) : réduisez-le ou "
                       "demandez plus d'espace."}
        h.headers["X-Chapote-Lang"] = "en"
        r = await _create(h, acc.id, int(0.8 * GB))
        assert r.json()["detail"]["message"] == ("This file is 0,8 Go, more than your entire storage space (0,5 Go). "
                                                 "Make it smaller or ask for more space.")
    assert await _live(db, old.id) == ["main"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reupload_asks_before_rotating_then_rotates_once_confirmed(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    await _quota(db, u, GB)
    old = await _stored_post(db, tmp_path, u, acc, "ancienne", int(0.9 * GB), T_PUBLISHED, timedelta(days=10),
                             published=True, cover=False)
    missing = CmPost(owner_user_id=u.id, user_id=u.id, title="a-renvoyer", kind="video", status=POST_READY,
                     video_size=10, received_bytes=10, mime_type="video/mp4")
    db.add(missing)
    await db.flush()
    db.add(CmTarget(post_id=missing.id, platform="instagram", account_id=acc.id, status=T_SCHEDULED, options={},
                    scheduled_at=utcnow() + timedelta(days=1)))
    await db.commit()
    async with _client(db, u) as h:
        r = await h.put(f"/api/cm/posts/{missing.id}/video", json={"video_size": int(0.3 * GB),
                                                                   "confirm_rotation": False})
        assert r.status_code == 409, r.text
        detail = r.json()["detail"]
        assert detail["code"] == "rotation_required" and [c["post_id"] for c in detail["candidates"]] == [old.id]
        assert await _live(db, old.id) == ["main"]
        r = await h.put(f"/api/cm/posts/{missing.id}/video", json={"video_size": int(0.3 * GB),
                                                                   "confirm_rotation": detail["candidate_ids"]})
        assert r.status_code == 200, r.text
    assert (await _post(db, old.id)).media_removed_reason == "rotation" and await _live(db, old.id) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_client_that_does_not_send_the_consent_keeps_the_automatic_rotation(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    await _quota(db, u, GB)
    old = await _stored_post(db, tmp_path, u, acc, "ancienne", int(0.9 * GB), T_PUBLISHED, timedelta(days=10),
                             published=True, cover=False)
    async with _client(db, u) as h:
        r = await _create(h, acc.id, int(0.3 * GB))
        assert r.status_code == 200, r.text
    assert (await _post(db, old.id)).media_removed_reason == "rotation" and await _live(db, old.id) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rotation_is_limited_to_the_accepted_posts_and_asks_again_when_the_plan_changes(pg_session, s3,
                                                                                             tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    await _quota(db, u, GB)
    mk = lambda *a, **kw: _stored_post(db, tmp_path, u, acc, *a, **kw, published=True, cover=False)  # noqa: E731
    oldest = await mk("ancienne", int(0.2 * GB), T_PUBLISHED, timedelta(days=10))
    older = await mk("moins-ancienne", int(0.4 * GB), T_PUBLISHED, timedelta(days=5))
    async with _client(db, u) as h:
        r = await _create(h, acc.id, int(0.5 * GB), confirm_rotation=False)
        assert r.status_code == 409 and r.json()["detail"]["candidate_ids"] == [oldest.id]

        await db.execute(update(CmMediaUserQuota).where(CmMediaUserQuota.user_id == u.id)
                         .values(quota_bytes=int(0.8 * GB)))
        await db.commit()
        r = await _create(h, acc.id, int(0.5 * GB), confirm_rotation=[oldest.id])
        assert r.status_code == 409, r.text
        detail = r.json()["detail"]
        assert (detail["code"], detail["candidate_ids"]) == ("rotation_required", [oldest.id, older.id])
        assert await _live(db, oldest.id) == ["main"] and await _live(db, older.id) == ["main"]
        assert (await _post(db, oldest.id)).media_removed_at is None

        r = await _create(h, acc.id, int(0.5 * GB), confirm_rotation=detail["candidate_ids"])
        assert r.status_code == 200, r.text
    assert await _live(db, oldest.id) == [] and await _live(db, older.id) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rotation_required_shows_the_first_candidates_and_returns_every_id(pg_session, s3, tmp_path,
                                                                                monkeypatch):
    db = pg_session
    monkeypatch.setattr(quota, "CANDIDATES_SHOWN", 2)
    u, acc = await _owner(db)
    await _quota(db, u, GB)
    posts = [await _stored_post(db, tmp_path, u, acc, f"p{i}", int(0.3 * GB), T_PUBLISHED, timedelta(days=10 - i),
                                published=True, cover=False) for i in range(3)]
    async with _client(db, u) as h:
        r = await _create(h, acc.id, int(0.9 * GB), confirm_rotation=False)
    detail = r.json()["detail"]
    assert [c["post_id"] for c in detail["candidates"]] == [posts[0].id, posts[1].id]
    assert (detail["candidates_count"], detail["candidate_ids"]) == (3, [p.id for p in posts])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_member_of_a_shared_drawer_is_told_only_the_owner_can_free_space(pg_session, s3, tmp_path, monkeypatch):
    db = pg_session
    monkeypatch.setattr(settings, "CM_MAX_UPLOAD_MB", 2048)
    owner, acc = await _owner(db)
    member = await _user(db, "b@t.dev")
    group = CmGroup(owner_user_id=owner.id, name="Ghost Hands")
    db.add(group)
    await db.flush()
    db.add_all([CmGroupAccount(group_id=group.id, platform="instagram", account_id=acc.id),
                CmGroupShare(group_id=group.id, email=member.email, user_id=member.id, role="editor",
                             status="accepted")])
    await db.commit()
    await _quota(db, owner, GB)
    old = await _stored_post(db, tmp_path, owner, acc, "ancienne", int(0.95 * GB), T_PUBLISHED, timedelta(days=10),
                             published=True, cover=False)
    async with _client(db, member) as h:
        for consent in ({}, {"confirm_rotation": False}, {"confirm_rotation": [old.id]}):
            r = await _create(h, acc.id, int(0.3 * GB), org_id=-owner.id, **consent)
            assert r.status_code == 409, r.text
            assert r.json()["detail"] == {"code": "storage_full", "reason": "owner_only", "needed_bytes": int(0.3 * GB),
                                          "free_bytes": GB - int(0.95 * GB), "message": quota.OWNER_ONLY_MESSAGE}
        r = await _create(h, acc.id, int(1.2 * GB), org_id=-owner.id)
        assert r.status_code == 409 and r.json()["detail"]["reason"] == "file_too_large"
        assert r.json()["detail"]["message"] == ("Ce fichier fait 1,2 Go, plus que tout l'espace de stockage du "
                                                 "propriétaire de ce tiroir (1,0 Go) : réduisez-le.")
        h.headers["X-Chapote-Lang"] = "en"
        r = await _create(h, acc.id, int(0.3 * GB), org_id=-owner.id)
        assert r.json()["detail"]["message"].startswith("This space's storage is full: only its owner")
        r = await _create(h, acc.id, int(1.2 * GB), org_id=-owner.id)
        assert r.json()["detail"]["message"] == ("This file is 1,2 Go, more than the space owner's entire storage "
                                                 "(1,0 Go). Make it smaller.")
        shared = next(sp for sp in (await h.get("/api/cm/spaces")).json() if sp["org_id"] == -owner.id)
        assert shared["storage"]["state"] == "almost_full" and shared["storage"]["rotation_next"] == []
        assert (await h.get(f"/api/cm/drive/storage?org_id=-{owner.id}")).json()["rotation_next"] == []
        assert (await h.get(f"/api/cm/drive/storages?org_id=-{owner.id}")).json()["rotation_next"] == []
    assert await _live(db, old.id) == ["main"] and (await _post(db, old.id)).media_removed_at is None
    async with _client(db, owner) as h:
        mine = (await h.get("/api/cm/spaces")).json()[0]["storage"]["rotation_next"]
        assert [c["post_id"] for c in mine] == [old.id]


# --------------------------------------------------------------------------
# Conservation choisie
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retention_is_set_by_the_drawer_owner_and_shown_in_the_storage_summary(pg_session, s3):
    db = pg_session
    owner, acc = await _owner(db)
    member = await _user(db, "b@t.dev")
    group = CmGroup(owner_user_id=owner.id, name="Ghost Hands")
    db.add(group)
    await db.flush()
    db.add_all([CmGroupAccount(group_id=group.id, platform="instagram", account_id=acc.id),
                CmGroupShare(group_id=group.id, email=member.email, user_id=member.id, role="admin",
                             status="accepted")])
    await db.commit()
    async with _client(db, owner) as h:
        assert (await h.get("/api/cm/drive/storage")).json()["retention_days"] is None
        r = await h.put("/api/cm/storage/retention", json={"retention_days": 30})
        assert r.status_code == 200, r.text
        assert (r.json()["retention_days"], r.json()["provider"]) == (30, "chapote")
        assert (await h.get("/api/cm/drive/storage")).json()["retention_days"] == 30
        assert (await h.get("/api/cm/drive/storages")).json()["retention_days"] == 30
        assert (await h.get("/api/cm/spaces")).json()[0]["storage"]["retention_days"] == 30
        for bad in ({"retention_days": 14}, {"retention_days": "30"}, {}):
            assert (await h.put("/api/cm/storage/retention", json=bad)).status_code == 422
        r = await h.put("/api/cm/storage/retention", json={"retention_days": None})
        assert r.status_code == 200 and r.json()["retention_days"] is None
        assert (await h.put("/api/cm/storage/retention", json={"retention_days": 7})).status_code == 200
    async with _client(db, member) as h:
        r = await h.put(f"/api/cm/storage/retention?org_id=-{owner.id}", json={"retention_days": 90})
        assert r.status_code == 403
        assert (await h.get("/api/cm/drive/storage")).json()["retention_days"] is None
    row = (await db.execute(select(CmMediaStorage).execution_options(populate_existing=True))).scalar_one()
    assert (row.owner_user_id, row.retention_days) == (owner.id, 7)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retention_removes_media_published_longer_ago_within_rotation_guards(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    other, other_acc = await _owner(db, "c@t.dev")
    mk = lambda *a, **kw: _stored_post(db, tmp_path, u, acc, *a, **kw)  # noqa: E731
    old = await mk("vieille", 100, T_PUBLISHED, timedelta(days=40), published=True)
    recent = await mk("recente", 100, T_PUBLISHED, timedelta(days=3), published=True)
    failed = await mk("en-echec", 100, T_FAILED, timedelta(days=10))
    scheduled = await mk("programmee", 100, T_SCHEDULED, timedelta(days=40))
    draft = await mk("brouillon", 100, T_DRAFT, timedelta(days=40))
    cancelled = await mk("annulee", 100, T_CANCELLED, timedelta(days=40))
    elsewhere = await _stored_post(db, tmp_path, other, other_acc, "sans-conservation", 100, T_PUBLISHED,
                                   timedelta(days=40), published=True)
    ids = {p.title: p.id for p in (old, recent, failed, scheduled, draft, cancelled, elsewhere)}
    await quota.set_retention(db, None, u.id, 7)

    await quota.housekeeping(db)
    post = await _post(db, ids["vieille"])
    assert post.media_removed_reason == "retention" and post.media_path is None and post.cover_path
    assert await _live(db, ids["vieille"]) == ["cover"]
    [obj] = (await db.execute(select(CmMediaObject).where(CmMediaObject.post_id == ids["vieille"],
                                                          CmMediaObject.role == "main"))).scalars()
    assert obj.deleted_reason == "retention"
    events = (await db.execute(select(CmMediaEvent.kind, CmMediaEvent.bytes, CmMediaEvent.source).where(
        CmMediaEvent.bytes < 0))).all()
    assert events == [("rotate", -100, "composer")]
    for title in ("recente", "en-echec", "programmee", "brouillon", "annulee", "sans-conservation"):
        pid = ids[title]
        assert (await _post(db, pid)).media_removed_at is None and await _live(db, pid) == ["main", "cover"]

    await quota.housekeeping(db, utcnow() + timedelta(days=5))
    assert (await _post(db, ids["recente"])).media_removed_reason == "retention"
    assert (await _post(db, ids["en-echec"])).media_removed_at is None
    assert (await _post(db, ids["annulee"])).media_removed_at is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_now_shows_what_goes_then_removes_only_media_no_publication_still_needs(pg_session, s3, tmp_path):
    db = pg_session
    u, acc = await _owner(db)
    member = await _user(db, "b@t.dev")
    group = CmGroup(owner_user_id=u.id, name="Ghost Hands")
    db.add(group)
    await db.flush()
    db.add_all([CmGroupAccount(group_id=group.id, platform="instagram", account_id=acc.id),
                CmGroupShare(group_id=group.id, email=member.email, user_id=member.id, role="admin",
                             status="accepted")])
    await db.commit()
    mk = lambda *a, **kw: _stored_post(db, tmp_path, u, acc, *a, **kw)  # noqa: E731
    published = await mk("publiee", 300, T_PUBLISHED, timedelta(days=2), published=True)
    just_now = await mk("a-l-instant", 100, T_PUBLISHED, timedelta(minutes=30), published=True)
    keep = [await mk("programmee", 100, T_SCHEDULED, timedelta(days=40)),
            await mk("brouillon", 100, T_DRAFT, timedelta(days=40)),
            await mk("en-echec", 100, T_FAILED, timedelta(days=10)),
            await mk("echec-ancien", 100, T_FAILED, timedelta(days=60))]
    half = await mk("publiee-et-programmee", 100, T_PUBLISHED, timedelta(days=5), published=True)
    db.add(CmTarget(post_id=half.id, platform="instagram", account_id=acc.id, status=T_SCHEDULED, options={},
                    scheduled_at=utcnow() + timedelta(days=1)))
    retry = await mk("publiee-puis-echec", 100, T_PUBLISHED, timedelta(days=5), published=True)
    db.add(CmTarget(post_id=retry.id, platform="instagram", account_id=acc.id, status=T_FAILED, options={},
                    scheduled_at=utcnow() - timedelta(days=40), updated_at=utcnow() - timedelta(days=40)))
    shared = await mk("partagee", 100, T_PUBLISHED, timedelta(days=5), published=True)
    db.add(CmPost(owner_user_id=u.id, user_id=u.id, title="copie", kind="video", status=POST_READY, video_size=10,
                  media_path=shared.media_path))
    await db.commit()
    keep += [half, retry, shared]

    async with _client(db, u) as h:
        r = await h.post("/api/cm/storage/retention/purge")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "retention_not_set"
        assert (await h.get("/api/cm/drive/storage")).json()["retention_due"] is None
        r = await h.put("/api/cm/storage/retention", json={"retention_days": 1})
        assert r.status_code == 200, r.text
        assert r.json()["retention_due"] == {"posts": 1, "files": 1, "bytes": 300}
        r = await h.put("/api/cm/storage/retention", json={"retention_days": 0})
        assert (r.json()["retention_days"], r.json()["retention_due"]) == (0, {"posts": 1, "files": 1, "bytes": 300})
    async with _client(db, member) as h:
        assert (await h.post(f"/api/cm/storage/retention/purge?org_id=-{u.id}")).status_code == 403
    assert (await _post(db, published.id)).media_removed_at is None

    async with _client(db, u) as h:
        r = await h.post("/api/cm/storage/retention/purge")
        assert r.status_code == 200, r.text
        assert r.json()["freed"] == {"posts": 1, "bytes": 300, "remaining": False}
        assert r.json()["retention_due"] == {"posts": 0, "files": 0, "bytes": 0}
    post = await _post(db, published.id)
    assert post.media_removed_reason == "retention" and await _live(db, published.id) == ["cover"]
    for p in (just_now, *keep):
        assert (await _post(db, p.id)).media_removed_at is None and await _live(db, p.id) == ["main", "cover"], p.title

    await quota.housekeeping(db, utcnow() + timedelta(hours=1))
    assert (await _post(db, just_now.id)).media_removed_reason == "retention"
    for p in keep:
        assert (await _post(db, p.id)).media_removed_at is None, p.title


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retention_migration_goes_up_and_down(pg_engine):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect

    path = next(Path(__file__).parent.parent.glob("alembic/versions/*_74d26f8dcf28_*.py"))
    spec = importlib.util.spec_from_file_location("m_74d26f8dcf28", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(conn, step):
        with Operations.context(MigrationContext.configure(conn)):
            getattr(mod, step)()
        insp = inspect(conn)
        return ({c["name"] for c in insp.get_columns("cm_media_storage")},
                {c["name"] for c in insp.get_check_constraints("cm_media_storage")})

    async with pg_engine.begin() as conn:
        cols, checks = await conn.run_sync(run, "downgrade")
        assert "retention_days" not in cols and "ck_cm_media_storage_retention" not in checks
        cols, checks = await conn.run_sync(run, "upgrade")
        assert "retention_days" in cols and "ck_cm_media_storage_retention" in checks



@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retention_after_publish_migration_goes_up_and_down(pg_engine):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = next(Path(__file__).parent.parent.glob("alembic/versions/*_b7e4d2a91c60_*.py"))
    spec = importlib.util.spec_from_file_location("m_b7e4d2a91c60", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(conn, step):
        with Operations.context(MigrationContext.configure(conn)):
            getattr(mod, step)()

    days = select(CmMediaStorage.retention_days)
    async with pg_engine.begin() as conn:
        await conn.run_sync(run, "upgrade")
        await conn.execute(insert(CmMediaStorage).values(owner_user_id=987654, state="ok", retention_days=0))
        await conn.run_sync(run, "downgrade")
        assert (await conn.execute(days)).scalar_one() == 1
        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await conn.execute(update(CmMediaStorage).values(retention_days=0))
        await conn.run_sync(run, "upgrade")
        await conn.execute(update(CmMediaStorage).values(retention_days=0))
        await conn.execute(delete(CmMediaStorage))
