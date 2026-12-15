from datetime import timedelta
from urllib.parse import parse_qs
import httpx
import pytest
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (CmTarget, FacebookPage,
                           ThreadsAccount)
from src.services import cm_jobs
from src.services import facebook_service as fb
from src.services import meta_graph
from src.services import threads_service as th
from src.services.crypto import encrypt_secret
from helpers.cm import cmenv  # noqa: F401  (fixture)


TH_SECRET = "threads-test-secret"


META_SECRET = "meta-test-secret"


TH_USER = "25000000000000001"


FB_USER = "10000000000000001"        # ID « app-scoped » de la personne Facebook


PAGE_A, PAGE_B = "100200300", "100200301"


class FakeMeta:
    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.containers: dict[str, dict] = {}
        self.status_seq: dict[str, list] = {}
        self.fb_posts: list[dict] = []
        self.reel_uploads: list[dict] = []
        self.n = 0
        self.share_status = "SUCCESS"       # crossreshare_to_ig_status renvoyé par threads_publish

    def _new(self, data: dict) -> str:
        self.n += 1
        cid = f"c{self.n}"
        self.containers[cid] = data
        return cid

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        host, path = req.url.host, req.url.path
        form = parse_qs(req.content.decode()) if req.content and req.method == "POST" else {}
        q = parse_qs(req.url.query.decode())
        if host == "graph.threads.com":
            return self._threads(req, path, form, q)
        if host in ("graph.facebook.com", "graph-video.facebook.com", "rupload.facebook.com"):
            return self._facebook(req, host, path, form, q)
        return httpx.Response(404, json={"error": {"message": host, "code": 100}})

    def _threads(self, req, path, form, q):
        if path == "/oauth/access_token":
            if form.get("code") == ["bad"]:
                return httpx.Response(400, json={"error_type": "OAuthException", "code": 400,
                                                 "error_message": "Invalid authorization code"})
            assert form["client_id"] == ["2366519300825411"] and form["redirect_uri"] == [settings.THREADS_REDIRECT_URI]
            return httpx.Response(200, json={"access_token": "THshort", "token_type": "bearer", "user_id": int(TH_USER)})
        if path == "/access_token":
            assert q["grant_type"] == ["th_exchange_token"]
            return httpx.Response(200, json={"access_token": "THlong", "token_type": "bearer", "expires_in": 5183944})
        if path == "/refresh_access_token":
            assert q["grant_type"] == ["th_refresh_token"]
            return httpx.Response(200, json={"access_token": "THlong2", "token_type": "bearer", "expires_in": 5183944})
        if req.headers.get("authorization") not in ("Bearer THlong", "Bearer THlong2"):
            return httpx.Response(401, json={"error": {"message": "Invalid OAuth access token", "type": "OAuthException", "code": 190}})
        v = f"/{settings.THREADS_API_VERSION}"
        if path == f"{v}/me":
            return httpx.Response(200, json={"id": TH_USER, "username": "ghosthands", "name": "Ghost Hands",
                                             "threads_profile_picture_url": "https://cdn.threads/p.jpg"})
        if path == f"{v}/{TH_USER}/threads_publishing_limit":
            return httpx.Response(200, json={"data": [{"quota_usage": 3, "config": {"quota_total": 250, "quota_duration": 86400}}]})
        if path == f"{v}/{TH_USER}/threads" and req.method == "POST":
            return httpx.Response(200, json={"id": self._new({k: v[0] for k, v in form.items()})})
        if path == f"{v}/{TH_USER}/threads_publish":
            cid = form["creation_id"][0]
            self.containers[cid]["published"] = True
            extra = {"crossreshare_to_ig_status": self.share_status} if self.containers[cid].get("crossreshare_to_ig") else {}
            return httpx.Response(200, json={"id": f"m-{cid}", **extra})
        if path.startswith(f"{v}/m-"):
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[1], "permalink": "https://www.threads.com/@ghosthands/post/X"})
        cid = path.rsplit("/", 1)[1]
        if cid in self.containers and q.get("fields") == ["status,error_message"]:
            seq = self.status_seq.get(cid) or ["FINISHED"]
            return httpx.Response(200, json={"id": cid, "status": seq.pop(0) if len(seq) > 1 else seq[0]})
        return httpx.Response(404, json={"error": {"message": path, "code": 100}})

    def _facebook(self, req, host, path, form, q):
        v = f"/{settings.FACEBOOK_API_VERSION}"
        if path == f"{v}/oauth/access_token":
            if q.get("grant_type") == ["fb_exchange_token"]:
                assert q["fb_exchange_token"] == ["FBshort"]
                return httpx.Response(200, json={"access_token": "FBlong", "token_type": "bearer", "expires_in": 5183944})
            assert q["client_id"] == ["1074761238923506"] and q["redirect_uri"] == [settings.FACEBOOK_REDIRECT_URI]
            return httpx.Response(200, json={"access_token": "FBshort", "token_type": "bearer", "expires_in": 3600})
        auth = req.headers.get("authorization") or ""
        if host == "rupload.facebook.com":
            assert auth == "OAuth PAGEtokA"
            self.reel_uploads.append({"path": path, "file_url": req.headers.get("file_url")})
            return httpx.Response(200, json={"success": True})
        if path in (f"{v}/me", f"{v}/me/permissions", f"{v}/me/accounts"):
            if auth != "Bearer FBlong":
                return httpx.Response(401, json={"error": {"message": "bad token", "type": "OAuthException", "code": 190}})
            if path.endswith("/me"):
                return httpx.Response(200, json={"id": FB_USER, "name": "Nathan"})
            if path.endswith("/permissions"):
                return httpx.Response(200, json={"data": [{"permission": p, "status": "granted"} for p in fb.SCOPES.split(",")]})
            return httpx.Response(200, json={"data": [
                {"id": PAGE_A, "name": "Ghost Hands", "username": "ghosthandsmusic", "category": "Musician/Band",
                 "access_token": "PAGEtokA", "tasks": ["ANALYZE", "ADVERTISE", "MODERATE", "CREATE_CONTENT", "MANAGE"],
                 "picture": {"data": {"url": "https://cdn.fb/a.jpg"}}},
                {"id": PAGE_B, "name": "Autre Page", "category": "Brand", "access_token": "PAGEtokB",
                 "tasks": ["ANALYZE"], "picture": {"data": {"url": "https://cdn.fb/b.jpg"}}},
            ], "paging": {"cursors": {"before": "x", "after": "y"}}})
        if auth != "Bearer PAGEtokA":
            return httpx.Response(401, json={"error": {"message": "bad page token", "type": "OAuthException", "code": 190}})
        if path == f"{v}/{PAGE_A}/subscribed_apps":
            return httpx.Response(200, json={"success": True})
        if path == f"{v}/{PAGE_A}/feed":
            self.fb_posts.append({"kind": "feed", **{k: x[0] for k, x in form.items()}})
            return httpx.Response(200, json={"id": f"{PAGE_A}_555"})
        if path == f"{v}/{PAGE_A}/photos":
            self.fb_posts.append({"kind": "photo", **{k: x[0] for k, x in form.items()}})
            return httpx.Response(200, json={"id": "777", "post_id": f"{PAGE_A}_777"})
        if path == f"{v}/{PAGE_A}/video_reels":
            self.fb_posts.append({"kind": "reel", **{k: x[0] for k, x in form.items()}})
            if form["upload_phase"] == ["start"]:
                return httpx.Response(200, json={"video_id": "vid1",
                                                 "upload_url": "https://rupload.facebook.com/video-upload/vid1"})
            return httpx.Response(200, json={"success": True})
        if path in (f"{v}/{PAGE_A}_555", f"{v}/{PAGE_A}_777"):
            return httpx.Response(200, json={"permalink_url": f"https://www.facebook.com/{path.rsplit('/', 1)[1]}"})
        if path == f"{v}/vid1":
            return httpx.Response(200, json={"id": "vid1", "permalink_url": "/reel/vid1",
                                             "status": {"video_status": "ready",
                                                        "publishing_phase": {"status": "complete", "publish_status": "published"}}})
        return httpx.Response(404, json={"error": {"message": path, "code": 100}})


