"""Natures ajoutées : photo et carrousel TikTok (liens signés de l'API, ouverts par TIKTOK_PHOTOS), sondage LinkedIn et
lien avec aperçu LinkedIn. Plateformes simulées (aucun appel réseau)."""
import io
from types import SimpleNamespace

import pytest
from PIL import Image

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import KIND_PLATFORMS
from src.models.tiktok import TikTokAccount
from src.cm import platforms
from src.cm.platforms import tiktok as tiktok_platform
from src.cm.platforms import tiktok_photos
from src.cm.platforms.base import Fail
from src.services import cm_jobs
from src.services import linkedin_service as li
from src.services import tiktok_service as tt

TIKTOK = platforms.get("tiktok")
LINKEDIN = platforms.get("linkedin")


def _image(fmt: str, size: tuple[int, int], mode: str = "RGB") -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30)).save(out, fmt)
    return out.getvalue()


def _size(data: bytes) -> tuple[str, tuple[int, int]]:
    with Image.open(io.BytesIO(data)) as im:
        return im.format, im.size


# --------------------------------------------------------------------------- Registre

def test_kinds_declared():
    assert TIKTOK.kinds == ("video", "image", "carousel")
    assert "tiktok" in KIND_PLATFORMS["image"] and "tiktok" in KIND_PLATFORMS["carousel"]
    assert KIND_PLATFORMS["poll"] == ("threads", "linkedin")
    assert TIKTOK.carousel_max == 35 and TIKTOK.carousel_videos is False


def test_tiktok_photos_closed_until_domain_verified(monkeypatch):
    from src.routers.cm import _post_kinds
    monkeypatch.setattr(settings, "TIKTOK_PHOTOS", False)
    kinds = _post_kinds()
    assert "tiktok" not in kinds["image"] and "tiktok" not in kinds["carousel"] and "tiktok" in kinds["video"]
    assert TIKTOK.kind_refused(None, "carousel", {}) == tiktok_platform.PHOTOS_CLOSED
    assert TIKTOK.kind_refused(None, "video", {}) is None
    monkeypatch.setattr(settings, "TIKTOK_PHOTOS", True)
    kinds = _post_kinds()
    assert "tiktok" in kinds["image"] and "tiktok" in kinds["carousel"]
    assert TIKTOK.kind_refused(None, "image", {}) is None


def test_tiktok_photo_options():
    image = TIKTOK.options_schema("carousel")["properties"]
    assert "auto_add_music" in image and "privacy_level" in image and "allow_comment" in image
    assert not {"allow_duet", "allow_stitch", "cover_timestamp_ms", "cover_image"} & set(image)
    assert "auto_add_music" not in TIKTOK.options_schema("video")["properties"]
    acc = SimpleNamespace(scopes="video.publish,video.upload")
    out = TIKTOK.normalize_options(acc, {"privacy_level": "SELF_ONLY", "auto_add_music": True}, "", "Mes photos")
    assert out["auto_add_music"] is True and out["title"] == "Mes photos"
    draft = TIKTOK.normalize_options(acc, {"mode": "draft", "auto_add_music": True}, "", "")
    assert draft["auto_add_music"] is False


@pytest.mark.parametrize("mime,size,error", [
    ("image/jpeg", 1000, None), ("image/png", 1000, None), ("image/webp", 1000, None),
    ("image/gif", 1000, "TikTok : image au format JPEG, PNG ou WebP seulement."),
    ("image/jpeg", tt.PHOTO_MAX_SIZE + 1, "TikTok : image trop lourde (20 Mo maximum)."),
])
def test_tiktok_check_image(mime, size, error):
    assert TIKTOK.check_image(mime, size) == error


# --------------------------------------------------------------------------- Images servies à TikTok

def test_fit_jpeg():
    assert tiktok_photos.fit_jpeg(_image("JPEG", (1080, 1350))) is None
    assert _size(tiktok_photos.fit_jpeg(_image("PNG", (800, 800), "RGBA"))) == ("JPEG", (800, 800))
    assert _size(tiktok_photos.fit_jpeg(_image("JPEG", (3000, 4000)))) == ("JPEG", (1080, 1440))
    assert _size(tiktok_photos.fit_jpeg(_image("WEBP", (4000, 1000)))) == ("JPEG", (1920, 480))


def test_api_media_url_checked_by_the_media_route():
    from src.services import cm_media_links
    from src.services import cm_service as cm
    url = cm_media_links.api_media_url(7, "image/jpeg", 0)
    assert url.startswith(f"{settings.CM_URL.rstrip('/')}/api/cm/media/7/i0/") and url.endswith(".jpg")
    exp, sig = url.rsplit("/", 2)[-2:]
    assert cm.check_media_link(7, int(exp), sig.rsplit(".", 1)[0], 0)
    assert not cm.check_media_link(7, int(exp), sig.rsplit(".", 1)[0], 1)


