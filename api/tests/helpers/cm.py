import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs
import httpx
import pytest
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import InstagramAccount
from src.services import cm_jobs
from src.services import cm_service as cm
from src.services import instagram_service as ig
from src.services.crypto import encrypt_secret
from helpers.tiktok import Client, _org, _shared_group, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)
from helpers.youtube import google  # noqa: F401  (fixture)


SERVICE = "svc-cm-token"


IG_ID = "17841400000000001"          # compte professionnel (/me user_id)


IG_APP_ID = "26000000000000001"      # ID « app-scoped » (jeton, /me id) : celui des rappels Meta


class FakeMeta:
    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.container_states = ["IN_PROGRESS", "FINISHED"]
        self.created: list[dict] = []
        self.account_type = "MEDIA_CREATOR"
        self.quota_usage = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        host, path = req.url.host, req.url.path
        if host == "api.instagram.com" and path == "/oauth/access_token":
            form = parse_qs(req.content.decode())
            if form["code"] == ["bad"]:
                return httpx.Response(400, json={"error_type": "OAuthException", "code": 400,
                                                 "error_message": "Invalid authorization code"})
            assert form["code"] == ["AQ123"], form["code"]       # « #_ » retiré
            return httpx.Response(200, json={"access_token": "IGshort", "user_id": int(IG_APP_ID),
                                             "permissions": [ig.SCOPE_BASIC, ig.SCOPE_PUBLISH, ig.SCOPE_INSIGHTS]})
        if path == "/access_token":
            return httpx.Response(200, json={"access_token": "IGlong", "token_type": "bearer", "expires_in": 5183944})
        if path == "/refresh_access_token":
            return httpx.Response(200, json={"access_token": "IGlong2", "token_type": "bearer", "expires_in": 5183944})
        auth = req.headers.get("authorization")
        if auth not in ("Bearer IGlong", "Bearer IGlong2"):
            return httpx.Response(401, json={"error": {"message": "Invalid OAuth access token", "type": "OAuthException", "code": 190}})
        v = f"/{settings.INSTAGRAM_API_VERSION}"
        if path == f"{v}/me":
            return httpx.Response(200, json={"id": IG_APP_ID, "user_id": IG_ID, "username": "ghosthands.music", "name": "Ghost Hands",
                                             "account_type": self.account_type, "profile_picture_url": "https://cdn.ig/p.jpg",
                                             "followers_count": 5400, "media_count": 120})
        if path == f"{v}/{IG_ID}/content_publishing_limit":
            return httpx.Response(200, json={"data": [{"quota_usage": self.quota_usage,
                                                       "config": {"quota_total": 100, "quota_duration": 86400}}]})
        if path == f"{v}/{IG_ID}/media" and req.method == "POST":
            self.created.append(parse_qs(req.content.decode()))
            return httpx.Response(200, json={"id": "cont1"})
        if path == f"{v}/cont1":
            return httpx.Response(200, json={"status_code": self.container_states.pop(0) if self.container_states else "FINISHED"})
        if path == f"{v}/{IG_ID}/media_publish":
            return httpx.Response(200, json={"id": "media9"})
        if path == f"{v}/media9":
            return httpx.Response(200, json={"id": "media9", "permalink": "https://www.instagram.com/reel/ABC/"})
        if path == f"{v}/{IG_ID}/media":
            return httpx.Response(200, json={"data": [
                {"id": "media9", "caption": "Clair de lune", "media_type": "VIDEO", "media_product_type": "REELS",
                 "permalink": "https://www.instagram.com/reel/ABC/", "timestamp": (utcnow() - timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
                 "like_count": 300, "comments_count": 12},
                {"id": "img1", "media_type": "IMAGE", "like_count": 5, "timestamp": (utcnow() - timedelta(days=45)).strftime("%Y-%m-%dT%H:%M:%S+0000")},
            ]})
        if path == f"{v}/{IG_ID}/insights":            # chiffres du compte jour par jour (historique)
            q = parse_qs(req.url.query.decode())
            if q["metric"] == ["views"]:
                return httpx.Response(200, json={"data": [{"name": "views", "period": "day", "total_value": {"value": 100}}]})
            since, until = int(q["since"][0]), int(q["until"][0])
            ends = range(since + 86400, until + 1, 86400)
            return httpx.Response(200, json={"data": [{"name": "follower_count", "period": "day", "values": [
                {"value": 2, "end_time": datetime.utcfromtimestamp(e).strftime("%Y-%m-%dT07:00:00+0000")} for e in ends]}]})
        if path == f"{v}/media9/insights":
            return httpx.Response(200, json={"data": [{"name": "views", "values": [{"value": 15000}]},
                                                      {"name": "shares", "values": [{"value": 40}]},
                                                      {"name": "saved", "values": [{"value": 90}]}]})
        return httpx.Response(404, json={"error": {"message": path, "code": 100}})


@pytest.fixture
def cmenv(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "a@t.dev")
    monkeypatch.setattr(cm, "PART_SIZE", 1024)
    launched: list[int] = []
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: launched.append(target_id))
    return launched


@pytest.fixture
def meta(monkeypatch):
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_ID", "990001")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", "ig-secret")
    fake = FakeMeta()
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(fake.handler))
    return fake


async def _send(h, post_id: int, data: bytes, part: int = 1024):
    for i in range(0, len(data), part):
        r = await h.put(f"/api/cm/posts/{post_id}/parts/{i // part}", content=data[i:i + part])
        assert r.status_code == 200, r.text


def _tt_target(acc_id, **kw):
    t = {"platform": "tiktok", "account_id": acc_id,
         "options": {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True}}
    t.update(kw)
    return t


def _yt_target(acc_id, **kw):
    t = {"platform": "youtube", "account_id": acc_id,
         "options": {"privacy_status": "public", "made_for_kids": False, "tags": ["piano"]}}
    t.update(kw)
    return t


def _ig_target(acc_id, **kw):
    t = {"platform": "instagram", "account_id": acc_id, "options": {"caption": "Clair de lune #piano"}}
    t.update(kw)
    return t


async def _publish(h, targets, data, **kw):
    body = {"title": "Clair de lune", "caption": "Debussy au piano #piano", "file_name": "clip.mp4",
            "video_size": len(data), "targets": targets}
    body.update(kw)
    r = await h.post("/api/cm/posts", json=body)
    assert r.status_code == 200, r.text
    plan = r.json()
    await _send(h, plan["post_id"], data)
    r = await h.post(f"/api/cm/posts/{plan['post_id']}/submit")
    return plan["post_id"], r


async def _ig_routine(db, owner=None, org=None, username="ghosthands.music") -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id if owner else None, organization_id=org.id if org else None,
                           mode="routine", username=username)
    db.add(acc)
    await db.flush()
    return acc


async def _ig_api(db, owner) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id, mode="api", ig_user_id=IG_ID, username="ghosthands.music",
                           scopes=ig.SCOPES, access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.flush()
    return acc


def _service(h):
    h.headers["Authorization"] = f"Bearer {SERVICE}"
    return h


def _signed(payload: dict, secret: str) -> str:
    def b64(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).decode().rstrip("=")
    body = b64(json.dumps(payload).encode())
    sig = b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"{sig}.{body}"
