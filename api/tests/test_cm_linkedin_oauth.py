"""Connexion LinkedIn (routers/cm_linkedin.py) : erreurs de LinkedIn traduites en réponses de cm, rafraîchissement
planifié des jetons (refresh token, profil « à reconnecter »), GIF accepté par LinkedIn seul ; puis, sur une vraie base jetable (`real_db`) : départ
OAuth (sans configuration, réseau fermé, adresse d'autorisation et state), échange du code (profil connecté avec ses
jetons chiffrés, sans e-mail gardé), state invalide ou déjà utilisé, code refusé par LinkedIn, déconnexion (jetons
effacés, profil gardé « déconnecté ») et reconnexion sur la même ligne, notification `reconnect` d'un profil marqué
« à reconnecter ». LinkedIn simulé par un httpx.MockTransport (aucun appel réseau)."""
import secrets
import uuid
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import jwt
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.i18n import tr
from src.main import app
from src.models.cm import LinkedInAccount
from src.models.cm_mobile import CmMobileDevice
from src.models.cm_notifications import CmNotification
from src.models.user import User, UserApp
from src.routers import cm_linkedin
from src.cm.core import features as cm_features
from src.cm.core import push as cm_push
from src.cm import platforms
from src.services import cm_service as cm
from src.services import linkedin_service as li
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.rate_limit import RateLimiter, SingleUseTokens

BASE = "/api/cm/linkedin"
ACCESS, REFRESH, CODE = "acc-tok-SECRET-1", "ref-tok-SECRET-1", "code-SECRET-xyz"
ME = {"sub": "abc123", "name": "Ada Lovelace", "picture": "https://media.licdn.com/p.jpg",
      "email": "ada@exemple.test", "email_verified": True}
TOKEN = {"access_token": ACCESS, "expires_in": 5184000, "scope": "openid,profile,w_member_social"}
ADAPTER = platforms.get("linkedin")


class FakeLinkedIn:
    """Réponses programmées par (méthode, chemin) : la dernière se répète ; chaque requête est notée."""

    def __init__(self):
        self.routes: dict = {}
        self.requests: list[httpx.Request] = []

    def on(self, method: str, path: str, *responses) -> None:
        self.routes[(method, path)] = list(responses)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        queue = self.routes.get((request.method, request.url.path))
        if not queue:
            return httpx.Response(404, json={"message": "inconnu"})
        status, body = queue.pop(0) if len(queue) > 1 else queue[0]
        return httpx.Response(status, json=body)


