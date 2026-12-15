"""« Supprimer mon compte » : refus sans rien changer au compte (services/account_deletion.py). Comptes
administrateurs, abonnements chapote.fr ou music en cours, équipe qui a d'autres membres ; ce qui ne bloque pas. DB
réelle."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity
from src.models.billing import BillingSubscription
from src.models.cm import POST_READY, T_CANCELLED, T_SCHEDULED, CmPost, CmTarget
from src.models.music import MusicSubscription
from src.models.tiktok import TikTokAccount
from src.models.user import Membership, Organization, User
from src.services import account_deletion
from src.services import tiktok_service as tt
from src.services.cm_account_data import DISCONNECTED
from src.services.crypto import encrypt_secret

from app_admins import make_admin
from deletion_helpers import _assert_open, _code, _delete, _fresh, apple_revoke  # noqa: F401  (fixture)
from helpers.auth_apple import BUNDLE
from helpers.auth_sessions import _browser, _login, db_app, mails  # noqa: F401
from helpers.twofa import _PW, _seed_user, _twofa_local_limits  # noqa: F401  (fixture)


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


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("model,state,message", [
    (BillingSubscription, "unpaid", account_deletion.SUBSCRIPTION_REFUSED),
    (BillingSubscription, "paused", account_deletion.SUBSCRIPTION_REFUSED),
    (BillingSubscription, "incomplete", account_deletion.PAYMENT_PENDING_REFUSED),
    (MusicSubscription, "incomplete", account_deletion.PAYMENT_PENDING_REFUSED),
    (MusicSubscription, "past_due", account_deletion.MUSIC_SUBSCRIPTION_REFUSED),
    (MusicSubscription, "unpaid", account_deletion.MUSIC_SUBSCRIPTION_REFUSED),
    (MusicSubscription, "paused", account_deletion.MUSIC_SUBSCRIPTION_REFUSED),
    (MusicSubscription, "active", account_deletion.SUBSCRIPTION_REFUSED),
])
async def test_unpaid_paused_and_pending_subscriptions_are_refused(db_app, mails, model, state, message):
    db = db_app
    user = await _seed_user(db, email="rita@test.dev")
    if model is BillingSubscription:
        db.add(BillingSubscription(user_id=user.id, stripe_subscription_id="sub_rita", grouping="total",
                                   scope_kind="user_all", status=state, created_at=utcnow() - timedelta(hours=2)))
    else:
        db.add(MusicSubscription(user_id=user.id, status=state, weekly_cents=199, consent_at=utcnow(),
                                 created_at=utcnow() - timedelta(hours=2)))
    await db.commit()
    async with _browser() as a:
        await _login(a, "rita@test.dev")
        r = await _delete(a, _PW)
        assert r.status_code == 409 and _code(r) == "subscription_active", r.text
        assert r.json()["detail"]["message"] == message
    await _assert_open(db, user.id)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("state,age_hours", [("incomplete", 25), ("incomplete_expired", 2)])
async def test_first_payment_abandoned_or_expired_does_not_block(db_app, mails, state, age_hours):
    db = db_app
    user = await _seed_user(db, email="sami@test.dev")
    db.add(BillingSubscription(user_id=user.id, stripe_subscription_id="sub_sami", grouping="total",
                               scope_kind="user_all", status=state, created_at=utcnow() - timedelta(hours=age_hours)))
    await db.commit()
    async with _browser() as a:
        await _login(a, "sami@test.dev")
        r = await _delete(a, _PW)
        assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_subscriptions_set_to_end_at_period_end_do_not_block(db_app, mails):
    db = db_app
    user = await _seed_user(db, email="theo@test.dev")
    db.add(BillingSubscription(user_id=user.id, stripe_subscription_id="sub_theo", grouping="total",
                               scope_kind="user_all", status="active", cancel_at_period_end=True))
    db.add(MusicSubscription(user_id=user.id, status="active", weekly_cents=199, consent_at=utcnow(),
                             cancel_at_period_end=True))
    await db.commit()
    async with _browser() as a:
        await _login(a, "theo@test.dev")
        r = await _delete(a, _PW)
        assert r.status_code == 200, r.text
    assert (await _fresh(db, User, user.id)).is_active is False
