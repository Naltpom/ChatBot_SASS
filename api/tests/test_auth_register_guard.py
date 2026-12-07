"""Garde anti-robot de l'inscription par e-mail (POST /api/auth/register) selon l'en-tête X-Chapote-App : « cm »
exige le champ piège vide, une saisie d'au moins 3 s et, si les deux clés Turnstile sont posées, un jeton accepté par
siteverify (simulé). cm-mobile (SIGNUP_GUARD_MOBILE), music et sans en-tête (SIGNUP_GUARD_OTHER) en observe :
inscription acceptée ; pour cm-mobile, refus qu'aurait fait la garde noté dans le relevé du compte (score), music et
sans en-tête n'ont pas de relevé à la création. En enforce, même refus que cm. Toute autre valeur de l'en-tête :
enforce. Clé publique Turnstile de GET /api/cm/public-config."""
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
from src.services import captcha

SITE_KEY = "0x-site-public"
SECRET_KEY = "0x-secret"
GOOD_TOKEN = "jeton-accepte"
HUMAN = {"website": "", "elapsed_ms": 5000}


def _body(email: str = "nina@test.dev", **extra) -> dict:
    return {"name": "Nina", "email": email, "password": "motdepasse-solide", **extra}


UNCONFIGURED_WARNING = "Turnstile non configuré : inscription cm acceptée sans vérification anti-robot"


class FakeSiteverify:
    """siteverify de Cloudflare : accepte GOOD_TOKEN seulement, note chaque appel (formulaire reçu). `outage` :
    "unreachable" (connexion impossible) ou "error" (réponse 500)."""

    def __init__(self):
        self.calls: list[dict] = []
        self.outage: str | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.calls.append(form)
        if self.outage == "unreachable":
            raise httpx.ConnectError("connexion refusée", request=request)
        if self.outage == "error":
            return httpx.Response(500, text="erreur interne")
        ok = form.get("secret") == SECRET_KEY and form.get("response") == GOOD_TOKEN
        return httpx.Response(200, json={"success": ok})


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    async def _ok(_key):
        return True
    monkeypatch.setattr("src.routers.auth.auth_limiter.check", _ok)


@pytest.fixture
def siteverify(monkeypatch):
    fake = FakeSiteverify()
    real_client = httpx.AsyncClient
    monkeypatch.setattr(captcha, "httpx", types.SimpleNamespace(
        AsyncClient=lambda **kw: real_client(transport=httpx.MockTransport(fake.handler), **kw),
        HTTPError=httpx.HTTPError))
    return fake


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", SITE_KEY)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", SECRET_KEY)


@pytest.fixture
def no_keys(monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", None)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", None)


@pytest.fixture
def mails(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr("src.routers.auth.send_account_email",
                        lambda to, subject, text, **kw: sent.append({"to": to, "text": text, **kw}))
    return sent


@pytest.fixture
def real_app(pg_session):
    async def _get_db():
        yield pg_session
    app.dependency_overrides[get_db] = _get_db
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


def _client(app_header: str | None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": app_header} if app_header else {}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("10.0.7.1", 1234)),
                             base_url="http://test", headers=headers)


def _refused(resp: httpx.Response, code: str) -> None:
    assert resp.status_code == 400, resp.text
    assert resp.json()["detail"]["code"] == code


# ------------------------------------------------------------- refus (aucun compte, aucun e-mail) ---

@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [{}, {"turnstile_token": ""}, {"turnstile_token": "jeton-refuse"}])
async def test_cm_signup_without_accepted_token_is_refused(overrides, db, keys, siteverify, mails, extra):
    async with _client("cm") as c:
        r = await c.post("/api/auth/register", json=_body(**HUMAN, **extra))
    _refused(r, "captcha_failed")
    assert db.rows(User) == [] and mails == []
    if extra.get("turnstile_token"):
        assert siteverify.calls == [{"secret": SECRET_KEY, "response": "jeton-refuse", "remoteip": "10.0.7.1"}]
    else:
        assert siteverify.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("outage", ["unreachable", "error"])
