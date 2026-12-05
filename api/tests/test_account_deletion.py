"""« Supprimer mon compte » : DELETE /api/auth/me (routers/auth.py, services/account_deletion.py). Refus, revérification
(mot de passe, connexion récente, second facteur), fermeture immédiate du compte partout, révocation chez Apple,
connexions refusées ensuite, comptes réseau sortis des tâches planifiées. DB réelle."""
import hashlib
import logging
import re
import secrets
import uuid
from datetime import timedelta
from pathlib import Path

import pyotp
import pytest
from sqlalchemy import select, text, update

from src.core.security import AUTH_COOKIE_NAME, _encode, create_twofa_challenge_token
from src.core.time import utcnow
from src.i18n import tr
from src.models.apple_identity import AppleIdentity
from src.models.auth_session import TrustedDevice, UserSession
from src.models.billing import BillingSubscription
from src.models.cm import (
    IG_MODE_API, POST_READY, T_AWAITING_ROUTINE, T_CANCELLED, T_PUBLISHED, T_SCHEDULED, CmKeywordRule, CmPost,
    CmTarget, InstagramAccount,
)
from src.models.cm_mobile import CmBiometricKey, CmMobileDevice
from src.models.music import MusicSubscription
from src.models.tiktok import TikTokAccount
from src.models.user import Membership, Organization, User, WebAuthnCredential
from src.models.youtube import YouTubeAccount
from src.routers import auth as auth_router
from src.services import (
    account_deletion, account_purge, auth_sessions, cm_access, cm_inbox, cm_jobs, cm_keywords, instagram_service,
    tiktok_jobs, youtube_jobs,
)
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.services.cm_account_data import DISCONNECTED
from src.services.crypto import encrypt_secret

from app_admins import make_admin
from test_auth_apple import BUNDLE, _apple_login, apple, configured, token as apple_token  # noqa: F401  (fixtures)
from test_auth_sessions import _browser, _claims, _login, _login_2fa, _totp_user, db_app, mails  # noqa: F401
from test_auth_stepup_guards import _trusted_only
from test_cm import cmenv  # noqa: F401  (fixture)
from test_cm_drawer import _group, _share
from test_tiktok import Client, _account, _state, tiktok  # noqa: F401  (fixture)
from test_tiktok import _user as _cm_user
from test_twofa import _PW, _seed_user, _twofa_local_limits  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36"


@pytest.fixture
def apple_revoke(monkeypatch, pg_engine):
    """Révocation chez Apple simulée : note chaque appel et l'état du compte en base vu d'une autre connexion."""
    class Fake:
        accept = True
        calls: list[tuple[str, str]] = []
        seen_closed: list[bool] = []

    async def revoke(tok: str, client_id: str) -> bool:
        Fake.calls.append((tok, client_id))
        async with pg_engine.connect() as conn:
            row = (await conn.execute(text("SELECT is_active, deletion_requested_at FROM users WHERE id = "
                                           "(SELECT user_id FROM apple_identities WHERE client_id = :c LIMIT 1)"),
                                      {"c": client_id})).first()
        Fake.seen_closed.append(row is not None and row[0] is False and row[1] is not None)
        return Fake.accept

    Fake.calls, Fake.seen_closed = [], []
    monkeypatch.setattr(account_deletion.apple_oauth, "revoke_refresh_token", revoke)
    return Fake


@pytest.fixture
def google(monkeypatch):
    """Connexion Google simulée : le jeton est l'adresse."""
    async def claims(credential: str) -> dict:
        return {"email": credential, "name": "Test"}

    async def no_avatar(_url):
        return None

    monkeypatch.setattr(auth_router, "verify_google_id_token", claims)
    monkeypatch.setattr(auth_router, "fetch_and_store_avatar", no_avatar)


async def _delete(client, password=None, **headers):
    body = {"password": password} if password is not None else None
    return await client.request("DELETE", "/api/auth/me", json=body, headers=headers)


async def _fresh(db, model, pk):
    return (await db.execute(select(model).where(model.id == pk).execution_options(populate_existing=True))).scalar_one()


async def _assert_open(db, user_id: int) -> None:
    user = await _fresh(db, User, user_id)
    assert user.is_active is True and user.deletion_requested_at is None


def _code(r) -> str:
    return r.json()["detail"]["code"]


async def _phone(browser, db) -> tuple[dict, object]:
    dev = (await browser.post("/api/cm/mobile/devices", json={"name": "Pixel", "platform": "android"})).json()
    phone = _browser("okhttp/4.12.0", "10.0.0.4", "cm-mobile")
    phone.cookies.set(AUTH_COOKIE_NAME, dev["session"])
    return dev, phone


