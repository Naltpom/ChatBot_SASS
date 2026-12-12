"""Registre des plateformes (src/services/platforms) : chaque plateforme branchée implémente toute l'interface.

Pendant la Phase 1 du refactoring, les adaptateurs sont des squelettes : `test_adapter_complete` échoue tant que
leurs méthodes ne sont pas écrites (c'est voulu). Les autres tests vérifient ce qui ne doit jamais changer :
ordre du registre, libellés, Literal FastAPI (mêmes 422), natures de publication, hygiène des imports.
"""
import inspect
import os
import subprocess
import sys
import types
from datetime import timedelta
from typing import Literal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError
from sqlalchemy import inspect as sa_inspect

from src.models.cm import KIND_PLATFORMS, PLATFORMS, POST_KINDS
from src.services import platforms
from src.services.platforms import base

OLD_LITERAL = Literal["tiktok", "youtube", "instagram", "threads", "facebook", "podcast", "linkedin"]

ADAPTERS = list(platforms.ALL)
IDS = [a.name for a in ADAPTERS]


# --------------------------------------------------------------------------
# Ordre et contenu du registre (valeurs historiques, à ne pas changer)
# --------------------------------------------------------------------------

def test_order_is_historic():
    assert platforms.NAMES == ("tiktok", "youtube", "instagram", "threads", "facebook", "podcast", "linkedin")
    assert platforms.NAMES == PLATFORMS
    assert tuple(a.name for a in platforms.ALL) == platforms.NAMES


def test_inbox_order_is_historic():
    # cm_inbox.INBOX_MODELS : ordre propre (instagram d'abord), sans TikTok.
    assert tuple(a.name for a in platforms.INBOX) == ("instagram", "youtube", "threads", "facebook")


def test_kind_platforms_match_models():
    assert tuple(base.KNOWN_KINDS) == tuple(POST_KINDS)
    assert platforms.kind_platforms() == KIND_PLATFORMS
    assert list(platforms.kind_platforms()) == list(KIND_PLATFORMS)


