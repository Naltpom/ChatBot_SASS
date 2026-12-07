"""Relevé anti-fraude écrit à la création d'un compte (routers/auth.py, services/signup_signals.py) : inscription par
e-mail, création par Google et par Apple, chacune une ligne signup_signals avec méthode, client, préfixe tronqué, pays
et ville, user-agent, langues, fuseau et page d'origine ; l'adresse IP de la requête n'est dans aucune colonne.
Connexion Google d'un compte existant : rien. Base de géolocalisation absente : inscription acceptée, pays nul, un
seul avertissement. Jeton Turnstile joint à Google : vérifié, noté, jamais bloquant. Vraie base jetable."""
import logging
import time
import types
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.main import app
from src.models.signup_signal import SignupSignal
from src.models.user import User
from src.services import captcha, geoip, signup_signals

PUBLIC_IP = "81.2.69.160"
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 "
          "Safari/537.36")
CONTEXT = {"tz": "Europe/Paris", "langs": ["fr-FR", "en"], "origin": "register", "select_by": "btn"}
HUMAN = {"website": "", "elapsed_ms": 5000}
SITE_KEY, SECRET_KEY, GOOD_TOKEN = "0x-site", "0x-secret", "jeton-accepte"
WEB_CLIENT = "client-web.apps.googleusercontent.com"


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    async def _ok(_key):
        return True
    monkeypatch.setattr("src.routers.auth.auth_limiter.check", _ok)
    monkeypatch.setattr("src.routers.auth.send_account_email", lambda *a, **kw: None)


@pytest.fixture
def real_app(pg_session):
    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def paris(monkeypatch):
    monkeypatch.setattr(signup_signals.geoip, "lookup",
                        lambda ip: geoip.Place("FR", "Paris") if ip == PUBLIC_IP else None)


@pytest.fixture
def no_keys(monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", None)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", None)


@pytest.fixture
def siteverify(monkeypatch):
    """Clés Turnstile posées ; siteverify simulé qui n'accepte que GOOD_TOKEN."""
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", SITE_KEY)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", SECRET_KEY)
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        calls.append(form)
        return httpx.Response(200, json={"success": form.get("response") == GOOD_TOKEN})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(captcha, "httpx", types.SimpleNamespace(
        AsyncClient=lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
        HTTPError=httpx.HTTPError))
    return calls


@pytest.fixture
def google(monkeypatch):
    async def verify(credential: str) -> dict:
        email = credential.split(":", 1)[1]
        return {"email": email, "email_verified": True, "name": "Ana", "sub": f"g-{email}", "azp": WEB_CLIENT,
                "aud": WEB_CLIENT}
    monkeypatch.setattr("src.routers.auth.verify_google_id_token", verify)


@pytest.fixture
def apple(monkeypatch):
    async def verify(id_token: str, nonce: str) -> dict:
        email = id_token.split(":", 1)[1]
        return {"sub": f"a-{email}", "email": email, "email_verified": True, "is_private_email": False,
                "exp": int(time.time()) + 600, "aud": "fr.chapote.cm"}
    monkeypatch.setattr("src.routers.auth.verify_apple_id_token", verify)


def _client(app_header: str | None = "cm") -> httpx.AsyncClient:
    headers = {"User-Agent": CHROME, "Accept-Language": "fr-FR,fr;q=0.9"}
    if app_header:
        headers["X-Chapote-App"] = app_header
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(PUBLIC_IP, 1234)),
                             base_url="http://test", headers=headers)


async def _signal(db, email: str) -> SignupSignal:
    user_id = (await db.execute(select(User.id).where(User.email == email))).scalar_one()
    return (await db.execute(select(SignupSignal).where(SignupSignal.user_id == user_id)
                             .execution_options(populate_existing=True))).scalar_one()


