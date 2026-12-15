"""Adaptateur LinkedIn (cm/platforms/linkedin.py) : options d'une cible, contrôles des fichiers, schéma des options,
envoi (texte, hashtags cliquables, image, plusieurs images, vidéo, vidéo encore en traitement, création non confirmée
jamais refaite, cible reprise par un autre envoi, jeton refusé et effacé, profil à reconnecter),
suivi d'un envoi interrompu, relevé du profil ; puis, sur une vraie base jetable (`real_db`) : GET /config
(LinkedIn annoncé selon la configuration, natures, app installée qui ne connaît pas LinkedIn), texte programmé par le
jeton de service avec la cible `linkedin:@<slug>` et publié à son heure, texte trop long refusé. LinkedIn simulé par
un httpx.MockTransport (aucun appel réseau)."""
import json
from datetime import timedelta
from types import SimpleNamespace
from typing import Optional

import httpx
import pytest
from sqlalchemy import update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import KIND_PLATFORMS, CmTarget, LinkedInAccount
from src.models.user import User
from src.services import cm_jobs, cm_service
from src.cm import platforms
from src.services import linkedin_service as li
from src.services.crypto import encrypt_secret
from src.cm.platforms.base import Fail, Retry

ACCESS = "acc-tok-SECRET-1"
AUTHOR = "urn:li:person:abc123"
UPLOAD = "https://www.linkedin.com/dms-uploads/sp/up"
SERVICE = "svc-linkedin-SECRET"
ADAPTER = platforms.get("linkedin")


class FakeLinkedIn:
    """Réponses programmées par (méthode, chemin, action) ; chaque requête est notée avec son corps."""

    def __init__(self):
        self.routes: dict = {}
        self.requests: list[tuple[httpx.Request, bytes]] = []
        self.on("POST", "/rest/posts", (201, {}, {"x-restli-id": "urn:li:share:7001"}))

    def on(self, method: str, path: str, *responses, action: str = "") -> None:
        self.routes[(method, path, action)] = list(responses)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request, request.read()))
        queue = self.routes.get((request.method, request.url.path, request.url.params.get("action", "")))
        if not queue:
            return httpx.Response(404, json={"message": "inconnu"})
        status, body, *rest = queue.pop(0) if len(queue) > 1 else queue[0]
        return httpx.Response(status, json=body, headers=rest[0] if rest else None)

    def bodies(self, path: str) -> list[dict]:
        return [json.loads(b) for r, b in self.requests if r.url.path == path and b]

    def count(self, method: str, path_start: str) -> int:
        return sum(1 for r, _ in self.requests if r.method == method and r.url.path.startswith(path_start))


