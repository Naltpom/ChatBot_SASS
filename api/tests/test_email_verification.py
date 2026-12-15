"""Vérification souple de l'email + réinitialisation de mot de passe.

Couvre les 4 endpoints ajoutés à routers/auth.py, dans le gabarit des tests
billing (FakeSession en mémoire, dépendances surchargées) :

- POST /api/auth/verify-email/request   (authentifié, (re)envoi)
- POST /api/auth/verify-email/confirm   (token -> email_verified, idempotent)
- POST /api/auth/password/forgot        (réponse neutre, zéro énumération)
- POST /api/auth/password/reset         (token lié au hash courant = usage unique)

Aucun SMTP : send_email part en fire-and-forget et log « SMTP non configuré »
(SMTP_HOST absent en test) -> aucun envoi réel, aucune exception.
"""
import httpx
import pytest

from src.core.config import settings
from src.core.database import get_db
from src.core.security import (
    account_fingerprint,
    create_password_reset_token,
    create_verify_email_token,
    decode_token,
)
from src.core.time import utcnow
from src.main import app as app_module
from src.models.user import User
from src.routers.auth import _send_verify_email
from src.services.email_service import verify_email_link


def _user(**kw) -> User:
    base = dict(id=1, email="alice@test.dev", hashed_password="hash-v1",
                name="Alice", email_verified=False, auth_source="local", is_active=True)
    base.update(kw)
    return User(**base)


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    """Neutralise l'anti-bruteforce par IP : la suite enchaîne >10 appels depuis
    la même IP de test, le limiteur (10/15 min) trancherait sinon en 429."""
    async def _ok(_key):
        return True
    monkeypatch.setattr("src.routers.auth.auth_limiter.check", _ok)


# --------------------------- verify-email/confirm ---------------------------

@pytest.mark.asyncio
async def test_confirm_ok(client, overrides, db):
    user = _user(email_verified=False)
    db.seed(user)
    token = create_verify_email_token(user.id, user.email)
    async with client as c:
        resp = await c.post("/api/auth/verify-email/confirm", json={"token": token})
    assert resp.status_code == 200
    assert resp.json() == {"verified": True}
    assert user.email_verified is True


@pytest.mark.asyncio
async def test_confirm_idempotent_already_verified(client, overrides, db):
    user = _user(email_verified=True)
    db.seed(user)
    token = create_verify_email_token(user.id, user.email)
    async with client as c:
        resp = await c.post("/api/auth/verify-email/confirm", json={"token": token})
    assert resp.status_code == 200
    assert resp.json() == {"verified": True}


