"""PKCE S256 des flux OAuth Google (YouTube, Google Drive) : bilan « flux sécurisés » de la Google Auth Platform."""
import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest

from src.core.config import settings
from src.services import google_pkce
from src.cm.apps.content.archive import service as cm_archive
from src.services import youtube_service as yt


def _s256(v: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()


def test_verifier_is_rfc_compliant_stable_and_per_state():
    v = google_pkce.verifier("state-1")
    assert 43 <= len(v) <= 128 and all(c.isalnum() or c in "-_" for c in v)
    assert v == google_pkce.verifier("state-1") != google_pkce.verifier("state-2")
    assert google_pkce.challenge("state-1") == _s256(v)
    assert google_pkce.token_params(None) == {}


def test_youtube_authorize_url_sends_s256_challenge(monkeypatch):
    monkeypatch.setattr(settings, "YOUTUBE_CLIENT_ID", "cid")
    q = parse_qs(urlparse(yt.authorize_url("ST")).query)
    assert q["code_challenge_method"] == ["S256"]
    assert q["code_challenge"] == [_s256(google_pkce.verifier("ST"))]


def test_drive_authorize_url_sends_s256_challenge():
    q = parse_qs(urlparse(cm_archive.authorize_url("ST")).query)
    assert q["code_challenge_method"] == ["S256"] and q["code_challenge"] == [google_pkce.challenge("ST")]


@pytest.mark.asyncio
async def test_exchange_sends_verifier(monkeypatch):
    sent = {}

    async def fake_yt(path, data):
        sent["yt"] = data
        return {"access_token": "a"}

    async def fake_drive(data):
        sent["drive"] = data
        return {"access_token": "a"}

    monkeypatch.setattr(yt, "_oauth_post", fake_yt)
    monkeypatch.setattr(cm_archive, "_token_post", fake_drive)
    await yt.exchange_code("c", "cm", state="ST")
    await cm_archive.exchange_code("c", state="ST")
    assert sent["yt"]["code_verifier"] == sent["drive"]["code_verifier"] == google_pkce.verifier("ST")