async def test_cm_signup_refused_when_turnstile_is_down(overrides, db, keys, siteverify, mails, outage):
    siteverify.outage = outage
    async with _client("cm") as c:
        r = await c.post("/api/auth/register", json=_body(turnstile_token=GOOD_TOKEN, **HUMAN))
    _refused(r, "captcha_failed")
    assert db.rows(User) == [] and mails == [] and len(siteverify.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("app_header", ["CM", "  cm  ", "Cm"])
async def test_cm_header_variants_get_the_guard(overrides, db, keys, siteverify, mails, app_header):
    async with _client(app_header) as c:
        r = await c.post("/api/auth/register", json=_body())
    _refused(r, "signup_rejected")
    assert db.rows(User) == [] and mails == [] and siteverify.calls == []


@pytest.mark.asyncio
async def test_cm_signup_trap_field_is_bounded(overrides, db, keys, siteverify, mails):
    async with _client("cm") as c:
        r = await c.post("/api/auth/register", json=_body(turnstile_token=GOOD_TOKEN, website="x" * 201,
                                                          elapsed_ms=5000))
    assert r.status_code == 422, r.text
    assert db.rows(User) == [] and mails == [] and siteverify.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("configured", [True, False])
@pytest.mark.parametrize("extra", [
    {"website": "https://spam.example", "elapsed_ms": 5000},
    {"website": "", "elapsed_ms": None},
    {"website": ""},
    {"website": "", "elapsed_ms": 2999},
    {"elapsed_ms": 5000, "website": "  x  "},
])
async def test_cm_signup_trap_or_too_fast_is_rejected(overrides, db, siteverify, mails, monkeypatch, configured,
                                                      extra):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", SITE_KEY if configured else None)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", SECRET_KEY if configured else None)
    async with _client("cm") as c:
        r = await c.post("/api/auth/register", json=_body(turnstile_token=GOOD_TOKEN, **extra))
    _refused(r, "signup_rejected")
    assert db.rows(User) == [] and mails == [] and siteverify.calls == []


def _raw_body(elapsed_ms: str) -> str:
    return ('{"name": "Nina", "email": "nina@test.dev", "password": "motdepasse-solide", "website": "", '
            f'"turnstile_token": "{GOOD_TOKEN}", "elapsed_ms": {elapsed_ms}}}')


@pytest.mark.asyncio
@pytest.mark.parametrize("elapsed_ms", ["NaN", "Infinity", "-Infinity"])
async def test_cm_signup_non_finite_duration_is_rejected(overrides, db, keys, siteverify, mails, elapsed_ms):
    """Nombre JSON non fini : compté comme absent, donc 400 `signup_rejected` (jamais une 500 à l'écriture du 422)."""
    async with _client("cm") as c:
        r = await c.post("/api/auth/register", content=_raw_body(elapsed_ms),
                         headers={"Content-Type": "application/json"})
    _refused(r, "signup_rejected")
    assert db.rows(User) == [] and mails == [] and siteverify.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("elapsed_ms", ["-1", "-0.5", '"NaN"', '"inf"'])
