"""Outils d'envoi du MCP utilisateur (cm_user_mcp_media) : vidéo créée par l'outil, morceaux et couverture posés par
le client sur les liens rendus, puis validée et programmée sur trois réseaux avec leurs textes ; carrousel ; même
référence deux fois ; stockage plein sans rotation tant que la personne n'a pas donné les `candidate_ids` ; fichier
refusé à la validation ; publication depuis une adresse (téléchargement joué par la vraie tâche, sans lien de
morceaux) et adresses refusées sans connexion ; couverture depuis une adresse ; consentement en lecture seule et
nature fermée au canal mcp ; journal sans adresse ni signature.

Vraie base jetable (real_db) ; plateformes, résolution DNS et serveur de fichiers simulés, aucun réseau réel."""
import asyncio
import io
import json
import logging
import secrets
import socket
import struct
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import pytest_asyncio
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.main import app
from src.models.cm import (POST_CANCELLED, POST_READY, POST_RECEIVING, T_DRAFT, T_FAILED, T_SCHEDULED, CmPost,
                           InstagramAccount)
from src.models.emails import McpAuditLog
from src.models.tiktok import TikTokAccount
from src.models.user import User
from src.models.youtube import YouTubeAccount
from src.services import cm_ai_connections, cm_jobs, cm_media_quota, cm_user_mcp, mcp_oauth, rate_limit
from src.cm.core import features as cm_features
from src.cm.apps.content.posts import receive
from src.services import cm_service as cm
from src.services import instagram_service as ig
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret

BASE = "https://cm.chapote.fr"
P = "/api/cm/user-mcp"
CLAUDE = "https://claude.ai/api/mcp/auth_callback"
ALL_SCOPES = "content:read content:write community:read community:write"
LIMITERS = ("cm_user_mcp_limiter", "cm_user_mcp_anon_limiter")
PART = 1024
HOST = "media.example.test"
FILE_URL = f"https://{HOST}/dossier/clip.mp4?jeton=secret-du-lien"
COVER_URL = f"https://{HOST}/images/cover.jpg?jeton=secret-image"
PUBLIC_IP = "93.184.216.34"
MEDIA_TOOLS = {"content_create_media_post", "content_upload_links", "content_set_cover", "content_submit_post"}
_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _mp4() -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, 20_000) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


def _image(fmt: str, color=(200, 30, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 80), color).save(buf, fmt)
    return buf.getvalue()


class Server:
    """Serveur de fichiers simulé : `reply` (statut, en-têtes, corps) à chaque requête vers HOST, résolu en une IP
    publique. Les clients httpx créés avec leur propre transport (pont du MCP, client du test) le gardent."""

    def __init__(self, monkeypatch, reply):
        self.reply, self.requests = reply, []
        monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: _REAL_ASYNC_CLIENT(
            *a, **{"transport": httpx.MockTransport(self.handle), **k}))
        loop = asyncio.get_running_loop()
        real = loop.getaddrinfo

        async def getaddrinfo(host, port, *a, **k):
            if host != HOST:
                return await real(host, port, *a, **k)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_IP, 0))]
        monkeypatch.setattr(loop, "getaddrinfo", getaddrinfo)

    async def handle(self, request):
        self.requests.append(request)
        status, headers, body = self.reply

        async def stream():
            yield body
        return httpx.Response(status, headers={"content-length": str(len(body)), **headers}, content=stream())


