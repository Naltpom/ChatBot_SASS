"""cm/core/oauth.py : ce que les flux de connexion (TikTok, YouTube, Instagram, Threads, Facebook) partagent.

Sans base ni réseau : les refus du state (avant tout accès à la base), les erreurs Meta, le signed_request (clé de
l'app concernée, via l'adaptateur) et les textes de l'adaptateur. Les parcours complets sont couverts par
test_tiktok, test_youtube, test_cm (Instagram) et test_cm_meta.
"""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.core.security import _encode
from src.cm.core import oauth as cm_oauth
from src.cm import platforms


class _Body:
    def __init__(self, state: str, code: str = "abc"):
        self.state, self.code = state, code


def _state(scope: str, sub: str = "7", **kw) -> str:
    return _encode({"sub": sub, "scope": scope, "org": None, "jti": "j" * 32, "grp": None, **kw}, timedelta(minutes=5))


class _NoStore:
    async def claim(self, jti):  # pragma: no cover - jamais atteint : refus avant
        raise AssertionError("le state refusé ne doit pas être consommé")


USER = SimpleNamespace(id=7)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["tiktok", "youtube", "instagram", "threads", "facebook"])
async def test_bad_state_messages(name):
    a = platforms.get(name)
    claims: dict = {}
    with pytest.raises(HTTPException) as e:
        await cm_oauth.verify_state(a, _Body("pas-un-jwt"), None, USER, claims, store=_NoStore())
    assert e.value.status_code == 400 and e.value.detail == a.oauth_bad_state_message
    assert claims["_why"] == "state illisible ou expiré (DecodeError)"


@pytest.mark.asyncio
async def test_state_of_another_platform_is_refused():
    """Un state Threads présenté à la connexion Facebook (même app Meta) : refusé, sans être consommé."""
    claims: dict = {}
    with pytest.raises(HTTPException) as e:
        await cm_oauth.verify_state(platforms.get("facebook"), _Body(_state("threads_oauth")), None, USER, claims,
                                    store=_NoStore())
    assert e.value.status_code == 400 and claims["_why"] == "state d'un autre usage"


@pytest.mark.asyncio
async def test_state_of_another_person_is_refused():
    claims: dict = {}
    with pytest.raises(HTTPException):
        await cm_oauth.verify_state(platforms.get("instagram"), _Body(_state("instagram_oauth", sub="8")), None, USER,
                                    claims, store=_NoStore())
    assert claims["_why"] == "connexion lancée par l'utilisateur 8, terminée par 7"


@pytest.mark.asyncio
async def test_grouped_check_and_on_fail():
    """TikTok : usage, personne et jti en un contrôle ; journal appelé avec le state décodé (ou non)."""
    seen = []

    async def on_fail(c, decoded):
        seen.append((c["_why"], decoded))

    tt = platforms.get("tiktok")
    with pytest.raises(HTTPException):
        await cm_oauth.verify_state(tt, _Body(_state("tiktok_oauth", sub="9")), None, USER, {}, store=_NoStore(),
                                    grouped_check=True, on_fail=on_fail)
    with pytest.raises(HTTPException):
        await cm_oauth.verify_state(tt, _Body("x#_"), None, USER, {}, store=_NoStore(), grouped_check=True,
                                    on_fail=on_fail)
    assert seen == [("lancée par 9, terminée par 7, usage tiktok_oauth", True),
                    ("state illisible ou expiré (DecodeError)", False)]


@pytest.mark.asyncio
async def test_hash_fragment_is_cut_only_when_asked():
    b = _Body("x#_", code="c#_")
    with pytest.raises(HTTPException):
        await cm_oauth.verify_state(platforms.get("threads"), b, None, USER, {}, store=_NoStore())
    assert (b.code, b.state) == ("c", "x")
    b = _Body("x#_", code="c#_")
    with pytest.raises(HTTPException):
        await cm_oauth.verify_state(platforms.get("youtube"), b, None, USER, {}, store=_NoStore(), split_hash=False,
                                    grouped_check=True)
    assert (b.code, b.state) == ("c#_", "x#_")