# --------------------------------------------------------------------------- Envoi et suivi TikTok

class FakeDb:
    def __init__(self, acc):
        self.acc = acc
        self.commits = 0

    async def get(self, model, ident):
        return self.acc if model is TikTokAccount and ident == self.acc.id else None

    async def commit(self):
        self.commits += 1


def _tt_acc():
    return SimpleNamespace(id=3, revoked_at=None, username="old", scopes="video.publish,video.upload")


def _photo_post(kind="carousel"):
    items = [{"path": "/m/a.png", "mime": "image/png"}, {"path": "/m/b.jpg", "mime": "image/jpeg"}]
    return SimpleNamespace(id=1, kind=kind, title="Titre " * 30, items=items if kind == "carousel" else None,
                           media_path="/m/a.jpg" if kind == "image" else None, organization_id=None,
                           owner_user_id=9, user_id=9, duration_sec=None)


def _photo_target(**options):
    return SimpleNamespace(id=21, account_id=3, status="DISPATCHING", notice=None, external_id=None, url=None,
                           tiktok_post_id=None, updated_at=utcnow(),
                           options={"mode": "direct", "title": "Ma légende", "privacy_level": "PUBLIC_TO_EVERYONE",
                                    "allow_comment": True, "auto_add_music": True, **options})


@pytest.fixture
def fake_tiktok(monkeypatch):
    calls = {}
    monkeypatch.setattr(settings, "TIKTOK_PHOTOS", True)
    monkeypatch.setattr(tt, "is_enabled", lambda: True)

    async def token(db, acc):
        return "tok"

    async def info(token):
        return {"creator_username": "moi", "privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"],
                "comment_disabled": False}

    async def check(key):
        return True

    async def count(*a):
        return 0

    async def init(token, post_info, urls, cover, direct=True, is_aigc=False):
        calls["init"] = dict(post_info=post_info, urls=urls, cover=cover, direct=direct, is_aigc=is_aigc)
        return {"publish_id": "p_1"}

    monkeypatch.setattr(tt, "valid_access_token", token)
    monkeypatch.setattr(tt, "creator_info", info)
    monkeypatch.setattr(tt.post_limiter, "check", check)
    monkeypatch.setattr(tiktok_platform, "active_count", count)
    monkeypatch.setattr(tt, "init_photo_post", init)
    return calls


@pytest.mark.asyncio
async def test_dispatch_carousel(fake_tiktok):
    t, post = _photo_target(), _photo_post()
    await TIKTOK.dispatch(FakeDb(_tt_acc()), t, post)
    init = fake_tiktok["init"]
    assert t.status == "PUBLISHING" and t.options["photo_publish_id"] == "p_1" and t.options["username"] == "moi"
    assert init["direct"] is True and len(init["urls"]) == 2
    assert all(u.startswith(f"{settings.CM_URL.rstrip('/')}/api/cm/media/21/i") and u.endswith(".jpg")
               for u in init["urls"])
    assert init["post_info"] == {"description": "Ma légende", "title": post.title[:90],
                                 "privacy_level": "PUBLIC_TO_EVERYONE", "disable_comment": False,
                                 "auto_add_music": True, "brand_content_toggle": False, "brand_organic_toggle": False}


@pytest.mark.asyncio
async def test_dispatch_photo_draft_and_closed(fake_tiktok, monkeypatch):
    t = _photo_target(mode="draft", privacy_level=None)
    await TIKTOK.dispatch(FakeDb(_tt_acc()), t, _photo_post("image"))
    assert fake_tiktok["init"]["direct"] is False and len(fake_tiktok["init"]["urls"]) == 1
    assert "privacy_level" not in fake_tiktok["init"]["post_info"]
    monkeypatch.setattr(settings, "TIKTOK_PHOTOS", False)
    with pytest.raises(Fail) as e:
        await TIKTOK.dispatch(FakeDb(_tt_acc()), _photo_target(), _photo_post())
    assert e.value.code == "photos_closed"


@pytest.mark.asyncio
async def test_dispatch_photo_refused(fake_tiktok, monkeypatch):
    async def refused(*a, **k):
        raise tt.TikTokError("url_ownership_unverified", "", "", 403)
    monkeypatch.setattr(tt, "init_photo_post", refused)
    t = _photo_target()
    with pytest.raises(Fail) as e:
        await TIKTOK.dispatch(FakeDb(_tt_acc()), t, _photo_post())
    assert e.value.code == "url_ownership_unverified" and "vérifié" in e.value.message