def _no_address(row: SignupSignal) -> None:
    for column in SignupSignal.__table__.columns:
        assert PUBLIC_IP not in str(getattr(row, column.name)), column.name


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_each_creation_writes_one_signal_without_the_address(real_app, paris, no_keys, google, apple):
    async with _client() as c:
        r = await c.post("/api/auth/register", json={"name": "Nina", "email": "nina@test.dev",
                                                     "password": "motdepasse-solide", **HUMAN, "context": CONTEXT})
        assert r.status_code == 200, r.text
    async with _client("cm-mobile") as c:
        r = await c.post("/api/auth/google", json={"credential": "g:gus@test.dev",
                                                   "context": {**CONTEXT, "origin": "mobile"}})
        assert r.status_code == 200, r.text
    async with _client() as c:
        r = await c.post("/api/auth/apple", json={"id_token": "a:abel@test.dev", "nonce": "n",
                                                  "context": {"tz": "Europe/Paris", "origin": "login"}})
        assert r.status_code == 200, r.text

    email = await _signal(real_app, "nina@test.dev")
    assert (email.kind, email.method, email.app, email.ip_prefix, email.country, email.city) == (
        "signup", "email", "cm", "81.2.69.x", "FR", "Paris")
    assert (email.user_agent, email.langs, email.accept_language, email.tz, email.origin, email.select_by) == (
        CHROME, ["fr-FR", "en"], "fr-FR,fr;q=0.9", "Europe/Paris", "register", "btn")
    assert (email.captcha, email.guard, email.elapsed_ms, email.score, email.reasons) == (
        "unconfigured", None, 5000, 1, [{"code": "no_captcha", "points": 1}])

    gus = await _signal(real_app, "gus@test.dev")
    assert (gus.method, gus.app, gus.origin, gus.azp, gus.captcha, gus.country) == (
        "google", "cm-mobile", "mobile", WEB_CLIENT, "unconfigured", "FR")
    abel = await _signal(real_app, "abel@test.dev")
    assert (abel.method, abel.origin, abel.tz, abel.langs, abel.azp, abel.city) == (
        "apple", "login", "Europe/Paris", None, None, "Paris")
    assert [r.kind for r in (email, gus, abel)] == ["signup"] * 3
    for row in (email, gus, abel):
        _no_address(row)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_login_of_an_existing_account_writes_nothing(real_app, paris, no_keys, google):
    async with _client() as c:
        assert (await c.post("/api/auth/google", json={"credential": "g:gus@test.dev"})).status_code == 200
        assert (await c.post("/api/auth/google", json={"credential": "g:gus@test.dev",
                                                       "context": CONTEXT})).status_code == 200
    assert len((await real_app.execute(select(SignupSignal))).scalars().all()) == 1
    assert (await _signal(real_app, "gus@test.dev")).tz is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_old_google_body_with_credential_only_is_accepted(real_app, paris, no_keys, google):
    async with _client(None) as c:
        r = await c.post("/api/auth/google", json={"credential": "g:old@test.dev"})
    assert r.status_code == 200, r.text
    row = await _signal(real_app, "old@test.dev")
    assert (row.app, row.origin, row.tz, row.captcha) == (None, None, None, "unconfigured")


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("token, captcha_state, codes", [
    (GOOD_TOKEN, "verified", []),
    ("jeton-refuse", "failed", ["guard_would_reject"]),
    (None, "absent", ["no_captcha"]),
])
async def test_google_turnstile_token_is_checked_and_never_blocks(real_app, paris, google, siteverify, token,
                                                                  captcha_state, codes):
    body = {"credential": "g:tina@test.dev", "context": CONTEXT} | ({"turnstile_token": token} if token else {})
    async with _client() as c:
        r = await c.post("/api/auth/google", json=body)
    assert r.status_code == 200, r.text
    row = await _signal(real_app, "tina@test.dev")
    assert row.captcha == captcha_state and [x["code"] for x in row.reasons] == codes
    assert siteverify == ([{"secret": SECRET_KEY, "response": token, "remoteip": PUBLIC_IP}] if token else [])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_missing_geoip_database_keeps_signup_and_warns_once(real_app, no_keys, monkeypatch, caplog, tmp_path):
    monkeypatch.setattr(settings, "GEOIP_CITY_DB", str(tmp_path / "absente.mmdb"))
    monkeypatch.setattr(geoip, "_readers", {})
    monkeypatch.setattr(geoip, "_warned", set())
    with caplog.at_level(logging.WARNING, logger=geoip.__name__):
        async with _client() as c:
            for name in ("ana", "bob"):
                r = await c.post("/api/auth/register", json={"name": name, "email": f"{name}@test.dev",
                                                             "password": "motdepasse-solide", **HUMAN})
                assert r.status_code == 200, r.text
    for name in ("ana", "bob"):
        row = await _signal(real_app, f"{name}@test.dev")
        assert (row.country, row.city, row.ip_prefix) == (None, None, "81.2.69.x")
    assert len([r for r in caplog.records if r.name == geoip.__name__]) == 1