def test_compat_mappings():
    from src.models.cm import FacebookPage, InstagramAccount, LinkedInAccount, ThreadsAccount
    from src.models.cm_podcast import CmPodcastShow
    from src.models.tiktok import TikTokAccount
    from src.models.youtube import YouTubeAccount
    from src.services import (cm_podcast, facebook_service, instagram_service, linkedin_service, threads_service,
                              tiktok_service, youtube_service)

    assert platforms.mapping("model") == {"tiktok": TikTokAccount, "youtube": YouTubeAccount,
                                          "instagram": InstagramAccount, "threads": ThreadsAccount,
                                          "facebook": FacebookPage, "podcast": CmPodcastShow,
                                          "linkedin": LinkedInAccount}
    assert platforms.mapping("service") == {"tiktok": tiktok_service, "youtube": youtube_service,
                                            "instagram": instagram_service, "threads": threads_service,
                                            "facebook": facebook_service, "podcast": cm_podcast,
                                            "linkedin": linkedin_service}
    assert platforms.labels() == {"tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram",
                                  "threads": "Threads", "facebook": "Facebook", "podcast": "Podcast",
                                  "linkedin": "LinkedIn"}
    assert platforms.mapping("account_label") == {"tiktok": "Compte TikTok", "youtube": "Chaîne YouTube",
                                                  "instagram": "Compte Instagram", "threads": "Profil Threads",
                                                  "facebook": "Page Facebook", "podcast": "Émission",
                                                  "linkedin": "Profil LinkedIn"}
    assert platforms.mapping("access_label") == {"tiktok": "Ce compte TikTok", "youtube": "Cette chaîne YouTube",
                                                 "instagram": "Ce compte Instagram", "threads": "Ce profil Threads",
                                                 "facebook": "Cette Page Facebook", "podcast": "Cette émission",
                                                 "linkedin": "Ce profil LinkedIn"}
    assert platforms.mapping("ext_key") == {"tiktok": "open_id", "youtube": "channel_id", "instagram": "ig_user_id",
                                            "threads": "threads_user_id", "facebook": "page_id", "podcast": "slug",
                                            "linkedin": "author_urn"}
    assert platforms.mapping("name_cols") == {
        "tiktok": ("display_name", "username", "open_id"), "youtube": ("title", "handle", "channel_id"),
        "instagram": ("username", "name", "ig_user_id"), "threads": ("username", "name", "threads_user_id"),
        "facebook": ("name", "username", "page_id"), "podcast": ("title", "slug"),
        "linkedin": ("name", "author_urn", "member_sub")}
    assert {a.name: a.inbox_sync_every for a in platforms.INBOX} == {
        "instagram": timedelta(minutes=15), "youtube": timedelta(minutes=5), "threads": timedelta(minutes=10),
        "facebook": timedelta(minutes=15)}
    assert {a.name: (a.health_key or a.name) for a in platforms.ALL} == {
        "tiktok": "tiktok", "youtube": "youtube", "instagram": "instagram_api", "threads": "threads",
        "facebook": "facebook", "podcast": "podcast", "linkedin": "linkedin"}
    assert [a.name for a in platforms.ALL if a.pulls_media] == ["instagram", "threads", "facebook"]
    assert [a.name for a in platforms.ALL if a.connect_explicit_only] == ["tiktok", "youtube"]
    assert [a.name for a in platforms.ALL if a.clears_token_on_invalid] == ["instagram", "threads", "facebook",
                                                                           "linkedin"]
    assert {a.name: a.stats_metrics for a in platforms.ALL if a.stats_metrics is not None} == {
        "tiktok": ("followers", "views", "likes", "comments", "shares"),
        "youtube": ("followers", "views", "likes", "comments"),
        "instagram": ("followers", "views", "likes", "comments", "shares", "saves"),
        "threads": ("followers", "views", "likes", "comments", "shares"),
        "facebook": ("followers", "views", "likes", "comments"),
        "podcast": ("views",),
        "linkedin": ()}
    assert [a.name for a in platforms.ALL if not a.oauth_state_scope] == ["podcast"]
    assert [a.name for a in platforms.ALL if not a.manual_switch] == ["podcast"]


def test_get_find():
    for a in platforms.ALL:
        assert platforms.get(a.name) is a
        assert platforms.find(a.name) is a
        assert platforms.by_model(a.model) is a
    with pytest.raises(KeyError):
        platforms.get("myspace")
    with pytest.raises(ValueError):
        platforms.get("myspace")
    assert platforms.find("myspace") is None
    assert platforms.find(None) is None


# --------------------------------------------------------------------------
# PlatformName : même comportement FastAPI / Pydantic que l'ancien Literal écrit à la main
# --------------------------------------------------------------------------

def test_platform_name_pydantic_same_errors():
    class Old(BaseModel):
        platform: OLD_LITERAL

    class New(BaseModel):
        platform: platforms.PlatformName

    assert New(platform="threads").platform == "threads"
    with pytest.raises(ValidationError) as old:
        Old(platform="myspace")
    with pytest.raises(ValidationError) as new:
        New(platform="myspace")
    assert new.value.errors() == old.value.errors()
    assert New.model_json_schema()["properties"] == Old.model_json_schema()["properties"]


def test_platform_name_fastapi_same_422_and_openapi():
    app = FastAPI()

    @app.get("/old/{platform}")
    async def old(platform: OLD_LITERAL):
        return {"p": platform}

    @app.get("/new/{platform}")
    async def new(platform: platforms.PlatformName):
        return {"p": platform}

    client = TestClient(app)
    assert client.get("/new/facebook").json() == {"p": "facebook"}
    r_old, r_new = client.get("/old/myspace"), client.get("/new/myspace")
    assert r_new.status_code == r_old.status_code == 422
    assert r_new.json() == r_old.json()
    spec = app.openapi()["paths"]
    assert spec["/new/{platform}"]["get"]["parameters"][0]["schema"] == \
        spec["/old/{platform}"]["get"]["parameters"][0]["schema"]


# --------------------------------------------------------------------------
# Chaque adaptateur est complet et cohérent
# --------------------------------------------------------------------------