@pytest.mark.asyncio
@pytest.mark.parametrize("status,expected", [
    ({"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [123]}, "PUBLISHED"),
    ({"status": "SEND_TO_USER_INBOX"}, "INBOX"),
    ({"status": "FAILED", "fail_reason": "photo_pull_failed"}, "FAILED"),
    ({"status": "PROCESSING_DOWNLOAD"}, "PUBLISHING"),
])
async def test_follow_photos(monkeypatch, status, expected):
    async def token(db, acc):
        return "tok"

    async def fetch(token, publish_id):
        assert publish_id == "p_1"
        return status

    async def record(db, t, post):
        t.status = "PUBLISHED"
    monkeypatch.setattr(tt, "valid_access_token", token)
    monkeypatch.setattr(tt, "publish_status", fetch)
    def fail(t, code, message):
        t.status, t.error_message = "FAILED", message
    monkeypatch.setattr(cm_jobs, "_record_published", record)
    monkeypatch.setattr(cm_jobs, "fail_target", fail)
    t = _photo_target(photo_publish_id="p_1", username="moi", photo_sent_at=utcnow().isoformat())
    t.status = "PUBLISHING"
    await TIKTOK.follow(FakeDb(_tt_acc()), t, _photo_post(), utcnow())
    assert t.status == expected
    if expected == "PUBLISHED":
        assert t.external_id == "123" and t.url == "https://www.tiktok.com/@moi/photo/123"
    if expected == "FAILED":
        assert t.error_message == tt.ERROR_MESSAGES["photo_pull_failed"]


# --------------------------------------------------------------------------- LinkedIn

def _li_acc():
    return SimpleNamespace(id=5, author_urn="urn:li:person:1")


def test_linkedin_poll_options():
    out = LINKEDIN.normalize_options(_li_acc(), {"text": "Votre avis ?", "poll_question": "Le meilleur réseau ?",
                                                 "poll_choices": [" TikTok ", "LinkedIn"]}, "", "")
    assert out["poll_question"] == "Le meilleur réseau ?" and out["poll_choices"] == ["TikTok", "LinkedIn"]
    assert out["poll_duration"] == "THREE_DAYS"
    assert LINKEDIN.kind_refused(_li_acc(), "poll", out) is None
    assert LINKEDIN.kind_refused(_li_acc(), "text", out) == "LinkedIn : les choix de sondage ne vont que sur un sondage."
    assert "2 à 4" in LINKEDIN.kind_refused(_li_acc(), "poll", {**out, "poll_choices": ["a"]})
    assert "30" in LINKEDIN.kind_refused(_li_acc(), "poll", {**out, "poll_choices": ["a", "b" * 31]})
    with pytest.raises(Exception) as e:
        LINKEDIN.normalize_options(_li_acc(), {"poll_question": "x" * 141, "poll_choices": ["a", "b"]}, "", "")
    assert e.value.status_code == 400
    with pytest.raises(Exception):
        LINKEDIN.normalize_options(_li_acc(), {"text": "q", "poll_choices": ["a", "b"], "poll_duration": "1Y"}, "", "")
    assert li.poll_content("Q ?", ["a", "b"], "ONE_DAY") == {
        "poll": {"question": "Q ?", "options": [{"text": "a"}, {"text": "b"}], "settings": {"duration": "ONE_DAY"}}}


def test_linkedin_link_preview():
    out = LINKEDIN.normalize_options(_li_acc(), {"text": "À lire", "link": "https://chapote.fr/blog"}, "", "")
    assert out["link"] == "https://chapote.fr/blog" and out["link_title"] == "chapote.fr"
    assert out["link_description"] is None
    out = LINKEDIN.normalize_options(_li_acc(), {"text": "À lire", "link": "https://chapote.fr/blog",
                                                 "link_description": "Nouveautés"}, "Notre blog", "")
    assert out["link_title"] == "Notre blog" and out["link_description"] == "Nouveautés"
    assert LINKEDIN.kind_refused(_li_acc(), "image", out).startswith("LinkedIn : le lien")
    with pytest.raises(Exception):
        LINKEDIN.normalize_options(_li_acc(), {"text": "x", "link": "pas un lien"}, "", "")
    assert li.article_content("https://a.b", "T", "D") == {"article": {"source": "https://a.b", "title": "T",
                                                                       "description": "D"}}


@pytest.mark.asyncio
async def test_linkedin_content():
    from src.cm.platforms.linkedin import _content
    poll = SimpleNamespace(options={"poll_question": "Q ?", "poll_choices": ["a", "b"], "poll_duration": "SEVEN_DAYS"})
    assert await _content(poll, SimpleNamespace(kind="poll"), "tok", "urn") == li.poll_content("Q ?", ["a", "b"],
                                                                                               "SEVEN_DAYS")
    link = SimpleNamespace(options={"link": "https://a.b", "link_title": "T"})
    assert await _content(link, SimpleNamespace(kind="text"), "tok", "urn") == li.article_content("https://a.b", "T")
    assert await _content(SimpleNamespace(options={}), SimpleNamespace(kind="text"), "tok", "urn") is None
