"""« Se connecter avec Apple » (POST /api/auth/apple, services/apple_oauth.py).

Jetons signés par une clé RSA de test, clés publiques d'Apple simulées (transport httpx). Vérification du jeton
(signature, émetteur, audience, expiration, nonce) sans base ; parcours complets (nouveau compte, compte existant
rapproché par e-mail, `sub` déjà relié, 2FA, adresse non vérifiée) sur une vraie base jetable."""
import base64
import hashlib
import re
import time
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jose import jwt
from sqlalchemy import select

from src.core.config import settings
from src.core.security import AUTH_COOKIE_NAME, hash_password, verify_password
from src.models.apple_identity import AppleIdentity
from src.models.user import User
from src.services import apple_oauth
from src.services.rate_limit import auth_limiter

from test_tiktok import Client, _user  # noqa: F401

BUNDLE = "fr.chapote.cm"
WEB = "fr.chapote.cm.web"
NONCE = "nonce-brut-0123456789abcdef"


def _b64(n: int) -> str:
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PEM = _KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
_OTHER_PEM = _OTHER.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption())
_PUB = _KEY.public_key().public_numbers()
JWKS = {"keys": [{"kty": "RSA", "kid": "test-kid", "use": "sig", "alg": "RS256", "n": _b64(_PUB.n), "e": _b64(_PUB.e)}]}


def token(sub="000123.abc", email="ana@t.dev", email_verified=True, aud=BUNDLE, nonce=NONCE,
          iss="https://appleid.apple.com", exp_in=600, kid="test-kid", key=_PEM, **extra) -> str:
    now = int(time.time())
    claims = {"iss": iss, "aud": aud, "sub": sub, "iat": now, "exp": now + exp_in,
              "nonce": hashlib.sha256(nonce.encode()).hexdigest() if nonce is not None else None, **extra}
    if email is not None:
        claims.update(email=email, email_verified="true" if email_verified else "false")
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256", headers={"kid": kid})


@pytest.fixture
def apple(monkeypatch):
    """Apple configuré (app + site), JWKS simulé (compte les requêtes), limiteur de connexion neutre."""
    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", BUNDLE)
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", WEB)
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(200, json=JWKS)
    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(apple_oauth, "_keys_cache", {})
    monkeypatch.setattr(apple_oauth, "_last_fetch", 0.0)

    async def _ok(_key):
        return True
    monkeypatch.setattr(auth_limiter, "check", _ok)
    return calls


# ----------------------------------------------------------------- jeton seul ---

@pytest.mark.asyncio
async def test_valid_token_app_and_site_audiences(apple):
    claims = await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert claims["sub"] == "000123.abc" and claims["email_verified"] is True and claims["is_private_email"] is False
    # Le site (identifiant de service) est accepté aussi, et les clés restent en cache.
    await apple_oauth.verify_apple_id_token(token(aud=WEB), NONCE)
    assert apple == [apple_oauth.APPLE_KEYS_URL]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad, nonce, message", [
    (dict(aud="com.autre.app"), NONCE, "autre application"),
    (dict(exp_in=-120), NONCE, "invalide"),
    (dict(), "un-autre-nonce-0123456789", "nonce"),
    (dict(nonce=None), NONCE, "nonce"),
    (dict(iss="https://accounts.google.com"), NONCE, "Émetteur"),
    (dict(key=_OTHER_PEM), NONCE, "invalide"),
])
async def test_rejected_tokens(apple, bad, nonce, message):
    with pytest.raises(apple_oauth.AppleAuthError, match=message):
        await apple_oauth.verify_apple_id_token(token(**bad), nonce)


@pytest.mark.asyncio
async def test_unknown_kid_refetches_at_most_once_a_minute(apple):
    with pytest.raises(apple_oauth.AppleAuthError, match="inconnue"):
        await apple_oauth.verify_apple_id_token(token(kid="ailleurs"), NONCE)
    with pytest.raises(apple_oauth.AppleAuthError, match="inconnue"):
        await apple_oauth.verify_apple_id_token(token(kid="encore"), NONCE)
    assert len(apple) == 1


@pytest.mark.asyncio
async def test_private_relay_and_not_configured(apple, monkeypatch):
    claims = await apple_oauth.verify_apple_id_token(token(email="x7k2@privaterelay.appleid.com"), NONCE)
    assert claims["is_private_email"] is True
    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", "")
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", None)
    with pytest.raises(apple_oauth.AppleNotConfigured):
        await apple_oauth.verify_apple_id_token(token(), NONCE)