async def test_cm_signup_negative_or_non_finite_text_duration_is_invalid(overrides, db, keys, siteverify, mails,
                                                                         elapsed_ms):
    async with _client("cm") as c:
        r = await c.post("/api/auth/register", content=_raw_body(elapsed_ms),
                         headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"][0]["loc"] == ["body", "elapsed_ms"]
    assert db.rows(User) == [] and mails == [] and siteverify.calls == []


# ------------------------------------------------------------- inscriptions acceptées ---

async def _created(db, email: str) -> User:
    return (await db.execute(select(User).where(User.email == email))).scalar_one()


async def _signal(db, user: User) -> SignupSignal:
    return (await db.execute(select(SignupSignal).where(SignupSignal.user_id == user.id))).scalar_one()


async def _no_signal(db) -> None:
    assert (await db.execute(select(SignupSignal.id))).scalars().all() == []


def _codes(row: SignupSignal) -> list[str]:
    return [r["code"] for r in row.reasons]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("app_header", ["cm-mobile", "music", None])
async def test_observe_clients_sign_up_without_guard_fields(real_app, keys, siteverify, mails, app_header):
    """Client pas encore équipé du piège ni du chrono : accepté ; l'app cm le note « client sans anti-robot »."""
    async with _client(app_header) as c:
        r = await c.post("/api/auth/register", json=_body())
    assert r.status_code == 200, r.text
    user = await _created(real_app, "nina@test.dev")
    assert r.json()["id"] == user.id
    assert [m["kind"] for m in mails] == ["verify"] and siteverify.calls == []
    if app_header != "cm-mobile":
        await _no_signal(real_app)
        return
    row = await _signal(real_app, user)
    assert (row.guard, row.captcha, row.elapsed_ms) == (None, "absent", None)
    assert "unprotected_client" in _codes(row) and "no_captcha" not in _codes(row)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("app_header", ["cm-mobile", "music", None])
@pytest.mark.parametrize("extra", [{"website": "https://spam.example", "elapsed_ms": 5000},
                                   {"website": "", "elapsed_ms": 1200}])
async def test_observe_clients_trapped_are_accepted_and_scored(real_app, no_keys, siteverify, mails, app_header,
                                                               extra):
    """Refus d'observe accepté ; noté seulement pour l'app cm, les autres clients n'ont pas de relevé à la création."""
    async with _client(app_header) as c:
        r = await c.post("/api/auth/register", json=_body(**extra))
    assert r.status_code == 200, r.text
    user = await _created(real_app, "nina@test.dev")
    if app_header != "cm-mobile":
        await _no_signal(real_app)
        return
    row = await _signal(real_app, user)
    assert row.guard == "signup_rejected" and row.score >= 3
    assert {"code": "guard_would_reject", "points": 3} in row.reasons
    assert "unprotected_client" not in _codes(row)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_observe_client_with_a_refused_token_is_accepted_and_scored(real_app, keys, siteverify, mails):
    async with _client("cm-mobile") as c:
        r = await c.post("/api/auth/register", json=_body(turnstile_token="jeton-refuse", **HUMAN))
    assert r.status_code == 200, r.text
    row = await _signal(real_app, await _created(real_app, "nina@test.dev"))
    assert (row.guard, row.captcha, row.elapsed_ms) == ("captcha_failed", "failed", 5000)
    assert _codes(row)[0] == "guard_would_reject"


@pytest.mark.asyncio
@pytest.mark.parametrize("app_header", ["autre-chose", " Chapote ", "cm-web"])
async def test_unknown_client_is_enforced(overrides, db, no_keys, siteverify, mails, app_header):
    async with _client(app_header) as c:
        r = await c.post("/api/auth/register", json=_body())
    _refused(r, "signup_rejected")
    assert db.rows(User) == [] and db.rows(SignupSignal) == [] and mails == []


@pytest.mark.asyncio
@pytest.mark.parametrize("setting, app_header", [("SIGNUP_GUARD_OTHER", None), ("SIGNUP_GUARD_OTHER", "music"),
                                                 ("SIGNUP_GUARD_MOBILE", "cm-mobile")])
async def test_enforce_setting_refuses_like_cm(overrides, db, keys, siteverify, mails, monkeypatch, setting,
                                               app_header):
    monkeypatch.setattr(settings, setting, " Enforce ")
    async with _client(app_header) as c:
        r = await c.post("/api/auth/register", json=_body())
        _refused(r, "signup_rejected")
        r = await c.post("/api/auth/register", json=_body(**HUMAN))
        _refused(r, "captcha_failed")
    assert db.rows(User) == [] and mails == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("elapsed_ms", [5000, 5000.5])
async def test_cm_signup_with_accepted_token(real_app, keys, siteverify, mails, elapsed_ms):
    async with _client("cm") as c:
        r = await c.post("/api/auth/register", json=_body(turnstile_token=GOOD_TOKEN, website="",
                                                          elapsed_ms=elapsed_ms))
    assert r.status_code == 200, r.text
    user = await _created(real_app, "nina@test.dev")
    assert user.signup_app == "cm"
    assert siteverify.calls == [{"secret": SECRET_KEY, "response": GOOD_TOKEN, "remoteip": "10.0.7.1"}]
    assert [m["kind"] for m in mails] == ["verify"]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("site, secret", [(None, None), (SITE_KEY, None), (None, SECRET_KEY)])
async def test_cm_signup_without_both_keys_needs_no_token(real_app, siteverify, mails, caplog, monkeypatch,
                                                          site, secret):
    """Une clé manque : le site ne peut pas afficher Turnstile, ou l'API ne peut pas vérifier le jeton."""
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", site)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", secret)
    async with _client("cm") as c:
        r = await c.post("/api/auth/register", json=_body(**HUMAN))
    assert r.status_code == 200, r.text
    await _created(real_app, "nina@test.dev")
    assert siteverify.calls == [] and [m["kind"] for m in mails] == ["verify"]
    assert [r.getMessage() for r in caplog.records if r.name == "src.services.signup_guard"] == [UNCONFIGURED_WARNING]


# ------------------------------------------------------------- GET /api/cm/public-config ---

async def _turnstile_site_key():
    async with _client(None) as c:
        r = await c.get("/api/cm/public-config")
    assert r.status_code == 200
    return r.json()["turnstile_site_key"]


@pytest.mark.asyncio
async def test_public_config_turnstile_site_key(monkeypatch):
    for site, secret, expected in ((SITE_KEY, SECRET_KEY, SITE_KEY), (None, None, None),
                                   (SITE_KEY, None, None), (None, SECRET_KEY, None)):
        monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", site)
        monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", secret)
        assert await _turnstile_site_key() == expected