@pytest_asyncio.fixture
async def env(pg_engine, pg_session, monkeypatch, tmp_path):
    await cm_ai_connections.set_global(pg_session, True, None, None)
    monkeypatch.setattr(settings, "CM_URL", BASE)
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    for name, value in (("INSTAGRAM_CLIENT_ID", "990001"), ("INSTAGRAM_CLIENT_SECRET", "ig-secret"),
                        ("TIKTOK_CLIENT_KEY", "ck_test"), ("TIKTOK_CLIENT_SECRET", "cs_test"),
                        ("YOUTUBE_CLIENT_ID", "cid.apps.googleusercontent.com"),
                        ("YOUTUBE_CLIENT_SECRET", "GOCSPX-test")):
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(cm, "PART_SIZE", PART)
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    platform_calls: list[str] = []

    def platform(req: httpx.Request) -> httpx.Response:
        platform_calls.append(str(req.url.host))
        return httpx.Response(500)
    for module in (ig, tt, yt):
        monkeypatch.setattr(module, "_transport", httpx.MockTransport(platform))
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(cm_user_mcp, "SessionFactory", factory)

    async def allow(key):
        return True
    for name in LIMITERS:
        monkeypatch.setattr(getattr(rate_limit, name), "check", allow)
    transfers: list[tuple] = []
    monkeypatch.setattr(receive, "start_direct", lambda *call: transfers.append(call))

    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    started, stop = asyncio.Event(), asyncio.Event()

    async def serve():
        async with cm_user_mcp.running():
            started.set()
            await stop.wait()
    task = asyncio.create_task(serve())
    await started.wait()
    try:
        yield {"db": pg_session, "factory": factory, "transfers": transfers}
    finally:
        stop.set()
        await task
        app.dependency_overrides.pop(get_db, None)
        cm_ai_connections.clear_global_cache()
    assert platform_calls == []


def http() -> httpx.AsyncClient:
    return _REAL_ASYNC_CLIENT(transport=httpx.ASGITransport(app=app), base_url=BASE)


