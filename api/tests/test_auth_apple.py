"""« Se connecter avec Apple » : services/apple_oauth.py, champs Apple de /api/cm/public-config, POST /api/auth/apple
et mot de passe d'un compte Apple.

Jetons signés par une clé RSA de test, clés publiques d'Apple simulées par httpx.MockTransport. Parcours de connexion
sur une vraie base jetable (real_db)."""
import base64
import hashlib
import json
import logging
import secrets
import time
from datetime import timedelta
from urllib.parse import parse_qsl

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
import jwt
from sqlalchemy import Update, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import Response

from src.core.config import Settings, settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, hash_password, verify_password
from src.core.time import utcnow
from src.i18n import tr
from src.main import app
from src.models.apple_identity import AppleIdentity, AppleUsedToken
from src.models.auth_session import TrustedDevice
from src.models.cm_journey import CmJourneyMilestone, CmProvisional
from src.models.user import Invitation, Membership, Organization, User
from src.routers import auth as auth_router
from src.services import apple_oauth, cm_journeys, cm_provisional, login_alerts
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.auth_sessions import TRUSTED_COOKIE
from src.services.rate_limit import auth_limiter, password_reset_email_limiter

BUNDLE = "fr.chapote.cm"
WEB = "fr.chapote.cm.web"
NONCE = "nonce-brut-0123456789abcdef"
KID = "test-kid"