@pytest.mark.asyncio
async def test_confirm_invalid_token(client, overrides, db):
    db.seed(_user())
    async with client as c:
        resp = await c.post("/api/auth/verify-email/confirm", json={"token": "not-a-jwt"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_confirm_rejected_when_email_changed(client, overrides, db):
    # Token émis pour l'ancienne adresse ; l'email a changé depuis -> 401.
    user = _user(email="new@test.dev", email_verified=False)
    db.seed(user)
    token = create_verify_email_token(user.id, "old@test.dev")
    async with client as c:
        resp = await c.post("/api/auth/verify-email/confirm", json={"token": token})
    assert resp.status_code == 401
    assert user.email_verified is False


@pytest.mark.asyncio
@pytest.mark.parametrize("verified", [False, True])
async def test_confirm_rejected_on_a_closed_account(client, overrides, db, verified):
    # Compte fermé (suppression demandée, ou purge de la liste d'attente de cm) : même 401 qu'un lien invalide.
    user = _user(email_verified=verified, deletion_requested_at=utcnow(), is_active=False)
    db.seed(user)
    token = create_verify_email_token(user.id, user.email)
    async with client as c:
        resp = await c.post("/api/auth/verify-email/confirm", json={"token": token})
    assert resp.status_code == 401
    assert resp.json()["message"] == "Lien de confirmation invalide ou expiré"
    assert user.email_verified is verified


# --------------------------- verify-email/request ---------------------------

@pytest.mark.asyncio
async def test_request_authenticated_ok(client, overrides, current_user):
    current_user.email = "alice@test.dev"
    current_user.email_verified = False
    async with client as c:
        resp = await c.post("/api/auth/verify-email/request")
    assert resp.status_code == 200
    assert resp.json() == {"sent": True}


@pytest.mark.asyncio
async def test_request_already_verified_noop(client, overrides, current_user):
    current_user.email = "alice@test.dev"
    current_user.email_verified = True
    async with client as c:
        resp = await c.post("/api/auth/verify-email/request")
    assert resp.status_code == 200
    assert resp.json() == {"sent": True}


# ------------------------------ password/forgot -----------------------------

@pytest.mark.asyncio
async def test_forgot_no_enumeration(client, overrides, db):
    # Compte existant.
    db.seed(_user(email="known@test.dev"))
    async with client as c:
        existing = await c.post("/api/auth/password/forgot", json={"email": "known@test.dev"})
        missing = await c.post("/api/auth/password/forgot", json={"email": "ghost@test.dev"})
    assert existing.status_code == 200
    assert missing.status_code == 200
    # Réponse STRICTEMENT identique (corps + statut) que le compte existe ou non.
    assert existing.json() == missing.json()


# ------------------------------ password/reset ------------------------------

@pytest.mark.asyncio
async def test_reset_ok_changes_password(client, overrides, db):
    user = _user(hashed_password="hash-v1")
    db.seed(user)
    token = create_password_reset_token(user.id, user.hashed_password)
    async with client as c:
        resp = await c.post("/api/auth/password/reset",
                            json={"token": token, "new_password": "brandnewpwd"})
    assert resp.status_code == 200
    assert resp.json() == {"changed": True}
    assert user.hashed_password != "hash-v1"  # ré-haché (bcrypt)


@pytest.mark.asyncio
async def test_reset_invalid_token(client, overrides, db):
    db.seed(_user())
    async with client as c:
        resp = await c.post("/api/auth/password/reset",
                            json={"token": "not-a-jwt", "new_password": "brandnewpwd"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_reset_token_single_use_after_change(client, overrides, db):
    # Token lié au hash courant : si le mot de passe a déjà changé, il est cassé.
    user = _user(hashed_password="hash-v1")
    db.seed(user)
    token = create_password_reset_token(user.id, "hash-v1")
    user.hashed_password = "hash-v2"  # mot de passe déjà modifié entre-temps
    async with client as c:
        resp = await c.post("/api/auth/password/reset",
                            json={"token": token, "new_password": "brandnewpwd"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_reset_password_too_short(client, overrides, db):
    user = _user(hashed_password="hash-v1")
    db.seed(user)
    token = create_password_reset_token(user.id, user.hashed_password)
    async with client as c:
        resp = await c.post("/api/auth/password/reset",
                            json={"token": token, "new_password": "short"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_reset_rejected_when_inactive(client, overrides, db):
    # Compte désactivé entre l'émission du lien et son usage -> 401 (le lien ne
    # doit pas survivre à la désactivation, même dans sa fenêtre de validité).
    user = _user(hashed_password="hash-v1", is_active=False)
    db.seed(user)
    token = create_password_reset_token(user.id, user.hashed_password)
    async with client as c:
        resp = await c.post("/api/auth/password/reset",
                            json={"token": token, "new_password": "brandnewpwd"})
    assert resp.status_code == 401
    assert user.hashed_password == "hash-v1"  # inchangé


@pytest.mark.asyncio
async def test_reset_rejected_when_not_local(client, overrides, db):
    # Compte SSO (Google) : pas de reset du mot de passe local -> 401.
    user = _user(hashed_password="hash-v1", auth_source="google")
    db.seed(user)
    token = create_password_reset_token(user.id, user.hashed_password)
    async with client as c:
        resp = await c.post("/api/auth/password/reset",
                            json={"token": token, "new_password": "brandnewpwd"})
    assert resp.status_code == 401
    assert user.hashed_password == "hash-v1"  # inchangé


def test_fingerprint_changes_with_value():
    """L'empreinte change si la valeur liée change (email / hash) : c'est ce qui
    casse le lien à usage unique."""
    assert account_fingerprint("a@x.dev") != account_fingerprint("b@x.dev")
    assert account_fingerprint("hash-v1") != account_fingerprint("hash-v2")


# --------------------------- langue (Chapote CM) ---------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("headers, lang, subject, phrase", [
    ({"X-Chapote-Lang": "en"}, "en", "Confirm your email address", "Thanks for creating your Chapote account."),
    ({}, "fr", "Confirmez votre adresse email", "Merci d'avoir créé votre compte Chapote."),
])
async def test_register_email_in_request_language(pg_session, monkeypatch, headers, lang, subject, phrase):
    """E-mail d'inscription dans la langue de la requête : anglais avec X-Chapote-Lang: en (site et app cm),
    français sans (chapote.fr)."""
    from helpers.tiktok import Client
    sent = []
    monkeypatch.setattr("src.routers.auth.send_account_email",
                        lambda to, subject, text, **kw: sent.append((to, subject, text, kw)))
    async with Client(pg_session) as c:
        r = await c.http.post("/api/auth/register", headers=headers,
                              json={"email": "new@t.dev", "password": "motdepasse-solide", "name": "Ann"})
        assert r.status_code == 200, r.text
    (to, subj, text, kw), = [m for m in sent if m[3].get("kind") == "verify"]
    assert to == ["new@t.dev"] and subj == subject and phrase in text and kw.get("lang") == lang
    assert text.startswith("Hi Ann," if lang == "en" else "Bonjour Ann,")


# --------------------------- lien selon l'app, bienvenue ---------------------------

@pytest.fixture
def account_mails(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr("src.routers.auth.send_account_email",
                        lambda to, subject, text, **kw: sent.append({"to": to, "text": text, **kw}))
    return sent


def _verify_link(app: str | None) -> str:
    return f"{settings.CM_URL}/confirmer-email?token=" if app in ("cm", "cm-mobile") else \
        f"{settings.APP_URL}/verify-email?token="


@pytest.mark.parametrize("app, base", [
    ("cm", "CM_URL"), ("chapote", "APP_URL"), ("music", "APP_URL"), (None, "APP_URL"),
])
def test_verify_email_link_by_app(app, base):
    user = _user(id=7, email="ann@test.dev")
    link = verify_email_link(user, app)
    page = "/confirmer-email" if base == "CM_URL" else "/verify-email"
    prefix = f"{getattr(settings, base)}{page}?token="
    assert link.startswith(prefix)
    payload = decode_token(link[len(prefix):], expected_scope="verify_email")
    assert payload["sub"] == "7" and payload["fp"] == account_fingerprint("ann@test.dev")


@pytest.mark.parametrize("app, base, page", [("cm", "CM_URL", "/confirmer-email"), (None, "APP_URL", "/verify-email")])
def test_verify_email_link_without_double_slash(monkeypatch, app, base, page):
    monkeypatch.setattr(settings, base, "https://site.test/")
    assert verify_email_link(_user(id=7, email="ann@test.dev"), app).startswith(f"https://site.test{page}?token=")


@pytest.mark.asyncio
@pytest.mark.parametrize("app", ["cm", "cm-mobile", "music", None])
async def test_request_link_points_to_the_requesting_app(client, overrides, current_user, account_mails, app):
    current_user.email_verified = False
    headers = {"X-Chapote-App": app} if app else {}
    async with client as c:
        resp = await c.post("/api/auth/verify-email/request", headers=headers)
    assert resp.status_code == 200
    (mail,) = account_mails
    assert mail["kind"] == "verify" and _verify_link(app) in mail["text"]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("app", ["cm", "cm-mobile", "music", None])
async def test_register_link_points_to_the_signup_app(pg_session, account_mails, monkeypatch, app):
    async def _get_db():
        yield pg_session
    monkeypatch.setitem(app_module.dependency_overrides, get_db, _get_db)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", None)
    headers = {"X-Chapote-App": app} if app else {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module), base_url="http://test") as c:
        r = await c.post("/api/auth/register", headers=headers,
                         json={"email": "new@t.dev", "password": "motdepasse-solide", "name": "Ann",
                               "website": "", "elapsed_ms": 5000})
        assert r.status_code == 200, r.text
    (mail,) = [m for m in account_mails if m["kind"] == "verify"]
    assert _verify_link(app) in mail["text"]


@pytest.mark.parametrize("signup_app", ["cm", "chapote", "music", None])
def test_link_without_request_follows_the_signup_app(account_mails, signup_app):
    """Sans requête (finalisation d'un compte provisoire du parcours cm par services/cm_provisional.py)."""
    _send_verify_email(_user(id=7, email="ann@test.dev", signup_app=signup_app))
    (mail,) = account_mails
    assert mail["kind"] == "verify" and _verify_link(signup_app) in mail["text"]


@pytest.mark.asyncio
@pytest.mark.parametrize("signup_app, welcomed", [("cm", False), ("chapote", True), ("music", True), (None, True)])
async def test_welcome_only_outside_cm(client, overrides, db, account_mails, signup_app, welcomed):
    user = _user(email_verified=False, signup_app=signup_app)
    db.seed(user)
    token = create_verify_email_token(user.id, user.email)
    async with client as c:
        resp = await c.post("/api/auth/verify-email/confirm", json={"token": token})
    assert resp.status_code == 200 and resp.json() == {"verified": True}
    assert user.email_verified is True
    assert [m["kind"] for m in account_mails] == (["welcome"] if welcomed else [])
