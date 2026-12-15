"""Nature « document » (PDF, LinkedIn seul) : registre et fonctionnalité `kind_document`, contrôles du document (type,
octets, pages), lecture des pages d'un PDF, extension du fichier reçu, rangé dans le Drive et téléchargé, envoi par
la Documents API avec le titre de la publication ; puis, sur une vraie base jetable (`real_db`) : GET /config (nature
et taille maximale annoncées, app installée qui ne connaît pas LinkedIn, nature fermée), document programmé par le
jeton de service, reçu, vérifié et publié à son heure, document trop lourd, fichier qui n'est pas un PDF, PDF de plus
de 300 pages, nature fermée (403 avant le contrôle de taille). LinkedIn simulé par un httpx.MockTransport (aucun appel
réseau)."""
import io
import json
from datetime import timedelta
from types import SimpleNamespace
from typing import Optional

import httpx
import pytest
from pypdf import PdfWriter
from sqlalchemy import update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import KIND_PLATFORMS, POST_KINDS, CmTarget, LinkedInAccount
from src.models.user import User
from src.services import cm_jobs
from src.cm.apps.content.archive import service as cm_archive
from src.cm.core import features as cm_features
from src.cm.apps.content.library import service as cm_library
from src.cm.apps.content.post_files import service as cm_post_files
from src.cm import platforms
from src.services import cm_service as cm
from src.services import linkedin_service as li
from src.services.crypto import encrypt_secret
from src.cm.platforms import base

ACCESS = "acc-tok-SECRET-1"
AUTHOR = "urn:li:person:abc123"
UPLOAD = "https://www.linkedin.com/dms-uploads/sp/doc"
SERVICE = "svc-linkedin-doc-SECRET"
ADAPTER = platforms.get("linkedin")


def _pdf(pages: int = 2, password: Optional[str] = None) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=200, height=200)
    if password:
        w.encrypt(password)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


class FakeLinkedIn:
    """Réponses programmées par (méthode, chemin, action) ; chaque requête est notée avec son corps."""

    def __init__(self):
        self.routes: dict = {}
        self.requests: list[tuple[httpx.Request, bytes]] = []
        self.on("POST", "/rest/posts", (201, {}, {"x-restli-id": "urn:li:share:8001"}))
        self.on("POST", "/rest/documents", (200, {"value": {"uploadUrl": UPLOAD, "document": "urn:li:document:1"}}),
                action="initializeUpload")
        self.on("PUT", "/dms-uploads/sp/doc", (201, {}))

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
        return [json.loads(b) for r, b in self.requests if r.url.path == path and b and r.method == "POST"]

    def uploaded(self) -> list[bytes]:
        return [b for r, b in self.requests if r.method == "PUT"]


