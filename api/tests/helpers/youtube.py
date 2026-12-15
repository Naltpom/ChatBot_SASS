from datetime import timedelta
from urllib.parse import parse_qs
import httpx
import pytest
from src.core.config import settings
from src.core.time import utcnow
from src.models.youtube import YouTubeAccount
from src.routers import youtube as youtube_router
from src.services import youtube_jobs
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret
from src.services.rate_limit import RateLimiter


SESSION_URL = "https://upload.youtube.test/upload/youtube/v3/videos?upload_id=SECRET"


SCOPES = f"{yt.SCOPE_UPLOAD} {yt.SCOPE_READONLY}"


class FakeGoogle:
    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.channel = {"id": "UC123", "snippet": {"title": "Ghost Hands", "customUrl": "@ghosthands.music",
                                                   "thumbnails": {"default": {"url": "https://yt3.ggpht/a.jpg"}}}}
        self.scope = SCOPES
        self.refresh_error = None
        self.insert_error = None
        self.received = 0
        self.put_failures: list[int] = []     # codes HTTP (0 = coupure réseau) avant succès
        self.video_status = {"uploadStatus": "processed", "privacyStatus": "public"}
        self.refresh_count = 0
        self.revoked: list[str] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        path = req.url.path
        if req.url.host == "oauth2.googleapis.com" and path == "/token":
            form = parse_qs(req.content.decode())
            if form["grant_type"] == ["refresh_token"]:
                if self.refresh_error:
                    return httpx.Response(400, json={"error": self.refresh_error, "error_description": "Token has been expired or revoked."})
                self.refresh_count += 1
                return httpx.Response(200, json={"access_token": f"ya29.new{self.refresh_count}", "expires_in": 3599,
                                                 "scope": self.scope, "token_type": "Bearer"})
            if form["code"] == ["bad"]:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Bad Request"})
            return httpx.Response(200, json={"access_token": "ya29.1", "refresh_token": "1//rt", "expires_in": 3599,
                                             "scope": self.scope, "token_type": "Bearer"})
        if req.url.host == "oauth2.googleapis.com" and path == "/revoke":
            self.revoked.append(parse_qs(req.content.decode())["token"][0])
            return httpx.Response(200, content=b"")
        if path == "/youtube/v3/channels":
            return httpx.Response(200, json={"items": [self.channel] if self.channel else []})
        if path == "/upload/youtube/v3/videos" and req.method == "POST":
            if self.insert_error:
                code, reason = self.insert_error
                return httpx.Response(code, json={"error": {"code": code, "message": "nope",
                                                            "errors": [{"reason": reason, "domain": "youtube"}]}})
            self.received = 0
            return httpx.Response(200, headers={"Location": SESSION_URL})
        if req.url.host == "upload.youtube.test":
            rng = req.headers["Content-Range"]
            total = int(rng.rsplit("/", 1)[1])
            if rng.startswith("bytes */"):          # demande d'état
                return self._progress(total)
            if self.put_failures:
                code = self.put_failures.pop(0)
                if code == 0:
                    raise httpx.ConnectError("coupure", request=req)
                return httpx.Response(code, text="Service Unavailable")
            start, end = (int(x) for x in rng.split(" ")[1].split("/")[0].split("-"))
            assert start == self.received, (start, self.received)
            self.received = end + 1
            return self._progress(total)
        if path == "/youtube/v3/videos":
            return httpx.Response(200, json={"items": [{"id": "vid42", "status": self.video_status,
                                                        "processingDetails": {"processingStatus": "succeeded"}}]})
        return httpx.Response(404, json={"error": {"code": 404, "message": path}})

    def _progress(self, total: int) -> httpx.Response:
        if self.received >= total:
            return httpx.Response(200, json={"id": "vid42", "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}})
        headers = {"Range": f"bytes=0-{self.received - 1}"} if self.received else {}
        return httpx.Response(308, headers=headers)

    def last(self, path):
        return [c for c in self.calls if c.url.path == path][-1]


@pytest.fixture
def google(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "YOUTUBE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "YOUTUBE_CLIENT_SECRET", "GOCSPX-test")
    monkeypatch.setattr(settings, "YOUTUBE_TMP_DIR", str(tmp_path / "yt"))
    fake = FakeGoogle()
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(fake.handler))
    fake.launched = []
    monkeypatch.setattr(youtube_jobs, "launch", lambda post_id: fake.launched.append(post_id))
    monkeypatch.setattr(youtube_router, "PART_SIZE", 1024)
    monkeypatch.setattr("src.services.youtube_service.post_limiter", RateLimiter("rl:test-ytpost:", 1000, 86400))
    monkeypatch.setattr(yt, "CHUNK_RETRY_DELAYS", (0, 0, 0))
    return fake


async def _account(db, *, org=None, owner=None, by=None, channel_id="UC123", **kw) -> YouTubeAccount:
    now = utcnow()
    acc = YouTubeAccount(
        organization_id=org.id if org else None, owner_user_id=owner.id if owner else None,
        connected_by_user_id=(by or owner).id if (by or owner) else None,
        channel_id=channel_id, title="Ghost Hands", scopes=SCOPES,
        access_token_enc=encrypt_secret("ya29.1"), refresh_token_enc=encrypt_secret("1//rt"),
        access_token_expires_at=now + timedelta(minutes=50),
    )
    for k, v in kw.items():
        setattr(acc, k, v)
    db.add(acc)
    await db.flush()
    return acc