@pytest.mark.asyncio
async def test_public_config_and_route_closed_without_config(monkeypatch):
    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", "")
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", None)

    async def _ok(_key):
        return True
    monkeypatch.setattr(auth_limiter, "check", _ok)
    from src.main import app
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        cfg = (await c.get("/api/cm/public-config")).json()
        assert cfg["apple_web_client_id"] is None and cfg["apple_client_ids"] == []
        r = await c.post("/api/auth/apple", json={"id_token": "x", "nonce": NONCE})
        assert r.status_code == 503
    monkeypatch.setattr(settings, "APPLE_CLIENT_IDS", f"{BUNDLE}, autre.bundle")
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", WEB)
    assert apple_oauth.public_config() == {"apple_web_client_id": WEB, "apple_client_ids": [BUNDLE, "autre.bundle", WEB]}


def test_route_exposed_on_cm_nginx():
    conf = (Path(__file__).resolve().parents[2] / "cm/nginx.conf").read_text()
    rx = re.compile(re.search(r"location ~ (\^/api/auth/\S+) \{", conf).group(1))
    assert rx.match("/api/auth/apple") and rx.match("/api/auth/google")
    assert "https://appleid.cdn-apple.com/" in conf


# ------------------------------------------------------------ parcours complets ---

async def _login(db, tok, nonce=NONCE, name=None):
    async with Client(db) as c:
        r = await c.http.post("/api/auth/apple", json={"id_token": tok, "nonce": nonce, "name": name})
        return r, c.http.cookies.get(AUTH_COOKIE_NAME)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_account_then_same_sub_without_email(pg_session, apple):
    r, cookie = await _login(pg_session, token(sub="s-1", email="new@t.dev"), name="Ana Martin")
    assert r.status_code == 200, r.text
    assert cookie and r.json()["email"] == "new@t.dev" and r.json()["auth_source"] == "apple"
    u = (await pg_session.execute(select(User).where(User.email == "new@t.dev"))).scalar_one()
    assert u.name == "Ana Martin" and u.email_verified
    ident = (await pg_session.execute(select(AppleIdentity))).scalar_one()
    assert (ident.user_id, ident.sub, ident.email) == (u.id, "s-1", "new@t.dev")
    # Connexions suivantes : le nom n'est plus donné, l'adresse peut manquer ; le `sub` suffit.
    r, cookie = await _login(pg_session, token(sub="s-1", email=None))
    assert r.status_code == 200 and cookie and r.json()["id"] == u.id
    await pg_session.refresh(u)
    assert u.name == "Ana Martin"
    # Mauvais nonce : refusé, même pour un `sub` connu.
    r, cookie = await _login(pg_session, token(sub="s-1"), nonce="pas-le-bon-nonce-0123")
    assert r.status_code == 401 and not cookie


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_private_relay_account_gets_neutral_name(pg_session, apple):
    r, _ = await _login(pg_session, token(sub="s-2", email="qz81x@privaterelay.appleid.com", is_private_email="true"))
    assert r.status_code == 200 and r.json()["name"] == "Apple"
    ident = (await pg_session.execute(select(AppleIdentity))).scalar_one()
    assert ident.is_private_email


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_existing_account_by_verified_email_like_google(pg_session, apple):
    local = await _user(pg_session, "bob@t.dev")
    local.hashed_password = hash_password("motdepasse1")
    google = await _user(pg_session, "gil@t.dev", auth_source="google")
    await pg_session.commit()
    # Adresse NON vérifiée par Apple : aucun rattachement, aucune création.
    r, cookie = await _login(pg_session, token(sub="s-3", email="bob@t.dev", email_verified=False))
    assert r.status_code == 422 and not cookie
    assert (await pg_session.execute(select(AppleIdentity))).first() is None
    # Vérifiée : compte adopté, mot de passe posé avant invalidé (anti pre-hijacking, comme Google).
    r, cookie = await _login(pg_session, token(sub="s-3", email="bob@t.dev"))
    assert r.status_code == 200 and cookie and r.json()["id"] == local.id
    await pg_session.refresh(local)
    assert local.auth_source == "apple" and not verify_password("motdepasse1", local.hashed_password)
    # Compte Google : relié, il reste un compte Google.
    r, _ = await _login(pg_session, token(sub="s-4", email="gil@t.dev"))
    assert r.status_code == 200 and r.json()["id"] == google.id
    await pg_session.refresh(google)
    assert google.auth_source == "google"
    assert len((await pg_session.execute(select(User))).scalars().all()) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_linked_sub_wins_over_email_and_disabled_or_2fa(pg_session, apple):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    pg_session.add(AppleIdentity(user_id=a.id, sub="s-5", email="a@t.dev"))
    await pg_session.commit()
    # Le jeton porte l'adresse de B, mais ce `sub` est relié à A : c'est A qui se connecte.
    r, _ = await _login(pg_session, token(sub="s-5", email="b@t.dev"))
    assert r.status_code == 200 and r.json()["id"] == a.id
    assert len((await pg_session.execute(select(AppleIdentity))).scalars().all()) == 1
    # Double authentification : challenge, pas de cookie.
    a.totp_enabled = True
    await pg_session.commit()
    r, cookie = await _login(pg_session, token(sub="s-5"))
    assert r.status_code == 200 and r.json()["twofa_required"] is True and not cookie
    # Compte désactivé : refusé.
    a.is_active = False
    await pg_session.commit()
    r, cookie = await _login(pg_session, token(sub="s-5"))
    assert r.status_code == 403 and not cookie
    assert b.id