# ------------------------------------------------------------------ CA1 ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_password_account_is_closed_everywhere(db_app, mails, apple_revoke):
    db = db_app
    user = await _seed_user(db, email="ana@test.dev")
    db.add(TrustedDevice(user_id=user.id, token_hash="t" * 64, expires_at=utcnow() + timedelta(days=3)))
    await db.commit()
    async with _browser(CHROME, "10.0.0.1") as a, _browser(CHROME, "10.0.0.2") as b:
        await _login(a, "ana@test.dev")
        await _login(b, "ana@test.dev")
        _, phone = await _phone(a, db)
        async with phone:
            assert (await phone.get("/api/auth/me")).status_code == 200
            old_cookie = a.cookies.get(AUTH_COOKIE_NAME)
            r = await _delete(a, _PW)
            assert r.status_code == 200, r.text
            assert r.json() == {"deleted": True, "purge_within_days": 7}
            assert any(h.startswith(f'{AUTH_COOKIE_NAME}=""') or "Max-Age=0" in h
                       for h in r.headers.get_list("set-cookie"))
            a.cookies.set(AUTH_COOKIE_NAME, old_cookie)
            for client in (a, b, phone):
                assert (await client.get("/api/auth/me")).status_code == 401
    user = await _fresh(db, User, user.id)
    assert user.is_active is False and utcnow() - user.deletion_requested_at < timedelta(minutes=1)
    assert all(s.revoked_at is not None for s in (await db.execute(
        select(UserSession).where(UserSession.user_id == user.id).execution_options(populate_existing=True))).scalars())
    phone_row = (await db.execute(select(CmMobileDevice).execution_options(populate_existing=True))).scalar_one()
    assert phone_row.revoked_at is not None
    trusted = (await db.execute(select(TrustedDevice).execution_options(populate_existing=True))).scalar_one()
    assert trusted.revoked_at is not None
    assert apple_revoke.calls == []


# ------------------------------------------------------------------ CA2 ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_wrong_or_missing_password_changes_nothing_and_is_rate_limited(db_app, mails):
    db = db_app
    user = await _seed_user(db, email="bob@test.dev")
    async with _browser() as a:
        await _login(a, "bob@test.dev")
        for attempt in (await _delete(a, "pas-le-bon"), await _delete(a), await _delete(a, "")):
            assert attempt.status_code == 403 and _code(attempt) == "reauth_failed"
            assert attempt.json()["detail"]["message"] == "Mot de passe incorrect."
        await _assert_open(db, user.id)
        assert (await a.get("/api/auth/me")).status_code == 200
        statuses = [(await _delete(a, "pas-le-bon")).status_code for _ in range(8)]
        assert statuses[-1] == 429 and set(statuses) <= {403, 429}
        r = await _delete(a, _PW)
        assert r.status_code == 429
    await _assert_open(db, user.id)


# ------------------------------------------------------------------ CA3 ---

async def _age_session(db, client, minutes: int) -> None:
    sid = _claims(client)["sid"]
    await db.execute(update(UserSession).where(UserSession.sid == sid)
                     .values(created_at=utcnow() - timedelta(minutes=minutes)))
    await db.commit()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_google_account_needs_a_login_less_than_15_minutes_old(db_app, mails, google, apple_revoke):
    db = db_app
    user = User(email="gaby@test.dev", name="Gaby", hashed_password="x", auth_source="google", email_verified=True)
    db.add(user)
    await db.commit()
    async with _browser() as a:
        assert (await a.post("/api/auth/google", json={"credential": "gaby@test.dev"})).status_code == 200
        await _age_session(db, a, 16)
        r = await _delete(a)
        assert r.status_code == 403 and _code(r) == "reauth_required"
        assert r.json()["detail"]["message"] == (
            "Pour confirmer, déconnectez-vous puis reconnectez-vous, et recommencez dans les 15 minutes.")
        await _assert_open(db, user.id)
        # Session ouverte par le lien de l'app vers le navigateur : pas une connexion.
        row = UserSession(user_id=user.id, sid=secrets.token_urlsafe(16), created_at=utcnow(), last_seen_at=utcnow(),
                          expires_at=utcnow() + timedelta(hours=1), method="mobile_link", app="cm")
        db.add(row)
        await db.commit()
        async with _browser() as linked:
            linked.cookies.set(AUTH_COOKIE_NAME, auth_sessions._token_for(row)[0])
            r = await _delete(linked)
            assert r.status_code == 403 and _code(r) == "reauth_required"
        await _age_session(db, a, 14)
        r = await _delete(a)
        assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False


