"""Taille maximale d'un fichier publié par cm : limite de chaque réseau, la plus petite pour plusieurs comptes, plafond
du mode d'envoi (par l'API ou direct au bucket), refus 413 qui nomme le réseau. Sans base de données."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.core.config import Settings, settings
from src.cm.apps.content.posts import create as cm_post_create
from src.cm.apps.content.posts import ready as cm_post_ready
from src.cm.apps.content.post_uploads import limits
from src.services import instagram_service as ig
from src.cm import platforms

MIB = 1024 * 1024
GIB = 1024 * MIB
DIRECT = limits.UPLOAD_DIRECT


@pytest.fixture(autouse=True)
def default_upload_settings(monkeypatch):
    """Réglages de production, pas ceux d'un .env local."""
    for name in ("CM_MAX_UPLOAD_MB", "CM_DIRECT_MAX_UPLOAD_MB", "TIKTOK_MAX_UPLOAD_MB", "YOUTUBE_MAX_UPLOAD_MB"):
        monkeypatch.setattr(settings, name, Settings.model_fields[name].default)


@pytest.mark.parametrize("platform, kind, limit", [
    ("youtube", "video", 256 * GIB),
    ("tiktok", "video", 4_000_000_000),
    ("instagram", "video", 300 * MIB),
    ("instagram", "story", 100 * MIB),
    ("threads", "video", GIB),
    ("facebook", "video", GIB),
    ("facebook", "story", GIB),
    ("linkedin", "video", 500 * MIB),
])
def test_each_network_has_its_own_limit_in_direct_upload(platform, kind, limit):
    assert limits.upload_max_bytes([platform], kind, DIRECT) == (limit, platform)


@pytest.mark.parametrize("names, expected", [
    (["youtube", "tiktok"], (4_000_000_000, "tiktok")),
    (["youtube", "tiktok", "linkedin", "threads"], (500 * MIB, "linkedin")),
    (["threads", "instagram", "youtube"], (300 * MIB, "instagram")),
])
def test_smallest_limit_applies_with_several_accounts(names, expected):
    assert limits.upload_max_bytes(names, "video", DIRECT) == expected


def test_upload_through_api_stays_at_one_gigabyte():
    assert limits.upload_max_bytes(["youtube"]) == (GIB, None)
    assert limits.upload_max_bytes(["youtube", "tiktok"]) == (GIB, None)
    assert limits.upload_max_bytes(["youtube", "instagram"]) == (300 * MIB, "instagram")
    assert limits.upload_max_bytes(["facebook"]) == (GIB, "facebook")


def test_direct_guard_caps_youtube(monkeypatch):
    monkeypatch.setattr(settings, "CM_DIRECT_MAX_UPLOAD_MB", 2048)
    assert limits.upload_max_bytes(["youtube"], "video", DIRECT) == (2 * GIB, "youtube")
    assert limits.upload_max_bytes(["tiktok"], "video", DIRECT) == (2 * GIB, None)
    assert limits.upload_max_bytes([], "video", DIRECT) == (2 * GIB, None)


def test_network_without_own_limit_and_other_kinds_keep_one_gigabyte():
    assert limits.upload_max_bytes(["podcast"], "video", DIRECT) == (GIB, None)
    assert limits.upload_max_bytes(["podcast", "youtube"], "video", DIRECT) == (GIB, None)
    for kind in ("image", "carousel", "document", "audio"):
        assert limits.upload_max_bytes(["linkedin", "instagram", "podcast"], kind, DIRECT) == (GIB, None)


def test_too_large_message_names_the_network_and_its_limit():
    assert limits.too_large_message(4_000_000_000, "tiktok") == "Vidéo trop volumineuse pour TikTok (3,7 Go maximum)."
    assert limits.too_large_message(256 * GIB, "youtube") == "Vidéo trop volumineuse pour YouTube (256 Go maximum)."
    assert limits.too_large_message(500 * MIB, "linkedin") == (
        f"Vidéo trop volumineuse pour {platforms.get('linkedin').label} (500 Mo maximum).")
    assert limits.too_large_message(GIB, None) == "Vidéo trop volumineuse (1024 Mo maximum)."


