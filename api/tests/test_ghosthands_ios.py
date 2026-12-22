"""App Ghost Hands sur iOS : connexion avec Apple native (/api/music/app/apple) et abonnements App Store (transactions
et notifications signées, vérifiées contre une racine de test)."""
import base64
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from src.core.config import settings
from src.core.time import utcnow
from src.ghosthands.billing import app_store

from helpers.auth_apple import NONCE, apple, configured, token  # noqa: F401  (fixture)
from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, ghapp  # noqa: F401  (fixture)

BUNDLE = settings.GHOSTHANDS_IOS_BUNDLE
LEAF_OID, INTERMEDIATE_OID = "1.2.840.113635.100.6.11.1", "1.2.840.113635.100.6.2.1"


def _cert(name, key, issuer_name, issuer_key, *, ca, oid=None):
    now = datetime.now(timezone.utc)
    b = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
         .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer_name)]))
         .public_key(key.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
         .add_extension(x509.KeyUsage(digital_signature=not ca, key_cert_sign=ca, crl_sign=ca, content_commitment=False,
                                      key_encipherment=False, data_encipherment=False, key_agreement=False,
                                      encipher_only=False, decipher_only=False), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False))
    if issuer_key is not key:
        b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False)
    if oid:
        b = b.add_extension(x509.UnrecognizedExtension(x509.ObjectIdentifier(oid), b"\x05\x00"), critical=False)
    return b.sign(issuer_key, hashes.SHA256())


_ROOT_KEY, _MID_KEY, _LEAF_KEY = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
_ROOT = _cert("Test Root", _ROOT_KEY, "Test Root", _ROOT_KEY, ca=True)
_MID = _cert("Test Intermediate", _MID_KEY, "Test Root", _ROOT_KEY, ca=True, oid=INTERMEDIATE_OID)
_LEAF = _cert("Test Leaf", _LEAF_KEY, "Test Intermediate", _MID_KEY, ca=False, oid=LEAF_OID)
_X5C = [base64.b64encode(c.public_bytes(serialization.Encoding.DER)).decode() for c in (_LEAF, _MID, _ROOT)]


def _sign(payload: dict) -> str:
    return jwt.encode(payload, _LEAF_KEY, algorithm="ES256", headers={"x5c": _X5C})


def _tx(original="1000", product=f"{BUNDLE}.pro.monthly", expires_in=timedelta(days=30), env="Sandbox", **extra):
    now = int(time.time() * 1000)
    return _sign({"originalTransactionId": original, "transactionId": f"{original}-{now}", "productId": product,
                  "bundleId": BUNDLE, "environment": env, "type": "Auto-Renewable Subscription", "signedDate": now,
                  "purchaseDate": now, "expiresDate": now + int(expires_in.total_seconds() * 1000), **extra})


def _notification(tx: str, renewal: dict | None = None, env="Sandbox") -> str:
    data = {"bundleId": BUNDLE, "environment": env, "signedTransactionInfo": tx}
    if renewal is not None:
        data["signedRenewalInfo"] = _sign({"environment": env, "signedDate": int(time.time() * 1000), **renewal})
    return _sign({"notificationType": "DID_CHANGE_RENEWAL_STATUS", "notificationUUID": "u-1", "version": "2.0",
                  "signedDate": int(time.time() * 1000), "data": data})


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(app_store, "ROOT_CERT", type("Root", (), {"read_bytes": lambda self: _ROOT.public_bytes(
        serialization.Encoding.DER)})())
    app_store._verifier.cache_clear()
    yield
    app_store._verifier.cache_clear()


def test_transaction_verified_against_root_and_summarized(store):
    info = app_store.transaction(_tx(product=f"{BUNDLE}.player.yearly"))
    assert info["key"] == "apple:1000" and info["state"] == app_store.ACTIVE
    assert info["product_id"] == f"{BUNDLE}.player.yearly" and info["expires_at"] > utcnow()
    assert app_store.transaction(_tx(env="Production"))["state"] == app_store.ACTIVE
    assert app_store.transaction(_tx(expires_in=timedelta(minutes=-1)))["state"] == app_store.EXPIRED
    assert app_store.transaction(_tx(revocationDate=int(time.time() * 1000)))["state"] == app_store.REVOKED


