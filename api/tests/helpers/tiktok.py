import os
import struct
from datetime import timedelta
from urllib.parse import parse_qs
from typing import Optional
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, _encode, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.tiktok import TikTokAccount
from src.models.user import Membership, Organization, User
from src.routers import tiktok as tiktok_router
from src.services import tiktok_jobs
from src.services import tiktok_service as tt
from src.services.crypto import encrypt_secret


UPLOAD_URL = "https://upload.tiktok.test/video/?token=xyz"


SCOPES = "user.info.basic,video.upload,video.publish"


class FakeTikTok:
    """Faux serveur TikTok : enregistre les requêtes, réponses configurables."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.open_id = "oid-1"
        self.creator = {
            "creator_nickname": "Studio Démo", "creator_username": "studio.demo",
            "creator_avatar_url": "https://p16.tiktok/a.jpg",
            "privacy_level_options": ["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"],
            "comment_disabled": False, "duet_disabled": True, "stitch_disabled": False,
            "max_video_post_duration_sec": 600,
        }
        self.creator_error = None
        self.refresh_error = None
        self.init_error = None
        self.status = {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [123]}
        self.refresh_count = 0
        self.upload_failures = []      # codes HTTP renvoyés (un par PUT) avant succès

    @staticmethod
    def ok(data):
        return httpx.Response(200, json={"data": data, "error": {"code": "ok", "message": "", "log_id": "L"}})

    @staticmethod
    def err(http, code):
        return httpx.Response(http, json={"data": {}, "error": {"code": code, "message": "nope", "log_id": "LOG42"}})

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        path = req.url.path
        if path == "/v2/oauth/token/":
            form = parse_qs(req.content.decode())
            if form["grant_type"] == ["refresh_token"]:
                if self.refresh_error:
                    return httpx.Response(400, json={"error": self.refresh_error, "error_description": "bad", "log_id": "R"})
                self.refresh_count += 1
                n = self.refresh_count
                return httpx.Response(200, json={"access_token": f"act.new{n}", "refresh_token": f"rft.new{n}",
                                                 "expires_in": 86400, "refresh_expires_in": 31536000,
                                                 "open_id": self.open_id, "scope": SCOPES})
            if form["code"] == ["bad"]:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Code expired", "log_id": "X1"})
            return httpx.Response(200, json={"access_token": "act.1", "refresh_token": "rft.1", "expires_in": 86400,
                                             "refresh_expires_in": 31536000, "open_id": self.open_id,
                                             "scope": SCOPES, "token_type": "Bearer"})
        if path == "/v2/oauth/revoke/":
            return httpx.Response(200, content=b"")  # corps vide, comme TikTok
        if path == "/v2/user/info/":
            user = {"open_id": self.open_id, "display_name": "studio.demo", "avatar_url": "https://p16.tiktok/a.jpg"}
            fields = req.url.params.get("fields", "")
            if "bio_description" in fields:
                user.update(username="studio.demo", bio_description="Bio démo", is_verified=False,
                            profile_deep_link="https://vm.tiktok.com/demo")
            if "follower_count" in fields:
                user.update(follower_count=1200, following_count=80, likes_count=45000, video_count=37)
            return self.ok({"user": user})
        if path == "/v2/video/list/":
            return self.ok({"videos": [{"id": 7311, "title": "Clip", "create_time": 1764590000,
                                        "cover_image_url": "https://p16.tiktok/c.jpg",
                                        "share_url": "https://www.tiktok.com/@studio.demo/video/7311",
                                        "duration": 21, "view_count": 5400, "like_count": 410,
                                        "comment_count": 12, "share_count": 9}],
                            "has_more": False, "cursor": 0})
        if path == "/v2/post/publish/creator_info/query/":
            if self.creator_error:
                return self.err(403, self.creator_error)
            return self.ok(self.creator)
        if path in ("/v2/post/publish/video/init/", "/v2/post/publish/inbox/video/init/"):
            if self.init_error:
                return self.err(403, self.init_error)
            return self.ok({"publish_id": "v_pub_file~1", "upload_url": UPLOAD_URL})
        if req.url.host == "upload.tiktok.test":
            if self.upload_failures:
                code = self.upload_failures.pop(0)
                if code == 0:
                    raise httpx.ConnectError("coupure", request=req)
                return httpx.Response(code, text="<html>Service Temporarily Unavailable</html>")
            rng = req.headers["Content-Range"].split("/")
            end = int(rng[0].split("-")[1])
            return httpx.Response(201 if end + 1 == int(rng[1]) else 206)
        if path == "/v2/post/publish/status/fetch/":
            return self.ok(self.status)
        return httpx.Response(404, json={"error": {"code": "not_found", "message": path}})

    def paths(self):
        return [c.url.path for c in self.calls]

    def last(self, path):
        return [c for c in self.calls if c.url.path == path][-1]


@pytest.fixture
def tiktok(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "TIKTOK_CLIENT_KEY", "ck_test")
    monkeypatch.setattr(settings, "TIKTOK_CLIENT_SECRET", "cs_test")
    monkeypatch.setattr(settings, "TIKTOK_TMP_DIR", str(tmp_path / "tt"))
    fake = FakeTikTok()
    monkeypatch.setattr(tt, "_transport", httpx.MockTransport(fake.handler))
    # Envoi TikTok : capturé (exécuté explicitement par le test, sur pg_session).
    fake.launched = []
    monkeypatch.setattr(tiktok_jobs, "launch", lambda post_id: fake.launched.append(post_id))
    # Morceaux de 1 Ko vers Chapote : vidéos de test légères.
    monkeypatch.setattr(tiktok_router, "PART_SIZE", 1024)
    monkeypatch.setattr(tt, "CHUNK_RETRY_DELAYS", (0, 0, 0))
    return fake


def _box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def mp4_bytes(duration_ms: int = 42_000, *, brand: bytes = b"isom", v1: bool = False,
              moov_last: bool = False, mdat: int = 3000) -> bytes:
    if v1:
        mvhd = bytes([1, 0, 0, 0]) + struct.pack(">QQIQ", 0, 0, 1000, duration_ms) + bytes(80)
    else:
        mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, duration_ms) + bytes(80)
    ftyp = _box(b"ftyp", brand + bytes(4) + brand)
    moov = _box(b"moov", _box(b"mvhd", mvhd))
    data = _box(b"mdat", b"\x00" * mdat)
    return ftyp + (data + moov if moov_last else moov + data)


class Client:
    """Client HTTP authentifié par le vrai cookie de session dashboard."""

    def __init__(self, session: AsyncSession):
        self._session = session

    async def __aenter__(self):
        async def _get_db():
            yield self._session
        app.dependency_overrides[get_db] = _get_db
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        return self

    async def __aexit__(self, *exc):
        await self.http.aclose()
        app.dependency_overrides.pop(get_db, None)

    def as_(self, user: User):
        self.http.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
        return self.http


async def _user(db, email, **kw) -> User:
    kw.setdefault("email_verified", True)       # adresse confirmée (accepter une invitation l'exige)
    kw.setdefault("name", email.split("@")[0])
    u = User(email=email, hashed_password="x", is_active=True, **kw)
    db.add(u)
    await db.flush()
    if kw.get("is_superadmin"):                 # ancien superadmin = admin de chaque app (tests/app_admins.py)
        from app_admins import make_admin
        await make_admin(db, u)
    return u


async def _org(db, owner: User, *members: tuple[User, str]) -> Organization:
    org = Organization(name=f"Org {owner.name}", owner_user_id=owner.id)
    db.add(org)
    await db.flush()
    db.add(Membership(user_id=owner.id, organization_id=org.id, role="admin", permissions={}))
    for u, role in members:
        db.add(Membership(user_id=u.id, organization_id=org.id, role=role, permissions={}))
    await db.flush()
    return org


async def _shared_group(db, owner: User, guest: Optional[User], *accounts, role: str = "editor", name: str = "Groupe",
                        keywords: bool = False, status: str = "accepted"):
    """Groupe du tiroir de `owner` avec ces comptes, partagé avec `guest` (partage accepté par défaut ; sans `guest` :
    groupe seul). Rend le groupe."""
    from src.models.cm import CmGroup, CmGroupAccount, CmGroupShare
    from src.services.cm_access import MODELS
    g = CmGroup(owner_user_id=owner.id, name=name)
    db.add(g)
    await db.flush()
    for acc in accounts:
        platform = next(p for p, m in MODELS.items() if isinstance(acc, m))
        db.add(CmGroupAccount(group_id=g.id, platform=platform, account_id=acc.id))
    if guest is not None:
        db.add(CmGroupShare(group_id=g.id, email=guest.email.lower(), user_id=guest.id if status == "accepted" else None,
                            role=role, keywords=keywords, status=status, invited_by_user_id=owner.id))
    await db.flush()
    return g


async def _account(db, *, org=None, owner=None, by=None, open_id="oid-1", **kw) -> TikTokAccount:
    now = utcnow()
    acc = TikTokAccount(
        organization_id=org.id if org else None, owner_user_id=owner.id if owner else None,
        connected_by_user_id=(by or owner).id if (by or owner) else None,
        open_id=open_id, display_name="studio.demo", scopes=SCOPES,
        access_token_enc=encrypt_secret("act.1"), refresh_token_enc=encrypt_secret("rft.1"),
        access_token_expires_at=now + timedelta(hours=10), refresh_token_expires_at=now + timedelta(days=300),
    )
    for k, v in kw.items():
        setattr(acc, k, v)
    db.add(acc)
    await db.flush()
    return acc


def _state(user_id, org_id=None, **over) -> str:
    claims = {"sub": str(user_id), "scope": "tiktok_oauth", "org": org_id, "jti": os.urandom(8).hex()}
    claims.update(over)
    return _encode(claims, timedelta(minutes=10))
