"""Liens d'envoi signés d'une publication (POST /posts/{id}/upload-links, PUT /uploads/…) : morceaux et couverture
envoyés sans session puis programmés par submit ; refus (taille, ordre, signature fausse, expirée, d'une autre
publication, d'une autre cible ou d'un lien /dl/, publication sortie de réception) sans écriture ; personne qui ne
peut plus utiliser le MCP ; refus avant transfert de POST /posts ; fichier refusé au submit ; carrousel, image et
story. Aucune signature dans les journaux. Vraie base jetable ; plateformes simulées, jamais appelées."""
import io
import logging
import struct
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import pytest_asyncio
from PIL import Image

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import _without_params, app
from src.models.cm import POST_CANCELLED, POST_READY, T_DRAFT, T_FAILED, T_SCHEDULED, CmPost, CmTarget, InstagramAccount
from src.models.tiktok import TikTokAccount
from src.models.user import User
from src.models.youtube import YouTubeAccount
from src.cm.apps.content.post_files import router as cm_post_files_router
from src.services import cm_ai_connections, cm_jobs
from src.cm.core import features as cm_features
from src.cm.apps.content.post_uploads import service as cm_post_upload
from src.services import cm_service as cm
from src.services import instagram_service as ig
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret

PART = 1024
BASE = "https://cm.chapote.test"


def _mp4(duration_ms: int = 20_000) -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_ms) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


def _image(fmt: str, color=(200, 30, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 80), color).save(buf, fmt)
    return buf.getvalue()


@pytest_asyncio.fixture
async def env(pg_session, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", BASE)
    for name, value in (("INSTAGRAM_CLIENT_ID", "990001"), ("INSTAGRAM_CLIENT_SECRET", "ig-secret"),
                        ("TIKTOK_CLIENT_KEY", "ck_test"), ("TIKTOK_CLIENT_SECRET", "cs_test"),
                        ("YOUTUBE_CLIENT_ID", "cid.apps.googleusercontent.com"),
                        ("YOUTUBE_CLIENT_SECRET", "GOCSPX-test")):
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(cm, "PART_SIZE", PART)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    calls: list[str] = []

    def platform(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url.host))
        return httpx.Response(500)
    for module in (ig, tt, yt):
        monkeypatch.setattr(module, "_transport", httpx.MockTransport(platform))
    await cm_ai_connections.set_global(pg_session, True, None, None)

    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    try:
        yield calls
    finally:
        app.dependency_overrides.pop(get_db, None)
        cm_ai_connections.clear_global_cache()
    assert calls == []


def _http(user: User | None = None) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _user(db, email: str = "a@t.dev", mcp: bool = True) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, email_verified=True)
    db.add(u)
    await db.commit()
    await cm_features.set_mcp_access(db, u.id, mcp, None)
    return u


async def _instagram(db, owner: User) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id, mode="api", ig_user_id=f"1784{owner.id:013d}",
                           username=f"ig{owner.id}", scopes=ig.SCOPES, access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.commit()
    return acc


async def _tiktok(db, owner: User) -> TikTokAccount:
    now = utcnow()
    acc = TikTokAccount(owner_user_id=owner.id, connected_by_user_id=owner.id, open_id=f"oid-{owner.id}",
                        display_name="studio.demo", scopes=tt.SCOPES, access_token_enc=encrypt_secret("act.1"),
                        refresh_token_enc=encrypt_secret("rft.1"), access_token_expires_at=now + timedelta(hours=10),
                        refresh_token_expires_at=now + timedelta(days=300))
    db.add(acc)
    await db.commit()
    return acc


async def _youtube(db, owner: User) -> YouTubeAccount:
    acc = YouTubeAccount(owner_user_id=owner.id, connected_by_user_id=owner.id, channel_id=f"UC{owner.id}",
                         title="Ghost Hands", scopes=yt.SCOPES, access_token_enc=encrypt_secret("ya29.1"),
                         refresh_token_enc=encrypt_secret("1//rt"),
                         access_token_expires_at=utcnow() + timedelta(minutes=50))
    db.add(acc)
    await db.commit()
    return acc


