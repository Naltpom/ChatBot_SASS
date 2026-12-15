"""Connexion Twitch : réseau `platform_twitch` exigé pour se connecter, départ OAuth, échange, chaînes de la personne, rafraîchissement à l'usage,
validation horaire, déconnexion, purge du compte, erreurs de Twitch et journaux sans secret. Vraie base jetable, vraie session (cookie)
sur l'application complète ; Twitch simulé par un httpx.MockTransport (aucun appel réseau)."""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app_admins import make_admin
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.twitch import TwitchAccount
from src.models.user import User, UserApp
from src.routers import cm_twitch
from src.services import account_deletion, account_purge
from src.cm.core import features as cm_features
from src.services import twitch_service as tw
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.rate_limit import RateLimiter, SingleUseTokens

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

BASE = "/api/cm/twitch"
ACCESS, REFRESH, CODE = "acc-tok-SECRET-1", "ref-tok-SECRET-1", "code-SECRET-xyz"
PROFILE = {"id": "4242", "login": "streamer", "display_name": "Streamer", "broadcaster_type": "affiliate",
           "profile_image_url": "https://static-cdn.jtvnw.net/p.png"}


class FakeTwitch:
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
        r = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(r, Exception):
            raise r
        status, body = r
        return httpx.Response(status, json=body)

    def calls(self, path: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path == path]


def form(request: httpx.Request) -> dict:
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


def token_ok(access=ACCESS, refresh=REFRESH, scope=("channel:manage:clips",)):
    return 200, {"access_token": access, "refresh_token": refresh, "expires_in": 14000, "scope": list(scope),
                 "token_type": "bearer"}


@pytest.fixture
def twitch(monkeypatch, pg_session):
    fake = FakeTwitch()
    monkeypatch.setattr(tw, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(settings, "TWITCH_CLIENT_ID", "cid-test")
    monkeypatch.setattr(settings, "TWITCH_CLIENT_SECRET", "csecret-SECRET")
    monkeypatch.setattr(settings, "TWITCH_REDIRECT_URI", "https://cm.chapote.fr/twitch/callback")
    run = uuid.uuid4().hex
    monkeypatch.setattr(cm_twitch, "state_store", SingleUseTokens(f"rl:twitchstate:{run}:", 600))
    monkeypatch.setattr(cm_twitch, "oauth_limiter", RateLimiter(f"rl:twitchoauth:{run}:", 20, 3600))

    async def _db():
        yield pg_session
    app.dependency_overrides[get_db] = _db
    yield fake
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email, *features, admin=False, twitch=True) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        await make_admin(db, u, ("cm",))
    await db.commit()
    for key in (*features, *(("platform_twitch",) if twitch else ())):
        await cm_features.set_user(db, u.id, key, True)
    return u


def _client(user: User) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _state(c: httpx.AsyncClient) -> str:
    r = await c.post(f"{BASE}/oauth/start")
    assert r.status_code == 200, r.text
    return parse_qs(urlsplit(r.json()["authorize_url"]).query)["state"][0]


async def _account(db, owner: User, twitch_id="4242", **kw) -> TwitchAccount:
    acc = TwitchAccount(owner_user_id=owner.id, twitch_user_id=twitch_id, login=f"l{twitch_id}",
                        access_token_enc=encrypt_secret(kw.pop("access", ACCESS)),
                        refresh_token_enc=encrypt_secret(kw.pop("refresh", REFRESH)),
                        access_token_expires_at=kw.pop("expires", utcnow() + timedelta(hours=3)), **kw)
    db.add(acc)
    await db.commit()
    return acc


def _detail(r: httpx.Response) -> dict:
    return r.json()["detail"]


async def test_start_refused_without_config(twitch, pg_session, monkeypatch):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    async with _client(admin) as c:
        for missing in ("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET"):
            with monkeypatch.context() as m:
                m.setattr(settings, missing, None)
                r = await c.post(f"{BASE}/oauth/start")
                assert r.status_code == 503
                assert _detail(r) == {"code": "twitch_disabled",
                                      "message": "La connexion Twitch n'est pas encore disponible."}
                r = await c.post(f"{BASE}/oauth/exchange", json={"code": "c", "state": "s"})
                assert r.status_code == 503 and _detail(r)["code"] == "twitch_disabled"
                assert (await c.get(f"{BASE}/accounts")).json() == {"enabled": False, "accounts": []}
    assert twitch.requests == []