# ------------------------------------------------- jeton forgé, clés d'Apple en panne ---

@pytest.mark.asyncio
@pytest.mark.parametrize("kid", [["a"], 12, "k" * 200])
async def test_forged_kid_is_a_clean_401_not_a_500(apple, kid):
    # En-tête `"kid": ["a"]` : levait TypeError (500) à la recherche dans le cache.
    bad = jwt.encode({"sub": "x"}, _PEM, algorithm="RS256", headers={"kid": kid})
    with pytest.raises(apple_oauth.AppleAuthError, match="identifiant de clé"):
        await apple_oauth.verify_apple_id_token(bad, NONCE)
    assert apple == []


@pytest.mark.asyncio
async def test_apple_keys_not_json_then_cooldown_even_with_empty_cache(apple, monkeypatch):
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(200, text="<html>maintenance</html>")
    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(handler))
    for _ in range(3):
        with pytest.raises(apple_oauth.AppleAuthError, match="injoignables"):
            await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert len(calls) == 1   # échec : pas de nouvel appel avant une minute, même sans aucune clé en cache


@pytest.mark.asyncio
async def test_old_key_cache_is_reloaded_even_for_a_known_kid(apple, monkeypatch):
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert len(apple) == 1
    # Cache vieux de plus de 24 h (et dernier appel loin) : rechargé, une clé retirée par Apple ne vaut plus.
    monkeypatch.setattr(apple_oauth, "_keys_loaded_at", apple_oauth._keys_loaded_at - apple_oauth._KEYS_TTL_S - 1)
    monkeypatch.setattr(apple_oauth, "_last_fetch", apple_oauth._last_fetch - apple_oauth._REFETCH_MIN_S - 1)
    await apple_oauth.verify_apple_id_token(token(), NONCE)
    assert len(apple) == 2


# ------------------------------------------- rejeu, adoption, révocation et suppression ---

_EC = ec.generate_private_key(ec.SECP256R1())
_EC_PEM = _EC.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()