def _ig_target(acc_id: int, when: str | None = None) -> dict:
    return {"platform": "instagram", "account_id": acc_id, "scheduled_at": when,
            "options": {"caption": "Légende Instagram #piano"}}


async def _create(h, targets: list[dict], data: bytes, **body) -> int:
    r = await h.post("/api/cm/posts", json={"title": "Clair de lune", "file_name": "clip.mp4",
                                            "video_size": len(data), "targets": targets, **body})
    assert r.status_code == 200, r.text
    return r.json()["post_id"]


async def _links(h, pid: int) -> dict:
    r = await h.post(f"/api/cm/posts/{pid}/upload-links")
    assert r.status_code == 200, r.text
    return r.json()


async def _put_parts(parts_url: str, data: bytes) -> list[int]:
    received = []
    async with _http() as anon:
        for i in range(0, len(data), PART):
            r = await anon.put(parts_url.replace("{index}", str(i // PART)), content=data[i:i + PART])
            assert r.status_code == 200, r.text
            received.append(r.json()["received_bytes"])
    return received


def _query(url: str) -> dict:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def _with(url: str, **params) -> str:
    q = {**_query(url), **{k: str(v) for k, v in params.items()}}
    return url.split("?")[0] + "?" + "&".join(f"{k}={v}" for k, v in q.items())


async def _fresh(db, pid: int) -> CmPost:
    return await db.get(CmPost, pid, populate_existing=True)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_video_sent_by_signed_links_then_scheduled_on_three_accounts(pg_session, env, caplog):
    caplog.set_level(logging.DEBUG)
    u = await _user(pg_session)
    ig_acc, tt_acc, yt_acc = await _instagram(pg_session, u), await _tiktok(pg_session, u), await _youtube(pg_session, u)
    when = (utcnow() + timedelta(days=1)).replace(microsecond=0).isoformat() + "Z"
    data = _mp4()
    targets = [_ig_target(ig_acc.id, when),
               {"platform": "tiktok", "account_id": tt_acc.id, "scheduled_at": when,
                "options": {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True,
                            "title": "Titre TikTok #piano"}},
               {"platform": "youtube", "account_id": yt_acc.id, "scheduled_at": when,
                "options": {"privacy_status": "public", "made_for_kids": False, "title": "Titre YouTube",
                            "description": "Description YouTube", "tags": ["piano", "debussy"]}}]
    async with _http(u) as h:
        pid = await _create(h, targets, data)
        links = await _links(h, pid)
        assert links["post_id"] == pid and links["part_size"] == PART
        assert links["part_count"] == -(-len(data) // PART) and links["items"] is None
        assert "{index}" in links["parts_url"] and links["parts_url"].startswith(f"{BASE}/api/cm/uploads/{pid}/main/")
        assert links["cover_url"].startswith(f"{BASE}/api/cm/uploads/{pid}/cover?")
        expires = datetime.fromisoformat(links["expires_at"].rstrip("Z"))
        assert utcnow() + timedelta(minutes=119) <= expires <= utcnow() + timedelta(hours=2)
        statuses = {t.status for t in (await pg_session.execute(
            CmTarget.__table__.select().where(CmTarget.post_id == pid))).all()}
        assert statuses == {T_DRAFT}

        received = await _put_parts(links["parts_url"], data)
        assert received[-1] == len(data) and received == sorted(received)
        assert (await h.get(f"/api/cm/posts/{pid}")).json()["received_bytes"] == len(data)
        async with _http() as anon:
            r = await anon.put(links["cover_url"], content=_image("JPEG"))
        assert r.status_code == 200 and r.json() == {"ok": True, "size": len(_image("JPEG"))}

        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 200, r.text
        post = r.json()
        assert post["status"] == POST_READY and post["has_cover"] is True
        by = {t["platform"]: t for t in post["targets"]}
        assert {t["status"] for t in by.values()} == {T_SCHEDULED}
        assert all(t["scheduled_at"].startswith(when[:16]) for t in by.values())
        assert by["instagram"]["options"]["caption"] == "Légende Instagram #piano"
        assert by["tiktok"]["options"]["title"] == "Titre TikTok #piano"
        assert (by["youtube"]["options"]["title"], by["youtube"]["options"]["description"],
                by["youtube"]["options"]["tags"]) == ("Titre YouTube", "Description YouTube", ["piano", "debussy"])
        assert {t["platform"] for t in (await h.get(f"/api/cm/posts/{pid}")).json()["targets"]} == set(by)
    stored = await _fresh(pg_session, pid)
    assert stored.media_path and not stored.media_path.endswith(".part")
    for url in (links["parts_url"], links["cover_url"]):
        sig = _query(url)["sig"]
        assert sig not in caplog.text
        assert sig not in _without_params(urlparse(url).path + "?" + urlparse(url).query)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_signed_part_refusals_write_nothing(pg_session, env):
    u = await _user(pg_session)
    acc = await _instagram(pg_session, u)
    data = _mp4()
    async with _http(u) as h:
        pid = await _create(h, [_ig_target(acc.id)], data)
        other = await _create(h, [_ig_target(acc.id)], data)
        links, other_links = await _links(h, pid), await _links(h, other)
    url = links["parts_url"]
    q = _query(url)
    path = (await _fresh(pg_session, pid)).media_path
    async with _http() as anon:
        assert (await anon.put(url.replace("{index}", "0"), content=data[:PART - 1])).status_code == 400
        r = await anon.put(url.replace("{index}", "1"), content=data[PART:2 * PART])
        assert r.status_code == 409
        assert (await anon.put(url.replace("{index}", "99"), content=b"x")).status_code == 400

        exp = int(q["exp"])
        dl_sig = cm_post_files_router._sign_download(pid, "video", exp)
        forged = {
            "altérée": _with(url, sig=("0" if q["sig"][0] != "0" else "1") + q["sig"][1:]),
            "autre personne": _with(url, uid=int(q["uid"]) + 1),
            "autre expiration": _with(url, exp=exp + 60),
            "expirée": _with(url, exp=exp - 3 * 3600,
                             sig=cm_post_upload.sign(u.id, pid, "main", exp - 3 * 3600)),
            "autre publication": _with(url, sig=_query(other_links["parts_url"])["sig"]),
            "lien /dl/": _with(url, sig=dl_sig),
            "signature de couverture": url.replace("/main/", "/cover/").split("?")[0] + "?" +
                                       urlparse(links["cover_url"]).query,
            "cible inconnue": url.replace("/main/", "/item-0/"),
        }
        for label, bad in forged.items():
            r = await anon.put(bad.replace("{index}", "0"), content=data[:PART])
            assert r.status_code == 403, label
            assert r.json()["detail"]["code"] == "upload_link_invalid", label
        bad_cover = _with(links["cover_url"], sig=_query(url)["sig"])
        assert (await anon.put(bad_cover, content=_image("JPEG"))).status_code == 403
        up_sig = q["sig"]
        assert (await anon.get(f"/api/cm/dl/{pid}/video/{exp}/{up_sig[:40]}")).status_code == 404
    post = await _fresh(pg_session, pid)
    assert post.received_bytes == 0 and post.cover_path is None
    with open(path, "rb") as f:
        assert f.read() == b""

    async with _http(u) as h:
        assert (await h.delete(f"/api/cm/posts/{pid}")).status_code == 200
    async with _http() as anon:
        r = await anon.put(url.replace("{index}", "0"), content=data[:PART])
        assert r.status_code == 409, r.text
        assert (await anon.put(links["cover_url"], content=_image("JPEG"))).status_code == 409


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_out_of_receiving_refuses_parts(pg_session, env):
    u = await _user(pg_session)
    acc = await _instagram(pg_session, u)
    data = _mp4()
    async with _http(u) as h:
        pid = await _create(h, [_ig_target(acc.id)], data)
        links = await _links(h, pid)
        await _put_parts(links["parts_url"], data)
        assert (await h.post(f"/api/cm/posts/{pid}/submit")).status_code == 200
        again = await _links(h, pid)
    assert again["parts_url"] is None and again["cover_url"]
    async with _http() as anon:
        r = await anon.put(links["parts_url"].replace("{index}", "0"), content=data[:PART])
        assert r.status_code == 409
        assert r.json()["detail"] == cm_post_upload.NOT_WAITING_VIDEO
        assert (await anon.put(again["cover_url"], content=_image("PNG"))).status_code == 200
    assert (await _fresh(pg_session, pid)).cover_path


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_links_follow_the_persons_mcp_access(pg_session, env):
    u = await _user(pg_session)
    off = await _user(pg_session, "off@t.dev", mcp=False)
    acc, off_acc = await _instagram(pg_session, u), await _instagram(pg_session, off)
    data = _mp4()
    async with _http(off) as h:
        pid_off = await _create(h, [_ig_target(off_acc.id)], data)
        r = await h.post(f"/api/cm/posts/{pid_off}/upload-links")
    assert r.status_code == 403 and r.json()["detail"]["code"] == cm_ai_connections.MCP_OFF
    async with _http(u) as h:
        pid = await _create(h, [_ig_target(acc.id)], data)
        links = await _links(h, pid)
    first = links["parts_url"].replace("{index}", "0")

    await cm_features.set_mcp_access(pg_session, u.id, False, None)
    async with _http() as anon:
        r = await anon.put(first, content=data[:PART])
    assert r.status_code == 403 and r.json()["detail"]["code"] == cm_ai_connections.MCP_OFF

    await cm_features.set_mcp_access(pg_session, u.id, True, None)
    u.is_active = False
    await pg_session.commit()
    async with _http() as anon:
        r = await anon.put(first, content=data[:PART])
    assert r.status_code == 403 and r.json()["detail"]["code"] == cm_ai_connections.INACTIVE

    u.is_active = True
    await pg_session.commit()
    await cm_ai_connections.set_global(pg_session, False, None, None)
    async with _http() as anon:
        r = await anon.put(first, content=data[:PART])
    assert r.status_code == 403 and r.json()["detail"]["code"] == cm_ai_connections.GLOBAL_OFF
    assert (await _fresh(pg_session, pid)).received_bytes == 0

    await cm_ai_connections.set_global(pg_session, True, None, None)
    async with _http() as anon:
        assert (await anon.put(first, content=data[:PART])).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_link_of_a_post_the_person_can_no_longer_edit(pg_session, env):
    u, intruder = await _user(pg_session), await _user(pg_session, "b@t.dev")
    acc = await _instagram(pg_session, u)
    async with _http(u) as h:
        pid = await _create(h, [_ig_target(acc.id)], _mp4())
    async with _http(intruder) as h:
        assert (await h.post(f"/api/cm/posts/{pid}/upload-links")).status_code == 404
    exp = int((utcnow() + timedelta(hours=1)).timestamp())
    forged = (f"/api/cm/uploads/{pid}/main/parts/0?uid={intruder.id}&exp={exp}"
              f"&sig={cm_post_upload.sign(intruder.id, pid, 'main', exp)}")
    async with _http() as anon:
        assert (await anon.put(forged, content=_mp4()[:PART])).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refusals_before_transfer_are_unchanged(pg_session, env, monkeypatch):
    u = await _user(pg_session)
    acc = await _instagram(pg_session, u)
    monkeypatch.setattr(settings, "CM_MAX_UPLOAD_MB", 1)
    async with _http(u) as h:
        r = await h.post("/api/cm/posts", json={"title": "Gros", "file_name": "g.mp4", "video_size": 2 * 1024 * 1024,
                                                "targets": [_ig_target(acc.id)]})
        assert r.status_code == 413, r.text
        for _ in range(3):
            await _create(h, [_ig_target(acc.id)], _mp4())
        r = await h.post("/api/cm/posts", json={"title": "Quatrième", "file_name": "q.mp4", "video_size": 5000,
                                                "targets": [_ig_target(acc.id)]})
        assert r.status_code == 429, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_file_cancels_the_post(pg_session, env):
    u = await _user(pg_session)
    acc = await _instagram(pg_session, u)
    data = b"pas une video" * 200
    async with _http(u) as h:
        pid = await _create(h, [_ig_target(acc.id)], data)
        await _put_parts((await _links(h, pid))["parts_url"], data)
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 400, r.text
        message = r.json()["detail"]
    post = await _fresh(pg_session, pid)
    assert post.status == POST_CANCELLED
    t = (await pg_session.execute(CmTarget.__table__.select().where(CmTarget.post_id == pid))).one()
    assert t.status == T_FAILED and t.error_message == message


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cover_must_be_a_small_jpeg_or_png(pg_session, env, monkeypatch):
    u = await _user(pg_session)
    acc = await _instagram(pg_session, u)
    async with _http(u) as h:
        pid = await _create(h, [_ig_target(acc.id)], _mp4())
        cover = (await _links(h, pid))["cover_url"]
    monkeypatch.setattr(cm, "COVER_MAX_BYTES", 2000)
    async with _http() as anon:
        assert (await anon.put(cover, content=_image("GIF"))).status_code == 400
        big = _image("PNG") + b"\x00" * 2000
        assert (await anon.put(cover, content=big)).status_code == 400
        assert (await _fresh(pg_session, pid)).cover_path is None
        assert (await anon.put(cover, content=_image("PNG"))).status_code == 200
    async with _http(u) as h:
        assert (await h.get(f"/api/cm/posts/{pid}")).json()["has_cover"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_carousel_image_and_story_by_signed_links(pg_session, env):
    u = await _user(pg_session)
    acc = await _instagram(pg_session, u)
    files = [_image("JPEG"), _image("JPEG", (0, 90, 200)), _mp4()]
    async with _http(u) as h:
        r = await h.post("/api/cm/posts", json={
            "title": "Diapos", "kind": "carousel", "targets": [_ig_target(acc.id)],
            "items": [{"file_name": f"e{i}", "size": len(d)} for i, d in enumerate(files)]})
        assert r.status_code == 200, r.text
        pid = r.json()["post_id"]
        links = await _links(h, pid)
        assert links["parts_url"] is None and [it["index"] for it in links["items"]] == [0, 1, 2]
        for it, data in zip(links["items"], files):
            assert it["part_count"] == -(-len(data) // PART)
            assert (await _put_parts(it["parts_url"], data))[-1] == len(data)
        assert (await h.get(f"/api/cm/posts/{pid}")).json()["received_bytes"] == sum(map(len, files))
        async with _http() as anon:
            r = await anon.put(links["items"][0]["parts_url"].replace("{index}", "0"), content=files[0])
            assert r.status_code == 200
            swapped = links["items"][0]["parts_url"].replace("/item-0/", "/item-1/")
            assert (await anon.put(swapped.replace("{index}", "0"), content=files[1])).status_code == 403
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 200, r.text
        assert r.json()["status"] == POST_READY and r.json()["item_count"] == 3

        for kind, data in (("image", _image("JPEG")), ("story", _image("JPEG")), ("story", _mp4(10_000))):
            pid = await _create(h, [_ig_target(acc.id)], data, kind=kind)
            await _put_parts((await _links(h, pid))["parts_url"], data)
            r = await h.post(f"/api/cm/posts/{pid}/submit")
            assert r.status_code == 200, (kind, r.text)
            assert r.json()["status"] == POST_READY and r.json()["kind"] == kind