@pytest.mark.parametrize("adapter", ADAPTERS, ids=IDS)
def test_adapter_complete(adapter):
    """Aucune méthode abstraite restante (échoue tant que l'adaptateur est un squelette de la Phase 1)."""
    missing = getattr(adapter, "_incomplete", ())
    assert not missing, f"{adapter.name} : méthodes à écrire : {', '.join(missing)}"
    assert not inspect.isabstract(type(adapter))


@pytest.mark.parametrize("adapter", ADAPTERS, ids=IDS)
def test_adapter_identity(adapter):
    assert isinstance(adapter, base.PlatformAdapter)
    for attr in ("name", "label", "account_label", "access_label", "ext_key", "error_name"):
        value = getattr(adapter, attr)
        assert isinstance(value, str) and value.strip(), f"{adapter.name}.{attr} vide"
    assert isinstance(adapter.oauth_state_scope, str)
    assert adapter.name == adapter.name.lower() and adapter.name.isidentifier()
    if adapter.oauth_state_scope:          # comptes OAuth : « Compte TikTok », « Ce compte TikTok »…
        assert adapter.label in adapter.account_label and adapter.label in adapter.access_label
    assert adapter.name_cols and all(isinstance(c, str) for c in adapter.name_cols)
    assert adapter.kinds and "video" in adapter.kinds
    assert set(adapter.kinds) <= set(base.KNOWN_KINDS)
    assert isinstance(adapter.inbox_sync_every, timedelta)


@pytest.mark.parametrize("adapter", ADAPTERS, ids=IDS)
def test_adapter_model_is_mapped(adapter):
    mapper = sa_inspect(adapter.model)          # lève si la classe n'est pas mappée
    cols = set(mapper.columns.keys())
    assert adapter.ext_key in cols
    assert set(adapter.name_cols) <= cols
    # Colonnes lues par le code générique pour toute plateforme ; permissions accordées : comptes OAuth seulement.
    assert {"id", "organization_id", "owner_user_id", "revoked_at", "needs_reconnect", "created_at"} <= cols
    assert "connected_by_user_id" in mapper.all_orm_descriptors.keys()
    if adapter.oauth_state_scope:
        assert "scopes" in cols
    if adapter.meta_user_attr:
        assert adapter.meta_user_attr in cols


@pytest.mark.parametrize("adapter", ADAPTERS, ids=IDS)
def test_adapter_service_module(adapter):
    svc = adapter.service
    assert isinstance(svc, types.ModuleType)
    assert issubclass(adapter.error_class, Exception)
    assert issubclass(adapter.reconnect_class, Exception)
    for fn in ("is_enabled", "clear_tokens"):
        assert callable(getattr(svc, fn)), f"{svc.__name__}.{fn} absent"


def _overrides(adapter, method: str) -> bool:
    return getattr(type(adapter), method) is not getattr(base.PlatformAdapter, method)


@pytest.mark.parametrize("adapter", ADAPTERS, ids=IDS)
def test_capabilities_have_methods(adapter):
    """Une capacité annoncée par un drapeau a sa méthode (pas le défaut de la base)."""
    if adapter.has_inbox:
        for m in ("sync_video_comments", "reply_comment", "hide_comment"):
            assert _overrides(adapter, m), f"{adapter.name}.{m}"
    if adapter.supports_private_reply:
        assert _overrides(adapter, "private_reply")
    if adapter.supports_dm:
        assert adapter.dm_pending_code
        for m in ("dm_check", "dm_self_id", "dm_live_ids", "dm_conversations", "dm_messages", "dm_subscribe", "dm_send"):
            assert _overrides(adapter, m), f"{adapter.name}.{m}"
    if adapter.meta_user_attr or adapter.signed_request_bad_status != 403:
        assert _overrides(adapter, "parse_signed_request")