def _b64(n: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes((n.bit_length() + 7) // 8, "big")).decode().rstrip("=")


def _pem(key) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PUB = _KEY.public_key().public_numbers()
JWKS = {"keys": [{"kty": "RSA", "kid": KID, "use": "sig", "alg": "RS256", "n": _b64(_PUB.n), "e": _b64(_PUB.e)}]}
_TEAM = ec.generate_private_key(ec.SECP256R1())
TEAM_KEY = _pem(_TEAM).decode()
TEAM_PUB = _TEAM.public_key().public_bytes(serialization.Encoding.PEM,
                                           serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def token(sub="000123.abc", email="ana@t.dev", email_verified=True, aud=BUNDLE, nonce=NONCE,
          iss="https://appleid.apple.com", exp_in=600, kid=KID, key=_KEY, **extra) -> str:
    now = int(time.time())
    # jti : deux jetons émis dans la même seconde restent distincts (chaque jeton ne sert qu'une fois).
    claims = {"iss": iss, "aud": aud, "sub": sub, "iat": now, "exp": now + exp_in, "jti": secrets.token_hex(8),
              "nonce": hashlib.sha256(nonce.encode()).hexdigest() if nonce is not None else None, **extra}
    if email is not None:
        claims.update(email=email, email_verified="true" if email_verified else "false")
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, _pem(key), algorithm="RS256",
                      headers={"kid": kid})


class FakeApple:
    """JWKS simulé : compte les requêtes, peut tomber en panne."""

    def __init__(self):
        self.calls = 0
        self.down = False

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert str(req.url) == apple_oauth.APPLE_KEYS_URL
        self.calls += 1
        return httpx.Response(503) if self.down else httpx.Response(200, json=JWKS)


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", BUNDLE)
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", WEB)
    monkeypatch.setattr(settings, "APPLE_TEAM_ID", "TEAM123456")
    monkeypatch.setattr(settings, "APPLE_KEY_ID", "KEY1234567")
    monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", TEAM_KEY)


@pytest.fixture
def apple(monkeypatch, configured):
    fake = FakeApple()
    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(apple_oauth, "_keys_cache", {})
    monkeypatch.setattr(apple_oauth, "_last_fetch", float("-inf"))
    monkeypatch.setattr(apple_oauth, "_keys_loaded_at", float("-inf"))
    return fake


async def _public_config() -> dict:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/api/cm/public-config")
    assert r.status_code == 200
    return r.json()


@pytest.mark.asyncio
async def test_public_config_lists_audiences_when_configured(configured, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "google-id")
    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", f"{BUNDLE}, autre.bundle  troisieme.bundle")
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", None)
    assert await _public_config() == {
        "google_client_id": "google-id", "app_url": settings.APP_URL, "turnstile_site_key": None,
        "apple_client_ids": [BUNDLE, "autre.bundle", "troisieme.bundle", WEB], "apple_web_client_id": WEB}

    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", Settings.model_fields["APPLE_CLIENT_IDS"].default)
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", None)
    cfg = await _public_config()
    assert cfg["apple_client_ids"] == [BUNDLE] and cfg["apple_web_client_id"] is None
    assert cfg["google_client_id"] == "google-id" and cfg["app_url"] == settings.APP_URL

    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", f"{WEB},{BUNDLE}")
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", WEB)
    assert (await _public_config())["apple_client_ids"] == [WEB, BUNDLE]


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["APPLE_TEAM_ID", "APPLE_KEY_ID", "APPLE_PRIVATE_KEY"])
async def test_without_team_key_apple_is_off(apple, monkeypatch, missing):
    monkeypatch.setattr(settings, missing, None)
    cfg = await _public_config()
    assert cfg["apple_client_ids"] == [] and cfg["apple_web_client_id"] is None
    with pytest.raises(apple_oauth.AppleNotConfigured):
        await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 0


@pytest.mark.asyncio
async def test_valid_token_for_app_and_site(apple):
    claims = await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert claims["sub"] == "000123.abc" and claims["aud"] == BUNDLE
    assert claims["email_verified"] is True and claims["is_private_email"] is False
    claims = await apple_oauth.verify_apple_id_token(token(aud=["autre.app", WEB]), NONCE)
    assert claims["aud"] == WEB


@pytest.mark.asyncio
async def test_flags_read_as_bool_or_string_and_private_relay(apple):
    claims = await apple_oauth.verify_apple_id_token(
        token(email="x7k2@PrivateRelay.AppleID.com", email_verified=False), NONCE)
    assert claims["email_verified"] is False and claims["is_private_email"] is True
    claims = await apple_oauth.verify_apple_id_token(token(email=None, is_private_email=True), NONCE)
    assert claims["is_private_email"] is True and "email" not in claims


@pytest.mark.asyncio
@pytest.mark.parametrize("bad, nonce, message", [
    (dict(aud="com.autre.app"), NONCE, "autre application"),
    (dict(exp_in=-120), NONCE, "invalide"),
    (dict(), "un-autre-nonce-0123456789", "nonce"),
    (dict(nonce=None), NONCE, "nonce"),
    (dict(), "", "Nonce manquant"),
    (dict(iss="https://accounts.google.com"), NONCE, "Émetteur"),
    (dict(key=_OTHER), NONCE, "invalide"),
    (dict(sub=""), NONCE, "sans identifiant$"),
])
async def test_rejected_tokens(apple, bad, nonce, message):
    with pytest.raises(apple_oauth.AppleAuthError, match=message):
        await apple_oauth.verify_apple_id_token(token(**bad), nonce)


@pytest.mark.asyncio
async def test_unreadable_token_and_bad_kid_never_reach_apple(apple):
    with pytest.raises(apple_oauth.AppleAuthError, match="illisible"):
        await apple_oauth.verify_apple_id_token("pas-un-jeton", NONCE)
    now = int(time.time())
    forged = _with_header(jwt.encode({"sub": "x", "exp": now + 60}, _pem(_KEY), algorithm="RS256"),
                          {"alg": "RS256", "kid": ["a"]})
    with pytest.raises(apple_oauth.AppleAuthError, match="illisible"):
        await apple_oauth.verify_apple_id_token(forged, NONCE)
    with pytest.raises(apple_oauth.AppleAuthError, match="identifiant de clé"):
        await apple_oauth.verify_apple_id_token(token(kid="k" * 101), NONCE)
    assert apple.calls == 0


@pytest.mark.asyncio
async def test_keys_loaded_once_for_two_logins(apple):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    await apple_oauth.verify_apple_id_token(token(sub="autre"), NONCE)
    assert apple.calls == 1


@pytest.mark.asyncio
async def test_unknown_kid_reloads_at_most_once_a_minute(apple, monkeypatch):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    for kid in ("ailleurs", "encore", "toujours"):
        with pytest.raises(apple_oauth.AppleAuthError, match="inconnue"):
            await apple_oauth.verify_apple_id_token(token(kid=kid), NONCE)
    assert apple.calls == 1

    monkeypatch.setattr(apple_oauth, "_last_fetch", time.monotonic() - 61)
    with pytest.raises(apple_oauth.AppleAuthError, match="inconnue"):
        await apple_oauth.verify_apple_id_token(token(kid="ailleurs"), NONCE)
    assert apple.calls == 2
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 2


@pytest.mark.asyncio
async def test_keys_reloaded_after_24_hours(apple, monkeypatch):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    old = time.monotonic() - 24 * 3600 - 1
    monkeypatch.setattr(apple_oauth, "_keys_loaded_at", old)
    monkeypatch.setattr(apple_oauth, "_last_fetch", old)
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 2
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 2


@pytest.mark.asyncio
async def test_cached_key_survives_apple_outage(apple, monkeypatch):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    apple.down = True
    old = time.monotonic() - 24 * 3600 - 1
    monkeypatch.setattr(apple_oauth, "_keys_loaded_at", old)
    monkeypatch.setattr(apple_oauth, "_last_fetch", old)
    claims = await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert claims["sub"] == "000123.abc" and apple.calls == 2
    with pytest.raises(apple_oauth.AppleAuthError, match="inconnue"):
        await apple_oauth.verify_apple_id_token(token(kid="nouvelle"), NONCE)
    assert apple.calls == 2


@pytest.mark.asyncio
async def test_apple_unreachable_on_first_load(apple):
    apple.down = True
    with pytest.raises(apple_oauth.AppleAuthError, match="injoignables"):
        await apple_oauth.verify_apple_id_token(token(), NONCE)
    with pytest.raises(apple_oauth.AppleAuthError, match="injoignables"):
        await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert apple.calls == 1


def test_digests():
    assert apple_oauth.nonce_digest("abc") == hashlib.sha256(b"abc").hexdigest()
    assert apple_oauth.token_digest("a.b.c") == hashlib.sha256(b"a.b.c").hexdigest()
    assert apple_oauth.token_digest("a.b.c") != apple_oauth.token_digest("a.b.d")


class AppleEndpoints(FakeApple):
    """JWKS, /auth/token et /auth/revoke simulés : chaque POST est noté (adresse, formulaire). `status` : réponse
    d'Apple aux POST ; /auth/token donne « rt-<code> »."""

    def __init__(self):
        super().__init__()
        self.posts: list[tuple[str, dict]] = []
        self.status = 200

    def handler(self, req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return super().handler(req)
        form = dict(parse_qsl(req.content.decode()))
        self.posts.append((str(req.url), form))
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "invalid_grant"})
        if str(req.url) == apple_oauth.APPLE_TOKEN_URL:
            return httpx.Response(200, json={"access_token": "a", "id_token": "x", "refresh_token": "rt-" + form["code"]})
        return httpx.Response(200)