@pytest.fixture
def linkedin(monkeypatch):
    fake = FakeLinkedIn()
    monkeypatch.setattr(li, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid-test")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "csecret-SECRET")
    return fake


def _account(**kw) -> LinkedInAccount:
    values = dict(id=5, owner_user_id=1, author_type="person", author_urn=AUTHOR, member_sub="abc123",
                  name="Ada Lovelace", scopes="openid,profile,email,w_member_social",
                  access_token_enc=encrypt_secret(ACCESS), access_token_expires_at=utcnow() + timedelta(days=30),
                  needs_reconnect=False)
    values.update(kw)
    return LinkedInAccount(**values)


# --------------------------------------------------------------------------- Sans base

def test_document_kind_registered():
    assert "document" in POST_KINDS and tuple(base.KNOWN_KINDS) == tuple(POST_KINDS)
    assert KIND_PLATFORMS["document"] == ("linkedin",) and platforms.kind_platforms()["document"] == ("linkedin",)
    assert cm_features.POST_KIND_FEATURES["document"] == "kind_document"
    assert cm_features.BY_KEY["kind_document"].app == "content"


def test_check_kind_refuses_document_elsewhere():
    assert cm.check_kind("linkedin", "document") is None
    for name in platforms.NAMES:
        if name != "linkedin":
            assert cm.check_kind(name, "document") is not None, name
            assert platforms.get(name).check_document("application/pdf", 10) is not None, name


@pytest.mark.parametrize("mime,size,pages,error", [
    ("application/pdf", 1000, 1, None),
    ("application/pdf", li.MAX_DOCUMENT_SIZE, li.MAX_DOCUMENT_PAGES, None),
    ("application/pdf", 1000, None, None),
    ("application/msword", 1000, 1, "LinkedIn : document au format PDF seulement."),
    ("application/pdf", li.MAX_DOCUMENT_SIZE + 1, 1, "LinkedIn : document trop lourd (100 Mo maximum)."),
    ("application/pdf", 1000, 301, "LinkedIn : document trop long (301 pages pour 300 maximum)."),
])
def test_check_document(mime, size, pages, error):
    assert ADAPTER.check_document(mime, size, pages) == error


def test_pdf_pages(tmp_path):
    ok, locked, broken = tmp_path / "ok.pdf", tmp_path / "locked.pdf", tmp_path / "broken.pdf"
    ok.write_bytes(_pdf(3))
    locked.write_bytes(_pdf(1, password="secret"))
    broken.write_bytes(b"%PDF-1.7\nrien de lisible")
    assert cm_post_files.pdf_pages(str(ok)) == 3
    assert cm_post_files.pdf_pages(str(locked)) is None
    assert cm_post_files.pdf_pages(str(broken)) is None


def test_final_path_extensions():
    assert cm_post_files._final_path("/m/a.part", "application/pdf") == "/m/a.pdf"
    assert cm_post_files._final_path("/m/a.part", "image/gif") == "/m/a.gif"
    assert cm_post_files._final_path("/m/a.part", "video/mp4") == "/m/a.mp4"


def test_options_schema_document():
    props = ADAPTER.options_schema("document")["properties"]
    assert "text" in props and "visibility" in props and "alt_text" not in props


class FakeDb:
    def __init__(self, acc):
        self.acc = acc

    async def get(self, model, ident):
        return self.acc if model is LinkedInAccount and ident == self.acc.id else None

    async def execute(self, stmt):
        return SimpleNamespace(rowcount=1)

    async def commit(self):
        pass


@pytest.mark.asyncio
async def test_dispatch_document(linkedin, monkeypatch, tmp_path):
    done = []

    async def record(db, t, post):
        done.append(t)
    monkeypatch.setattr(cm_jobs, "_record_published", record)
    path = tmp_path / "deck.pdf"
    path.write_bytes(_pdf(2))
    t = SimpleNamespace(id=11, account_id=5, options={"text": "Mon deck", "visibility": "PUBLIC"},
                        ig_container_id=None, status="DISPATCHING", attempts=1, notice=None, external_id=None, url=None)
    post = SimpleNamespace(kind="document", title="Bilan 2026", media_path=str(path), mime_type="application/pdf")
    await ADAPTER.dispatch(FakeDb(_account()), t, post)
    assert done == [t] and t.external_id == "urn:li:share:8001"
    init, sent = linkedin.bodies("/rest/documents")[0], linkedin.bodies("/rest/posts")[0]
    assert init == {"initializeUploadRequest": {"owner": AUTHOR}}
    assert sent["content"] == {"media": {"id": "urn:li:document:1", "title": "Bilan 2026"}}
    assert linkedin.uploaded() == [path.read_bytes()]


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


async def _owner_with_account(db) -> tuple[int, int]:
    u = User(email="ada@t.dev", hashed_password="x", is_active=True, email_verified=True, name="ada")
    db.add(u)
    await db.flush()
    acc = _account(id=None, owner_user_id=u.id, connected_by_user_id=u.id)
    db.add(acc)
    await db.commit()
    return u.id, acc.id


async def _send(c: httpx.AsyncClient, acc_id: int, data: bytes, title: str = "Bilan 2026") -> httpx.Response:
    """Document créé puis envoyé en un morceau et validé : réponse de la validation (ou de la création si refusée)."""
    r = await c.post("/api/cm/posts", json={
        "title": title, "caption": "Mon deck", "kind": "document", "file_name": "deck.pdf", "video_size": len(data),
        "targets": [{"platform": "linkedin", "account_id": acc_id,
                     "scheduled_at": (utcnow() + timedelta(hours=1)).isoformat() + "Z"}]})
    if r.status_code != 200:
        return r
    post_id = r.json()["post_id"]
    assert r.json()["part_count"] == 1
    up = await c.put(f"/api/cm/posts/{post_id}/parts/0", content=data)
    assert up.status_code == 200, up.text
    return await c.post(f"/api/cm/posts/{post_id}/submit")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_announces_document(pg_session, service, linkedin):
    uid, _ = await _owner_with_account(pg_session)
    owner = await pg_session.get(User, uid)
    async with _Client(pg_session, owner) as c:
        cfg = (await c.get("/api/cm/config")).json()
        old_app = (await c.get("/api/cm/config", headers={"X-Chapote-App": "cm-mobile"})).json()
        await cm_features.set_user(pg_session, uid, "kind_document", False)
        closed = (await c.get("/api/cm/config")).json()
    assert cfg["post_kinds"]["document"] == ["linkedin"]
    assert cfg["linkedin_document_max_bytes"] == 100 * 1024 * 1024
    assert "document" not in old_app["post_kinds"] and "linkedin_document_max_bytes" not in old_app
    assert closed["post_kinds"]["document"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_document_published_on_time(pg_session, service, linkedin):
    _, acc_id = await _owner_with_account(pg_session)
    data = _pdf(3)
    async with _Client(pg_session) as c:
        r = await _send(c, acc_id, data)
    assert r.status_code == 200, r.text
    post = r.json()
    assert post["kind"] == "document" and post["mime_type"] == "application/pdf" and post["status"] == "READY"
    target = post["targets"][0]
    assert target["status"] == "SCHEDULED"
    await pg_session.execute(update(CmTarget).where(CmTarget.id == target["id"])
                             .values(scheduled_at=utcnow() - timedelta(minutes=1)))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    t = await pg_session.get(CmTarget, target["id"])
    await pg_session.refresh(t)
    assert t.status == "PUBLISHED", t.error_message
    assert t.url == "https://www.linkedin.com/feed/update/urn:li:share:8001"
    sent, = linkedin.bodies("/rest/posts")
    assert sent["content"] == {"media": {"id": "urn:li:document:1", "title": "Bilan 2026"}}
    assert sent["commentary"] == "Mon deck" and linkedin.uploaded() == [data]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_document_too_heavy_refused_before_upload(pg_session, service, linkedin):
    _, acc_id = await _owner_with_account(pg_session)
    async with _Client(pg_session) as c:
        r = await c.post("/api/cm/posts", json={
            "title": "Gros", "kind": "document", "video_size": li.MAX_DOCUMENT_SIZE + 1,
            "targets": [{"platform": "linkedin", "account_id": acc_id}]})
        empty = await c.post("/api/cm/posts", json={
            "title": "Vide", "kind": "document", "targets": [{"platform": "linkedin", "account_id": acc_id}]})
    assert r.status_code == 400 and r.json()["detail"] == "LinkedIn : document trop lourd (100 Mo maximum)."
    assert empty.status_code == 400 and empty.json()["detail"] == "Choisissez un document PDF."
    assert linkedin.requests == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("data,detail", [
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "Document refusé : PDF seulement."),
    (_pdf(1, password="secret"), "Document refusé : PDF illisible ou protégé par un mot de passe."),
    (_pdf(301), "LinkedIn : document trop long (301 pages pour 300 maximum)."),
])
async def test_received_document_checked(pg_session, service, linkedin, data, detail):
    _, acc_id = await _owner_with_account(pg_session)
    async with _Client(pg_session) as c:
        r = await _send(c, acc_id, data)
    assert r.status_code == 400 and r.json()["detail"] == detail
    assert linkedin.requests == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_document_kind_closed(pg_session, service, linkedin):
    uid, acc_id = await _owner_with_account(pg_session)
    await cm_features.set_user(pg_session, uid, "kind_document", False)
    await pg_session.commit()
    async with _Client(pg_session) as c:
        r = await _send(c, acc_id, _pdf(1))
        heavy = await c.post("/api/cm/posts", json={
            "title": "Gros", "kind": "document", "video_size": li.MAX_DOCUMENT_SIZE + 1,
            "targets": [{"platform": "linkedin", "account_id": acc_id}]})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "feature_off"
    assert heavy.status_code == 403 and heavy.json()["detail"]["code"] == "feature_off"


def test_extensions_in_drive_and_downloads():
    assert [cm_archive.media_ext(m) for m in ("application/pdf", "image/gif")] == ["pdf", "gif"]
    assert [cm_library.file_ext(m) for m in ("application/pdf", "image/gif")] == ["pdf", "gif"]