@pytest.fixture
def apple_keys(apple, monkeypatch):
    """Clé de l'équipe posée : échange du code et révocation simulés (requêtes notées)."""
    monkeypatch.setattr(settings, "APPLE_TEAM_ID", "TEAM123")
    monkeypatch.setattr(settings, "APPLE_KEY_ID", "KEY123")
    monkeypatch.setattr(settings, "APPLE_PRIVATE_KEY", _EC_PEM.replace("\n", "\\n"))   # collée sur une ligne
    posts = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url == apple_oauth.APPLE_KEYS_URL:
            return httpx.Response(200, json=JWKS)
        form = dict(x.split("=", 1) for x in req.content.decode().split("&"))
        secret = jwt.decode(form["client_secret"], _EC.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode(),
            algorithms=["ES256"], audience="https://appleid.apple.com")
        posts.append((str(req.url), form, secret))
        if req.url == apple_oauth.APPLE_TOKEN_URL:
            return httpx.Response(200, json={"access_token": "a", "refresh_token": "rt-" + form["code"], "id_token": "x"})
        return httpx.Response(200)
    monkeypatch.setattr(apple_oauth, "_transport", httpx.MockTransport(handler))
    return posts


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_same_token_twice_is_refused(pg_session, apple):
    tok = token(sub="s-r", email="r@t.dev")
    r, cookie = await _login(pg_session, tok)
    assert r.status_code == 200 and cookie
    r, cookie = await _login(pg_session, tok)
    assert r.status_code == 401 and "déjà utilisé" in r.text and not cookie


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_adoption_closes_sessions_and_wipes_unproven_factors(pg_session, apple):
    # L'attaquant crée le compte avec l'adresse de la victime (jamais prouvée), y pose sa 2FA et reste connecté.
    squat = await _user(pg_session, "vic@t.dev", email_verified=False)
    squat.hashed_password = hash_password("motdepasse1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.post("/api/auth/login", json={"email": "vic@t.dev", "password": "motdepasse1"})
        assert r.status_code == 200, r.text
        assert (await c.http.get("/api/auth/me")).status_code == 200
        squatter = c.http.cookies.get(AUTH_COOKIE_NAME)
    squat.totp_enabled, squat.totp_secret = True, "chiffré"
    await pg_session.commit()
    # La victime passe par Apple : compte adopté, sans buter sur la 2FA de l'attaquant…
    r, cookie = await _login(pg_session, token(sub="s-v", email="vic@t.dev"))
    assert r.status_code == 200 and cookie and r.json()["id"] == squat.id
    await pg_session.refresh(squat)
    assert squat.email_verified and not squat.totp_enabled and squat.totp_secret is None
    # …et la session ouverte avant l'adoption ne vaut plus rien.
    async with Client(pg_session) as c:
        c.http.cookies.set(AUTH_COOKIE_NAME, squatter)
        assert (await c.http.get("/api/auth/me")).status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_code_exchanged_then_revoked_when_account_deleted(pg_session, apple_keys):
    async with Client(pg_session) as c:
        r = await c.http.post("/api/auth/apple", json={"id_token": token(sub="s-d", email="del@t.dev"), "nonce": NONCE,
                                                       "authorization_code": "c0de"})
        assert r.status_code == 200, r.text
        ident = (await pg_session.execute(select(AppleIdentity))).scalar_one()
        assert ident.client_id == BUNDLE and ident.refresh_token and "rt-c0de" not in ident.refresh_token  # chiffré
        url, form, secret = apple_keys[0]
        assert url == apple_oauth.APPLE_TOKEN_URL and form["client_id"] == BUNDLE and "redirect_uri" not in form
        assert (secret["iss"], secret["sub"]) == ("TEAM123", BUNDLE)

        r = await c.http.request("DELETE", "/api/auth/me")
        assert r.status_code == 200, r.text
        url, form, _ = apple_keys[-1]
        assert url == apple_oauth.APPLE_REVOKE_URL and form["token"] == "rt-c0de" and form["token_type_hint"] == "refresh_token"
        u = (await pg_session.execute(select(User).where(User.email == "del@t.dev"))).scalar_one()
        await pg_session.refresh(u)
        assert not u.is_active and u.deletion_requested_at is not None
        assert (await pg_session.execute(select(AppleIdentity))).first() is None
        assert (await c.http.get("/api/auth/me")).status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_delete_needs_password_or_recent_sso_login(pg_session, apple, monkeypatch):
    local = await _user(pg_session, "loc@t.dev")
    local.hashed_password = hash_password("motdepasse1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert (await c.http.post("/api/auth/login", json={"email": "loc@t.dev", "password": "motdepasse1"})).status_code == 200
        r = await c.http.request("DELETE", "/api/auth/me", json={"password": "faux"})
        assert r.status_code == 403
        await pg_session.refresh(local)
        assert local.is_active
        r = await c.http.request("DELETE", "/api/auth/me", json={"password": "motdepasse1"})
        assert r.status_code == 200
    # Compte Apple connecté il y a plus de 15 minutes : il faut se reconnecter d'abord.
    from src.routers import auth as auth_router
    monkeypatch.setattr(auth_router, "DELETE_REAUTH_WINDOW", auth_router.timedelta(seconds=-1))
    r, cookie = await _login(pg_session, token(sub="s-o", email="old@t.dev"))
    assert r.status_code == 200
    async with Client(pg_session) as c:
        c.http.cookies.set(AUTH_COOKIE_NAME, cookie)
        r = await c.http.request("DELETE", "/api/auth/me")
        assert r.status_code == 403 and "reconnectez-vous" in r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_adoption_closes_sessions_too(pg_session, apple, monkeypatch):
    # Même défaut, même correction pour Google (sinon l'attaque passerait toujours par Google).
    from src.routers import auth as auth_router

    async def _claims(_cred):
        return {"email": "gvic@t.dev", "name": "Vic", "picture": None}
    monkeypatch.setattr(auth_router, "verify_google_id_token", _claims)
    squat = await _user(pg_session, "gvic@t.dev", email_verified=False, avatar_url="/a.png")
    squat.hashed_password = hash_password("motdepasse1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert (await c.http.post("/api/auth/login", json={"email": "gvic@t.dev", "password": "motdepasse1"})).status_code == 200
        squatter = c.http.cookies.get(AUTH_COOKIE_NAME)
        r = await c.http.post("/api/auth/google", json={"credential": "x"})
        assert r.status_code == 200 and r.json()["id"] == squat.id
    async with Client(pg_session) as c:
        c.http.cookies.set(AUTH_COOKIE_NAME, squatter)
        assert (await c.http.get("/api/auth/me")).status_code == 401