@pytest.mark.asyncio
async def test_why_detail_keeps_unverified_fields():
    """Instagram : state expiré, ses champs utiles gardés pour le journal (jamais le state lui-même)."""
    expired = _encode({"sub": "7", "scope": "instagram_oauth", "jti": "k" * 32, "org": 3}, timedelta(seconds=-5))
    claims: dict = {}
    with pytest.raises(HTTPException):
        await cm_oauth.verify_state(platforms.get("instagram"), _Body(expired), None, USER, claims, store=_NoStore(),
                                    why_detail=True)
    assert claims["_why"].startswith("state illisible ou expiré (ExpiredSignatureError: ")
    assert claims["org"] == 3 and claims["sub"] == "7" and "scope" not in claims


def test_meta_http_codes():
    def err(code, http):
        return SimpleNamespace(code=code, http_status=http, describe=lambda: f"{code}/{http}")
    assert cm_oauth.meta_http(err("rate_limited", 400)).status_code == 429
    assert cm_oauth.meta_http(err("network", 0)).status_code == 502
    assert cm_oauth.meta_http(err("x", 403)).status_code == 400
    assert cm_oauth.meta_http(err("x", 0)).status_code == 400
    assert cm_oauth.meta_http(err("x", 500)).detail == "x/500"
    from src.routers import cm_instagram as cm_instagram_router
    from src.cm.apps.community.meta import router as cm_meta
    assert cm_instagram_router._ig_http is cm_oauth.meta_http and cm_meta._meta_http is cm_oauth.meta_http


def test_signed_user_uses_the_adapter(monkeypatch):
    """Threads / Facebook : clé de l'app via l'adaptateur ; signature invalide -> 403 ; sans user_id -> 400."""
    from src.services import threads_service as th
    monkeypatch.setattr(th, "parse_signed_request", lambda sr: None if sr == "bad" else ({} if sr == "anon" else {"user_id": 42}))
    a = platforms.get("threads")
    assert cm_oauth.signed_user(a, "ok", "désautorisation") == "42"
    with pytest.raises(HTTPException) as e:
        cm_oauth.signed_user(a, "bad", "désautorisation")
    assert (e.value.status_code, e.value.detail) == (403, "signed_request invalide")
    with pytest.raises(HTTPException) as e:
        cm_oauth.signed_user(a, "anon", "désautorisation")
    assert (e.value.status_code, e.value.detail) == (400, "signed_request sans user_id")


def test_require_enabled(monkeypatch):
    from src.services import youtube_service as yt
    monkeypatch.setattr(yt, "is_enabled", lambda: False)
    with pytest.raises(HTTPException) as e:
        cm_oauth.require_enabled(platforms.get("youtube"))
    assert (e.value.status_code, e.value.detail) == (503, "Le module YouTube n'est pas disponible pour le moment.")
    monkeypatch.setattr(yt, "is_enabled", lambda: True)
    cm_oauth.require_enabled(platforms.get("youtube"))


def test_router_facades():
    from src.cm.apps.content.post_files import router as cm_post_files_router
    from src.cm.apps.content.targets import router as cm_targets_router
    from src.services import cm_account_stats
    from src.cm.apps.community.inbox import router as inbox_router
    from src.cm.apps.community.meta import router as cm_meta
    assert cm_meta.STATE_SCOPE == {"threads": "threads_oauth", "facebook": "facebook_oauth"}
    assert cm_meta.NAME == {"threads": "Threads", "facebook": "Facebook"}
    assert cm_post_files_router.PULL_PLATFORMS == ("tiktok", "instagram", "threads", "facebook")
    assert cm_account_stats.METRICS == {"tiktok": ["followers", "views", "likes", "comments", "shares"],
                                        "youtube": ["followers", "views", "likes", "comments"],
                                        "instagram": ["followers", "views", "likes", "comments", "shares", "saves"],
                                        "threads": ["followers", "views", "likes", "comments", "shares"],
                                        "facebook": ["followers", "views", "likes", "comments"],
                                        "podcast": ["views"], "linkedin": []}
    assert cm_targets_router.TIKTOK_VIDEO_RE is platforms.tiktok.MANUAL_LINK_RE
    assert inbox_router.DmPlatform.__args__ == ("instagram", "facebook")
    assert cm_meta.MetaPlatform.__args__ == ("threads", "facebook")
