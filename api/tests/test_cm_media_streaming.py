"""Vidéo de cm envoyée à YouTube, TikTok et LinkedIn depuis le magasin des médias, sans copie sur le disque : objet lu
par plages, un morceau à la fois, lecture coupée reprise à l'octet atteint (YouTube : morceaux de 8 Mio, reprise à
l'octet confirmé après une 503 ; TikTok : chunks FILE_UPLOAD, vidéo absente refusée avant l'init ; LinkedIn : parts
données par initializeUpload, relues à un nouvel essai), rien écrit dans les dossiers temporaires des modules ni dans
CM_MEDIA_DIR. Faux client S3 en mémoire qui note chaque plage demandée ; YouTube, TikTok et LinkedIn simulés par des
httpx.MockTransport (aucun réseau). Envois de publications par les tâches de fond : vraie base jetable (`real_db`)."""
import json
import os
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from urllib3.exceptions import ProtocolError

from src.core.config import settings
from src.core.time import utcnow
from src.models import tiktok as tk_models
from src.models import youtube as yt_models
from src.models.cm import POST_KIND_VIDEO, POST_READY, CmPost, CmTarget
from src.models.tiktok import TikTokAccount, TikTokPost
from src.models.user import User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_media_direct
from src.services import cm_media_store as store
from src.services import linkedin_service as li
from src.services import tiktok_jobs
from src.services import tiktok_service as tt
from src.services import youtube_jobs
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret
from src.services.platforms import linkedin as linkedin_adapter

MIB = 1024 ** 2
MB = 1000 * 1000
KEY = "media/u1/1/main-0123456789abcdef0123456789abcdef.mp4"
YT_SESSION = "https://upload.youtube.test/upload/youtube/v3/videos?upload_id=SECRET"
TT_UPLOAD = "https://upload.tiktok.test/video/?token=xyz"