@pytest.fixture
def metaenv(monkeypatch):
    monkeypatch.setattr(settings, "THREADS_APP_ID", "2366519300825411")
    monkeypatch.setattr(settings, "THREADS_APP_SECRET", TH_SECRET)
    monkeypatch.setattr(settings, "META_APP_ID", "1074761238923506")
    monkeypatch.setattr(settings, "META_APP_SECRET", META_SECRET)
    monkeypatch.setattr(settings, "FB_LOGIN_CONFIG_ID", "1648334733462996")
    fake = FakeMeta()
    monkeypatch.setattr(meta_graph, "_transport", httpx.MockTransport(fake.handler))
    return fake


async def _threads_acc(db, owner) -> ThreadsAccount:
    acc = ThreadsAccount(owner_user_id=owner.id, threads_user_id=TH_USER, username="ghosthands", name="Ghost Hands",
                         profile_picture_url="https://cdn.threads/p.jpg", scopes=th.SCOPES,
                         access_token_enc=encrypt_secret("THlong"), access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.flush()
    return acc


async def _page(db, owner, page_id=PAGE_A, fb_user=FB_USER) -> FacebookPage:
    acc = FacebookPage(owner_user_id=owner.id, page_id=page_id, fb_user_id=fb_user, name="Ghost Hands",
                       username="ghosthandsmusic", picture_url="https://cdn.fb/a.jpg", scopes=fb.SCOPES,
                       tasks="CREATE_CONTENT,MODERATE,MANAGE", access_token_enc=encrypt_secret("PAGEtokA"))
    db.add(acc)
    await db.flush()
    return acc


async def _follow_until_done(db, tid: int, rounds: int = 5) -> CmTarget:
    t = await db.get(CmTarget, tid)
    for _ in range(rounds):
        await db.refresh(t)
        if t.status not in ("PUBLISHING", "DISPATCHING"):
            break
        await cm_jobs.follow_pending(db)
    await db.refresh(t)
    return t