async def _age_login_and_phone(db, user_id: int, login_minutes: int, phone_minutes: int) -> None:
    await db.execute(update(UserSession).where(UserSession.user_id == user_id)
                     .values(created_at=utcnow() - timedelta(minutes=login_minutes)))
    await db.execute(update(CmMobileDevice).where(CmMobileDevice.user_id == user_id)
                     .values(created_at=utcnow() - timedelta(minutes=phone_minutes)))
    await db.commit()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_new_phone_does_not_make_an_old_login_recent(db_app, mails, google, apple_revoke):
    db = db_app
    user = User(email="hugo@test.dev", name="Hugo", hashed_password="x", auth_source="google", email_verified=True)
    db.add(user)
    await db.commit()
    async with _browser() as a:
        assert (await a.post("/api/auth/google", json={"credential": "hugo@test.dev"})).status_code == 200
        await _age_session(db, a, 16)
        _, phone = await _phone(a, db)
        async with phone:
            assert (await phone.get("/api/auth/me")).status_code == 200
            r = await _delete(phone)
            assert r.status_code == 403 and _code(r) == "reauth_required", r.text
    await _assert_open(db, user.id)
    assert apple_revoke.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_phone_link_session_before_the_phone_is_not_a_login(db_app, mails, google, apple_revoke):
    db = db_app
    user = User(email="ines@test.dev", name="Ines", hashed_password="x", auth_source="google", email_verified=True)
    db.add(user)
    await db.commit()
    async with _browser() as a:
        assert (await a.post("/api/auth/google", json={"credential": "ines@test.dev"})).status_code == 200
        await _age_session(db, a, 16)
        link = UserSession(user_id=user.id, sid=secrets.token_urlsafe(16), created_at=utcnow() - timedelta(minutes=1),
                           last_seen_at=utcnow(), expires_at=utcnow() + timedelta(hours=1), method="mobile_link",
                           app="cm")
        db.add(link)
        await db.commit()
        _, phone = await _phone(a, db)
        async with phone:
            r = await _delete(phone)
            assert r.status_code == 403 and _code(r) == "reauth_required", r.text
            await _assert_open(db, user.id)
            # Même session vue comme une vraie connexion : c'est bien son `method` qui l'écartait.
            await db.execute(update(UserSession).where(UserSession.id == link.id).values(method="google"))
            await db.commit()
            r = await _delete(phone)
            assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False
    assert apple_revoke.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apple_account_on_the_phone_right_after_signing_in_in_the_app(db_app, mails, apple, apple_revoke):
    db = db_app
    user = User(email="alix@test.dev", name="Alix", hashed_password="x", auth_source="apple", email_verified=True)
    db.add(user)
    await db.flush()
    db.add(AppleIdentity(user_id=user.id, sub="s-alix", email="alix@test.dev", is_private_email=False))
    await db.commit()
    r, cookie = await _apple_login(apple_token(sub="s-alix", email="alix@test.dev"))
    assert r.status_code == 200, r.text
    async with _browser() as a:
        a.cookies.set(AUTH_COOKIE_NAME, cookie)
        _, phone = await _phone(a, db)
        # Comme finishCookieLogin de mobile/src/lib/auth.ts : le cookie de la connexion est rendu aussitôt.
        assert (await a.post("/api/auth/logout")).status_code == 200
        async with phone:
            await _age_login_and_phone(db, user.id, login_minutes=17, phone_minutes=16)
            r = await _delete(phone)
            assert r.status_code == 403 and _code(r) == "reauth_required"
            await _assert_open(db, user.id)
            await _age_login_and_phone(db, user.id, login_minutes=3, phone_minutes=2)
            r = await _delete(phone)
            assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False