@pytest.fixture
def linkedin(monkeypatch):
    fake = FakeLinkedIn()
    monkeypatch.setattr(li, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid-test")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "csecret-SECRET")
    return fake


def _account(**kw) -> LinkedInAccount:
    values = dict(id=5, owner_user_id=1, author_type="person", author_urn=AUTHOR, member_sub="abc123",
                  name="Ada Lovelace", profile_picture_url="https://media.licdn.com/p.jpg",
                  scopes="openid,profile,email,w_member_social", access_token_enc=encrypt_secret(ACCESS),
                  access_token_expires_at=utcnow() + timedelta(days=30), needs_reconnect=False)
    values.update(kw)
    return LinkedInAccount(**values)


class FakeDb:
    """`claimed` : nombre de lignes rendu par le passage en PUBLISHING (0 : cible reprise par un autre envoi)."""

    def __init__(self, acc, claimed: int = 1):
        self.acc = acc
        self.claimed = claimed
        self.commits = 0
        self.rollbacks = 0

    async def get(self, model, ident):
        return self.acc if model is LinkedInAccount and ident == self.acc.id else None

    async def execute(self, stmt):
        return SimpleNamespace(rowcount=self.claimed)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _target(**options) -> SimpleNamespace:
    return SimpleNamespace(id=11, account_id=5, options={"text": "Bonjour", "visibility": "PUBLIC", **options},
                           ig_container_id=None, status="DISPATCHING", attempts=1, notice=None, external_id=None,
                           url=None, updated_at=utcnow())


@pytest.fixture
def published(monkeypatch):
    done = []

    async def record(db, t, post):
        t.status = "PUBLISHED"
        done.append(t)
    monkeypatch.setattr(cm_jobs, "_record_published", record)
    return done


def _file(tmp_path, name: str, data: bytes) -> str:
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


# --------------------------------------------------------------------------- Registre et options

def test_registry_entry():
    assert ADAPTER.kinds == ("video", "image", "text", "carousel", "document")
    assert [k for k, names in KIND_PLATFORMS.items() if "linkedin" in names] == ["video", "image", "text", "carousel",
                                                                                "document"]
    assert ADAPTER.carousel_max == 20 and ADAPTER.carousel_videos is False
    assert ADAPTER.stats_metrics == () and not ADAPTER.has_inbox and ADAPTER.pulls_media is False
    acc = _account()
    assert ADAPTER.account_name(acc) == "Ada Lovelace"
    assert cm_service.account_slug("linkedin", acc) == "linkedin:@ada-lovelace"
    assert ADAPTER.view_extras(acc) == {"author_type": "person", "missing_scopes": []}


def test_can_publish(monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    assert ADAPTER.can_publish(_account())
    assert not ADAPTER.can_publish(_account(scopes="openid,profile"))
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", None)
    assert not ADAPTER.can_publish(_account())


def test_normalize_options():
    acc = _account()
    assert ADAPTER.normalize_options(acc, None, "Titre", "Légende") == \
        {"text": "Légende", "visibility": "PUBLIC", "alt_text": None}
    out = ADAPTER.normalize_options(acc, {"text": "Salut", "visibility": "CONNECTIONS", "hashtags": ["piano"],
                                          "alt_text": "  Un piano  "}, "", "")
    assert out == {"text": "Salut\n\n#piano", "visibility": "CONNECTIONS", "alt_text": "Un piano",
                   "hashtag_links": ["piano"]}
    assert ADAPTER.normalize_options(acc, {"text": "x" * li.TEXT_MAX}, "", "")["text"] == "x" * li.TEXT_MAX
    with pytest.raises(Exception) as e:
        ADAPTER.normalize_options(acc, {"text": "x" * (li.TEXT_MAX + 1)}, "", "")
    assert e.value.status_code == 400 and e.value.detail == "LinkedIn : texte trop long (3000 caractères maximum)."
    with pytest.raises(Exception) as e:
        ADAPTER.normalize_options(acc, {"visibility": "LOGGED_IN"}, "", "")
    assert e.value.status_code == 400


def test_options_schema():
    image = ADAPTER.options_schema("image")["properties"]
    assert set(image) == {"text", "visibility", "alt_text"}
    assert image["visibility"]["enum"] == ["PUBLIC", "CONNECTIONS"] and image["visibility"]["default"] == "PUBLIC"
    assert set(ADAPTER.options_schema("text")["properties"]) == {"text", "visibility"}
    with pytest.raises(ValueError):
        ADAPTER.options_schema("story")


@pytest.mark.parametrize("mime,size,error", [
    ("image/jpeg", 1000, None), ("image/png", 1000, None), ("image/gif", 1000, None),
    ("image/webp", 1000, "LinkedIn : image au format JPEG, PNG ou GIF seulement."),
    ("image/jpeg", li.MAX_IMAGE_SIZE + 1, "LinkedIn : image trop lourde (10 Mo maximum)."),
])
def test_check_image(mime, size, error):
    assert ADAPTER.check_image(mime, size) == error


@pytest.mark.parametrize("mime,duration,size,error", [
    ("video/mp4", 30, 10_000_000, None),
    ("video/quicktime", 30, 10_000_000, "LinkedIn : format non pris en charge (MP4 seulement)."),
    ("video/mp4", 2, 10_000_000, "LinkedIn : vidéo trop courte (3 s minimum)."),
    ("video/mp4", 1801, 10_000_000, "LinkedIn : vidéo trop longue (1801 s pour 30 min maximum)."),
    ("video/mp4", 30, 1000, "LinkedIn : vidéo trop légère (75 Ko minimum)."),
    ("video/mp4", 30, li.MAX_VIDEO_SIZE + 1, "LinkedIn : vidéo trop volumineuse (500 Mo maximum)."),
])
def test_check_video(mime, duration, size, error):
    assert ADAPTER.check_video(None, mime, duration, size) == error


def test_check_text_post():
    assert ADAPTER.check_text_post({"text": ""}) == "LinkedIn : écrivez le texte de la publication."
    assert ADAPTER.check_text_post({"text": "Bonjour"}) is None


# --------------------------------------------------------------------------- Envoi

@pytest.mark.asyncio
async def test_dispatch_text(linkedin, published):
    db, t = FakeDb(_account()), _target(text="(test) @nom #tag * _", visibility="CONNECTIONS")
    await ADAPTER.dispatch(db, t, SimpleNamespace(kind="text"))
    assert published == [t] and t.external_id == "urn:li:share:7001"
    assert t.url == "https://www.linkedin.com/feed/update/urn:li:share:7001"
    sent, = linkedin.bodies("/rest/posts")
    assert sent["author"] == AUTHOR and sent["visibility"] == "CONNECTIONS"
    assert sent["commentary"] == r"\(test\) \@nom \#tag \* \_" and "content" not in sent


@pytest.mark.asyncio
async def test_hashtags_option_clickable(linkedin, published):
    options = ADAPTER.normalize_options(_account(), {"text": "Concert (live) #direct",
                                                     "hashtags": ["piano", "#jazz_2"]}, "", "")
    await ADAPTER.dispatch(FakeDb(_account()), _target(**options), SimpleNamespace(kind="text"))
    sent, = linkedin.bodies("/rest/posts")
    assert sent["commentary"] == "Concert \\(live\\) \\#direct\n\n{hashtag|\\#|piano} {hashtag|\\#|jazz\\_2}"


@pytest.mark.asyncio
async def test_target_taken_by_another_dispatch_not_published(linkedin, published):
    db, t = FakeDb(_account(), claimed=0), _target()
    await ADAPTER.dispatch(db, t, SimpleNamespace(kind="text"))
    assert published == [] and db.rollbacks == 1 and t.status == "DISPATCHING"
    assert linkedin.count("POST", "/rest/posts") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["timeout", "503", "no_urn"])
async def test_unconfirmed_post_fails_without_retry(linkedin, published, monkeypatch, failure):
    if failure == "timeout":
        def handler(request):
            linkedin.requests.append((request, request.read()))
            raise httpx.ReadTimeout("délai dépassé", request=request)
        monkeypatch.setattr(li, "_transport", httpx.MockTransport(handler))
    else:
        linkedin.on("POST", "/rest/posts", (503, {}) if failure == "503" else (201, {}))
    with pytest.raises(Fail) as e:
        await ADAPTER.dispatch(FakeDb(_account()), _target(), SimpleNamespace(kind="text"))
    assert e.value.code == "publish_uncertain"
    assert e.value.message == "LinkedIn n'a pas confirmé la publication : vérifiez votre profil avant de relancer."
    assert linkedin.count("POST", "/rest/posts") == 1 and published == []


@pytest.mark.asyncio
async def test_dispatch_image(linkedin, published, tmp_path):
    linkedin.on("POST", "/rest/images", (200, {"value": {"uploadUrl": UPLOAD, "image": "urn:li:image:1"}}),
                action="initializeUpload")
    linkedin.on("PUT", "/dms-uploads/sp/up", (201, {}))
    t = _target(alt_text="Un piano")
    post = SimpleNamespace(kind="image", media_path=_file(tmp_path, "a.png", b"\x89PNG"), mime_type="image/png")
    await ADAPTER.dispatch(FakeDb(_account()), t, post)
    assert published == [t]
    assert linkedin.bodies("/rest/posts")[0]["content"] == {"media": {"id": "urn:li:image:1", "altText": "Un piano"}}


@pytest.mark.asyncio
async def test_dispatch_carousel(linkedin, published, tmp_path):
    linkedin.on("POST", "/rest/images",
                (200, {"value": {"uploadUrl": UPLOAD, "image": "urn:li:image:1"}}),
                (200, {"value": {"uploadUrl": UPLOAD, "image": "urn:li:image:2"}}), action="initializeUpload")
    linkedin.on("PUT", "/dms-uploads/sp/up", (201, {}))
    items = [{"path": _file(tmp_path, f"{i}.jpg", b"\xff\xd8\xff"), "mime": "image/jpeg"} for i in range(2)]
    await ADAPTER.dispatch(FakeDb(_account()), _target(), SimpleNamespace(kind="carousel", items=items))
    assert linkedin.bodies("/rest/posts")[0]["content"] == \
        {"multiImage": {"images": [{"id": "urn:li:image:1"}, {"id": "urn:li:image:2"}]}}
    assert linkedin.count("PUT", "/dms-uploads") == 2


def _video_routes(fake: FakeLinkedIn) -> None:
    fake.on("POST", "/rest/videos", (200, {"value": {
        "video": "urn:li:video:1", "uploadToken": "",
        "uploadInstructions": [{"uploadUrl": UPLOAD, "firstByte": 0, "lastByte": 9}]}}), action="initializeUpload")
    fake.on("PUT", "/dms-uploads/sp/up", (200, {}, {"ETag": "etag-1"}))
    fake.on("POST", "/rest/videos", (200, {}), action="finalizeUpload")


@pytest.mark.asyncio
async def test_dispatch_video(linkedin, published, tmp_path):
    _video_routes(linkedin)
    t = _target()
    post = SimpleNamespace(kind="video", media_path=_file(tmp_path, "v.mp4", b"0123456789"), mime_type="video/mp4")
    await ADAPTER.dispatch(FakeDb(_account()), t, post)
    assert published == [t] and t.ig_container_id is None
    assert linkedin.bodies("/rest/posts")[0]["content"] == {"media": {"id": "urn:li:video:1"}}


@pytest.mark.asyncio
async def test_video_still_processing_retries_without_new_upload(linkedin, published, tmp_path):
    _video_routes(linkedin)
    linkedin.on("POST", "/rest/posts", (400, {"message": "Video urn:li:video:1 is still PROCESSING"}),
                (201, {}, {"x-restli-id": "urn:li:ugcPost:9"}))
    db, t = FakeDb(_account()), _target()
    post = SimpleNamespace(kind="video", media_path=_file(tmp_path, "v.mp4", b"0123456789"), mime_type="video/mp4")
    with pytest.raises(Retry) as e:
        await ADAPTER.dispatch(db, t, post)
    assert e.value.code == "media_processing"
    assert t.ig_container_id == "urn:li:video:1" and t.status == "PUBLISHING" and db.commits >= 1
    t.notice = "LinkedIn traite encore le fichier envoyé. Nouvel essai automatique dans 1 min."
    await ADAPTER.dispatch(db, t, post)
    assert published == [t] and t.external_id == "urn:li:ugcPost:9" and t.notice is None
    assert linkedin.count("POST", "/rest/videos") == 2 and linkedin.count("PUT", "/dms-uploads") == 1


@pytest.mark.asyncio
async def test_dispatch_rejected_token_marks_reconnect(linkedin, published):
    linkedin.on("POST", "/rest/posts", (401, {"message": "Invalid access token"}))
    acc = _account(refresh_token_enc=encrypt_secret("ref-SECRET"))
    with pytest.raises(Fail) as e:
        await ADAPTER.dispatch(FakeDb(acc), _target(), SimpleNamespace(kind="text"))
    assert e.value.code == "invalid_token" and e.value.reconnect == ("linkedin", 5)
    assert e.value.message == li.ERROR_MESSAGES["invalid_token"] and published == []
    assert acc.needs_reconnect is True and acc.access_token_enc is None and acc.refresh_token_enc is None


@pytest.mark.asyncio
async def test_dispatch_expired_token_needs_reconnect(linkedin, published):
    acc = _account(access_token_expires_at=utcnow() - timedelta(minutes=1))
    with pytest.raises(Fail) as e:
        await ADAPTER.dispatch(FakeDb(acc), _target(), SimpleNamespace(kind="text"))
    assert e.value.code == "reconnect_required" and acc.needs_reconnect is True
    assert linkedin.count("POST", "/rest/posts") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("path,status,code", [("/rest/posts", 429, "rate_limited"),
                                              ("/rest/images", 503, "network")])
async def test_dispatch_transient_errors_retry(linkedin, published, tmp_path, path, status, code):
    linkedin.on("POST", path, (status, {}), action="initializeUpload" if path == "/rest/images" else "")
    post = SimpleNamespace(kind="text") if path == "/rest/posts" else \
        SimpleNamespace(kind="image", media_path=_file(tmp_path, "a.png", b"\x89PNG"), mime_type="image/png")
    with pytest.raises(Retry) as e:
        await ADAPTER.dispatch(FakeDb(_account()), _target(), post)
    assert e.value.code == code


@pytest.mark.asyncio
async def test_dispatch_refused_before_any_call(linkedin, published):
    with pytest.raises(Fail) as e:
        await ADAPTER.dispatch(FakeDb(_account(revoked_at=utcnow())), _target(), SimpleNamespace(kind="text"))
    assert e.value.code == "account_removed"
    with pytest.raises(Fail) as e:
        await ADAPTER.dispatch(FakeDb(_account(scopes="openid,profile")), _target(), SimpleNamespace(kind="text"))
    assert e.value.code == "scope_missing"
    assert linkedin.requests == []


@pytest.mark.asyncio
async def test_follow_timeout(monkeypatch):
    failed = []
    monkeypatch.setattr(cm_jobs, "fail_target", lambda t, code, message: failed.append((code, message)))
    await ADAPTER.follow(None, SimpleNamespace(updated_at=utcnow()), None, utcnow())
    assert failed == []
    t = SimpleNamespace(updated_at=utcnow() - cm_jobs.DISPATCHING_TIMEOUT - timedelta(minutes=1))
    await ADAPTER.follow(None, t, None, utcnow())
    assert failed == [("dispatch_interrupted", "L'envoi à LinkedIn a été interrompu. Réessayez.")]


@pytest.mark.asyncio
async def test_sync_stats_rereads_profile(linkedin, monkeypatch):
    linkedin.on("GET", "/v2/userinfo", (200, {"sub": "abc123", "name": "Ada King",
                                              "picture": "https://media.licdn.com/new.jpg"}))
    saved = []

    async def save_snapshot(db, platform, account_id, **kw):
        saved.append((platform, account_id, kw))
        return "row"
    monkeypatch.setattr(cm_service, "save_snapshot", save_snapshot)
    acc = _account()
    assert await ADAPTER.sync_stats(FakeDb(acc), acc) == "row"
    assert (acc.name, acc.profile_picture_url) == ("Ada King", "https://media.licdn.com/new.jpg")
    assert saved == [("linkedin", 5, {})]


# --------------------------------------------------------------------------- API (vraie base)

class _Client:
    """Client de l'application sur la base de test : jeton de service, ou session de `user` (cookie)."""

    def __init__(self, session, user: Optional[User] = None):
        self._session = session
        self._user = user

    async def __aenter__(self):
        async def _get_db():
            yield self._session
        app.dependency_overrides[get_db] = _get_db
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        if self._user is None:
            self.http.headers["Authorization"] = f"Bearer {SERVICE}"
        else:
            self.http.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(self._user.id))
        return self.http

    async def __aexit__(self, *exc):
        await self.http.aclose()
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def service(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "ada@t.dev")
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)