@pytest.fixture
def apple_api(monkeypatch, apple):
    fake = AppleEndpoints()
    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(fake.handler))
    return fake


def _secret_claims(secret: str) -> dict:
    return jwt.decode(secret, TEAM_PUB, algorithms=["ES256"], audience=apple_oauth.APPLE_ISS)


def test_client_secret_signed_by_team_key(configured, monkeypatch):
    for pasted in (TEAM_KEY, TEAM_KEY.replace("\n", "\\n")):
        monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", pasted)
        secret = apple_oauth.client_secret(WEB)
        header = jwt.get_unverified_header(secret)
        assert (header["alg"], header["kid"]) == ("ES256", "KEY1234567")
        claims = _secret_claims(secret)
        assert (claims["iss"], claims["sub"], claims["aud"]) == ("TEAM123456", WEB, "https://appleid.apple.com")
        assert 0 < claims["exp"] - claims["iat"] <= 300 and abs(claims["iat"] - time.time()) < 5


@pytest.mark.asyncio
async def test_exchange_code_for_app_and_site(apple_api, monkeypatch):
    monkeypatch.setattr(settings, "CM_URL", "https://cm.example.test/")
    assert await apple_oauth.exchange_code("c-app", BUNDLE) == "rt-c-app"
    assert await apple_oauth.exchange_code("c-web", WEB) == "rt-c-web"
    (url, app_form), (_, web_form) = apple_api.posts
    assert url == "https://appleid.apple.com/auth/token"
    assert (app_form["client_id"], app_form["code"], app_form["grant_type"]) == (BUNDLE, "c-app", "authorization_code")
    assert "redirect_uri" not in app_form and _secret_claims(app_form["client_secret"])["sub"] == BUNDLE
    assert web_form["redirect_uri"] == "https://cm.example.test/connexion"
    assert _secret_claims(web_form["client_secret"])["sub"] == WEB


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 503])
async def test_exchange_code_failure_returns_none_without_secrets_in_logs(apple_api, caplog, status):
    apple_api.status = status
    with caplog.at_level(logging.WARNING, logger=apple_oauth.__name__):
        assert await apple_oauth.exchange_code("c-secret", BUNDLE) is None
    assert len(apple_api.posts) == 1 and "échange du code" in caplog.text
    assert "c-secret" not in caplog.text and "BEGIN" not in caplog.text


@pytest.mark.asyncio
async def test_exchange_code_with_badly_pasted_key_or_unusable_answer(apple_api, monkeypatch):
    monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", "pas une clé")
    assert await apple_oauth.exchange_code("c", BUNDLE) is None
    assert apple_api.posts == []
    monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", TEAM_KEY)
    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(lambda req: httpx.Response(200, json={})))
    assert await apple_oauth.exchange_code("c", BUNDLE) is None
    monkeypatch.setattr(settings, "APPLE_KEY_ID", None)
    assert await apple_oauth.exchange_code("c", BUNDLE) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [{}, {"refresh_token": ""}, {"refresh_token": 42}])
async def test_exchange_code_without_refresh_token_is_logged(apple_api, monkeypatch, caplog, answer):
    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(lambda req: httpx.Response(200, json=answer)))
    with caplog.at_level(logging.WARNING, logger=apple_oauth.__name__):
        assert await apple_oauth.exchange_code("c-secret", BUNDLE) is None
    assert "échange du code sans jeton de rafraîchissement" in caplog.text
    assert "c-secret" not in caplog.text and "BEGIN" not in caplog.text


@pytest.mark.asyncio
async def test_keep_refresh_token_never_raises_even_if_rollback_fails(apple_api, caplog):
    class _BrokenDb:
        async def execute(self, *_a, **_kw):
            raise RuntimeError("base perdue")

        async def rollback(self):
            raise ConnectionError("connexion fermée")

    with caplog.at_level(logging.WARNING, logger=apple_oauth.__name__):
        await apple_oauth.keep_refresh_token(_BrokenDb(), 1, "c-rb", BUNDLE)
    assert "jeton de rafraîchissement non gardé (RuntimeError)" in caplog.text
    assert "rt-c-rb" not in caplog.text