# ------------------------------------------------------------------ CA4 ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trusted_device_session_needs_the_second_factor_first(db_app, mails):
    db = db_app
    user, secret = await _totp_user(db, "tess@test.dev")
    async with _browser() as a:
        await _trusted_only(a, "tess@test.dev", secret)
        r = await _delete(a, _PW)
        assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required"
        await _assert_open(db, user.id)
        r = await a.post("/api/auth/2fa/step-up")
        r = await a.post("/api/auth/2fa/login/totp", json={"challenge": r.json()["challenge"],
                                                            "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 200 and _claims(a)["mfa"] is True
        r = await _delete(a, _PW)
        assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False


# ------------------------------------------------------------------ CA5 ---

@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["superadmin", "platform_owner", "app_admin"])
async def test_admin_accounts_are_refused_without_touching_anything(db_app, mails, apple_revoke, kind):
    db = db_app
    user = await _seed_user(db, email="admin@test.dev")
    if kind == "superadmin":
        user.is_superadmin = True
    elif kind == "platform_owner":
        user.is_platform_owner = True
    else:
        await make_admin(db, user, ["cm"])
    db.add(AppleIdentity(user_id=user.id, sub="s-admin", is_private_email=False, client_id=BUNDLE,
                         refresh_token=encrypt_secret("rt-admin")))
    await db.commit()
    async with _browser() as a:
        await _login(a, "admin@test.dev")
        # Sans le mot de passe, rien n'apprend que le compte est administrateur.
        r = await _delete(a, "pas-le-bon")
        assert r.status_code == 403 and _code(r) == "reauth_failed", r.text
        r = await _delete(a, _PW)
        assert r.status_code == 403 and _code(r) == "account_admin", r.text
        assert (await a.get("/api/auth/me")).status_code == 200
    await _assert_open(db, user.id)
    assert apple_revoke.calls == []
    assert (await db.execute(select(AppleIdentity.refresh_token))).scalar_one() is not None


# ------------------------------------------------------------------ CA6 ---

@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("blocker", ["billing", "music", "music_paying", "team"])
async def test_subscriptions_and_teams_with_members_are_refused(db_app, mails, blocker):
    db = db_app
    user = await _seed_user(db, email="paul@test.dev")
    other = await _seed_user(db, email="other@test.dev")
    alone = Organization(name="Seul", owner_user_id=user.id)
    db.add(alone)
    db.add(BillingSubscription(user_id=user.id, stripe_subscription_id="sub_old", grouping="total",
                               scope_kind="user_all", status="canceled"))
    await db.flush()
    db.add(Membership(user_id=user.id, organization_id=alone.id, role="admin", permissions={}))
    if blocker == "billing":
        db.add(BillingSubscription(user_id=user.id, stripe_subscription_id="sub_live", grouping="total",
                                   scope_kind="user_all", status="past_due"))
    elif blocker == "music":
        db.add(MusicSubscription(user_id=user.id, status="trialing", weekly_cents=199, consent_at=utcnow()))
    elif blocker == "music_paying":
        db.add(MusicSubscription(user_id=user.id, status="incomplete", weekly_cents=199, consent_at=utcnow(),
                                 created_at=utcnow() - timedelta(hours=2)))
    else:
        team = Organization(name="Équipe", owner_user_id=user.id)
        db.add(team)
        await db.flush()
        db.add_all([Membership(user_id=user.id, organization_id=team.id, role="admin", permissions={}),
                    Membership(user_id=other.id, organization_id=team.id, role="member", permissions={})])
    await db.commit()
    async with _browser() as a:
        await _login(a, "paul@test.dev")
        r = await _delete(a, "pas-le-bon")
        assert r.status_code == 403 and _code(r) == "reauth_failed", r.text
        r = await _delete(a, _PW)
        assert r.status_code == 409, r.text
        assert _code(r) == ("organization_has_members" if blocker == "team" else "subscription_active")
    await _assert_open(db, user.id)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ended_subscription_and_team_of_one_do_not_block(db_app, mails):
    db = db_app
    user = await _seed_user(db, email="zoe@test.dev")
    boss = await _seed_user(db, email="boss@test.dev")
    org = Organization(name="Seule", owner_user_id=user.id)
    elsewhere = Organization(name="Ailleurs", owner_user_id=boss.id)
    db.add_all([org, elsewhere])
    db.add(MusicSubscription(user_id=user.id, status="canceled", weekly_cents=199, consent_at=utcnow()))
    # Paiement abandonné il y a plus de 24 h (session Checkout expirée chez Stripe) : ne bloque plus.
    db.add(MusicSubscription(user_id=user.id, status="incomplete", weekly_cents=199, consent_at=utcnow(),
                             created_at=utcnow() - timedelta(hours=25)))
    await db.flush()
    db.add_all([Membership(user_id=user.id, organization_id=org.id, role="admin", permissions={}),
                Membership(user_id=boss.id, organization_id=elsewhere.id, role="admin", permissions={}),
                Membership(user_id=user.id, organization_id=elsewhere.id, role="member", permissions={})])
    now = utcnow()
    team_tk = TikTokAccount(organization_id=org.id, open_id="oid-team-zoe", display_name="zoe", scopes=tt.SCOPES,
                            access_token_enc=encrypt_secret("act"), refresh_token_enc=encrypt_secret("rft"),
                            access_token_expires_at=now + timedelta(hours=1),
                            refresh_token_expires_at=now + timedelta(days=300))
    other_tk = TikTokAccount(organization_id=elsewhere.id, open_id="oid-boss", display_name="boss", scopes=tt.SCOPES,
                             access_token_enc=encrypt_secret("act"), refresh_token_enc=encrypt_secret("rft"),
                             access_token_expires_at=now + timedelta(hours=1),
                             refresh_token_expires_at=now + timedelta(days=300))
    db.add_all([team_tk, other_tk])
    await db.flush()
    post = CmPost(organization_id=org.id, user_id=user.id, title="Équipe", video_size=10, status=POST_READY)
    db.add(post)
    await db.flush()
    later = CmTarget(post_id=post.id, platform="tiktok", account_id=team_tk.id, status=T_SCHEDULED,
                     scheduled_at=now + timedelta(days=1), options={})
    db.add(later)
    await db.commit()
    async with _browser() as a:
        await _login(a, "zoe@test.dev")
        assert (await _delete(a, _PW)).status_code == 200
    team_tk = await _fresh(db, TikTokAccount, team_tk.id)
    assert team_tk.revoked_at is not None and team_tk.access_token_enc is not None
    later = await _fresh(db, CmTarget, later.id)
    assert (later.status, later.fail_reason) == (T_CANCELLED, DISCONNECTED)
    assert (await _fresh(db, TikTokAccount, other_tk.id)).revoked_at is None


# ------------------------------------------------------------------ CA7 ---

async def _apple_user_logged_in(db, email: str, sub: str, refresh: str):
    user = User(email=email, name="Apple", hashed_password="x", auth_source="apple", email_verified=True)
    db.add(user)
    await db.flush()
    db.add(AppleIdentity(user_id=user.id, sub=sub, email=email, is_private_email=False, client_id=BUNDLE,
                         refresh_token=encrypt_secret(refresh)))
    await db.commit()
    r, cookie = await _apple_login(apple_token(sub=sub, email=email))
    assert r.status_code == 200, r.text
    return user, cookie


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apple_access_revoked_after_the_account_is_closed(db_app, mails, apple, apple_revoke):
    db = db_app
    user, cookie = await _apple_user_logged_in(db, "rose@test.dev", "s-rose", "rt-rose")
    async with _browser() as a:
        a.cookies.set(AUTH_COOKIE_NAME, cookie)
        r = await _delete(a)
        assert r.status_code == 200, r.text
    assert apple_revoke.calls == [("rt-rose", BUNDLE)]
    assert apple_revoke.seen_closed == [True]
    ident = await _fresh(db, AppleIdentity, (await db.execute(select(AppleIdentity.id))).scalar_one())
    assert ident.refresh_token is None and ident.sub == "s-rose"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apple_refusal_still_closes_the_account_and_keeps_the_token(db_app, mails, apple, apple_revoke,
                                                                          caplog):
    db = db_app
    apple_revoke.accept = False
    user, cookie = await _apple_user_logged_in(db, "lou@test.dev", "s-lou", "rt-lou")
    async with _browser() as a:
        a.cookies.set(AUTH_COOKIE_NAME, cookie)
        with caplog.at_level(logging.WARNING, logger=account_deletion.__name__):
            r = await _delete(a)
        assert r.status_code == 200 and r.json() == {"deleted": True, "purge_within_days": 7}
    assert apple_revoke.calls == [("rt-lou", BUNDLE)]
    ident = await _fresh(db, AppleIdentity, (await db.execute(select(AppleIdentity.id))).scalar_one())
    assert ident.refresh_token is not None
    assert f"compte {user.id}" in caplog.text and "rt-lou" not in caplog.text
    assert (await _fresh(db, User, user.id)).is_active is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_one_failing_apple_identity_does_not_stop_the_next_one(db_app, mails, apple, monkeypatch, caplog):
    db = db_app
    user, cookie = await _apple_user_logged_in(db, "ines@test.dev", "s-ines", "rt-ines-1")
    db.add(AppleIdentity(user_id=user.id, sub="s-ines-2", email="ines@test.dev", is_private_email=False,
                         client_id=BUNDLE, refresh_token=encrypt_secret("rt-ines-2")))
    await db.commit()
    calls = []

    async def revoke(tok: str, client_id: str) -> bool:
        calls.append(tok)
        if tok == "rt-ines-1":
            raise RuntimeError(f"Apple injoignable pour {tok}")
        return True

    monkeypatch.setattr(account_deletion.apple_oauth, "revoke_refresh_token", revoke)
    async with _browser() as a:
        a.cookies.set(AUTH_COOKIE_NAME, cookie)
        with caplog.at_level(logging.WARNING, logger=account_deletion.__name__):
            r = await _delete(a)
        assert r.status_code == 200 and r.json() == {"deleted": True, "purge_within_days": 7}
    assert calls == ["rt-ines-1", "rt-ines-2"]
    kept = {i.sub: i.refresh_token for i in (await db.execute(
        select(AppleIdentity).execution_options(populate_existing=True))).scalars()}
    assert kept["s-ines"] is not None and kept["s-ines-2"] is None
    assert f"compte {user.id}" in caplog.text and "RuntimeError" in caplog.text
    assert "rt-ines" not in caplog.text


# ------------------------------------------------------------------ CA8 ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_every_way_back_in_is_refused_after_closing(db_app, mails, google, apple, apple_revoke):
    db = db_app
    user, secret = await _totp_user(db, "max@test.dev")
    db.add(AppleIdentity(user_id=user.id, sub="s-max", email="max@test.dev", is_private_email=False))
    db.add(WebAuthnCredential(user_id=user.id, credential_id="cred-max", public_key="pk", name="Clé"))
    key_secret = "k" * 32
    key = CmBiometricKey(user_id=user.id, name="Pixel", secret_hash=hashlib.sha256(key_secret.encode()).hexdigest())
    db.add(key)
    await db.commit()
    async with _browser() as a:
        await _login_2fa(a, "max@test.dev", secret, remember=False)
        dev, phone = await _phone(a, db)
        await phone.aclose()
        assert (await _delete(a, _PW)).status_code == 200

    async with _browser() as c:
        r = await c.post("/api/auth/login", json={"email": "max@test.dev", "password": _PW})
        assert r.status_code == 401
        r = await c.post("/api/auth/google", json={"credential": "max@test.dev"})
        assert r.status_code == 403 and r.json()["detail"] == "Compte désactivé"
        r = await c.post("/api/auth/register", json={"email": "max@test.dev", "password": "Autre-mdp-42",
                                                     "name": "Max", "account_type": "perso"})
        assert r.status_code == 409
        r = await c.post("/api/auth/2fa/login/totp", json={"challenge": create_twofa_challenge_token(user.id),
                                                            "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 401
        ceremony = _encode({"scope": "passkey_login", "ch": "x", "jti": uuid.uuid4().hex}, timedelta(minutes=5))
        r = await c.post("/api/auth/2fa/passkey/complete", json={"ceremony": ceremony, "credential": {"id": "cred-max"}})
        assert r.status_code == 401
        r = await c.post("/api/cm/mobile/biometric/login", json={
            "challenge": create_twofa_challenge_token(user.id), "key_id": key.id, "secret": key_secret})
        assert r.status_code == 401
        r = await c.post("/api/cm/mobile/refresh", json={"refresh_token": dev["refresh_token"]})
        assert r.status_code == 401
        # Même avec un téléphone resté actif, le compte fermé ne rafraîchit plus rien.
        await db.execute(update(CmMobileDevice).values(revoked_at=None))
        await db.commit()
        auth_sessions._cache.clear()
        r = await c.post("/api/cm/mobile/refresh", json={"refresh_token": dev["refresh_token"]})
        assert r.status_code == 401 and r.json()["detail"] == "Compte désactivé."
    r, cookie = await _apple_login(apple_token(sub="s-max", email="max@test.dev"))
    assert r.status_code == 403 and not cookie
    assert (await _fresh(db, User, user.id)).is_active is False


# ------------------------------------------------------------------ CA9 ---

class _Calls:
    def __init__(self):
        self.seen: list[tuple[str, int]] = []

    def recorder(self, name: str, raise_exc=None):
        async def record(*args, **_kw):
            acc = next((a for a in args if hasattr(a, "revoked_at")), None)
            self.seen.append((name, acc.id if acc is not None else args[-1]))
            if raise_exc is not None:
                raise raise_exc()
        return record

    def names(self) -> set[str]:
        return {n for n, _ in self.seen}


async def _run_jobs(db) -> set:
    await cm_jobs.dispatch_due(db)
    await cm_jobs.sync_due(db)
    await cm_inbox.sync_due(db)
    await cm_jobs.refresh_instagram_tokens(db)
    await tiktok_jobs.refresh_due_tokens(db)
    await youtube_jobs.check_accounts(db)
    return set().union(*[{a.id for a in await cm_keywords.rule_accounts(db, r)} for r in (await db.execute(
        select(CmKeywordRule).execution_options(populate_existing=True))).scalars()])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_closed_account_networks_leave_every_scheduled_task(db_app, mails, monkeypatch):
    db = db_app
    user = await _seed_user(db, email="nina@test.dev")
    now = utcnow()
    ig = InstagramAccount(owner_user_id=user.id, mode=IG_MODE_API, ig_user_id="17841", username="nina",
                          access_token_enc=encrypt_secret("ig-token"), access_token_expires_at=now + timedelta(days=50))
    tk = TikTokAccount(owner_user_id=user.id, open_id="oid-nina", display_name="nina", scopes=tt.SCOPES,
                       access_token_enc=encrypt_secret("act"), refresh_token_enc=encrypt_secret("rft"),
                       access_token_expires_at=now + timedelta(minutes=5),
                       refresh_token_expires_at=now + timedelta(days=300))
    ch = YouTubeAccount(owner_user_id=user.id, channel_id="UC-nina", access_token_enc=encrypt_secret("ya"),
                        refresh_token_enc=encrypt_secret("yr"), access_token_expires_at=now + timedelta(hours=1))
    db.add_all([ig, tk, ch])
    await db.flush()
    post = CmPost(owner_user_id=user.id, user_id=user.id, title="Vidéo", video_size=10, status=POST_READY)
    db.add(post)
    await db.flush()
    targets = {
        "due": CmTarget(post_id=post.id, platform="instagram", account_id=ig.id, status=T_SCHEDULED,
                        scheduled_at=now - timedelta(minutes=1), options={}),
        "later": CmTarget(post_id=post.id, platform="tiktok", account_id=tk.id, status=T_SCHEDULED,
                          scheduled_at=now + timedelta(days=1), options={}),
        "routine": CmTarget(post_id=post.id, platform="instagram", account_id=ig.id, status=T_AWAITING_ROUTINE,
                            scheduled_at=now + timedelta(hours=2), options={}),
        "done": CmTarget(post_id=post.id, platform="youtube", account_id=ch.id, status=T_PUBLISHED,
                         scheduled_at=now - timedelta(days=1), options={}),
    }
    db.add_all(targets.values())
    db.add(CmKeywordRule(owner_user_id=user.id, words=["prix"], messages=["Bonjour"], auto=True,
                         accounts=[f"instagram:{ig.id}"]))
    await db.commit()
    ids = {k: t.id for k, t in targets.items()}
    acc_ids = {"instagram": ig.id, "tiktok": tk.id, "youtube": ch.id}

    calls = _Calls()
    monkeypatch.setattr(cm_jobs, "dispatch_target", calls.recorder("dispatch"))
    monkeypatch.setattr(cm_jobs.cm, "sync_account", calls.recorder("stats"))
    monkeypatch.setattr(cm_inbox, "sync_account", calls.recorder("comments"))
    monkeypatch.setattr(cm_inbox, "capabilities", lambda platform, acc: {"read": True, "source": "api"})

    async def always(_key):
        return True

    monkeypatch.setattr(cm_inbox.sync_lock, "claim", always)
    monkeypatch.setattr(instagram_service, "refresh_if_due", calls.recorder("ig_refresh"))
    monkeypatch.setattr(tiktok_jobs.tt, "valid_access_token", calls.recorder("tiktok_refresh", tt.ReconnectRequired))
    monkeypatch.setattr(youtube_jobs.yt, "valid_access_token", calls.recorder("youtube_check", yt.ReconnectRequired))

    async def age_youtube():
        await db.execute(update(YouTubeAccount).values(updated_at=utcnow() - timedelta(days=2)))
        await db.commit()

    # Témoin : avant la fermeture, chaque tâche prend ces comptes.
    await age_youtube()
    assert await _run_jobs(db) == {ig.id}
    assert calls.names() == {"dispatch", "stats", "comments", "ig_refresh", "tiktok_refresh", "youtube_check"}

    async with _browser() as a:
        await _login(a, "nina@test.dev")
        assert (await _delete(a, _PW)).status_code == 200

    for platform, model in (("instagram", InstagramAccount), ("tiktok", TikTokAccount), ("youtube", YouTubeAccount)):
        acc = await _fresh(db, model, acc_ids[platform])
        assert acc.revoked_at is not None and acc.access_token_enc is not None, platform
    status = {k: await _fresh(db, CmTarget, i) for k, i in ids.items()}
    assert [(status[k].status, status[k].fail_reason) for k in ("due", "later", "routine")] == [
        (T_CANCELLED, DISCONNECTED)] * 3
    assert status["done"].status == T_PUBLISHED

    calls.seen.clear()
    await age_youtube()
    assert await _run_jobs(db) == set()
    assert calls.seen == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_closed_account_drawer_is_closed_to_its_collaborators(pg_session, cmenv, tiktok):
    db = pg_session
    owner = await _cm_user(db, "owner@t.dev")
    collab = await _cm_user(db, "collab@t.dev")
    acc = await _account(db, owner=owner, open_id="oid-closed")
    await db.commit()
    async with Client(db) as c:
        g = await _group(c, owner, "Clients", acc)
        drawer = await _share(c, owner, collab, g["id"], "admin")
        h = c.as_(collab)
        assert (await h.get(f"/api/cm/accounts?org_id={drawer}")).status_code == 200
        post = CmPost(owner_user_id=owner.id, user_id=owner.id, title="Vidéo", video_size=10, status=POST_READY)
        db.add(post)
        await db.flush()
        later = CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, status=T_SCHEDULED,
                         scheduled_at=utcnow() + timedelta(days=1), options={})
        db.add(later)
        await db.commit()

        await account_deletion.close_account(db, owner)

        unknown = await h.get("/api/cm/accounts?org_id=-999999")
        r = await h.get(f"/api/cm/accounts?org_id={drawer}")
        assert (r.status_code, r.json()) == (404, unknown.json())
        assert [t.owner_user_id for t in await cm_access._all_tenants(db, collab)] == [collab.id]
        r = await h.post("/api/cm/posts", json={"org_id": drawer, "title": "x", "file_name": "c.mp4",
                                                 "video_size": 10, "targets": [
                                                     {"platform": "tiktok", "account_id": acc.id}]})
        assert r.status_code == 404, r.text
        r = await h.post("/api/tiktok/oauth/start", json={"app": "cm", "group_id": g["id"]})
        assert r.status_code == 404, r.text
        tiktok.open_id = "oid-closed"
        r = await h.post("/api/tiktok/oauth/exchange", json={
            "code": "ok", "state": _state(collab.id, drawer, app="cm", grp=g["id"])})
        assert r.status_code == 404, r.text
        r = await h.post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(collab.id, None, app="cm")})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "account_disconnected_elsewhere", r.text
    acc = await _fresh(db, TikTokAccount, acc.id)
    assert acc.revoked_at is not None and acc.owner_user_id == owner.id
    later = await _fresh(db, CmTarget, later.id)
    assert (later.status, later.fail_reason) == (T_CANCELLED, DISCONNECTED)
    assert (await db.execute(select(TikTokAccount.id).where(TikTokAccount.open_id == "oid-closed"))).scalars().all() \
        == [acc.id]