def test_adapters_accept_up_to_the_network_limit():
    youtube, tiktok = platforms.get("youtube"), platforms.get("tiktok")
    assert youtube.check_video(None, "video/mp4", 60, 256 * GIB) is None
    assert youtube.check_video(None, "video/mp4", 60, 256 * GIB + 1) == "YouTube : vidéo trop volumineuse."
    assert tiktok.check_video(None, "video/mp4", 60, 4_000_000_000) is None
    assert tiktok.check_video(None, "video/mp4", 60, 4_000_000_001) == "TikTok : vidéo trop volumineuse."


def test_discovery_limits_follow_the_network_limits(monkeypatch):
    youtube, tiktok = platforms.get("youtube"), platforms.get("tiktok")
    assert tiktok.discussion_limits(10 * GIB)["max_bytes"] == 4_000_000_000
    assert youtube.discussion_limits(10 * GIB)["max_bytes"] == 10 * GIB
    assert tiktok.discussion_limits(GIB)["max_bytes"] == youtube.discussion_limits(GIB)["max_bytes"] == GIB
    monkeypatch.setattr(settings, "CM_DIRECT_MAX_UPLOAD_MB", 2048)
    assert youtube.discussion_limits(10 * GIB)["max_bytes"] == 2 * GIB


def _target(platform: str) -> SimpleNamespace:
    return SimpleNamespace(platform=platform, account_id=1, account=None, scheduled_at=None, options={})


async def _plan(monkeypatch, size: int, names: list[str], **kw):
    async def allowed(*a, **k):
        return None
    monkeypatch.setattr(cm_post_ready.cm_quotas, "require_kind", allowed)
    return await cm_post_ready.plan(None, None, None, title="t", caption="", targets=[_target(n) for n in names],
                                    size=size, **kw)


@pytest.mark.asyncio
async def test_plan_refuses_over_the_network_limit_with_413(monkeypatch):
    with pytest.raises(HTTPException) as e:
        await _plan(monkeypatch, 4_000_000_001, ["youtube", "tiktok"], upload=DIRECT)
    assert e.value.status_code == 413
    assert e.value.detail == "Vidéo trop volumineuse pour TikTok (3,7 Go maximum)."


@pytest.mark.asyncio
async def test_plan_through_api_keeps_one_gigabyte(monkeypatch):
    with pytest.raises(HTTPException) as e:
        await _plan(monkeypatch, GIB + 1, ["youtube"])
    assert (e.value.status_code, e.value.detail) == (413, "Vidéo trop volumineuse (1024 Mo maximum).")


@pytest.mark.asyncio
async def test_plan_story_uses_the_story_limit(monkeypatch):
    with pytest.raises(HTTPException) as e:
        await _plan(monkeypatch, 100 * MIB + 1, ["instagram"], kind="story", upload=DIRECT)
    assert (e.value.status_code, e.value.detail) == (413, "Vidéo trop volumineuse pour Instagram (100 Mo maximum).")


@pytest.mark.asyncio
async def test_routine_video_refused_over_the_network_limit(monkeypatch, tmp_path):
    async def tenant(*a, **k):
        return SimpleNamespace()
    monkeypatch.setattr(cm_post_create.cm_tenant, "tenant", tenant)
    monkeypatch.setattr(cm_post_create.cm_access, "require", lambda *a, **k: None)
    monkeypatch.setattr(ig, "MAX_VIDEO_SIZE", 10)
    source = tmp_path / "v.mp4"
    source.write_bytes(b"\0" * 11)
    with pytest.raises(cm_post_create.VideoRefused) as e:
        await cm_post_create.create_video_post(None, SimpleNamespace(id=1), str(source), title="t",
                                               targets=[cm_post_create.TargetSpec(platform="instagram")])
    assert e.value.status == 413
    assert e.value.detail == "Vidéo trop volumineuse pour Instagram (10 o maximum)."