def test_forged_or_foreign_transaction_is_refused(store):
    other = ec.generate_private_key(ec.SECP256R1())
    forged = jwt.encode(jwt.decode(_tx(), options={"verify_signature": False}), other, algorithm="ES256",
                        headers={"x5c": _X5C})
    with pytest.raises(app_store.StoreError):
        app_store.transaction(forged)
    foreign = _sign({**jwt.decode(_tx(), options={"verify_signature": False}), "bundleId": "fr.chapote.cm"})
    with pytest.raises(app_store.StoreError):
        app_store.transaction(foreign)


def test_notification_reads_renewal_status_and_grace_period(store):
    assert app_store.notification(_notification(_tx(), {"autoRenewStatus": 0}))["state"] == app_store.CANCELED
    grace = int((time.time() + 3 * 86400) * 1000)
    info = app_store.notification(_notification(_tx(expires_in=timedelta(hours=-1)),
                                                {"autoRenewStatus": 1, "gracePeriodExpiresDate": grace}))
    assert info["state"] == app_store.GRACE and info["expires_at"] > utcnow() + timedelta(days=2)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_app_store_purchase_gives_plan_and_notifications_update_it(pg_session, ghapp, store):
    a = await _user(pg_session, "ios-a@t.dev")
    b = await _user(pg_session, "ios-b@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        from helpers.music_app import _link
        ta, tb = await _link(c, a), await _link(c, b)
        r = await c.http.post("/api/music/app/billing/apple", headers=_bearer(ta),
                              json={"signed_transaction": _tx(product=f"{BUNDLE}.player.monthly")})
        assert r.status_code == 200, r.text
        assert r.json()["entitlement"] | {"expires_at": None} == {
            "pro": False, "plan": "player", "source": "apple", "expires_at": None,
            "product_id": f"{BUNDLE}.player.monthly", "renewing": True}
        r = await c.http.post("/api/music/app/billing/apple", headers=_bearer(tb), json={"signed_transaction": _tx()})
        assert r.status_code == 409
        r = await c.http.post("/api/music/app/billing/apple", headers=_bearer(ta), json={"signed_transaction": "x" * 20})
        assert r.status_code == 400
        mine = (await c.http.get("/api/music/app/me", headers=_bearer(tb))).json()["apple_account_token"]
        r = await c.http.post("/api/music/app/billing/apple", headers=_bearer(ta),
                              json={"signed_transaction": _tx(original="2000", appAccountToken=mine)})
        assert r.status_code == 409, "achat fait pour un autre compte"
        r = await c.http.post("/api/music/app/billing/apple", headers=_bearer(tb),
                              json={"signed_transaction": _tx(original="2000", appAccountToken=mine)})
        assert r.status_code == 200

        upgrade = _tx(product=f"{BUNDLE}.pro.yearly")
        r = await c.http.post("/api/music/app/billing/apple/notifications",
                              json={"signedPayload": _notification(upgrade, {"autoRenewStatus": 1})})
        assert r.status_code == 200
        r = await c.http.get("/api/music/app/me", headers=_bearer(ta))
        assert r.json()["entitlement"]["plan"] == "creator"

        refunded = _tx(product=f"{BUNDLE}.pro.yearly", revocationDate=int(time.time() * 1000))
        r = await c.http.post("/api/music/app/billing/apple/notifications", json={"signedPayload": _notification(refunded)})
        assert r.status_code == 200
        r = await c.http.get("/api/music/app/me", headers=_bearer(ta))
        assert r.json()["entitlement"]["plan"] is None
        r = await c.http.post("/api/music/app/billing/apple/notifications", json={"signedPayload": "x" * 20})
        assert r.status_code == 400


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_native_apple_sign_in_opens_a_device_session(pg_session, ghapp, apple):
    known = await _user(pg_session, "known@t.dev", auth_source="apple", email_verified=True)
    await _user(pg_session, "otp@t.dev", auth_source="apple", email_verified=True, totp_enabled=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        tok = token(aud=BUNDLE, email="known@t.dev", sub="sub-known")
        r = await c.http.post("/api/music/app/apple", json={"id_token": tok, "nonce": NONCE, "platform": "ios"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["user"]["email"] == "known@t.dev" and out["refresh_token"]
        r = await c.http.get("/api/music/app/me", headers=_bearer(out))
        assert r.status_code == 200 and r.json()["user"]["id"] == known.id
        r = await c.http.post("/api/music/app/apple", json={"id_token": tok, "nonce": NONCE})
        assert r.status_code == 401

        r = await c.http.post("/api/music/app/apple", json={"id_token": token(aud=BUNDLE, email="new@t.dev", sub="s2"),
                                                            "nonce": NONCE, "name": "Neo"})
        assert r.status_code == 200 and r.json()["user"]["email"] == "new@t.dev"

        r = await c.http.post("/api/music/app/apple", json={"id_token": token(aud=BUNDLE, email="otp@t.dev", sub="s3"),
                                                            "nonce": NONCE})
        assert r.status_code == 403 and r.json()["detail"] == "two_factor_required"
        r = await c.http.post("/api/music/app/apple", json={"id_token": token(aud="fr.chapote.cm"), "nonce": NONCE})
        assert r.status_code == 401


def test_web_redirect_follows_the_site_origin(monkeypatch):
    from src.services import apple_oauth
    monkeypatch.setattr(settings, "APPLE_WEB_SERVICE_ID", "fr.chapote.web")
    monkeypatch.setattr(settings, "MUSIC_URL", "https://music.test")
    monkeypatch.setattr(settings, "CM_URL", "https://cm.test")
    assert apple_oauth._redirect_for("fr.chapote.web", "https://music.test") == "https://music.test/account"
    assert apple_oauth._redirect_for("fr.chapote.web", None) == "https://cm.test/connexion"
    assert apple_oauth._redirect_for(BUNDLE, "https://music.test") is None


@pytest.mark.asyncio
async def test_connect_page_and_music_config_offer_apple(ghapp, configured, monkeypatch):
    from helpers.music_app import _pkce
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", None)
    async with Client(None) as c:
        r = await c.http.get("/api/music/config")
        assert r.json()["apple_web_client_id"] == settings.APPLE_WEB_SERVICE_ID
        r = await c.http.get("/api/music/app/connect", params={"redirect_uri": "ghosthands://auth", "challenge": _pkce()[1]})
        assert r.status_code == 200
        assert f'data-client="{settings.APPLE_WEB_SERVICE_ID}"' in r.text and 'data-redirect="https://music.test/account"' in r.text
        csp = r.headers["content-security-policy"]
        assert "appleid.cdn-apple.com" in csp and "accounts.google.com" not in csp


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_an_older_transaction_does_not_undo_a_refund(pg_session, ghapp, store):
    a = await _user(pg_session, "refund@t.dev")
    await pg_session.commit()
    product, now = f"{BUNDLE}.pro.yearly", int(time.time() * 1000)
    old = _tx(product=product, signedDate=now - 60_000)
    async with Client(pg_session) as c:
        from helpers.music_app import _link
        h = _bearer(await _link(c, a))

        async def send(tx):
            r = await c.http.post("/api/music/app/billing/apple", headers=h, json={"signed_transaction": tx})
            assert r.status_code == 200, r.text
            return r.json()["entitlement"]["plan"]

        assert await send(old) == "creator"
        await c.http.post("/api/music/app/billing/apple/notifications",
                          json={"signedPayload": _notification(_tx(product=product, signedDate=now, revocationDate=now))})
        assert await send(old) is None
        assert await send(_tx(product=product, signedDate=now + 60_000)) == "creator", "nouvel achat après remboursement"