@pytest.mark.parametrize("adapter", ADAPTERS, ids=IDS)
def test_keyword_flags_match_methods(adapter):
    """Capacités de réponse déduites des méthodes redéfinies, jamais posées à la main."""
    assert adapter.supports_comment_reply == _overrides(adapter, "reply_comment")
    assert adapter.supports_dm_reply == _overrides(adapter, "dm_reply")
    assert adapter.supports_private_reply == _overrides(adapter, "private_reply")
    comment = adapter.has_inbox and (_overrides(adapter, "reply_comment") or _overrides(adapter, "private_reply"))
    dm = _overrides(adapter, "dm_reply") and adapter.pushes_dm
    assert adapter.keyword_triggers == tuple(t for t, on in (("comment", comment), ("dm", dm)) if on)
    assert tuple(adapter.keyword_replies) == adapter.keyword_triggers
    if comment:
        assert ("reply" in adapter.keyword_replies["comment"]) == _overrides(adapter, "reply_comment")
        assert ("private_reply" in adapter.keyword_replies["comment"]) == _overrides(adapter, "private_reply")
    if dm:
        assert adapter.keyword_replies["dm"] == ("dm",)
    # Une réponse a sa fenêtre déclarée ; un message privé reçu suppose la messagerie de la boîte.
    assert (adapter.private_reply_window is not None) == _overrides(adapter, "private_reply")
    assert (adapter.dm_reply_window is not None) == _overrides(adapter, "dm_reply")
    if _overrides(adapter, "dm_reply"):
        assert adapter.supports_dm
    if adapter.supports_keywords:
        assert adapter.keyword_triggers


def test_unique_names_and_models():
    assert len(set(platforms.NAMES)) == len(platforms.NAMES)
    assert len({a.model for a in platforms.ALL}) == len(platforms.ALL)
    scopes = [a.oauth_state_scope for a in platforms.ALL if a.oauth_state_scope]
    assert len(set(scopes)) == len(scopes)


# --------------------------------------------------------------------------
# Plateforme factice : register / registered
# --------------------------------------------------------------------------

class _Fake(base.PlatformAdapter):
    name = "fakebook"
    label = "Fakebook"
    account_label = "Compte Fakebook"
    access_label = "Ce compte Fakebook"
    ext_key = "page_id"
    name_cols = ("name",)
    error_name = "FacebookError"
    oauth_state_scope = "fakebook_oauth"

    def account_name(self, acc): return acc.name
    def slug_handle(self, acc): return acc.name
    def avatar(self, acc): return None
    def stats_available(self, acc): return False
    def can_publish(self, acc): return False
    def view_extras(self, acc): return {}
    def normalize_options(self, acc, options, post_title, post_caption): return {}
    def check_video(self, acc, mime, duration, size): return None
    async def dispatch(self, db, t, post): return None
    async def follow(self, db, t, post, now): return None
    async def sync_stats(self, db, acc, full=False): return None
    async def valid_token(self, db, acc): return "x"
    def inbox_capabilities(self, acc): return {}


def test_register_fake_platform():
    fake = _Fake()
    assert not inspect.isabstract(_Fake)
    before = platforms.NAMES
    with platforms.registered(fake):
        assert platforms.NAMES == before + ("fakebook",)
        assert platforms.get("fakebook") is fake
        assert fake.check_image("image/png", 1) == \
            "Fakebook : publication d'images non prise en charge (vidéo seulement)."
    assert platforms.NAMES == before
    assert platforms.find("fakebook") is None
    with pytest.raises(ValueError):
        platforms.register(platforms.ALL[0])


# --------------------------------------------------------------------------
# Hygiène des imports : le paquet ne charge ni cm_service, ni cm_jobs, ni cm_inbox, ni les routeurs
# --------------------------------------------------------------------------

def test_platforms_import_is_light():
    code = ("import sys; import src.services.platforms; "
            "bad = [m for m in sys.modules if m.startswith('src.routers') or m in "
            "('src.services.cm_service', 'src.services.cm_jobs', 'src.services.cm_inbox', 'src.services.cm_access', "
            "'src.services.cm_account_data', 'src.main')]; "
            "assert not bad, bad")
    api_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    res = subprocess.run([sys.executable, "-c", code], cwd=api_dir, capture_output=True, text=True, env=os.environ)
    assert res.returncode == 0, res.stderr[-2000:]
