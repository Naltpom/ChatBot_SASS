"""Publication depuis l'adresse d'un fichier (`content.post.publish`, `source=url`,
services/bricks/content_publish_url.py) dans de vraies exécutions : adresses refusées avant ou pendant le
téléchargement, page HTML, webhook signé vers Instagram, TikTok et YouTube, Drive absent, image et story, adresse
absente des sorties, de `again` et des journaux. Vraie base jetable ; catalogue réel ; résolution DNS et serveur
simulés (getaddrinfo et httpx.MockTransport), aucun réseau réel."""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import socket
import struct
import time
from datetime import timedelta

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import block, make_user, runs_of, steps_of
from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmPost, CmTarget, InstagramAccount
from src.models.cm_chain import CmChainProduced, CmChainRun
from src.models.cm_post_download import CmPostDownload
from src.models.tiktok import TikTokAccount
from src.models.youtube import YouTubeAccount
from src.services import background, cm_events, cm_jobs, instagram_service, tiktok_service, youtube_service
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain.hooks import service as cm_chain_hooks
from src.cm.core import storage as cm_storage
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.cm.apps.content.posts import download as dl
from src.services.bricks import content_publish_url as by_url
from src.cm.apps.chain.vars import iso
from src.services.crypto import encrypt_secret

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

KEY = "content.post.publish"
ADMIN = "admin@example.test"
HOST = "media.example.test"
PUBLIC_IP = "93.184.216.34"
HOOK = block("chain.hook.received", text_vars=["video_url", "image_url"])
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200
_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _mp4(duration_ms: int) -> bytes:
    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_ms) + bytes(80)
    return box(b"ftyp", b"isom" + bytes(4) + b"isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", bytes(3000))


class Server:
    """Serveur simulé : la même réponse (statut, en-têtes, corps) à chaque requête vers HOST, résolu en `ips`."""

    def __init__(self, monkeypatch, reply, ips=(PUBLIC_IP,)):
        self.reply, self.ips, self.requests = reply, ips, []
        monkeypatch.setattr(httpx, "AsyncClient",
                            lambda *a, **k: _REAL_ASYNC_CLIENT(*a, transport=httpx.MockTransport(self.handle), **k))
        loop = asyncio.get_running_loop()
        real = loop.getaddrinfo

        async def getaddrinfo(host, port, *a, **k):
            if host != HOST:
                return await real(host, port, *a, **k)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in self.ips]
        monkeypatch.setattr(loop, "getaddrinfo", getaddrinfo)

    async def handle(self, request):
        self.requests.append(request)
        status, headers, body = self.reply

        async def stream():
            yield body
        return httpx.Response(status, headers={"content-length": str(len(body)), **headers}, content=stream())


class Transfers:
    """Départs du téléchargement notés par la brique, joués à la demande par le vrai `cm_post_download.run`."""

    def __init__(self, monkeypatch, factory):
        self.calls, self.played, self.factory = [], 0, factory
        monkeypatch.setattr(by_url, "start", lambda *call: self.calls.append(call))

    async def play(self):
        async def no_pause(seconds):
            return None
        for post_id, url, accept, attempt in self.calls[self.played:]:
            await dl.run(post_id, url, accept, attempt, session_factory=self.factory, sleep=no_pause)
        self.played = len(self.calls)


@pytest.fixture
def env(pg_session, pg_engine, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_ID", "990001")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", "ig-secret")
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(tiktok_service, "is_enabled", lambda: True)
    monkeypatch.setattr(youtube_service, "is_enabled", lambda: True)
    monkeypatch.setattr(cm_chain_hooks, "LIMITERS", cm_chain_hooks.make_limiters())
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(cm_chain_hooks, "AsyncSessionLocal", factory)
    monkeypatch.setattr(by_url, "AsyncSessionLocal", factory)
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def transfers(pg_engine, monkeypatch):
    return Transfers(monkeypatch, async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))