# ------------------------------------------------------------- CA13, CA14, CA16 ---

def test_cm_nginx_passes_delete_me_to_the_api():
    conf = (ROOT / "cm/nginx.conf").read_text()
    m = re.search(r"location ~ (\^/api/auth/\S+) \{(.*?)\n    \}", conf, re.S)
    assert re.match(m.group(1), "/api/auth/me")
    assert "limit_except" not in m.group(2)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_english_client_gets_english_messages_with_the_same_codes(db_app, mails):
    db = db_app
    await _seed_user(db, email="eve@test.dev")
    async with _browser() as a:
        await _login(a, "eve@test.dev")
        r = await _delete(a, "pas-le-bon", **{"X-Chapote-Lang": "en"})
        assert r.status_code == 403
        assert r.json()["detail"] == {"code": "reauth_failed", "message": "Incorrect password."}
    assert tr(account_deletion.REAUTH_REQUIRED.format(15), "en") == (
        "To confirm, sign out, sign back in, and try again within 15 minutes.")
    for fr in (account_deletion.ADMIN_REFUSED, account_deletion.SUBSCRIPTION_REFUSED,
               account_deletion.ORGANIZATION_REFUSED, account_deletion.REAUTH_FAILED):
        assert tr(fr, "en") != fr, fr


def test_server_delays_match_the_shared_rules():
    src = (ROOT / "shared/cm-core/account-deletion.ts").read_text()
    shared = {name: int(re.search(rf"export const {name} = (\d+)", src).group(1))
              for name in ("DELETION_DAYS", "REAUTH_MINUTES")}
    assert shared == {"DELETION_DAYS": account_deletion.DELETION_DAYS,
                      "REAUTH_MINUTES": account_deletion.REAUTH_MINUTES}
    assert re.search(r"export const PRIVACY_EMAIL = '([^']+)'", src).group(1) == account_deletion.PRIVACY_EMAIL
    assert account_purge.PRIVACY_EMAIL is account_deletion.PRIVACY_EMAIL
    assert account_deletion.PRIVACY_EMAIL in account_deletion.ADMIN_REFUSED
    assert re.search(r"passwordSection\(authSource\) === 'form'", src)
    assert account_deletion.PASSWORDLESS_SOURCES == ("google", "apple")
