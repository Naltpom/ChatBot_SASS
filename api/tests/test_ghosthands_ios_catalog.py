"""Catalogue de l'app sur iPhone : seuls les morceaux du domaine public, repérés par le User-Agent natif d'iOS."""
import asyncio

from src.ghosthands.catalog import access
from src.models.music import MusicSheet

IOS_UA = "GhostHands/12 CFNetwork/1568.300.101 Darwin/24.2.0"
ANDROID_UA = "okhttp/4.12.0"


def _sheet(public_domain: bool) -> MusicSheet:
    return MusicSheet(has_notes=True, published=True, public_domain=public_domain)


def _seen(path: str, ua: str) -> bool:
    seen = {}

    async def app(scope, receive, send):
        seen["public_only"] = access._public_only.get()

    headers = [(b"user-agent", ua.encode())]
    asyncio.run(access.PublicOnlyOnIos(app)({"type": "http", "path": path, "headers": headers}, None, None))
    return seen["public_only"]


def test_ios_user_agent():
    assert access.is_ios_client(IOS_UA)
    assert not access.is_ios_client(ANDROID_UA)
    assert not access.is_ios_client("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) Safari/605.1.15")


def test_middleware_marks_only_ios_app_requests():
    assert _seen("/api/music/app/catalog", IOS_UA)
    assert not _seen("/api/music/app/catalog", ANDROID_UA)
    assert not _seen("/api/music/sheets", IOS_UA)
    assert not access._public_only.get()


def test_middleware_off_with_setting(monkeypatch):
    monkeypatch.setattr(access.settings, "GH_IOS_PUBLIC_DOMAIN_ONLY", False)
    assert not _seen("/api/music/app/catalog", IOS_UA)


def test_is_listed_hides_protected_on_ios():
    token = access._public_only.set(True)
    try:
        assert access.is_listed(_sheet(True))
        assert not access.is_listed(_sheet(False))
        assert "public_domain" in str(access.listed())
    finally:
        access._public_only.reset(token)
    assert access.is_listed(_sheet(False))
    assert "public_domain" not in str(access.listed())