async def test_start_builds_authorize_url_for_people_with_twitch_only(twitch, pg_session):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    friend = await _user(pg_session, "f@t.dev")
    other = await _user(pg_session, "o@t.dev", "app_clip", admin=True, twitch=False)
    async with _client(admin) as c:
        r = await c.post(f"{BASE}/oauth/start")
    assert r.status_code == 200, r.text
    u = urlsplit(r.json()["authorize_url"])
    assert (u.scheme, u.hostname, u.path) == ("https", "id.twitch.tv", "/oauth2/authorize")
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    assert q["client_id"] == "cid-test"
    assert q["redirect_uri"] == settings.TWITCH_REDIRECT_URI
    assert q["response_type"] == "code" and q["scope"] == "channel:manage:clips" and q["force_verify"] == "true"
    claims = jwt.decode(q["state"], settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    assert claims["scope"] == "twitch_oauth" and claims["sub"] == str(admin.id) and claims["jti"]
    assert claims["exp"] - claims["iat"] == 600
    async with _client(friend) as c:
        assert (await c.post(f"{BASE}/oauth/start")).status_code == 200
    async with _client(other) as c:
        for r in (await c.post(f"{BASE}/oauth/start"),
                  await c.post(f"{BASE}/oauth/exchange", json={"code": "c", "state": "s"})):
            assert r.status_code == 403
            assert _detail(r) == {"code": "platform_off", "platform": "twitch",
                                  "message": "Ce réseau n'est pas ouvert pour votre compte."}
        r = await c.get(f"{BASE}/accounts")                       # ni réseau ni chaîne : rubrique cachée
        assert r.status_code == 403 and _detail(r)["code"] == "platform_off"
        assert (await c.delete(f"{BASE}/accounts/1")).status_code == 404
    assert twitch.requests == []


async def test_exchange_connects_channel_once_with_encrypted_tokens(twitch, pg_session):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    twitch.on("POST", "/oauth2/token", token_ok())
    twitch.on("GET", "/helix/users", (200, {"data": [PROFILE]}))
    async with _client(admin) as c:
        state = await _state(c)
        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": state})
        assert r.status_code == 200, r.text
        assert ACCESS not in r.text and REFRESH not in r.text and "token" not in r.text
        out = r.json()
        assert out["created"] is True
        acc_out = out["account"]
        assert {k: acc_out[k] for k in ("twitch_user_id", "login", "display_name", "broadcaster_type", "status")} == \
            {"twitch_user_id": "4242", "login": "streamer", "display_name": "Streamer",
             "broadcaster_type": "affiliate", "status": "ok"}
        assert acc_out["profile_image_url"] == PROFILE["profile_image_url"]
        assert acc_out["scopes"] == ["channel:manage:clips"]

        token_call = form(twitch.calls("/oauth2/token")[0])
        assert token_call == {"client_id": "cid-test", "client_secret": "csecret-SECRET", "code": CODE,
                              "grant_type": "authorization_code", "redirect_uri": settings.TWITCH_REDIRECT_URI}
        users_call = twitch.calls("/helix/users")[0]
        assert users_call.headers["Authorization"] == f"Bearer {ACCESS}"
        assert users_call.headers["Client-Id"] == "cid-test"
        assert all(r.url.host in ("id.twitch.tv", "api.twitch.tv") for r in twitch.requests)

        acc = (await pg_session.execute(select(TwitchAccount))).scalar_one()
        assert acc.owner_user_id == admin.id
        assert ACCESS not in acc.access_token_enc and REFRESH not in acc.refresh_token_enc
        assert decrypt_secret(acc.access_token_enc) == ACCESS and decrypt_secret(acc.refresh_token_enc) == REFRESH

        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": state})
        assert r.status_code == 400 and _detail(r)["code"] == "twitch_bad_state"

        twitch.on("POST", "/oauth2/token", token_ok(access="acc-tok-SECRET-2", refresh="ref-tok-SECRET-2"))
        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": await _state(c)})
        assert r.status_code == 200 and r.json()["created"] is False and r.json()["account"]["id"] == acc.id
    assert (await pg_session.execute(select(func.count()).select_from(TwitchAccount))).scalar_one() == 1
    await pg_session.refresh(acc)
    assert decrypt_secret(acc.access_token_enc) == "acc-tok-SECRET-2"


async def test_exchange_refuses_foreign_state_missing_scope_and_bad_code(twitch, pg_session):
    a = await _user(pg_session, "a@t.dev", admin=True)
    b = await _user(pg_session, "b@t.dev", admin=True)
    twitch.on("GET", "/helix/users", (200, {"data": [PROFILE]}))
    twitch.on("POST", "/oauth2/revoke", (200, {}))
    async with _client(a) as ca, _client(b) as cb:
        b_state = await _state(cb)
        r = await ca.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": b_state})
        assert r.status_code == 400 and _detail(r)["code"] == "twitch_bad_state"
        for bad in ("abc", jwt.encode({"sub": str(a.id), "scope": "twitch_oauth", "jti": "x"}, "autre-cle")):
            r = await ca.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": bad})
            assert r.status_code == 400 and _detail(r)["code"] == "twitch_bad_state"
        assert twitch.requests == []

        twitch.on("POST", "/oauth2/token", token_ok(scope=("user:read:email",)))
        r = await ca.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": await _state(ca)})
        assert r.status_code == 400 and _detail(r)["code"] == "twitch_scope_missing"
        assert form(twitch.calls("/oauth2/revoke")[0]) == {"client_id": "cid-test", "token": ACCESS}
        assert twitch.calls("/helix/users") == []

        twitch.on("POST", "/oauth2/token", (400, {"status": 400, "message": "Invalid authorization code"}))
        r = await ca.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": await _state(ca)})
        assert r.status_code == 400 and _detail(r)["code"] == "twitch_code_invalid"

        twitch.on("POST", "/oauth2/token", token_ok())
        r = await cb.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": b_state})
        assert r.status_code == 200, r.text
    rows = (await pg_session.execute(select(TwitchAccount))).scalars().all()
    assert [x.owner_user_id for x in rows] == [b.id]


async def test_accounts_lists_only_own_channels_without_tokens(twitch, pg_session):
    a = await _user(pg_session, "a@t.dev", admin=True)
    b = await _user(pg_session, "b@t.dev", "app_clip")
    await _account(pg_session, a, "1")
    await _account(pg_session, a, "2", needs_reconnect=True)
    await _account(pg_session, b, "3")
    async with _client(a) as c:
        r = await c.get(f"{BASE}/accounts")
    assert r.status_code == 200
    assert ACCESS not in r.text and REFRESH not in r.text and "token" not in r.text
    out = r.json()
    assert out["enabled"] is True
    assert [(x["twitch_user_id"], x["status"]) for x in out["accounts"]] == [("1", "ok"), ("2", "reconnect")]
    async with _client(b) as c:
        assert [x["twitch_user_id"] for x in (await c.get(f"{BASE}/accounts")).json()["accounts"]] == ["3"]


async def test_expired_token_is_refreshed_then_call_retried_once(twitch, pg_session):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    acc = await _account(pg_session, owner, expires=utcnow() - timedelta(minutes=1))
    twitch.on("POST", "/oauth2/token", token_ok(access="acc-new", refresh="ref-new"))
    twitch.on("GET", "/helix/streams", (200, {"data": []}))
    assert await tw.get_streams(pg_session, acc) == {"data": []}
    assert form(twitch.calls("/oauth2/token")[0])["grant_type"] == "refresh_token"
    assert form(twitch.calls("/oauth2/token")[0])["refresh_token"] == REFRESH
    assert twitch.calls("/helix/streams")[0].headers["Authorization"] == "Bearer acc-new"
    assert decrypt_secret(acc.refresh_token_enc) == "ref-new" and acc.access_token_expires_at > utcnow()

    twitch.requests.clear()
    twitch.on("GET", "/helix/streams", (401, {"message": "Invalid OAuth token"}), (200, {"data": [{"id": "s"}]}))
    twitch.on("POST", "/oauth2/token", token_ok(access="acc-new2"))
    assert await tw.get_streams(pg_session, acc) == {"data": [{"id": "s"}]}
    assert [r.url.path for r in twitch.requests] == ["/helix/streams", "/oauth2/token", "/helix/streams"]

    twitch.requests.clear()
    twitch.on("GET", "/helix/clips", (401, {"message": "Invalid OAuth token"}))
    twitch.on("POST", "/oauth2/token", (400, {"status": 400, "message": "Invalid refresh token"}))
    with pytest.raises(tw.ReconnectRequired) as e:
        await tw.get_clips(pg_session, acc)
    assert [r.url.path for r in twitch.requests] == ["/helix/clips", "/oauth2/token"]
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is True and acc.access_token_enc is None and acc.refresh_token_enc is None
    http = cm_twitch.twitch_http(e.value)
    assert http.status_code == 409 and http.detail["code"] == "twitch_reconnect"

    twitch.requests.clear()
    with pytest.raises(tw.ReconnectRequired):
        await tw.get_videos(pg_session, acc)
    assert twitch.requests == []
    async with _client(owner) as c:
        assert (await c.get(f"{BASE}/accounts")).json()["accounts"][0]["status"] == "reconnect"


async def test_helix_reads_send_channel_parameters(twitch, pg_session):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    acc = await _account(pg_session, owner)
    twitch.on("GET", "/helix/clips/downloads", (200, {"data": []}))
    twitch.on("GET", "/helix/videos", (200, {"data": [], "pagination": {}}))
    await tw.get_clip_downloads(pg_session, acc, ["c1", "c2"])
    await tw.get_videos(pg_session, acc, after="cur")
    downloads, videos = twitch.requests
    assert downloads.url.params.get_list("clip_id") == ["c1", "c2"]
    assert downloads.url.params["editor_id"] == downloads.url.params["broadcaster_id"] == "4242"
    assert dict(videos.url.params) == {"user_id": "4242", "type": "archive", "first": "20", "after": "cur"}
    with pytest.raises(ValueError):
        await tw.get_clip_downloads(pg_session, acc, [str(i) for i in range(11)])


async def test_validation_runs_hourly_and_marks_dead_tokens(twitch, pg_session, monkeypatch):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    good = await _account(pg_session, owner, "1", access="tok-good")
    dead = await _account(pg_session, owner, "2", access="tok-dead", refresh="ref-dead")
    renewed = await _account(pg_session, owner, "3", access="tok-old", refresh="ref-ok")
    skipped = await _account(pg_session, owner, "4", access="tok-skip", needs_reconnect=True)

    def validate_reply(request: httpx.Request) -> httpx.Response:
        twitch.requests.append(request)
        tok = request.headers["Authorization"].removeprefix("OAuth ")
        if tok in ("tok-good", "tok-renewed"):
            return httpx.Response(200, json={"client_id": "cid-test", "user_id": "1", "expires_in": 3000,
                                             "scopes": ["channel:manage:clips"]})
        return httpx.Response(401, json={"status": 401, "message": "invalid access token"})

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/validate":
            return validate_reply(request)
        if form(request).get("refresh_token") == "ref-ok":
            twitch.requests.append(request)
            return httpx.Response(200, json={"access_token": "tok-renewed", "expires_in": 14000})
        return twitch.handler(request)
    monkeypatch.setattr(tw, "_transport", httpx.MockTransport(handler))
    twitch.on("POST", "/oauth2/token", (400, {"status": 400, "message": "Invalid refresh token"}))

    t0 = utcnow()
    await tw.validate_due(pg_session, now=t0)
    validated = [r.headers["Authorization"] for r in twitch.calls("/oauth2/validate")]
    assert sorted(validated) == ["OAuth tok-dead", "OAuth tok-good", "OAuth tok-old", "OAuth tok-renewed"]
    for acc in (good, dead, renewed, skipped):
        await pg_session.refresh(acc)
    assert (good.needs_reconnect, dead.needs_reconnect, renewed.needs_reconnect) == (False, True, False)
    assert decrypt_secret(renewed.access_token_enc) == "tok-renewed"
    assert good.checked_at == t0 and skipped.checked_at is None

    twitch.requests.clear()
    await tw.validate_due(pg_session, now=t0 + timedelta(minutes=59))
    assert twitch.requests == []
    await tw.validate_due(pg_session, now=t0 + timedelta(hours=1))
    assert sorted(r.headers["Authorization"] for r in twitch.calls("/oauth2/validate")) == \
        ["OAuth tok-good", "OAuth tok-renewed"]


async def test_validation_outage_waits_an_hour_and_disabled_does_nothing(twitch, pg_session, monkeypatch):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    acc = await _account(pg_session, owner)
    twitch.on("GET", "/oauth2/validate", httpx.ConnectError("coupé"))
    t0 = utcnow()
    await tw.validate_due(pg_session, now=t0)
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is False and acc.checked_at == t0
    twitch.requests.clear()
    await tw.validate_due(pg_session, now=t0 + timedelta(minutes=30))
    assert twitch.requests == []
    monkeypatch.setattr(settings, "TWITCH_CLIENT_SECRET", None)
    await tw.validate_due(pg_session, now=t0 + timedelta(hours=2))
    assert twitch.requests == []


async def test_delete_revokes_then_removes_even_when_twitch_fails(twitch, pg_session, caplog):
    a = await _user(pg_session, "a@t.dev", admin=True)
    b = await _user(pg_session, "b@t.dev", admin=True)
    first = await _account(pg_session, a, "1", access="tok-1")
    second = await _account(pg_session, a, "2", access="tok-2")
    foreign = await _account(pg_session, b, "3")
    twitch.on("POST", "/oauth2/revoke", (200, {}), (503, {}))
    caplog.set_level(logging.INFO)
    async with _client(a) as c:
        r = await c.delete(f"{BASE}/accounts/{foreign.id}")
        assert r.status_code == 404 and _detail(r)["code"] == "twitch_not_found"
        assert (await c.delete(f"{BASE}/accounts/{first.id}")).json() == {"ok": True}
        assert (await c.delete(f"{BASE}/accounts/{second.id}")).json() == {"ok": True}
        assert (await c.get(f"{BASE}/accounts")).json()["accounts"] == []
    assert [form(r) for r in twitch.calls("/oauth2/revoke")] == [{"client_id": "cid-test", "token": "tok-1"},
                                                                 {"client_id": "cid-test", "token": "tok-2"}]
    rows = (await pg_session.execute(select(TwitchAccount.id))).scalars().all()
    assert rows == [foreign.id]
    assert f"révocation chez Twitch impossible (chaîne {second.id}, unavailable)" in caplog.text
    assert "tok-2" not in caplog.text


@pytest.mark.parametrize("reply, status, code", [
    ((429, {"message": "Too Many Requests"}), 429, "twitch_rate_limited"),
    ((503, {"message": "down"}), 502, "twitch_unavailable"),
    ((500, {"message": "oops"}), 502, "twitch_unavailable"),
    (httpx.ConnectError("refusée"), 502, "twitch_unavailable"),
    (httpx.ReadTimeout("lent"), 502, "twitch_unavailable"),
])
async def test_twitch_errors_become_named_errors(twitch, pg_session, reply, status, code):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    twitch.on("POST", "/oauth2/token", reply)
    async with _client(admin) as c:
        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": await _state(c)})
    assert r.status_code == status and _detail(r)["code"] == code


async def test_helix_errors_after_exchange_and_unreadable_answers(twitch, pg_session):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    twitch.on("POST", "/oauth2/token", token_ok())
    async with _client(admin) as c:
        for users, status, code in (((429, {}), 429, "twitch_rate_limited"), ((200, {"data": []}), 502,
                                    "twitch_unavailable"), ((502, {}), 502, "twitch_unavailable")):
            twitch.on("GET", "/helix/users", users)
            r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": await _state(c)})
            assert r.status_code == status and _detail(r)["code"] == code
    assert (await pg_session.execute(select(func.count()).select_from(TwitchAccount))).scalar_one() == 0


async def test_no_secret_in_logs(twitch, pg_session, caplog):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    other = await _user(pg_session, "b@t.dev", admin=True)
    caplog.set_level(logging.DEBUG)
    twitch.on("POST", "/oauth2/token", token_ok())
    twitch.on("GET", "/helix/users", (200, {"data": [PROFILE]}))
    twitch.on("POST", "/oauth2/revoke", (500, {}))
    states = []
    async with _client(admin) as c, _client(other) as co:
        states.append(await _state(c))
        assert (await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": states[-1]})).status_code == 200
        assert (await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": states[-1]})).status_code == 400
        states.append(await _state(co))
        assert (await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": states[-1]})).status_code == 400
        twitch.on("POST", "/oauth2/token", (429, {}))
        states.append(await _state(c))
        assert (await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": states[-1]})).status_code == 429
        acc = (await pg_session.execute(select(TwitchAccount))).scalar_one()
        acc.access_token_expires_at = utcnow() - timedelta(minutes=1)
        await pg_session.commit()
        twitch.on("POST", "/oauth2/token", (400, {"message": "Invalid refresh token"}))
        with pytest.raises(tw.ReconnectRequired):
            await tw.get_streams(pg_session, acc)
        assert (await c.delete(f"{BASE}/accounts/{acc.id}")).status_code == 200
    text = caplog.text
    assert "twitch" in text
    for secret in (ACCESS, REFRESH, CODE, "csecret-SECRET", *states, *(s.split(".")[2] for s in states)):
        assert secret not in text


async def test_start_refused_after_twenty_per_hour(twitch, pg_session):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    async with _client(admin) as c:
        for _ in range(20):
            assert (await c.post(f"{BASE}/oauth/start")).status_code == 200
        r = await c.post(f"{BASE}/oauth/start")
    assert r.status_code == 429 and _detail(r)["code"] == "twitch_too_many"
    assert twitch.requests == []


async def test_expired_state_refused(twitch, pg_session):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    now = utcnow().replace(tzinfo=timezone.utc)
    expired = jwt.encode({"sub": str(admin.id), "scope": "twitch_oauth", "jti": uuid.uuid4().hex,
                          "iat": int((now - timedelta(minutes=20)).timestamp()),
                          "exp": int((now - timedelta(minutes=10)).timestamp())},
                         settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    async with _client(admin) as c:
        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": expired})
    assert r.status_code == 400 and _detail(r)["code"] == "twitch_bad_state"
    assert twitch.requests == []


@pytest.mark.parametrize("url", [
    "https://evil.example/oauth2/token",
    "http://id.twitch.tv/oauth2/token",
    "https://id.twitch.tv:8443/oauth2/token",
    "https://user@id.twitch.tv/oauth2/token",
    "https://id.twitch.tv.evil.example/oauth2/token",
])
async def test_send_refuses_any_other_address(twitch, url):
    with pytest.raises(ValueError):
        await tw._send("GET", url)
    assert twitch.requests == []


async def test_app_config_error_on_refresh_keeps_tokens(twitch, pg_session, caplog):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    acc = await _account(pg_session, owner, expires=utcnow() - timedelta(minutes=1))
    caplog.set_level(logging.INFO)
    for reply in ((403, {"status": 403, "message": "invalid client secret"}),
                  (400, {"status": 400, "message": "invalid client"})):
        twitch.on("POST", "/oauth2/token", reply)
        with pytest.raises(tw.TwitchError) as e:
            await tw.get_streams(pg_session, acc)
        assert e.value.code == "unavailable"
        await pg_session.refresh(acc)
        assert acc.needs_reconnect is False
        assert decrypt_secret(acc.access_token_enc) == ACCESS and decrypt_secret(acc.refresh_token_enc) == REFRESH
    assert twitch.calls("/helix/streams") == []
    assert "/oauth2/token refusé par Twitch (403, invalid client secret)" in caplog.text
    assert "csecret-SECRET" not in caplog.text and REFRESH not in caplog.text

    twitch.requests.clear()
    twitch.on("GET", "/oauth2/validate", (401, {"status": 401, "message": "invalid access token"}))
    await tw.validate_due(pg_session)
    assert [r.url.path for r in twitch.requests] == ["/oauth2/validate", "/oauth2/token"]
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is False and decrypt_secret(acc.refresh_token_enc) == REFRESH

    twitch.on("POST", "/oauth2/token", (403, {"status": 403, "message": "invalid client secret"}))
    async with _client(owner) as c:
        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": await _state(c)})
    assert r.status_code == 502 and _detail(r)["code"] == "twitch_unavailable"


async def test_second_helix_401_erases_tokens_only_when_validate_refuses(twitch, pg_session):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    acc = await _account(pg_session, owner)
    twitch.on("GET", "/helix/streams", (401, {"message": "Invalid OAuth token"}))
    twitch.on("POST", "/oauth2/token", token_ok(access="acc-new"))
    twitch.on("GET", "/oauth2/validate", (200, {"client_id": "cid-test", "scopes": ["channel:manage:clips"]}))
    with pytest.raises(tw.TwitchError) as e:
        await tw.get_streams(pg_session, acc)
    assert e.value.code == "unavailable"
    assert [r.url.path for r in twitch.requests] == ["/helix/streams", "/oauth2/token", "/helix/streams",
                                                     "/oauth2/validate"]
    assert twitch.calls("/oauth2/validate")[0].headers["Authorization"] == "OAuth acc-new"
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is False and decrypt_secret(acc.access_token_enc) == "acc-new"

    twitch.on("GET", "/oauth2/validate", (401, {"status": 401, "message": "invalid access token"}))
    with pytest.raises(tw.ReconnectRequired):
        await tw.get_streams(pg_session, acc)
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is True and acc.access_token_enc is None and acc.refresh_token_enc is None


async def test_disconnect_refreshes_an_expired_token_before_revoking(twitch, pg_session):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    acc = await _account(pg_session, owner, access="tok-old", expires=utcnow() - timedelta(minutes=1))
    twitch.on("POST", "/oauth2/token", token_ok(access="tok-fresh"))
    twitch.on("POST", "/oauth2/revoke", (200, {}))
    async with _client(owner) as c:
        assert (await c.delete(f"{BASE}/accounts/{acc.id}")).json() == {"ok": True}
    assert [r.url.path for r in twitch.requests] == ["/oauth2/token", "/oauth2/revoke"]
    assert form(twitch.calls("/oauth2/token")[0])["refresh_token"] == REFRESH
    assert form(twitch.calls("/oauth2/revoke")[0]) == {"client_id": "cid-test", "token": "tok-fresh"}
    assert (await pg_session.execute(select(func.count()).select_from(TwitchAccount))).scalar_one() == 0


async def test_simultaneous_exchange_updates_the_row_created_meanwhile(twitch, pg_session, pg_engine, monkeypatch):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    twitch.on("POST", "/oauth2/token", token_ok(access="acc-second"))
    twitch.on("GET", "/helix/users", (200, {"data": [PROFILE]}))
    real_find = tw._find_account
    raced = []

    async def find(db, user_id, twitch_id):
        if not raced:
            raced.append(True)
            async with async_sessionmaker(pg_engine, class_=AsyncSession)() as other:
                other.add(TwitchAccount(owner_user_id=user_id, twitch_user_id=twitch_id, login="streamer",
                                        access_token_enc=encrypt_secret("acc-first")))
                await other.commit()
            return None
        return await real_find(db, user_id, twitch_id)
    monkeypatch.setattr(tw, "_find_account", find)
    acc, created = await tw.connect(pg_session, owner.id, CODE)
    assert created is False
    rows = (await pg_session.execute(select(TwitchAccount).execution_options(populate_existing=True))).scalars().all()
    assert [r.id for r in rows] == [acc.id]
    assert decrypt_secret(rows[0].access_token_enc) == "acc-second" and rows[0].display_name == "Streamer"


async def test_clip_dates_are_sent_in_utc_rfc3339(twitch, pg_session):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    acc = await _account(pg_session, owner)
    twitch.on("GET", "/helix/clips", (200, {"data": [], "pagination": {}}))
    paris = timezone(timedelta(hours=2))
    await tw.get_clips(pg_session, acc, started_at=datetime(2026, 12, 6, 10, 30, 15, 123456, tzinfo=paris),
                       ended_at=datetime(2026, 12, 6, 12, 0, 0, 987))
    params = twitch.calls("/helix/clips")[0].url.params
    assert params["started_at"] == "2026-12-06T08:30:15Z"
    assert params["ended_at"] == "2026-12-06T12:00:00Z"


@pytest.mark.parametrize("url, kept", [
    ("https://static-cdn.jtvnw.net/p.png", True),
    ("http://static-cdn.jtvnw.net/p.png", False),
    ("javascript:alert(1)", False),
    ("https://static-cdn.jtvnw.net/" + "a" * 1100, False),
    (None, False),
])
async def test_profile_image_kept_only_in_https_and_bounded(twitch, pg_session, url, kept):
    admin = await _user(pg_session, "a@t.dev", admin=True)
    twitch.on("POST", "/oauth2/token", token_ok())
    twitch.on("GET", "/helix/users", (200, {"data": [{**PROFILE, "profile_image_url": url}]}))
    async with _client(admin) as c:
        r = await c.post(f"{BASE}/oauth/exchange", json={"code": CODE, "state": await _state(c)})
    assert r.status_code == 200, r.text
    assert r.json()["account"]["profile_image_url"] == (url if kept else None)


async def test_hourly_validation_uses_a_short_timeout(twitch, pg_session):
    owner = await _user(pg_session, "a@t.dev", admin=True)
    await _account(pg_session, owner)
    twitch.on("GET", "/oauth2/validate", (401, {"status": 401, "message": "invalid access token"}),
              (200, {"client_id": "cid-test", "scopes": ["channel:manage:clips"]}))
    twitch.on("POST", "/oauth2/token", token_ok(access="acc-new"))
    await tw.validate_due(pg_session)
    assert [r.url.path for r in twitch.requests] == ["/oauth2/validate", "/oauth2/token", "/oauth2/validate"]
    assert all(r.extensions["timeout"]["read"] == tw.VALIDATE_TIMEOUT_S == 5.0 for r in twitch.requests)


async def test_closed_accounts_are_not_validated(twitch, pg_session):
    open_ = await _user(pg_session, "a@t.dev", admin=True)
    closed = await _user(pg_session, "b@t.dev", admin=True)
    inactive = await _user(pg_session, "c@t.dev", admin=True)
    await _account(pg_session, open_, "1", access="tok-open")
    await _account(pg_session, closed, "2", access="tok-closed")
    await _account(pg_session, inactive, "3", access="tok-inactive")
    await account_deletion.close_account(pg_session, closed)
    inactive.is_active = False
    await pg_session.commit()
    twitch.on("GET", "/oauth2/validate", (200, {"client_id": "cid-test", "scopes": ["channel:manage:clips"]}))
    await tw.validate_due(pg_session)
    assert [r.headers["Authorization"] for r in twitch.calls("/oauth2/validate")] == ["OAuth tok-open"]


async def test_account_purge_revokes_twitch_channels(twitch, pg_session, caplog, monkeypatch):
    owner = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    await _account(pg_session, owner, "1", access="tok-valid")
    await _account(pg_session, owner, "2", access="tok-old", refresh="ref-old",
                   expires=utcnow() - timedelta(minutes=1))
    await _account(pg_session, owner, "3", access="tok-down")
    await _account(pg_session, other, "4", access="tok-other")
    owner_id = owner.id
    await account_deletion.close_account(pg_session, owner)
    twitch.on("POST", "/oauth2/token", token_ok(access="tok-fresh"))

    def revoke_reply(request: httpx.Request) -> httpx.Response:
        twitch.requests.append(request)
        return httpx.Response(503 if form(request)["token"] == "tok-down" else 200, json={})

    def handler(request: httpx.Request) -> httpx.Response:
        return revoke_reply(request) if request.url.path == "/oauth2/revoke" else twitch.handler(request)
    monkeypatch.setattr(tw, "_transport", httpx.MockTransport(handler))
    caplog.set_level(logging.INFO)

    assert await account_purge.purge_user(pg_session, owner_id) == "purged"
    assert [form(r)["refresh_token"] for r in twitch.calls("/oauth2/token")] == ["ref-old"]
    assert sorted(form(r)["token"] for r in twitch.calls("/oauth2/revoke")) == ["tok-down", "tok-fresh", "tok-valid"]
    rows = (await pg_session.execute(select(TwitchAccount.twitch_user_id))).scalars().all()
    assert rows == ["4"]
    assert "révocation chez Twitch impossible" in caplog.text and "tok-down" not in caplog.text