class _Space:
    """Personne admin de CM, son tiroir, un compte Instagram en routine, un connecté officiellement, TikTok et
    YouTube."""

    async def make(self, db):
        self.db = db
        self.user = await make_user(db, ADMIN)
        u = self.user.id
        self.ig = InstagramAccount(owner_user_id=u, mode="routine", username="ig.a")
        self.api = InstagramAccount(owner_user_id=u, mode="api", ig_user_id="17841400000000001",
                                    username="ghosthands.music", scopes=instagram_service.SCOPES,
                                    access_token_enc=encrypt_secret("IGlong"),
                                    access_token_expires_at=utcnow() + timedelta(days=50))
        self.tt = TikTokAccount(owner_user_id=u, open_id=f"oid-{u}", display_name="tt.a",
                                scopes="video.publish,video.upload")
        self.yt = YouTubeAccount(owner_user_id=u, channel_id=f"UC{u}", title="Ghost",
                                 scopes=youtube_service.SCOPE_UPLOAD)
        db.add_all([self.ig, self.api, self.tt, self.yt])
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    def url(self, media_url="{{hook.video_url}}", **kw):
        return {"platform": "instagram", "kind": "video", "account": f"instagram:{self.ig.id}", "source": "url",
                "media_url": media_url, "title": "Clair de lune", "caption": "Debussy", "when": "next_slot",
                "instagram_share_to_feed": True, **kw}

    def tiktok(self, **kw):
        return {"platform": "tiktok", "kind": "video", "account": f"tiktok:{self.tt.id}", "source": "post",
                "post": "{{steps.1.post.id}}", "when": "next_slot", "tiktok_mode": "draft", **kw}

    def youtube(self, **kw):
        return {"platform": "youtube", "kind": "video", "account": f"youtube:{self.yt.id}", "source": "post",
                "post": "{{steps.1.post.id}}", "when": "next_slot", "youtube_made_for_kids": "no", **kw}

    async def rule(self, steps):
        return await cm_chain.create_rule(self.db, self.user, self.tenant, title="r", enabled=True,
                                          definition={"trigger": HOOK, "conditions": [], "steps": steps})

    async def call(self, rule, **received):
        """Webhook reçu, comme l'écrit la réception : le tick suivant joue l'automatisation."""
        await cm_events.emit(self.db, "chain.hook.received", drawer=(None, self.user.id), subject=("chain_hook", 1),
                             data={"rule_id": rule.id, "hook_id": 1, "vars": received, "at": iso(utcnow())})
        await self.db.commit()
        await cm_chain_engine.tick(self.db)
        (run,) = await runs_of(self.db, rule.id)
        return run


async def _resume(db, transfers, run) -> CmChainRun:
    """Transferts lancés joués, puis reprise de l'exécution en attente au tick suivant."""
    await transfers.play()
    await db.execute(update(CmChainRun).where(CmChainRun.id == run.id)
                     .values(resume_at=utcnow() - timedelta(seconds=1)))
    await db.commit()
    await cm_chain_engine.tick(db)
    (again,) = await runs_of(db, run.rule_id)
    return again


async def _count(db, model=CmPost) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def _targets(db, post_id) -> list[CmTarget]:
    return list((await db.execute(select(CmTarget).where(CmTarget.post_id == post_id).order_by(CmTarget.id)
                                  .execution_options(populate_existing=True))).scalars())


def _media() -> list[str]:
    folder = settings.CM_MEDIA_DIR
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


@pytest.mark.parametrize("url, reason", [
    (f"http://{HOST}/clip.mp4", "url_refused:scheme"),
    ("https://10.0.0.7/clip.mp4", "url_refused:not_public"),
])
async def test_ca28_address_refused_before_anything_is_created(env, transfers, url, reason):
    space = await _Space().make(env)
    run = await space.call(await space.rule([block(KEY, **space.url())]), video_url=url)
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.status, step.reason_code) == ("failed", "failed", reason)
    assert transfers.calls == [] and await _count(env) == 0 and _media() == []


@pytest.mark.parametrize("reply, ips, reason", [
    ((200, {"content-type": "video/mp4"}, _mp4(30_000)), ("10.0.0.7",), "url_refused:not_public"),
    ((302, {"location": "https://www.dropbox.com/s/clip.mp4"}, b""), (PUBLIC_IP,), "url_refused:redirect"),
    ((200, {"content-type": "video/mp4"}, bytes(1024 * 1024 + 1)), (PUBLIC_IP,), "download_failed:too_large"),
    ((200, {"content-type": "text/html; charset=utf-8"}, b"<html>YouTube</html>"), (PUBLIC_IP,),
     "url_refused:content_type"),
])
async def test_ca28_cah_download_refused_leaves_no_post_and_no_file(env, transfers, monkeypatch, reply, ips, reason):
    monkeypatch.setattr(settings, "CM_MAX_UPLOAD_MB", 1)
    space = await _Space().make(env)
    server = Server(monkeypatch, reply, ips=ips)
    run = await space.call(await space.rule([block(KEY, **space.url())]), video_url=f"https://{HOST}/clip.mp4")
    assert run.status == "waiting" and await _count(env) == 1
    run = await _resume(env, transfers, run)
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.status, step.reason_code) == ("failed", "failed", reason)
    assert len(server.requests) == (0 if ips != (PUBLIC_IP,) else 1)
    assert await _count(env) == 0 and await _count(env, CmPostDownload) == 0 and _media() == []