@pytest.mark.asyncio
async def test_revoke_refresh_token(apple_api, monkeypatch):
    assert await apple_oauth.revoke_refresh_token("rt-1", BUNDLE) is True
    url, form = apple_api.posts[0]
    assert url == "https://appleid.apple.com/auth/revoke"
    assert (form["client_id"], form["token"], form["token_type_hint"]) == (BUNDLE, "rt-1", "refresh_token")
    assert _secret_claims(form["client_secret"])["sub"] == BUNDLE

    apple_api.status = 400
    assert await apple_oauth.revoke_refresh_token("rt-2", BUNDLE) is False
    apple_api.status = 503
    assert await apple_oauth.revoke_refresh_token("rt-3", BUNDLE) is False
    assert await apple_oauth.revoke_refresh_token("", BUNDLE) is False
    monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", "pas une clé")
    assert await apple_oauth.revoke_refresh_token("rt-4", BUNDLE) is False
    assert len(apple_api.posts) == 3


@pytest.fixture
def db_app(pg_session, monkeypatch):
    """Routes branchées sur la base jetable, limiteur de connexion neutre, sans e-mail d'alerte."""
    async def _get_db():
        yield pg_session

    async def _allowed(_key):
        return True

    monkeypatch.setattr(auth_limiter, "check", _allowed)
    monkeypatch.setattr(login_alerts, "send_account_email", lambda *a, **kw: None)
    app.dependency_overrides[get_db] = _get_db
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


def _browser(**cookies) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("10.0.0.1", 1234)),
                          base_url="http://test", headers={"X-Chapote-App": "cm"})
    for name, value in cookies.items():
        c.cookies.set(name, value)
    return c


async def _apple_login(tok: str, nonce: str = NONCE, name=None, code=None,
                       **cookies) -> tuple[httpx.Response, str | None]:
    body = ({"id_token": tok, "nonce": nonce} | ({"name": name} if name is not None else {})
            | ({"authorization_code": code} if code is not None else {}))
    async with _browser(**cookies) as c:
        r = await c.post("/api/auth/apple", json=body)
        return r, c.cookies.get(AUTH_COOKIE_NAME)


async def _count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def _nothing_written(db) -> bool:
    return [await _count(db, m) for m in (User, AppleIdentity, AppleUsedToken)] == [0, 0, 0]


async def _user(db, email: str, *, auth_source: str = "local", password: str = "motdepasse1",
                email_verified: bool = True, sub: str | None = None) -> User:
    """Compte, relié à l'identité Apple `sub` si elle est donnée."""
    user = User(email=email, name=email.split("@")[0], hashed_password=hash_password(password), is_active=True,
                auth_source=auth_source, email_verified=email_verified)
    db.add(user)
    await db.flush()
    if sub:
        db.add(AppleIdentity(user_id=user.id, sub=sub, email=email, is_private_email=False))
    await db.commit()
    return user


def _signup_marker() -> str:
    resp = Response()
    cm_journeys.set_marker(resp, cm_journeys.CLASSIQUE, "visiteur-apple")
    return resp.headers["set-cookie"].split(";")[0].split("=", 1)[1]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["APPLE_TEAM_ID", "APPLE_KEY_ID", "APPLE_PRIVATE_KEY"])
async def test_route_off_without_team_key(db_app, apple, monkeypatch, missing):
    monkeypatch.setattr(settings, missing, None)
    r, cookie = await _apple_login(token())
    assert r.status_code == 503 and not cookie
    assert r.json() | {"detail": None} == {"detail": None, "code": "service_unavailable",
                                           "message": "Connexion avec Apple non configurée"}
    assert apple.calls == 0 and await _nothing_written(db_app)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_account_like_google(db_app, apple):
    db = db_app
    owner = await _user(db, "proprio@t.dev")
    org = Organization(name="Équipe", owner_user_id=owner.id)
    db.add(org)
    await db.flush()
    db.add(Invitation(organization_id=org.id, email="ana@t.dev", role="member"))
    await db.commit()
    org_id = org.id

    tok = token(sub="s-new", email="Ana@T.dev")
    r, cookie = await _apple_login(tok, name="  Ana Martin ", **{cm_journeys.MARKER_COOKIE: _signup_marker()})
    assert r.status_code == 200, r.text
    out = r.json()
    assert cookie and out["email"] == "ana@t.dev" and out["auth_source"] == "apple" and out["email_verified"]

    db.expire_all()
    user = (await db.execute(select(User).where(User.email == "ana@t.dev"))).scalar_one()
    assert user.name == "Ana Martin" and user.signup_app == "cm" and user.last_login is not None
    assert not verify_password("", user.hashed_password)
    ident = (await db.execute(select(AppleIdentity))).scalar_one()
    assert (ident.user_id, ident.sub, ident.email, ident.is_private_email) == (user.id, "s-new", "ana@t.dev", False)
    assert ident.last_login_at is not None
    members = (await db.execute(select(Membership).where(Membership.user_id == user.id))).scalars().all()
    assert [(m.organization_id, m.role) for m in members] == [(org_id, "member")]
    steps = (await db.execute(select(CmJourneyMilestone.step).where(CmJourneyMilestone.user_id == user.id))).scalars()
    assert cm_journeys.ACCOUNT_CREATED in list(steps)
    used = (await db.execute(select(AppleUsedToken))).scalar_one()
    assert used.digest == apple_oauth.token_digest(tok) and used.expires_at > utcnow()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_account_name_without_given_name(db_app, apple):
    r, _ = await _apple_login(token(sub="s-a", email="bruno.l@t.dev"))
    assert r.status_code == 200 and r.json()["name"] == "bruno.l"
    r, _ = await _apple_login(token(sub="s-b", email="qz81x@privaterelay.appleid.com"))
    assert r.status_code == 200 and r.json()["name"] == "Nouveau compte"
    ident = (await db_app.execute(select(AppleIdentity).where(AppleIdentity.sub == "s-b"))).scalar_one()
    assert ident.is_private_email is True