async def _owner(db) -> tuple[User, InstagramAccount]:
    """Personne avec le MCP et son compte Instagram connecté."""
    u = User(email="a@t.dev", hashed_password="x", name="a", is_active=True, email_verified=True)
    db.add(u)
    await db.commit()
    await cm_features.set_mcp_access(db, u.id, True, None)
    acc = InstagramAccount(owner_user_id=u.id, mode="api", ig_user_id=f"1784{u.id:013d}", username=f"ig{u.id}",
                           scopes=ig.SCOPES, access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.commit()
    return u, acc


async def _token(db, user: User, scope: str = ALL_SCOPES) -> str:
    oauth = cm_ai_connections.APP
    client, _ = await oauth.register_client(db, {"client_name": "Claude", "redirect_uris": [CLAUDE]}, None)
    verifier = secrets.token_urlsafe(48)
    code = await oauth.create_code(db, client, user.id, CLAUDE, mcp_oauth.pkce_s256(verifier), scope, None)
    tokens = await oauth.exchange_code(db, client, code, CLAUDE, verifier, None)
    await db.commit()
    return tokens["access_token"]


async def rpc(c, token: str, method: str, params: Optional[dict] = None) -> httpx.Response:
    return await c.post(P, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"})


async def tool(c, token: str, name: str, **args) -> tuple[bool, object]:
    r = await rpc(c, token, "tools/call", {"name": name, "arguments": args})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    text = result["content"][0]["text"]
    return (False, text) if result.get("isError") else (True, json.loads(text))


async def ok(c, token: str, name: str, **args):
    done, data = await tool(c, token, name, **args)
    assert done, data
    return data


async def tool_names(c, token: str) -> set[str]:
    return {t["name"] for t in (await rpc(c, token, "tools/list")).json()["result"]["tools"]}


async def _tiktok_and_youtube(db, owner: User) -> tuple[TikTokAccount, YouTubeAccount]:
    now = utcnow()
    tiktok = TikTokAccount(owner_user_id=owner.id, connected_by_user_id=owner.id, open_id=f"oid-{owner.id}",
                           display_name="studio.demo", username="studio.demo", scopes=tt.SCOPES,
                           access_token_enc=encrypt_secret("act.1"), refresh_token_enc=encrypt_secret("rft.1"),
                           access_token_expires_at=now + timedelta(hours=10),
                           refresh_token_expires_at=now + timedelta(days=300))
    youtube = YouTubeAccount(owner_user_id=owner.id, connected_by_user_id=owner.id, channel_id=f"UC{owner.id}",
                             title="Ghost Hands", scopes=yt.SCOPES, access_token_enc=encrypt_secret("ya29.1"),
                             refresh_token_enc=encrypt_secret("1//rt"),
                             access_token_expires_at=now + timedelta(minutes=50))
    db.add_all([tiktok, youtube])
    await db.commit()
    return tiktok, youtube


def _when(days: float = 1) -> datetime:
    return (datetime.now(timezone.utc) + timedelta(days=days)).replace(microsecond=0)


def _ig(acc: InstagramAccount, when: Optional[datetime] = None) -> dict:
    return {"account": f"instagram:{acc.id}", "scheduled_at": when.isoformat() if when else None,
            "options": {"caption": "Légende Instagram #piano"}}


async def _put_parts(parts_url: str, data: bytes) -> list[int]:
    received = []
    async with http() as anon:
        for i in range(0, len(data), PART):
            r = await anon.put(parts_url.replace("{index}", str(i // PART)), content=data[i:i + PART])
            assert r.status_code == 200, r.text
            received.append(r.json()["received_bytes"])
    return received


async def _journal(db, tool_name: str) -> list[McpAuditLog]:
    return list((await db.execute(select(McpAuditLog).where(McpAuditLog.tool == tool_name)
                                  .order_by(McpAuditLog.id))).scalars().all())


def _journal_text(rows: list[McpAuditLog]) -> str:
    return " ".join(f"{r.object_ref} {r.error_code}" for r in rows)


def test_media_tools_annotations():
    tools = {t.name: t for t in cm_user_mcp.mcp._tool_manager.list_tools()}
    # (destructif : rotation acceptée, idempotent, monde ouvert)
    expected = {"content_create_media_post": (True, False, True), "content_upload_links": (False, True, False),
                "content_set_cover": (False, True, True), "content_submit_post": (False, False, True)}
    for name, hints in expected.items():
        spec, ann = cm_user_mcp.TOOLS[name], tools[name].annotations
        assert (spec.app, spec.level, ann.readOnlyHint) == ("content", "write", False), name
        assert (ann.destructiveHint, ann.idempotentHint, ann.openWorldHint) == hints, name
    schema = tools["content_create_media_post"].parameters["properties"]
    assert not {"user_id", "org_id", "owner", "space"} & set(schema)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_video_sent_by_the_agent_then_scheduled_on_three_networks(env, caplog):
    caplog.set_level(logging.DEBUG)
    db = env["db"]
    u, ig_acc = await _owner(db)
    tt_acc, yt_acc = await _tiktok_and_youtube(db, u)
    when = _when()
    data = _mp4()
    targets = [_ig(ig_acc, when),
               {"account": f"tiktok:{tt_acc.id}", "scheduled_at": when.isoformat(),
                "options": {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True,
                            "title": "Titre TikTok #piano"}},
               {"account": f"youtube:{yt_acc.id}", "scheduled_at": when.isoformat(),
                "options": {"privacy_status": "public", "made_for_kids": False, "title": "Titre YouTube",
                            "description": "Description YouTube", "tags": ["piano", "debussy"]}}]
    async with http() as c:
        at = await _token(db, u)
        links = await ok(c, at, "content_create_media_post", title="Clair de lune", targets=targets,
                         file={"name": "clip.mp4", "size": len(data)})
        pid = links["post_id"]
        assert links["part_size"] == PART and links["part_count"] == -(-len(data) // PART)
        assert links["items"] is None and "{index}" in links["parts_url"]
        assert links["parts_url"].startswith(f"{BASE}/api/cm/uploads/{pid}/main/")
        assert links["cover_url"].startswith(f"{BASE}/api/cm/uploads/{pid}/cover?")
        expires = datetime.fromisoformat(links["expires_at"].rstrip("Z"))
        assert utcnow() + timedelta(minutes=119) <= expires <= utcnow() + timedelta(hours=2)
        before = await ok(c, at, "content_get_post", post_id=pid)
        assert {t["status"] for t in before["targets"]} == {T_DRAFT}
        assert (before["status"], before["received_bytes"], before["video_size"]) == (POST_RECEIVING, 0, len(data))
        assert before["download"] is None

        assert (await _put_parts(links["parts_url"], data))[-1] == len(data)
        assert (await ok(c, at, "content_get_post", post_id=pid))["received_bytes"] == len(data)
        async with http() as anon:
            assert (await anon.put(links["cover_url"], content=_image("JPEG"))).status_code == 200

        post = await ok(c, at, "content_submit_post", post_id=pid)
        assert post["status"] == POST_READY and post["has_cover"] is True
        by = {t["account"].split(":")[0]: t for t in post["targets"]}
        assert {t["status"] for t in by.values()} == {T_SCHEDULED}
        assert all(datetime.fromisoformat(t["scheduled_at"].replace("Z", "+00:00")) == when for t in by.values())
        assert by["instagram"]["options"]["caption"] == "Légende Instagram #piano"
        assert by["tiktok"]["options"]["title"] == "Titre TikTok #piano"
        assert (by["youtube"]["options"]["title"], by["youtube"]["options"]["description"],
                by["youtube"]["options"]["tags"]) == ("Titre YouTube", "Description YouTube", ["piano", "debussy"])
        again = await ok(c, at, "content_upload_links", post_id=pid)
        assert again["parts_url"] is None and again["cover_url"]
    stored = await db.get(CmPost, pid, populate_existing=True)
    assert stored.media_path and not stored.media_path.endswith(".part")
    rows = [r for name in MEDIA_TOOLS for r in await _journal(db, name)]
    assert {(r.tool, r.status, r.object_ref) for r in rows} == {
        ("content_create_media_post", "ok", f"post:{pid}"), ("content_submit_post", "ok", f"post:{pid}"),
        ("content_upload_links", "ok", f"post:{pid}")}
    for url in (links["parts_url"], links["cover_url"]):
        sig = parse_qs(urlparse(url).query)["sig"][0]
        assert sig not in caplog.text and sig not in _journal_text(rows)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_carousel_sent_element_by_element(env):
    db = env["db"]
    u, acc = await _owner(db)
    files = [_image("JPEG"), _image("JPEG", (0, 90, 200)), _mp4()]
    async with http() as c:
        at = await _token(db, u)
        done, text = await tool(c, at, "content_create_media_post", title="Diapos", kind="carousel",
                                targets=[_ig(acc)], file={"name": "a.jpg", "size": 10})
        assert not done and "`items`" in text
        links = await ok(c, at, "content_create_media_post", title="Diapos", kind="carousel", targets=[_ig(acc)],
                         items=[{"name": f"e{i}.bin", "size": len(d)} for i, d in enumerate(files)])
        assert links["parts_url"] is None and [it["index"] for it in links["items"]] == [0, 1, 2]
        for it, data in zip(links["items"], files):
            assert it["part_count"] == -(-len(data) // PART)
            await _put_parts(it["parts_url"], data)
        post = await ok(c, at, "content_submit_post", post_id=links["post_id"])
    assert post["status"] == POST_READY and post["item_count"] == 3 and post["kind"] == "carousel"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_same_ref_twice_returns_the_first_post(env):
    db = env["db"]
    u, acc = await _owner(db)
    args = {"title": "Clip", "targets": [_ig(acc, _when())], "file": {"name": "clip.mp4", "size": 5000},
            "ref": "agent/clip-1"}
    async with http() as c:
        at = await _token(db, u)
        first = await ok(c, at, "content_create_media_post", **args)
        second = await ok(c, at, "content_create_media_post", **args)
    assert second["duplicate"] is True and second["post_id"] == first["post_id"]
    assert second["post"]["ref"] == "agent/clip-1" and second["post"]["status"] == POST_RECEIVING
    assert "parts_url" not in second
    count = (await db.execute(select(func.count()).select_from(CmPost).where(CmPost.ref == "agent/clip-1"))).scalar()
    assert count == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_full_storage_rotates_only_the_candidates_the_person_accepted(env, monkeypatch):
    db = env["db"]
    u, acc = await _owner(db)
    consents: list = []

    async def check_deposit(db_, org_id, owner_id, needed, consent=None, owner_only=False):
        consents.append(consent)
        if consent is None or 41 not in consent:
            raise cm_media_quota._rotation_required(needed, 0, 5000, [
                {"post_id": 41, "title": "ancienne", "kind": "video", "size_bytes": 5000,
                 "published_at": "2026-01-01T00:00:00Z"}])
    monkeypatch.setattr(cm_media_quota, "check_deposit", check_deposit)
    data = _mp4()
    args = {"title": "Clip", "targets": [_ig(acc, _when())], "file": {"name": "clip.mp4", "size": len(data)}}
    async with http() as c:
        at = await _token(db, u)
        out = await ok(c, at, "content_create_media_post", **args)
        assert out["post_id"] is None and out["rotation_required"] is True
        assert out["candidate_ids"] == [41] and out["candidates"][0]["title"] == "ancienne"
        assert "confirm_rotation" in out["next_step"] and out["message"]
        assert (await db.execute(select(func.count()).select_from(CmPost))).scalar() == 0
        created = await ok(c, at, "content_create_media_post", **args, confirm_rotation=[41])
    assert created["post_id"] and created["parts_url"]
    assert consents == [[], [41]]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_file_at_submit_cancels_the_post(env):
    db = env["db"]
    u, acc = await _owner(db)
    data = b"pas une video" * 200
    async with http() as c:
        at = await _token(db, u)
        links = await ok(c, at, "content_create_media_post", title="Clip", targets=[_ig(acc)],
                         file={"name": "clip.mp4", "size": len(data)})
        await _put_parts(links["parts_url"], data)
        done, text = await tool(c, at, "content_submit_post", post_id=links["post_id"])
        post = await ok(c, at, "content_get_post", post_id=links["post_id"])
    assert not done and "La publication est annulée" in text
    assert post["status"] == POST_CANCELLED and len(post["targets"]) == 1
    t = post["targets"][0]
    assert t["status"] == T_FAILED and t["error_message"] and t["error_message"] in text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_media_url_downloaded_by_cm_then_scheduled(env, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    db = env["db"]
    u, acc = await _owner(db)
    server = Server(monkeypatch, (200, {"content-type": "video/mp4"}, _mp4()))
    async with http() as c:
        at = await _token(db, u)
        for url, reason in (("http://media.example.test/clip.mp4", "url_refused:scheme"),
                            ("https://10.0.0.1/clip.mp4", "url_refused:not_public"),
                            ("https://127.0.0.1/clip.mp4", "url_refused:not_public"),
                            ("https://169.254.169.254/latest/meta-data", "url_refused:not_public")):
            done, text = await tool(c, at, "content_create_media_post", title="Clip", targets=[_ig(acc)],
                                    media_url=url)
            assert not done and reason in text, (url, text)
        assert server.requests == [] and env["transfers"] == []
        assert (await db.execute(select(func.count()).select_from(CmPost))).scalar() == 0

        out = await ok(c, at, "content_create_media_post", title="Clip", targets=[_ig(acc, _when())],
                       media_url=FILE_URL)
        pid = out["post_id"]
        assert out["download"] == {"state": "running", "reason_code": None}
        assert "parts_url" not in out and out["cover_url"] and out["expires_at"]
        assert (await ok(c, at, "content_upload_links", post_id=pid))["parts_url"] is None
        done, text = await tool(c, at, "content_submit_post", post_id=pid)
        assert not done and "depuis une adresse" in text
        # Session de la base partagée par les routes du test : le refus du submit y laisse le verrou de la ligne, que
        # la session d'une vraie requête rendrait en se fermant.
        await db.rollback()

        async def no_pause(seconds):
            return None
        for post_id, url, kind in env["transfers"]:
            await receive.run_direct(post_id, url, kind, session_factory=env["factory"], sleep=no_pause)
        post = await ok(c, at, "content_get_post", post_id=pid)
    assert len(server.requests) == 1
    assert post["download"] == {"state": "done", "reason_code": None}
    assert post["status"] == POST_READY and [t["status"] for t in post["targets"]] == [T_SCHEDULED]
    rows = await _journal(db, "content_create_media_post")
    assert [r.status for r in rows] == ["error"] * 4 + ["ok"] and rows[-1].object_ref == f"post:{pid}"
    assert rows[0].error_code == "url_refused:scheme"
    for secret in (HOST, "secret-du-lien", "169.254.169.254"):
        assert secret not in caplog.text and secret not in _journal_text(rows)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cover_from_an_address(env, monkeypatch):
    db = env["db"]
    u, acc = await _owner(db)
    server = Server(monkeypatch, (200, {"content-type": "image/gif"}, _image("GIF")))
    data = _mp4()
    async with http() as c:
        at = await _token(db, u)
        links = await ok(c, at, "content_create_media_post", title="Clip", targets=[_ig(acc)],
                         file={"name": "clip.mp4", "size": len(data)})
        pid = links["post_id"]
        for url, reason in (("http://media.example.test/c.jpg", "url_refused:scheme"),
                            ("https://10.0.0.1/c.jpg", "url_refused:not_public"),
                            ("https://169.254.169.254/c.jpg", "url_refused:not_public")):
            done, text = await tool(c, at, "content_set_cover", post_id=pid, cover_url=url)
            assert not done and reason in text, (url, text)
        assert server.requests == []
        done, text = await tool(c, at, "content_set_cover", post_id=pid, cover_url=COVER_URL)
        assert not done and "url_refused:content_type" in text
        assert (await db.get(CmPost, pid, populate_existing=True)).cover_path is None

        server.reply = (302, {"location": "https://ailleurs.example.test/c.jpg"}, b"")
        done, text = await tool(c, at, "content_set_cover", post_id=pid, cover_url=COVER_URL)
        assert not done and "url_refused:redirect" in text

        jpeg = _image("JPEG")
        server.reply = (200, {"content-type": "image/jpeg"}, jpeg)
        out = await ok(c, at, "content_set_cover", post_id=pid, cover_url=COVER_URL)
        assert out == {"post_id": pid, "has_cover": True, "size": len(jpeg)}
        assert (await ok(c, at, "content_get_post", post_id=pid))["has_cover"] is True
    rows = await _journal(db, "content_set_cover")
    assert rows[-1].status == "ok" and rows[-1].object_ref == f"post:{pid}"
    assert "secret-image" not in _journal_text(rows) and HOST not in _journal_text(rows)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_read_only_consent_and_closed_kind(env):
    db = env["db"]
    u, acc = await _owner(db)
    async with http() as c:
        read_only = await _token(db, u, "content:read")
        assert not await tool_names(c, read_only) & MEDIA_TOOLS
        done, text = await tool(c, read_only, "content_create_media_post", title="Clip", targets=[_ig(acc)],
                                file={"name": "clip.mp4", "size": 100})
        assert not done and "lecture seule" in text
        full = await _token(db, u)
        assert MEDIA_TOOLS <= await tool_names(c, full)
        await cm_features.set_user(db, u.id, "kind_story", False, channel=cm_features.MCP)
        done, text = await tool(c, full, "content_create_media_post", title="Story", kind="story",
                                targets=[_ig(acc)], file={"name": "s.jpg", "size": 100})
        assert not done and "nature de publication n'est pas ouverte" in text
    assert (await db.execute(select(func.count()).select_from(CmPost))).scalar() == 0
