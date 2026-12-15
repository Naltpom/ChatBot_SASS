"""« Supprimer mon compte » : DELETE /api/auth/me (routers/auth.py, services/account_deletion.py). Fermeture immédiate
du compte partout, révocation chez Apple, connexions refusées ensuite, comptes réseau sortis des tâches planifiées.
Revérification : test_account_deletion_reauth.py ; refus : test_account_deletion_refusals.py. DB réelle."""
import hashlib
import logging
import re
import uuid
from datetime import timedelta
from pathlib import Path

import pyotp
import pytest
from sqlalchemy import select, update

from src.core.security import AUTH_COOKIE_NAME, _encode, create_twofa_challenge_token
from src.core.time import utcnow
from src.i18n import tr
from src.models.apple_identity import AppleIdentity
from src.models.auth_session import TrustedDevice, UserSession
from src.models.cm import (
    IG_MODE_API, POST_READY, T_AWAITING_ROUTINE, T_CANCELLED, T_PUBLISHED, T_SCHEDULED, CmKeywordRule, CmPost,
    CmTarget, InstagramAccount,
)
from src.models.cm_mobile import CmBiometricKey, CmMobileDevice
from src.models.tiktok import TikTokAccount
from src.models.user import User, WebAuthnCredential
from src.models.youtube import YouTubeAccount
from src.services import account_deletion, account_purge, auth_sessions, cm_jobs, instagram_service, tiktok_jobs, youtube_jobs
from src.cm.core import access as cm_access
from src.cm.apps.community.inbox import service as cm_inbox
from src.cm.apps.community.keywords import service as cm_keywords
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.cm.core.account_data import DISCONNECTED
from src.services.crypto import encrypt_secret

from deletion_helpers import CHROME, _delete, _fresh, _phone, apple_revoke, google  # noqa: F401  (fixtures)
from helpers.auth_apple import BUNDLE, _apple_login, apple, configured, token as apple_token  # noqa: F401  (fixtures)
from helpers.auth_sessions import _browser, _login, _login_2fa, _totp_user, db_app, mails  # noqa: F401
from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_drawer import _group, _share
from helpers.tiktok import Client, _account, _state, tiktok  # noqa: F401  (fixture)
from helpers.tiktok import _user as _cm_user
from helpers.twofa import _PW, _seed_user, _twofa_local_limits  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]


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
                                                     "name": "Max", "account_type": "perso", "website": "",
                                                     "elapsed_ms": 5000})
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
    return set().union(*[{acc.id for _a, acc in await cm_keywords.rule_targets(db, r)} for r in (await db.execute(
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
               account_deletion.MUSIC_SUBSCRIPTION_REFUSED, account_deletion.PAYMENT_PENDING_REFUSED,
               account_deletion.ORGANIZATION_REFUSED,
               account_deletion.REAUTH_FAILED):
        assert tr(fr, "en") != fr, fr


def test_server_delays_match_the_shared_rules():
    src = (ROOT / "shared/cm-core/apps/espace/settings/account-deletion.ts").read_text()
    shared = {name: int(re.search(rf"export const {name} = (\d+)", src).group(1))
              for name in ("DELETION_DAYS", "REAUTH_MINUTES")}
    assert shared == {"DELETION_DAYS": account_deletion.DELETION_DAYS,
                      "REAUTH_MINUTES": account_deletion.REAUTH_MINUTES}
    assert re.search(r"export const PRIVACY_EMAIL = '([^']+)'", src).group(1) == account_deletion.PRIVACY_EMAIL
    assert account_purge.PRIVACY_EMAIL is account_deletion.PRIVACY_EMAIL
    assert account_deletion.PRIVACY_EMAIL in account_deletion.ADMIN_REFUSED
    assert re.search(r"passwordSection\(authSource\) === 'form'", src)
    assert account_deletion.PASSWORDLESS_SOURCES == ("google", "apple")