class RangeS3:
    """Client S3 en mémoire : GetObject servi par plages, chaque plage demandée notée (octets de début et de fin).
    `cuts` : coupures du corps, une par GetObject (octets servis avant la coupure, exception levée)."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.ranges: list[tuple[int, int]] = []
        self.cuts: list[tuple[int, Exception]] = []

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(self.objects[Key])}

    def download_file(self, *args, **kwargs):
        raise AssertionError("copie complète de l'objet")

    def get_object(self, Bucket, Key, Range=None):
        assert Range, "lecture de l'objet entier"
        start, _, end = Range.removeprefix("bytes=").partition("-")
        start, end = int(start), int(end)
        self.ranges.append((start, end))
        data = self.objects[Key][start:end + 1]
        cut = self.cuts.pop(0) if self.cuts else None

        class Body:
            def iter_chunks(self, size):
                for i in range(0, len(data), size):
                    if cut is not None and i + size > cut[0]:
                        yield data[i:cut[0]]
                        raise cut[1]
                    yield data[i:i + size]

            def close(self):
                pass

        return {"Body": Body()}

    def sizes(self) -> list[int]:
        return [end - start + 1 for start, end in self.ranges]


@pytest.fixture
def s3(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "s3")
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "YOUTUBE_TMP_DIR", str(tmp_path / "yt"))
    monkeypatch.setattr(settings, "TIKTOK_TMP_DIR", str(tmp_path / "tt"))
    monkeypatch.setattr(store, "_backends", {})
    monkeypatch.setattr(cm_media_direct, "READ_RETRY_DELAY", 0)
    client = RangeS3()
    monkeypatch.setattr(store, "s3_client", lambda: client)
    return client


def _nothing_on_disk() -> bool:
    return all(not Path(d).exists() or not any(Path(d).rglob("*"))
               for d in (settings.YOUTUBE_TMP_DIR, settings.TIKTOK_TMP_DIR, settings.CM_MEDIA_DIR))


class ResumableYouTube:
    """Session d'envoi « resumable » : octets reçus gardés ; `fail_put` (rang du PUT de données, à partir de 1) :
    YouTube garde `keep` octets de ce morceau puis répond 503."""

    def __init__(self, size: int, fail_put: int = 0, keep: int = 0):
        self.data = bytearray()
        self.size = size
        self.puts: list[tuple[int, int]] = []
        self.fail_put, self.keep = fail_put, keep

    def _progress(self) -> httpx.Response:
        if len(self.data) >= self.size:
            return httpx.Response(200, json={"id": "vidS3", "status": {"uploadStatus": "uploaded",
                                                                        "privacyStatus": "private"}})
        return httpx.Response(308, headers={"Range": f"bytes=0-{len(self.data) - 1}"} if self.data else {})

    def handler(self, req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path == "/upload/youtube/v3/videos":
            return httpx.Response(200, headers={"Location": YT_SESSION})
        assert req.url.host == "upload.youtube.test", req.url
        rng = req.headers["Content-Range"]
        if rng.startswith("bytes */"):
            return self._progress()
        start = int(rng.split(" ")[1].split("-")[0])
        assert start == len(self.data), (start, len(self.data))
        self.puts.append((start, len(req.content)))
        if len(self.puts) == self.fail_put:
            self.data += req.content[:self.keep]
            return httpx.Response(503, text="Service Unavailable")
        self.data += req.content
        return self._progress()


# --------------------------------------------------------------------------- Lecture par plages

@pytest.mark.parametrize("error", [ProtocolError("Connection broken: IncompleteRead"),
                                   ReadTimeoutError(endpoint_url="https://s3.test")])
def test_cut_read_is_resumed_at_the_byte_reached(s3, caplog, error):
    data = os.urandom(3 * MIB)
    s3.objects[KEY] = data
    s3.cuts = [(100_000, error), (50_000, error)]
    raw = cm_media_direct.RangeReader(store.backend(), KEY, len(data))
    raw.seek(MIB)
    buffer = bytearray(2 * MIB)

    assert raw.readinto(buffer) == 2 * MIB

    assert bytes(buffer) == data[MIB:] and raw.tell() == 3 * MIB and raw.requests == 3
    end = 3 * MIB - 1
    assert s3.ranges == [(MIB, end), (MIB + 100_000, end), (MIB + 150_000, end)]
    assert caplog.text.count("lecture du magasin coupée") == 2 and KEY not in caplog.text


def test_read_cut_three_times_fails(s3):
    s3.objects[KEY] = os.urandom(3 * MIB)
    s3.cuts = [(10, ProtocolError("coupure"))] * 3
    raw = cm_media_direct.RangeReader(store.backend(), KEY, 3 * MIB)
    with pytest.raises(ProtocolError):
        raw.readinto(bytearray(MIB))
    assert raw.requests == cm_media_direct.READ_ATTEMPTS == 3 and raw.tell() == 0
    with pytest.raises(ValueError):
        raw.seek(0, 3)


def test_read_refused_by_s3_is_not_retried(s3):
    s3.objects[KEY] = os.urandom(MIB)
    refused = ClientError({"Error": {"Code": "AccessDenied"}, "ResponseMetadata": {"HTTPStatusCode": 403}}, "GetObject")
    s3.cuts = [(10, refused)]
    raw = cm_media_direct.RangeReader(store.backend(), KEY, MIB)
    with pytest.raises(ClientError):
        raw.readinto(bytearray(MIB))
    assert raw.requests == 1


# --------------------------------------------------------------------------- YouTube

@pytest.mark.asyncio
async def test_youtube_upload_reads_8_mib_ranges_and_resumes_at_the_confirmed_byte(s3, monkeypatch):
    size = 2 * yt.CHUNK_SIZE + 12_345
    data = os.urandom(size)
    s3.objects[KEY] = data
    confirmed = yt.CHUNK_SIZE + 3 * yt.CHUNK_UNIT
    google = ResumableYouTube(size, fail_put=2, keep=confirmed - yt.CHUNK_SIZE)
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(google.handler))
    monkeypatch.setattr(yt, "CHUNK_RETRY_DELAYS", (0, 0, 0))

    with cm_media_direct.open_media(store.stored_path(KEY)) as f:
        video = await yt.upload_file(YT_SESSION, f, size, "video/mp4")

    assert video["id"] == "vidS3" and bytes(google.data) == data
    assert yt.CHUNK_SIZE == 8 * MIB
    assert google.puts == [(0, yt.CHUNK_SIZE), (yt.CHUNK_SIZE, yt.CHUNK_SIZE), (confirmed, size - confirmed)]
    assert s3.ranges == [(0, yt.CHUNK_SIZE - 1), (yt.CHUNK_SIZE, 2 * yt.CHUNK_SIZE - 1), (confirmed, size - 1)]
    assert _nothing_on_disk()


@pytest.mark.asyncio
async def test_youtube_upload_of_a_local_file_reads_it_directly(s3, monkeypatch, tmp_path):
    data = os.urandom(5000)
    local = tmp_path / "ancienne.mp4"
    local.write_bytes(data)
    google = ResumableYouTube(len(data), fail_put=1, keep=2048)
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(google.handler))
    monkeypatch.setattr(yt, "CHUNK_RETRY_DELAYS", (0, 0, 0))
    video = await yt.upload_file(YT_SESSION, str(local), len(data), "video/mp4", chunk_size=4096)
    assert video["id"] == "vidS3" and bytes(google.data) == data
    assert google.puts == [(0, 4096), (2048, len(data) - 2048)] and s3.ranges == []


async def _cm_post(db, size: int, mime: str = "video/mp4") -> tuple[User, CmPost]:
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Clair de lune", kind=POST_KIND_VIDEO, status=POST_READY,
                  media_path=store.stored_path(KEY), mime_type=mime, file_name="clip.mp4", video_size=size,
                  duration_sec=600)
    db.add(post)
    await db.flush()
    return u, post


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_job_sends_the_stored_video_without_a_temporary_file(pg_session, s3, monkeypatch):
    size = yt.CHUNK_SIZE + 1000
    data = os.urandom(size)
    s3.objects[KEY] = data
    google = ResumableYouTube(size)
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(google.handler))
    u, post = await _cm_post(pg_session, size)
    acc = YouTubeAccount(owner_user_id=u.id, connected_by_user_id=u.id, channel_id="UC123", title="Ghost Hands",
                         scopes=yt.SCOPE_UPLOAD, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50))
    pg_session.add(acc)
    await pg_session.flush()
    yp = YouTubePost(owner_user_id=u.id, youtube_account_id=acc.id, user_id=u.id, title="Clair de lune",
                     privacy_status="private", file_name="clip.mp4", mime_type="video/mp4", video_size=size,
                     received_bytes=size, duration_sec=600, status=yt_models.POST_QUEUED)
    pg_session.add(yp)
    await pg_session.flush()
    pg_session.add(CmTarget(post_id=post.id, platform="youtube", account_id=acc.id, scheduled_at=utcnow(),
                            options={}, youtube_post_id=yp.id))
    await pg_session.commit()

    assert await youtube_jobs.process_post(pg_session, yp) is True
    assert yp.status == yt_models.POST_PROCESSING and yp.video_id == "vidS3" and yp.tmp_path is None
    assert bytes(google.data) == data and google.puts == [(0, yt.CHUNK_SIZE), (yt.CHUNK_SIZE, 1000)]
    assert s3.ranges == [(0, yt.CHUNK_SIZE - 1), (yt.CHUNK_SIZE, size - 1)]
    assert _nothing_on_disk()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_job_fails_cleanly_when_the_stored_video_is_gone(pg_session, s3, monkeypatch):
    google = ResumableYouTube(1000)
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(google.handler))
    u, post = await _cm_post(pg_session, 1000)
    acc = YouTubeAccount(owner_user_id=u.id, connected_by_user_id=u.id, channel_id="UC123", title="Ghost Hands",
                         scopes=yt.SCOPE_UPLOAD, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50))
    pg_session.add(acc)
    await pg_session.flush()
    yp = YouTubePost(owner_user_id=u.id, youtube_account_id=acc.id, user_id=u.id, title="Clair de lune",
                     privacy_status="private", mime_type="video/mp4", video_size=1000, received_bytes=1000,
                     status=yt_models.POST_QUEUED)
    pg_session.add(yp)
    await pg_session.flush()
    pg_session.add(CmTarget(post_id=post.id, platform="youtube", account_id=acc.id, scheduled_at=utcnow(),
                            options={}, youtube_post_id=yp.id))
    await pg_session.commit()

    await youtube_jobs.process_post(pg_session, yp)
    assert yp.status == yt_models.POST_FAILED and yp.fail_reason == "media_missing"
    assert google.puts == [] and _nothing_on_disk()


# --------------------------------------------------------------------------- TikTok

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tiktok_job_sends_the_stored_video_in_conform_chunks(pg_session, s3, monkeypatch):
    size = 70 * MB + 5
    data = os.urandom(size)
    s3.objects[KEY] = data
    received: list[tuple[str, bytes]] = []
    inits: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "upload.tiktok.test":
            received.append((req.headers["Content-Range"], req.content))
            end, total = req.headers["Content-Range"].split(" ")[1].split("-")[1].split("/")
            return httpx.Response(201 if int(end) + 1 == int(total) else 206)
        assert req.url.path == "/v2/post/publish/video/init/", req.url
        inits.append(json.loads(req.content))
        return httpx.Response(200, json={"data": {"publish_id": "v_pub_file~1", "upload_url": TT_UPLOAD},
                                         "error": {"code": "ok", "message": "", "log_id": "L"}})
    monkeypatch.setattr(tt, "_transport", httpx.MockTransport(handler))
    u, post = await _cm_post(pg_session, size)
    now = utcnow()
    acc = TikTokAccount(owner_user_id=u.id, connected_by_user_id=u.id, open_id="oid-1", display_name="studio.demo",
                        scopes="user.info.basic,video.upload,video.publish", access_token_enc=encrypt_secret("act.1"),
                        refresh_token_enc=encrypt_secret("rft.1"), access_token_expires_at=now + timedelta(hours=10),
                        refresh_token_expires_at=now + timedelta(days=300))
    pg_session.add(acc)
    await pg_session.flush()
    tp = TikTokPost(owner_user_id=u.id, tiktok_account_id=acc.id, user_id=u.id, mode="direct",
                    privacy_level="SELF_ONLY", disable_comment=True, disable_duet=True, disable_stitch=True,
                    brand_organic=False, brand_content=False, video_size=size, received_bytes=size,
                    mime_type="video/mp4", status=tk_models.POST_QUEUED)
    pg_session.add(tp)
    await pg_session.flush()
    pg_session.add(CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=now, options={},
                            tiktok_post_id=tp.id))
    await pg_session.commit()

    await tiktok_jobs.process_post(pg_session, tp)

    info = inits[0]["source_info"]
    assert info == {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": 10 * MB, "total_chunk_count": 7}
    bounds = [(i * 10 * MB, size - 1 if i == 6 else (i + 1) * 10 * MB - 1) for i in range(7)]
    assert [r for r, _ in received] == [f"bytes {a}-{b}/{size}" for a, b in bounds]
    assert all(tt.MIN_CHUNK <= len(c) <= tt.MAX_CHUNK for _, c in received[:-1])
    assert len(received[-1][1]) <= tt.MAX_LAST_CHUNK
    assert b"".join(c for _, c in received) == data
    assert tp.status == tk_models.POST_PROCESSING and tp.tmp_path is None
    assert max(s3.sizes()) <= max(len(c) for _, c in received) and sum(s3.sizes()) <= size + 256 * 1024
    assert _nothing_on_disk()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tiktok_job_fails_cleanly_when_the_stored_video_is_gone(pg_session, s3, monkeypatch, caplog):
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        return httpx.Response(500)
    monkeypatch.setattr(tt, "_transport", httpx.MockTransport(handler))
    u, post = await _cm_post(pg_session, 1000)
    now = utcnow()
    acc = TikTokAccount(owner_user_id=u.id, connected_by_user_id=u.id, open_id="oid-1", display_name="studio.demo",
                        scopes="user.info.basic,video.upload,video.publish", access_token_enc=encrypt_secret("act.1"),
                        refresh_token_enc=encrypt_secret("rft.1"), access_token_expires_at=now + timedelta(hours=10),
                        refresh_token_expires_at=now + timedelta(days=300))
    pg_session.add(acc)
    await pg_session.flush()
    tp = TikTokPost(owner_user_id=u.id, tiktok_account_id=acc.id, user_id=u.id, mode="direct",
                    privacy_level="SELF_ONLY", disable_comment=True, disable_duet=True, disable_stitch=True,
                    brand_organic=False, brand_content=False, video_size=1000, received_bytes=1000,
                    mime_type="video/mp4", status=tk_models.POST_QUEUED)
    pg_session.add(tp)
    await pg_session.flush()
    pg_session.add(CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=now, options={},
                            tiktok_post_id=tp.id))
    await pg_session.commit()

    await tiktok_jobs.process_post(pg_session, tp)

    assert tp.status == tk_models.POST_FAILED and tp.fail_reason == "media_missing"
    assert tp.error_message == "La vidéo n'est plus disponible : recréez la publication."
    assert tp.publish_id is None and calls == []
    assert "Traceback" not in caplog.text and not [r for r in caplog.records if r.levelname == "ERROR"]
    assert _nothing_on_disk()


# --------------------------------------------------------------------------- LinkedIn

def _linkedin(monkeypatch, size: int, cuts: list[int]) -> dict:
    """LinkedIn simulé : initializeUpload rend une part par intervalle de `cuts`, PUT notés, finalizeUpload gardé."""
    seen: dict = {"parts": {}, "init": None, "final": None}
    bounds = list(zip([0, *cuts], [c - 1 for c in cuts] + [size - 1]))

    def handler(req: httpx.Request) -> httpx.Response:
        body = req.read()
        if req.url.path == "/rest/videos" and req.url.params.get("action") == "initializeUpload":
            seen["init"] = json.loads(body)
            return httpx.Response(200, json={"value": {"video": "urn:li:video:9", "uploadToken": "tok",
                                                       "uploadInstructions": [
                {"uploadUrl": f"https://www.linkedin.com/dms-uploads/v/part-{i}", "firstByte": a, "lastByte": b}
                for i, (a, b) in enumerate(bounds)]}})
        if req.url.path.startswith("/dms-uploads/v/part-"):
            seen["parts"][req.url.path] = body
            return httpx.Response(200, headers={"ETag": f"etag-{req.url.path[-1]}"})
        assert req.url.params.get("action") == "finalizeUpload", req.url
        seen["final"] = json.loads(body)
        return httpx.Response(200, json={})
    monkeypatch.setattr(li, "_transport", httpx.MockTransport(handler))
    seen["bounds"] = bounds
    return seen


@pytest.mark.asyncio
async def test_linkedin_video_sent_from_the_store_part_by_part(s3, monkeypatch):
    size = 9 * MIB + 777
    data = os.urandom(size)
    s3.objects[KEY] = data
    seen = _linkedin(monkeypatch, size, [4 * MIB, 8 * MIB])
    t = SimpleNamespace(options={}, ig_container_id=None)
    post = SimpleNamespace(kind=POST_KIND_VIDEO, media_path=store.stored_path(KEY))

    content = await linkedin_adapter._content(t, post, "AQX-token", "urn:li:person:abc")

    assert t.ig_container_id == "urn:li:video:9" and content == li.media_content("urn:li:video:9")
    assert seen["init"]["initializeUploadRequest"]["fileSizeBytes"] == size
    assert [seen["parts"][f"/dms-uploads/v/part-{i}"] for i in range(3)] == [data[a:b + 1] for a, b in seen["bounds"]]
    assert seen["final"]["finalizeUploadRequest"]["uploadedPartIds"] == ["etag-0", "etag-1", "etag-2"]
    assert max(s3.sizes()) <= li.READ_BLOCK and sum(s3.sizes()) <= size + 256 * 1024
    assert _nothing_on_disk()


@pytest.mark.asyncio
async def test_linkedin_video_sent_again_after_a_failed_part_rereads_every_part(s3, monkeypatch):
    size = 9 * MIB + 777
    data = os.urandom(size)
    s3.objects[KEY] = data
    seen = _linkedin(monkeypatch, size, [4 * MIB, 8 * MIB])
    transport = li._transport
    failed: list[bytes] = []

    async def part_1_fails_once(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/dms-uploads/v/part-1" and not failed:
            failed.append(await req.aread())
            return httpx.Response(503)
        return await transport.handle_async_request(req)
    monkeypatch.setattr(li, "_transport", httpx.MockTransport(part_1_fails_once))
    t = SimpleNamespace(options={}, ig_container_id=None)
    post = SimpleNamespace(kind=POST_KIND_VIDEO, media_path=store.stored_path(KEY))

    with pytest.raises(li.LinkedInError) as e:
        await linkedin_adapter._content(t, post, "AQX-token", "urn:li:person:abc")
    assert e.value.transient and t.ig_container_id is None
    await linkedin_adapter._content(t, post, "AQX-token", "urn:li:person:abc")

    a, b = seen["bounds"][1]
    assert failed == [data[a:b + 1]]
    assert [seen["parts"][f"/dms-uploads/v/part-{i}"] for i in range(3)] == [data[a:b + 1] for a, b in seen["bounds"]]
    assert t.ig_container_id == "urn:li:video:9"


@pytest.mark.asyncio
async def test_linkedin_video_of_a_local_file_is_read_directly(s3, monkeypatch, tmp_path):
    data = os.urandom(3000)
    local = tmp_path / "ancienne.mp4"
    local.write_bytes(data)
    seen = _linkedin(monkeypatch, len(data), [1000])
    t = SimpleNamespace(options={}, ig_container_id=None)
    post = SimpleNamespace(kind=POST_KIND_VIDEO, media_path=str(local))
    await linkedin_adapter._content(t, post, "AQX-token", "urn:li:person:abc")
    assert seen["parts"] == {"/dms-uploads/v/part-0": data[:1000], "/dms-uploads/v/part-1": data[1000:]}
    assert s3.ranges == []
