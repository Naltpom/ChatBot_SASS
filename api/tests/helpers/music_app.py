import base64
import hashlib
import html
import re
import secrets
from urllib.parse import parse_qs, urlparse
import pytest
from src.core.config import settings
from src.routers import music_app
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)


@pytest.fixture
def ghapp(music, monkeypatch):
    async def _always(key):
        return True
    for lim in (music_app.connect_limiter, music_app.token_limiter, music_app.billing_limiter):
        monkeypatch.setattr(lim, "check", _always)
    monkeypatch.setattr(settings, "MOCK_BILLING", True)
    monkeypatch.setattr(settings, "GH_CREATOR_FOR_ALL", False)
    monkeypatch.setattr(settings, "GOOGLE_PLAY_RTDN_TOKEN", "rtdn-secret")
    return music


def _pkce():
    verifier = secrets.token_urlsafe(48)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


async def _link(c, user):
    verifier, challenge = _pkce()
    h = c.as_(user)
    r = await h.post("/api/music/app/connect", data={"redirect_uri": "ghosthands://auth", "challenge": challenge,
                                                     "state": "s1"})
    assert r.status_code == 200, r.text
    loc = html.unescape(re.search(r'content="0;url=([^"]+)"', r.text).group(1))
    assert loc.startswith("ghosthands://auth?")
    code = parse_qs(urlparse(loc).query)["code"][0]
    h.cookies.clear()
    r = await h.post("/api/music/app/token", json={"code": code, "verifier": verifier, "platform": "android"})
    assert r.status_code == 200, r.text
    r2 = await h.post("/api/music/app/token", json={"code": code, "verifier": verifier})
    assert r2.status_code == 400
    return r.json()


def _bearer(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}