async def _owner_with_account(db) -> tuple[User, LinkedInAccount]:
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    acc = _account(id=None, owner_user_id=u.id, connected_by_user_id=u.id)
    db.add(acc)
    await db.commit()
    return u, acc


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_without_linkedin_app(pg_session, service, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", None)
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", None)
    await _owner_with_account(pg_session)
    async with _Client(pg_session) as c:
        r = await c.get("/api/cm/config")
    assert r.status_code == 200, r.text
    assert r.json()["linkedin"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_announces_linkedin_kinds(pg_session, service, linkedin):
    owner, _ = await _owner_with_account(pg_session)
    async with _Client(pg_session, owner) as c:
        cfg = (await c.get("/api/cm/config")).json()
        old_app = (await c.get("/api/cm/config", headers={"X-Chapote-App": "cm-mobile"})).json()
        new_app = (await c.get("/api/cm/config", headers={"X-Chapote-App": "cm-mobile",
                                                          "X-Chapote-Platforms": "instagram,linkedin"})).json()
    assert cfg["linkedin"] is True and cfg["linkedin_text_max"] == 3000 and cfg["linkedin_carousel_max"] == 20
    assert [k for k, names in cfg["post_kinds"].items() if "linkedin" in names] == ["video", "image", "text",
                                                                                     "carousel", "document"]
    assert cfg["stats_metrics"]["linkedin"] == []
    assert "linkedin" not in old_app and all("linkedin" not in v for v in old_app["post_kinds"].values())
    assert "linkedin" not in old_app["stats_metrics"]
    assert new_app["linkedin"] is True and "linkedin" in new_app["post_kinds"]["text"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_text_post_by_slug_published_on_time(pg_session, service, linkedin):
    _, acc = await _owner_with_account(pg_session)
    async with _Client(pg_session) as c:
        r = await c.post("/api/cm/posts", json={
            "title": "Annonce", "caption": "(test) @nom #tag * _", "kind": "text",
            "targets": [{"platform": "linkedin", "account": "linkedin:@ada-lovelace",
                         "scheduled_at": (utcnow() + timedelta(hours=1)).isoformat() + "Z"}]})
    assert r.status_code == 200, r.text
    target = r.json()["post"]["targets"][0]
    assert target["status"] == "SCHEDULED" and target["account_id"] == acc.id
    await pg_session.execute(update(CmTarget).where(CmTarget.id == target["id"])
                             .values(scheduled_at=utcnow() - timedelta(minutes=1)))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    t = await pg_session.get(CmTarget, target["id"])
    await pg_session.refresh(t)
    assert t.status == "PUBLISHED", t.error_message
    assert t.external_id == "urn:li:share:7001" and t.url == "https://www.linkedin.com/feed/update/urn:li:share:7001"
    sent, = linkedin.bodies("/rest/posts")
    assert sent["author"] == AUTHOR and sent["commentary"] == r"\(test\) \@nom \#tag \* \_"
    request = next(r for r, _ in linkedin.requests if r.url.path == "/rest/posts")
    assert request.headers["Linkedin-Version"] == settings.LINKEDIN_API_VERSION


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_text_too_long_refused(pg_session, service, linkedin):
    _, acc = await _owner_with_account(pg_session)
    async with _Client(pg_session) as c:
        r = await c.post("/api/cm/posts", json={
            "title": "Annonce", "caption": "x" * 3001, "kind": "text",
            "targets": [{"platform": "linkedin", "account_id": acc.id}]})
    assert r.status_code == 400
    assert r.json()["detail"] == "LinkedIn : texte trop long (3000 caractères maximum)."
    assert linkedin.requests == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unconfirmed_post_failed_and_never_resent(pg_session, service, linkedin, monkeypatch):
    _, acc = await _owner_with_account(pg_session)
    async with _Client(pg_session) as c:
        r = await c.post("/api/cm/posts", json={
            "title": "Annonce", "caption": "Bonjour", "kind": "text",
            "targets": [{"platform": "linkedin", "account_id": acc.id}]})
    assert r.status_code == 200, r.text
    target_id = r.json()["post"]["targets"][0]["id"]

    def handler(request):
        linkedin.requests.append((request, request.read()))
        raise httpx.ReadTimeout("délai dépassé", request=request)
    monkeypatch.setattr(li, "_transport", httpx.MockTransport(handler))
    await pg_session.execute(update(CmTarget).where(CmTarget.id == target_id)
                             .values(scheduled_at=utcnow() - timedelta(minutes=1)))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    await cm_jobs.follow_pending(pg_session)
    await cm_jobs.dispatch_due(pg_session)
    t = await pg_session.get(CmTarget, target_id)
    await pg_session.refresh(t)
    assert t.status == "FAILED" and t.fail_reason == "publish_uncertain"
    assert sum(1 for req, _ in linkedin.requests if req.url.path == "/rest/posts") == 1