@pytest.fixture
def linkedin(monkeypatch):
    fake = FakeLinkedIn()
    monkeypatch.setattr(li, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid-test")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "csecret-SECRET")
    monkeypatch.setattr(settings, "LINKEDIN_REDIRECT_URI", "https://cm.chapote.fr/linkedin/callback")
    run = uuid.uuid4().hex
    monkeypatch.setattr(cm_linkedin, "state_store", SingleUseTokens(f"rl:linkedinstate:{run}:", 600))
    monkeypatch.setattr(cm_linkedin, "oauth_limiter", RateLimiter(f"rl:linkedinoauth:{run}:", 20, 3600))
    return fake


def _account(**kw) -> LinkedInAccount:
    values = dict(author_type="person", author_urn="urn:li:person:abc123", member_sub="abc123", name="Ada Lovelace",
                  scopes="openid,profile,email,w_member_social", access_token_enc=encrypt_secret(ACCESS),
                  access_token_expires_at=utcnow() + timedelta(days=30), needs_reconnect=False)
    values.update(kw)
    return LinkedInAccount(**values)


# --------------------------------------------------------------------------- Sans base

@pytest.mark.parametrize("code,status", [("rate_limited", 429), ("refused", 400), ("invalid_token", 400),
                                         ("scope_missing", 400), ("bad_request", 400), ("network", 502)])
def test_linkedin_errors_become_cm_responses(code, status):
    e = cm_linkedin.linkedin_http(li.LinkedInError(code, 401 if code == "invalid_token" else 0))
    assert e.status_code == status and e.status_code != 401


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return self.rows


class FakeDb:
    def __init__(self, rows):
        self.rows = rows
        self.commits = 0

    async def execute(self, stmt):
        return _Rows(self.rows)

    async def commit(self):
        self.commits += 1


@pytest.mark.asyncio
async def test_refresh_tokens_due(linkedin):
    linkedin.on("POST", "/oauth/v2/accessToken", (200, {"access_token": "acc-2", "expires_in": 5184000}))
    refreshable = _account(id=1, access_token_expires_at=utcnow() + timedelta(hours=2),
                           refresh_token_enc=encrypt_secret(REFRESH))
    expired = _account(id=2, access_token_expires_at=utcnow() - timedelta(minutes=1))
    soon = _account(id=3, access_token_expires_at=utcnow() + timedelta(hours=2))
    await ADAPTER.refresh_tokens_due(FakeDb([refreshable, expired, soon]))
    assert decrypt_secret(refreshable.access_token_enc) == "acc-2" and refreshable.needs_reconnect is False
    assert expired.needs_reconnect is True
    assert soon.needs_reconnect is False and decrypt_secret(soon.access_token_enc) == ACCESS
    assert len(linkedin.requests) == 1


@pytest.mark.asyncio
async def test_refresh_tokens_due_outage_keeps_going(linkedin):
    linkedin.on("POST", "/oauth/v2/accessToken", (503, {}))
    first = _account(id=1, access_token_expires_at=utcnow() - timedelta(minutes=1),
                     refresh_token_enc=encrypt_secret(REFRESH))
    second = _account(id=2, access_token_expires_at=utcnow() - timedelta(minutes=1))
    await ADAPTER.refresh_tokens_due(FakeDb([first, second]))
    assert first.needs_reconnect is False and second.needs_reconnect is True


@pytest.mark.parametrize("head", [b"GIF87a", b"GIF89a"])
def test_gif_accepted_by_linkedin_only(head):
    assert cm.media_image_kind(head + b"\x01\x00\x01\x00\x80\x00\x00\x00\x00") == "gif"
    for name in platforms.NAMES:
        refused = cm.check_image_for(name, "image/gif", 1000)
        assert (refused is None) == (name == "linkedin"), name


def test_other_images_unchanged():
    assert cm.media_image_kind(b"\xff\xd8\xff\xe0" + b"\x00" * 12) == "jpeg"
    assert cm.media_image_kind(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp"
    assert cm.media_image_kind(b"GIF90a" + b"\x00" * 10) is None


def test_disconnect_warning():
    warning = ADAPTER.disconnect_warning(SimpleNamespace())
    assert "LinkedIn" in warning and tr(warning, "en").startswith("Tokens deleted from Chapote.")


# --------------------------------------------------------------------------- API (vraie base)

@pytest.fixture
def api(pg_session, linkedin):
    async def _db():
        yield pg_session
    app.dependency_overrides[get_db] = _db
    yield linkedin
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email: str) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True,
             email_verified=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.commit()
    return u


def _client(user: User) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _state(c: httpx.AsyncClient) -> str:
    r = await c.post(f"{BASE}/oauth/start", json={})
    assert r.status_code == 200, r.text
    return parse_qs(urlsplit(r.json()["authorize_url"]).query)["state"][0]


async def _connect(c: httpx.AsyncClient) -> httpx.Response:
    return await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": await _state(c)})


async def _accounts(db) -> list[LinkedInAccount]:
    db.expire_all()
    return (await db.execute(select(LinkedInAccount).order_by(LinkedInAccount.id))).scalars().all()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_start_refused_without_config(api, pg_session, monkeypatch):
    u = await _user(pg_session, "ada@t.dev")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", None)
    async with _client(u) as c:
        assert (await c.post(f"{BASE}/oauth/start", json={})).status_code == 503
        assert (await c.post(f"{BASE}/oauth/exchange", json={"code": "c", "state": "s"})).status_code == 503
    assert api.requests == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_start_refused_when_network_closed(api, pg_session):
    u = await _user(pg_session, "ada@t.dev")
    await cm_features.set_user(pg_session, u.id, "platform_linkedin", False)
    async with _client(u) as c:
        r = await c.post(f"{BASE}/oauth/start", json={})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "platform_off"
    assert r.json()["detail"]["platform"] == "linkedin"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_start_builds_authorize_url(api, pg_session):
    u = await _user(pg_session, "ada@t.dev")
    async with _client(u) as c:
        r = await c.post(f"{BASE}/oauth/start", json={})
    assert r.status_code == 200, r.text
    url = urlsplit(r.json()["authorize_url"])
    assert (url.hostname, url.path) == ("www.linkedin.com", "/oauth/v2/authorization")
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q["scope"] == "openid profile w_member_social"
    assert q["redirect_uri"] == "https://cm.chapote.fr/linkedin/callback"
    claims = jwt.decode(q["state"], settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    assert claims["scope"] == "linkedin_oauth" and claims["sub"] == str(u.id)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_exchange_connects_profile(api, pg_session):
    api.on("POST", "/oauth/v2/accessToken", (200, TOKEN))
    api.on("GET", "/v2/userinfo", (200, ME))
    u = await _user(pg_session, "ada@t.dev")
    uid = u.id
    async with _client(u) as c:
        r = await _connect(c)
        assert r.status_code == 200, r.text
        assert ACCESS not in r.text and ME["email"] not in r.text
        listed = (await c.get("/api/cm/accounts")).json()
    assert r.json()["account"]["platform"] == "linkedin" and r.json()["account"]["name"] == "Ada Lovelace"
    acc, = await _accounts(pg_session)
    assert (acc.owner_user_id, acc.connected_by_user_id) == (uid, uid)
    assert (acc.author_type, acc.author_urn, acc.member_sub) == ("person", "urn:li:person:abc123", "abc123")
    assert acc.profile_picture_url == ME["picture"] and acc.scopes == "openid,profile,w_member_social"
    assert decrypt_secret(acc.access_token_enc) == ACCESS and acc.refresh_token_enc is None
    assert acc.access_token_expires_at - utcnow() > timedelta(days=59)
    assert ME["email"] not in {str(getattr(acc, col.name)) for col in LinkedInAccount.__table__.columns}
    assert any(a["platform"] == "linkedin" and a["id"] == acc.id for a in listed)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_exchange_bad_or_reused_state(api, pg_session):
    api.on("POST", "/oauth/v2/accessToken", (200, TOKEN))
    api.on("GET", "/v2/userinfo", (200, ME))
    u = await _user(pg_session, "ada@t.dev")
    async with _client(u) as c:
        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": "pas-un-state"})
        assert r.status_code == 400 and r.json()["detail"] == ADAPTER.oauth_bad_state_message
        state = await _state(c)
        assert (await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": state})).status_code == 200
        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": state})
        assert r.status_code == 400
    assert len(await _accounts(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_exchange_code_refused_by_linkedin(api, pg_session):
    api.on("POST", "/oauth/v2/accessToken", (400, {"error": "invalid_request",
                                                   "error_description": "authorization code expired"}))
    u = await _user(pg_session, "ada@t.dev")
    async with _client(u) as c:
        r = await _connect(c)
    assert r.status_code == 400 and r.json()["detail"] == li.ERROR_MESSAGES["refused"]
    assert await _accounts(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_disconnect_then_reconnect_same_row(api, pg_session):
    api.on("POST", "/oauth/v2/accessToken", (200, TOKEN), (200, {**TOKEN, "access_token": "acc-2"}))
    api.on("GET", "/v2/userinfo", (200, ME))
    u = await _user(pg_session, "ada@t.dev")
    async with _client(u) as c:
        assert (await _connect(c)).status_code == 200
        acc, = await _accounts(pg_session)
        r = await c.delete(f"{BASE}/accounts/{acc.id}")
        assert r.status_code == 200 and r.json()["ok"] is True and "LinkedIn" in r.json()["warning"]
        gone, = await _accounts(pg_session)
        assert gone.revoked_at is not None and gone.access_token_enc is None and gone.refresh_token_enc is None
        assert (await _connect(c)).status_code == 200
    back, = await _accounts(pg_session)
    assert back.id == acc.id and back.revoked_at is None and back.needs_reconnect is False
    assert decrypt_secret(back.access_token_enc) == "acc-2"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reconnect_notification(pg_session, linkedin):
    u = await _user(pg_session, "ada@t.dev")
    pg_session.add(CmMobileDevice(user_id=u.id, token_hash=secrets.token_hex(32), platforms="linkedin",
                                  push_token="ExponentPushToken[cccccccccccc]"))
    acc = _account(owner_user_id=u.id, connected_by_user_id=u.id, access_token_expires_at=utcnow() - timedelta(hours=1))
    pg_session.add(acc)
    await pg_session.commit()
    assert [m["title"] for m in await cm_push.collect(pg_session)] == []
    await ADAPTER.refresh_tokens_due(pg_session)
    assert acc.needs_reconnect is True
    msgs = await cm_push.collect(pg_session)
    assert [m["title"] for m in msgs] == ["LinkedIn à reconnecter"]
    assert msgs[0]["body"].startswith("Ada Lovelace")
    rows = (await pg_session.execute(select(CmNotification).where(CmNotification.user_id == u.id))).scalars().all()
    assert [r.kind for r in rows] == ["reconnect"]
    assert await cm_push.collect(pg_session) == []