def _with_header(signed: str, header: dict) -> str:
    """Jeton dont l'en-tête est remplacé : PyJWT refuse de signer un `kid` qui n'est pas du texte."""
    raw = base64.urlsafe_b64encode(json.dumps(header).encode()).decode().rstrip("=")
    return raw + signed[signed.index("."):]


def _forged_kid_token() -> str:
    claims = {"iss": apple_oauth.APPLE_ISS, "aud": BUNDLE, "sub": "s-x", "exp": int(time.time()) + 600,
              "nonce": hashlib.sha256(NONCE.encode()).hexdigest(), "email": "x@t.dev", "email_verified": True}
    return _with_header(jwt.encode(claims, _pem(_KEY), algorithm="RS256"), {"alg": "RS256", "kid": ["a"]})


_REJECTED = {
    "autre-cle": (lambda: token(key=_OTHER), NONCE), "kid-inconnu": (lambda: token(kid="inconnu"), NONCE),
    "iss": (lambda: token(iss="https://accounts.google.com"), NONCE),
    "aud": (lambda: token(aud="com.autre.app"), NONCE), "expire": (lambda: token(exp_in=-120), NONCE),
    "sans-nonce": (lambda: token(nonce=None), NONCE), "mauvais-nonce": (token, "un-autre-nonce-0123456789"),
    "nonce-vide": (token, ""), "kid-non-texte": (_forged_kid_token, NONCE),
    "illisible": (lambda: "pas-un-jeton", NONCE), "apple-injoignable": (token, NONCE),
}


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("case", list(_REJECTED))
async def test_rejected_tokens_write_nothing(db_app, apple, case):
    make, nonce = _REJECTED[case]
    apple.down = case == "apple-injoignable"
    r, cookie = await _apple_login(make(), nonce=nonce)
    assert r.status_code == 401 and r.json()["code"] == "unauthorized" and not cookie
    assert await _nothing_written(db_app)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_same_token_twice_is_refused_and_old_digests_purged(db_app, apple):
    db = db_app
    db.add(AppleUsedToken(digest="0" * 64, expires_at=utcnow() - timedelta(seconds=1)))
    db.add(AppleUsedToken(digest="1" * 64, expires_at=utcnow() + timedelta(minutes=5)))
    await db.commit()
    tok = token(sub="s-r", email="r@t.dev")
    r, cookie = await _apple_login(tok)
    assert r.status_code == 200 and cookie
    r, cookie = await _apple_login(tok)
    assert r.status_code == 401 and r.json()["message"] == "Jeton Apple déjà utilisé" and not cookie
    db.expire_all()
    digests = set((await db.execute(select(AppleUsedToken.digest))).scalars())
    assert digests == {"1" * 64, apple_oauth.token_digest(tok)}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_linked_sub_wins_over_the_address(db_app, apple):
    db = db_app
    a = await _user(db, "a@t.dev", sub="s-5")
    await _user(db, "b@t.dev")

    for tok in (token(sub="s-5", email="b@t.dev"), token(sub="s-5", email=None),
                token(sub="s-5", email="faux@t.dev", email_verified=False)):
        r, cookie = await _apple_login(tok)
        assert r.status_code == 200 and cookie and r.json()["id"] == a.id
    db.expire_all()
    ident = (await db.execute(select(AppleIdentity))).scalar_one()
    assert ident.email == "b@t.dev" and ident.last_login_at is not None

    r, _ = await _apple_login(token(sub="s-5", email="x7@privaterelay.appleid.com"))
    assert r.status_code == 200
    db.expire_all()
    ident = (await db.execute(select(AppleIdentity))).scalar_one()
    assert (ident.email, ident.is_private_email) == ("x7@privaterelay.appleid.com", True)
    users = (await db.execute(select(User).order_by(User.id))).scalars().all()
    assert [(u.email, u.auth_source) for u in users] == [("a@t.dev", "local"), ("b@t.dev", "local")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_linked_account_disabled_or_provisional(db_app, apple):
    db = db_app
    a = await _user(db, "a@t.dev", sub="s-6")
    a.is_active = False
    await db.commit()
    r, cookie = await _apple_login(token(sub="s-6"))
    assert r.status_code == 403 and r.json()["message"] == "Compte désactivé" and not cookie

    a.is_active = True
    db.add(CmProvisional(user_id=a.id, journey="planifier", visitor="v-prov", expires_at=utcnow() + timedelta(hours=1)))
    await db.commit()
    r, cookie = await _apple_login(token(sub="s-6"))
    assert r.status_code == 403 and r.json()["message"] == cm_provisional.LOGIN_REFUSED and not cookie


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_password_account_adopted_like_google(db_app, apple, monkeypatch):
    db = db_app
    calls = []
    real_adopt, real_release = auth_router.adopt_sso_account, cm_provisional.release_unproven_claim

    async def _adopt(db_, user, provider):
        calls.append(("adopt", user.email, provider))
        return await real_adopt(db_, user, provider)

    async def _release(db_, email, *a, **kw):
        calls.append(("release", email))
        return await real_release(db_, email, *a, **kw)

    monkeypatch.setattr(auth_router, "adopt_sso_account", _adopt)
    monkeypatch.setattr(cm_provisional, "release_unproven_claim", _release)

    # Un tiers crée le compte avec l'adresse de la victime, sans la prouver, s'y connecte puis y pose sa 2FA.
    squat = await _user(db, "vic@t.dev", password="Sq4tt3r!42", email_verified=False)
    squat_id = squat.id
    async with _browser() as c:
        r = await c.post("/api/auth/login", json={"email": "vic@t.dev", "password": "Sq4tt3r!42"})
        assert r.status_code == 200, r.text
        squatter_cookie = c.cookies.get(AUTH_COOKIE_NAME)
    squat.totp_enabled, squat.totp_secret = True, "chiffre"
    await db.commit()

    r, cookie = await _apple_login(token(sub="s-v", email="vic@t.dev"))
    assert r.status_code == 200, r.text
    assert cookie and "challenge" not in r.json() and r.json()["id"] == squat_id
    assert calls == [("release", "vic@t.dev"), ("adopt", "vic@t.dev", "apple")]

    db.expire_all()
    user = (await db.execute(select(User).where(User.id == squat_id))).scalar_one()
    assert user.auth_source == "apple" and user.email_verified and not user.totp_enabled and user.totp_secret is None
    assert not verify_password("Sq4tt3r!42", user.hashed_password)
    assert (await db.execute(select(AppleIdentity.user_id))).scalar_one() == squat_id
    async with _browser(**{AUTH_COOKIE_NAME: squatter_cookie}) as c:
        assert (await c.get("/api/auth/me")).status_code == 401
    async with _browser() as c:
        r = await c.post("/api/auth/login", json={"email": "vic@t.dev", "password": "Sq4tt3r!42"})
        assert r.status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_account_linked_without_changing_source(db_app, apple):
    db = db_app
    gil_id = (await _user(db, "gil@t.dev", auth_source="google", password="pas-change")).id
    r, cookie = await _apple_login(token(sub="s-g", email="gil@t.dev"))
    assert r.status_code == 200 and cookie and r.json()["id"] == gil_id
    db.expire_all()
    assert (await db.execute(select(User.auth_source).where(User.id == gil_id))).scalar_one() == "google"
    assert (await db.execute(select(AppleIdentity.user_id))).scalar_one() == gil_id
    hashed = (await db.execute(select(User.hashed_password).where(User.id == gil_id))).scalar_one()
    assert verify_password("pas-change", hashed) and await _count(db, User) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("email, verified", [(None, True), ("bob@t.dev", False)])
async def test_unknown_sub_without_verified_address(db_app, apple, email, verified):
    db = db_app
    await _user(db, "bob@t.dev")
    r, cookie = await _apple_login(token(sub="s-n", email=email, email_verified=verified))
    assert r.status_code == 422 and not cookie
    assert "connectez-vous avec votre e-mail" in r.json()["message"]
    assert await _count(db, User) == 1
    assert await _count(db, AppleIdentity) == 0 and await _count(db, AppleUsedToken) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_two_factor_challenge_then_trusted_device(db_app, apple):
    db = db_app
    a = await _user(db, "a@t.dev", sub="s-2fa")
    a.totp_enabled, a.totp_secret = True, "chiffre"
    await db.commit()
    r, cookie = await _apple_login(token(sub="s-2fa"))
    assert r.status_code == 200 and r.json()["twofa_required"] is True and r.json()["challenge"] and not cookie

    trust = "jeton-de-confiance-de-ce-navigateur"
    db.add(TrustedDevice(user_id=a.id, token_hash=hashlib.sha256(trust.encode()).hexdigest(),
                         expires_at=utcnow() + timedelta(days=3)))
    await db.commit()
    r, cookie = await _apple_login(token(sub="s-2fa"), **{TRUSTED_COOKIE: trust})
    assert r.status_code == 200 and "challenge" not in r.json() and r.json()["id"] == a.id and cookie


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_simultaneous_first_logins_give_409(db_app, pg_engine, apple, monkeypatch):
    async def _other_request_wins(*_a):
        async with AsyncSession(pg_engine) as other:
            user = User(email="autre@t.dev", name="Autre", hashed_password="x", auth_source="apple")
            other.add(user)
            await other.flush()
            other.add(AppleIdentity(user_id=user.id, sub="s-course", email="autre@t.dev", is_private_email=False))
            await other.commit()

    monkeypatch.setattr(auth_router, "consume_invitations", _other_request_wins)
    r, cookie = await _apple_login(token(sub="s-course", email="course@t.dev"))
    assert r.status_code == 409 and r.json()["message"] == "Connexion déjà en cours : réessayez." and not cookie
    assert await _count(db_app, User) == 1 and await _count(db_app, AppleUsedToken) == 0


async def _identity(db) -> AppleIdentity:
    db.expire_all()
    return (await db.execute(select(AppleIdentity))).scalar_one()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_authorization_code_exchanged_and_kept_encrypted(db_app, apple_api):
    r, cookie = await _apple_login(token(sub="s-c", email="c@t.dev"), code="c0de")
    assert r.status_code == 200 and cookie
    ident = await _identity(db_app)
    assert ident.client_id == BUNDLE and "rt-c0de" not in ident.refresh_token
    assert decrypt_secret(ident.refresh_token) == "rt-c0de"
    (url, form), = apple_api.posts
    assert url == apple_oauth.APPLE_TOKEN_URL and form["code"] == "c0de" and "redirect_uri" not in form

    r, _ = await _apple_login(token(sub="s-c", aud=WEB), code="autre")
    assert r.status_code == 200 and len(apple_api.posts) == 1
    ident = await _identity(db_app)
    assert (ident.client_id, decrypt_secret(ident.refresh_token)) == (BUNDLE, "rt-c0de")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_site_code_sent_with_redirect_uri(db_app, apple_api, monkeypatch):
    monkeypatch.setattr(settings, "CM_URL", "https://cm.example.test")
    r, _ = await _apple_login(token(sub="s-w", email="w@t.dev", aud=WEB), code="c-web")
    assert r.status_code == 200
    (_, form), = apple_api.posts
    assert form["client_id"] == WEB and form["redirect_uri"] == "https://cm.example.test/connexion"
    ident = await _identity(db_app)
    assert (ident.client_id, decrypt_secret(ident.refresh_token)) == (WEB, "rt-c-web")


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["apple-400", "apple-503", "cle-mal-collee"])
async def test_failed_exchange_keeps_nothing_and_is_retried(db_app, apple_api, monkeypatch, failure):
    if failure == "cle-mal-collee":
        monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", "pas une clé")
    else:
        apple_api.status = int(failure.split("-")[1])
    r, cookie = await _apple_login(token(sub="s-f", email="f@t.dev"), code="c-1")
    assert r.status_code == 200 and cookie and r.json()["email"] == "f@t.dev"
    ident = await _identity(db_app)
    assert ident.refresh_token is None and ident.client_id is None

    monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", TEAM_KEY)
    apple_api.status = 200
    r, cookie = await _apple_login(token(sub="s-f", email="f@t.dev"), code="c-2")
    assert r.status_code == 200 and cookie
    ident = await _identity(db_app)
    assert (ident.client_id, decrypt_secret(ident.refresh_token)) == (BUNDLE, "rt-c-2")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_login_without_code_calls_no_token_endpoint(db_app, apple_api):
    r, cookie = await _apple_login(token(sub="s-0", email="zero@t.dev"))
    assert r.status_code == 200 and cookie and apple_api.posts == []
    assert (await _identity(db_app)).refresh_token is None