async def test_ca31_signed_webhook_to_instagram_tiktok_and_youtube(env, transfers, monkeypatch):
    space = await _Space().make(env)
    rule = await space.rule([block(KEY, **space.url()), block(KEY, **space.tiktok()), block(KEY, **space.youtube())])
    hook, secrets = await cm_chain_hooks.create(env, space.tenant, rule.id, "signed")
    await env.commit()
    Server(monkeypatch, (200, {"content-type": "video/mp4"}, _mp4(30_000)))
    body = json.dumps({"video_url": f"https://{HOST}/clip.mp4"}).encode()
    ts = str(int(time.time()))
    signature = hmac.new(secrets["secret"].encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    async with _REAL_ASYNC_CLIENT(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post(f"/api/cm/hooks/{hook.public_id}", content=body, headers={
            "X-Chapote-Timestamp": ts, "X-Chapote-Signature": f"sha256={signature}", "X-Chapote-Event-Id": "evt-1",
            "Content-Type": "application/json"})
    assert r.status_code == 202, r.text
    while background._background_tasks:
        await asyncio.gather(*list(background._background_tasks), return_exceptions=True)
    (run,) = await runs_of(env, rule.id)
    post = (await env.execute(select(CmPost))).scalar_one()
    assert run.status == "waiting" and post.status == "RECEIVING" and post.ref == f"chain/{rule.id}/{run.id}/0"
    assert [t.status for t in await _targets(env, post.id)] == ["DRAFT"]
    run = await _resume(env, transfers, run)
    assert run.status == "succeeded", run.error
    post = (await env.execute(select(CmPost).execution_options(populate_existing=True))).scalar_one()
    instagram, tiktok, youtube = await _targets(env, post.id)
    assert post.status == "READY" and post.media_path.endswith(".mp4")
    assert [t.platform for t in (instagram, tiktok, youtube)] == ["instagram", "tiktok", "youtube"]
    assert {t.status for t in (instagram, tiktok, youtube)} == {"SCHEDULED"} and tiktok.options["mode"] == "draft"
    assert [s.status for s in await steps_of(env, run.id)] == ["ok", "ok", "ok"]


async def test_ca31_storage_full_nothing_is_downloaded(env, transfers, monkeypatch):
    async def full(*a, **k):
        raise HTTPException(409, {"code": "storage_full", "message": "Stockage Chapote plein."})
    monkeypatch.setattr(cm_storage, "check_create", full)
    space = await _Space().make(env)
    run = await space.call(await space.rule([block(KEY, **space.url())]), video_url=f"https://{HOST}/clip.mp4")
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.reason_code) == ("failed", "Stockage Chapote plein.")
    assert transfers.calls == [] and await _count(env) == 0


async def test_ca32_image_and_story_from_an_address(env, transfers, monkeypatch):
    space = await _Space().make(env)
    Server(monkeypatch, (200, {"content-type": "image/jpeg"}, JPEG))
    image = block(KEY, **space.url("{{hook.image_url}}", kind="image", account=f"instagram:{space.api.id}"))
    story = block(KEY, **space.url("{{hook.image_url}}", kind="story", account=f"instagram:{space.api.id}"))
    run = await space.call(await space.rule([image, story]), image_url=f"https://{HOST}/photo.jpg")
    run = await _resume(env, transfers, run)
    assert run.status == "waiting"
    run = await _resume(env, transfers, run)
    assert run.status == "succeeded", run.error
    posts = list((await env.execute(select(CmPost).order_by(CmPost.id))).scalars())
    assert [(p.kind, p.status, p.mime_type) for p in posts] == [("image", "READY", "image/jpeg"),
                                                                ("story", "READY", "image/jpeg")]
    assert [dl.accept_for(k) for k in ("image", "story")] == [c[2] for c in transfers.calls]


async def test_ca32_story_on_a_routine_account_is_refused_before_downloading(env, transfers):
    space = await _Space().make(env)
    run = await space.call(await space.rule([block(KEY, **space.url(kind="story"))]),
                           video_url=f"https://{HOST}/clip.mp4")
    (step,) = await steps_of(env, run.id)
    assert (run.status, step.reason_code) == ("failed", platforms.get("instagram").kind_refused(space.ig, "story",
                                                                                                 {})[:80])
    assert transfers.calls == [] and await _count(env) == 0


async def test_the_address_is_never_in_outputs_again_or_logs(env, transfers, monkeypatch, caplog):
    space = await _Space().make(env)
    secret_path = "f0e1d2c3-piste-privee.mp4"
    Server(monkeypatch, (200, {"content-type": "video/mp4"}, _mp4(30_000)))
    with caplog.at_level(logging.DEBUG):
        run = await space.call(await space.rule([block(KEY, **space.url())]),
                               video_url=f"https://{HOST}/{secret_path}")
        waiting = await env.get(CmChainRun, run.id, populate_existing=True)
        held = json.dumps(waiting.resume_on["again"])
        (step,) = await steps_of(env, run.id)
        first_output = json.dumps(step.output)
        run = await _resume(env, transfers, run)
    (step,) = await steps_of(env, run.id)
    assert run.status == "succeeded", run.error
    for text in (held, first_output, json.dumps(step.output), str(step.reason_code), str(run.error), caplog.text):
        assert secret_path not in text
    noted = set((await env.execute(select(CmChainProduced.object_kind).where(CmChainProduced.run_id == run.id)))
                .scalars())
    assert noted == {"post", "target"}
