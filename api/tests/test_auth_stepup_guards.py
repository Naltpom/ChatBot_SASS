"""Re-vérification de l'administration : la confiance d'un appareil (« C'est mon appareil ») ne doit jamais
devenir une session qui la franchit. Liste blanche de require_superadmin (claim `mfa`), refus de « blanchir » une
session de confiance en jeton de téléphone ou en lien vers le navigateur, et refus d'y ajouter un second facteur
(routes de l'app comprises). Limiteurs de la connexion par clé d'accès comptés par visiteur derrière le nginx de
cm.chapote.fr (IP signée par la clé du proxy). DB réelle."""
import pytest
from fastapi import HTTPException

from src.core.config import settings
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token, require_superadmin

from test_auth_sessions import (  # noqa: F401  (fixtures)
    _browser, _claims, _login, _login_2fa, _request_with, _totp_user, db_app, mails,
)
from test_twofa import _twofa_local_limits  # noqa: F401  (fixture)


async def _trusted_only(client, email: str, secret: str) -> None:
    """Connexion avec le second facteur et « C'est mon appareil », déconnexion, puis mot de passe seul."""
    await _login_2fa(client, email, secret, remember=True)
    await client.post("/api/auth/logout")
    await _login(client, email)
    assert _claims(client).get("trusted") is True and not _claims(client).get("mfa")


def _prod(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "TWOFA_ENFORCE_ADMIN", True)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trusted_session_cannot_mint_phone_or_browser_tokens(db_app, mails):
    db = db_app
    await _totp_user(db, "boss@test.dev", superadmin=True)
    user, secret = await _totp_user(db, "boss2@test.dev", superadmin=True)
    async with _browser() as a:
        await _trusted_only(a, "boss2@test.dev", secret)
        r = await a.post("/api/cm/mobile/devices", json={"name": "x", "platform": "android"})
        assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required"
        r = await a.post("/api/cm/mobile/web-link", json={"next": "https://accounts.google.com/x"})
        assert r.status_code == 403
        r = await a.post("/api/cm/mobile/connect", data={
            "redirect_uri": "chapotecm://auth", "challenge": "c" * 43, "state": "s" * 16})
        assert r.status_code == 403
    # Après re-vérification (même session, désormais `mfa`) : permis.
    async with _browser() as b:
        await _login_2fa(b, "boss2@test.dev", secret, remember=False)
        r = await b.post("/api/cm/mobile/devices", json={"name": "x", "platform": "android"})
        assert r.status_code == 200, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_require_superadmin_is_an_allow_list(db_app, mails, monkeypatch):
    db = db_app
    user, secret = await _totp_user(db, "boss2@test.dev", superadmin=True)
    _prod(monkeypatch)
    # Jeton du téléphone (via mobile, did) et ancien jeton sans sid : ni `mfa` ni `trusted` -> refusés.
    for token in (create_dashboard_token(user.id), create_dashboard_token(user.id, mfa=False)):
        with pytest.raises(HTTPException) as e:
            await require_superadmin(_request_with(token), user, db)
        assert e.value.detail == "twofa_session_required"
    assert await require_superadmin(_request_with(create_dashboard_token(user.id, mfa=True)), user, db) is user


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/cm/mobile/biometric/enable", "/api/cm/mobile/passkey/register/begin",
                                  "/api/cm/mobile/passkey/register/complete"])
async def test_trusted_session_cannot_enrol_from_app_routes(db_app, mails, path):
    db = db_app
    user, secret = await _totp_user(db, "boss3@test.dev", superadmin=True)
    async with _browser() as a:
        await _trusted_only(a, "boss3@test.dev", secret)
        body = {"name": "x"} if "biometric" in path else ({"credential": {}} if "complete" in path else None)
        r = await a.post(path, json=body) if body is not None else await a.post(path)
        assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required"
        assert not _claims(a).get("mfa")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_enrolment_still_works_for_first_factor_and_mfa_session(db_app, mails):
    from test_twofa import _seed_user

    db = db_app
    await _seed_user(db, email="new@test.dev")
    async with _browser() as a:
        await _login(a, "new@test.dev")
        r = await a.post("/api/cm/mobile/biometric/enable", json={"name": "x"})
        assert r.status_code == 200, r.text
    user, secret = await _totp_user(db, "boss4@test.dev")
    async with _browser() as b:
        await _login_2fa(b, "boss4@test.dev", secret, remember=False)
        assert (await b.post("/api/cm/mobile/biometric/enable", json={"name": "x"})).status_code == 200
        assert (await b.post("/api/cm/mobile/passkey/register/begin")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_biometric_key_counts_as_a_factor_for_enrolment(db_app, mails):
    """Seul facteur = une empreinte : une session de confiance n'ajoute pas de TOTP (le compte ne peut pas encore
    obtenir de session de confiance sans TOTP/clé, on vérifie donc la règle directement)."""
    from src.core.security import user_has_any_factor
    from src.models.cm_mobile import CmBiometricKey
    from test_twofa import _seed_user

    db = db_app
    user = await _seed_user(db, email="bio@test.dev")
    assert await user_has_any_factor(db, user) is False
    db.add(CmBiometricKey(user_id=user.id, name="t", secret_hash="x" * 64))
    await db.commit()
    assert await user_has_any_factor(db, user) is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_passkey_login_limiters_use_signed_client_ip(db_app, monkeypatch):
    from src.routers import twofa

    monkeypatch.setattr(settings, "CM_PROXY_KEY", "proxy-key-for-tests")
    seen: list[str] = []
    real = twofa.passkey_begin_limiter.check

    async def check(key):
        seen.append(key)
        return await real(key)

    monkeypatch.setattr(twofa.passkey_begin_limiter, "check", check)
    async with _browser() as a:
        await a.post("/api/auth/2fa/passkey/begin",
                     headers={"X-Cm-Proxy-Key": "proxy-key-for-tests", "X-Cm-Client-IP": "1.1.1.1"})
        await a.post("/api/auth/2fa/passkey/begin",
                     headers={"X-Cm-Proxy-Key": "proxy-key-for-tests", "X-Cm-Client-IP": "2.2.2.2"})
        # IP forgée sans la bonne clé : l'adresse vue par uvicorn.
        await a.post("/api/auth/2fa/passkey/begin", headers={"X-Cm-Proxy-Key": "wrong", "X-Cm-Client-IP": "3.3.3.3"})
    assert seen == ["1.1.1.1", "2.2.2.2", "10.0.0.1"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trusted_session_cannot_remove_a_passkey(db_app, mails):
    from src.models.user import WebAuthnCredential

    db = db_app
    user, secret = await _totp_user(db, "boss5@test.dev")
    cred = WebAuthnCredential(user_id=user.id, credential_id="k1", public_key="p", sign_count=0, name="Clé")
    db.add(cred)
    await db.commit()
    async with _browser() as a:
        await _trusted_only(a, "boss5@test.dev", secret)
        r = await a.delete(f"/api/auth/2fa/webauthn/credentials/{cred.id}")
        assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required"
    async with _browser() as b:
        await _login_2fa(b, "boss5@test.dev", secret, remember=False)
        assert (await b.delete(f"/api/auth/2fa/webauthn/credentials/{cred.id}")).status_code == 200