def _before_token_endpoint(monkeypatch, apple_api, before) -> None:
    """`before(req)` tourne quand /auth/token est appelé, avant la réponse d'Apple."""
    async def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and str(req.url) == apple_oauth.APPLE_TOKEN_URL:
            await before(req)
        return apple_api.handler(req)

    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(handler))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_code_exchanged_after_the_login_is_committed(db_app, pg_engine, apple_api, monkeypatch):
    seen = []

    async def _read_from_another_session(_req):
        async with AsyncSession(pg_engine) as other:
            user = (await other.execute(select(User).where(User.email == "seq@t.dev"))).scalar_one_or_none()
            ident = (await other.execute(select(AppleIdentity).where(AppleIdentity.sub == "s-seq"))
                     ).scalar_one_or_none()
            seen.append((user is not None, ident is not None and ident.last_login_at is not None,
                         await _count(other, AppleUsedToken)))

    _before_token_endpoint(monkeypatch, apple_api, _read_from_another_session)
    r, cookie = await _apple_login(token(sub="s-seq", email="seq@t.dev"), code="c-seq")
    assert r.status_code == 200 and cookie
    assert seen == [(True, True, 1)]
    assert decrypt_secret((await _identity(db_app)).refresh_token) == "rt-c-seq"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_conflicting_first_login_never_exchanges_the_code(db_app, pg_engine, apple_api, monkeypatch):
    async def _other_request_wins(*_a):
        async with AsyncSession(pg_engine) as other:
            user = User(email="autre@t.dev", name="Autre", hashed_password="x", auth_source="apple")
            other.add(user)
            await other.flush()
            other.add(AppleIdentity(user_id=user.id, sub="s-course-c", email="autre@t.dev", is_private_email=False))
            await other.commit()

    monkeypatch.setattr(auth_router, "consume_invitations", _other_request_wins)
    r, cookie = await _apple_login(token(sub="s-course-c", email="course@t.dev"), code="c-perdu")
    assert r.status_code == 409 and not cookie
    assert apple_api.posts == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_token_write_still_logs_in(db_app, apple_api, monkeypatch, caplog):
    db = db_app
    real_execute = db.execute

    async def _write_then_fail(stmt, *a, **kw):
        result = await real_execute(stmt, *a, **kw)
        if isinstance(stmt, Update) and stmt.table.name == "apple_identities":
            raise RuntimeError("base perdue")
        return result

    monkeypatch.setattr(db, "execute", _write_then_fail)
    with caplog.at_level(logging.WARNING, logger=apple_oauth.__name__):
        r, cookie = await _apple_login(token(sub="s-w2", email="w2@t.dev"), code="c-secret-w2")
    monkeypatch.setattr(db, "execute", real_execute)
    assert r.status_code == 200, r.text
    assert cookie and r.json()["email"] == "w2@t.dev"
    assert "jeton de rafraîchissement non gardé (RuntimeError)" in caplog.text
    assert "c-secret-w2" not in caplog.text and "rt-c-secret-w2" not in caplog.text and "BEGIN" not in caplog.text
    ident = await _identity(db)
    assert ident.refresh_token is None and ident.client_id is None and ident.last_login_at is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_concurrent_exchange_does_not_replace_a_kept_token(db_app, pg_engine, apple_api, monkeypatch):
    await _user(db_app, "dup@t.dev", sub="s-dup")

    async def _other_login_keeps_its_token_first(_req):
        async with AsyncSession(pg_engine) as other:
            ident = (await other.execute(select(AppleIdentity).where(AppleIdentity.sub == "s-dup"))).scalar_one()
            ident.refresh_token, ident.client_id = encrypt_secret("rt-premier"), WEB
            await other.commit()

    _before_token_endpoint(monkeypatch, apple_api, _other_login_keeps_its_token_first)
    r, cookie = await _apple_login(token(sub="s-dup", email="dup@t.dev"), code="second")
    assert r.status_code == 200 and cookie and len(apple_api.posts) == 1
    ident = await _identity(db_app)
    assert (ident.client_id, decrypt_secret(ident.refresh_token)) == (WEB, "rt-premier")


async def _change_password(cookie: str, lang: str | None = None) -> httpx.Response:
    async with _browser(**{AUTH_COOKIE_NAME: cookie}) as c:
        return await c.post("/api/auth/password", json={"current_password": "x", "new_password": "Nouveau-mdp-42"},
                            headers={"X-Chapote-Lang": lang} if lang else None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_password_change_refused_for_apple_account_naming_apple(db_app, apple):
    r, cookie = await _apple_login(token(sub="s-p", email="p@t.dev"))
    assert r.status_code == 200 and cookie
    r = await _change_password(cookie)
    assert r.status_code == 403
    assert r.json()["message"] == "Compte géré par Apple : la connexion passe par Apple, sans mot de passe local"
    assert "Google" not in r.json()["message"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apple_messages_in_english(db_app, apple):
    r, cookie = await _apple_login(token(sub="s-en", email="en@t.dev"))
    assert r.status_code == 200 and cookie
    r = await _change_password(cookie, lang="en")
    assert r.status_code == 403
    assert r.json()["message"] == "Account managed by Apple: sign in with Apple, there's no local password"
    async with _browser() as c:
        r = await c.post("/api/auth/apple", json={"id_token": token(sub="s-en"), "nonce": "un-autre-nonce-0123"},
                         headers={"X-Chapote-Lang": "en"})
    assert r.status_code == 401 and r.json()["message"] == "Apple token: wrong nonce"


@pytest.mark.parametrize("fr", [
    "Compte géré par Apple : la connexion passe par Apple, sans mot de passe local",
    "Connexion avec Apple non configurée", "Jeton Apple déjà utilisé", auth_router._APPLE_CONFLICT,
    auth_router._APPLE_NO_EMAIL, apple_oauth._KEYS_UNREACHABLE, apple_oauth._KEY_UNKNOWN, "Nonce manquant",
    "Jeton Apple illisible", "Jeton Apple sans identifiant de clé", "Jeton Apple invalide (Signature has expired.)",
    "Émetteur du jeton inattendu", "Jeton Apple émis pour une autre application", "Jeton Apple sans date d'expiration",
    "Jeton Apple : nonce incorrect", "Jeton Apple sans identifiant",
])
def test_apple_messages_translated(fr):
    en = tr(fr, "en")
    assert en != fr and "Jeton" not in en and "Connexion" not in en


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_reset_link_for_apple_account(db_app, monkeypatch):
    sent = []

    async def _allowed(_key):
        return True

    monkeypatch.setattr(password_reset_email_limiter, "check", _allowed)
    monkeypatch.setattr(auth_router, "send_account_email", lambda to, *a, **kw: sent.append(to))
    await _user(db_app, "apple@t.dev", auth_source="apple")
    await _user(db_app, "local@t.dev")
    async with _browser() as c:
        for email in ("apple@t.dev", "local@t.dev"):
            r = await c.post("/api/auth/password/forgot", json={"email": email})
            assert r.status_code == 200
    assert sent == [["local@t.dev"]]
