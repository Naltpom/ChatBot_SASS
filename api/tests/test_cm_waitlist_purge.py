"""Purge des comptes e-mail jamais confirmés de la liste d'attente de cm (services/cm_waitlist_purge.py), au ménage
horaire de cm_jobs : compte échu et prévenu supprimé sans e-mail, chaque exclusion garde le compte, revérifications
avant la fermeture et avant la purge, purge en échec reprise par account_purge, lots et budget par passage. Vraie base
jetable."""
import asyncio
import logging
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from purge_helpers import BUNDLE, exists, make_user, rows_citing
from purge_helpers import files, fresh_pass, remote, sent  # noqa: F401 — fixtures pytest
from src.core.config import settings
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity
from src.models.billing import BillingSubscription
from src.models.bot import Bot
from src.models.cm import (
    IG_MODE_API,
    POST_READY,
    CmDriveLink,
    CmGoogleIdentity,
    CmGroup,
    CmGroupShare,
    CmPost,
    CmTransfer,
    InstagramAccount,
)
from src.models.cm_admin import CmMcpAccess, CmUserFeature
from src.models.cm_journey import CmProvisional
from src.models.cm_launch import CmWaitlist
from src.models.cm_mobile import CmBiometricKey, CmFeedback
from src.models.emails import McpOAuthClient, McpOAuthToken
from src.models.music import MusicOrder, MusicSubscription
from src.models.oauth import OAuthRedirectDomain, OAuthToken
from src.models.user import Invitation, Membership, Organization, User, UserApp, WebAuthnCredential
from src.models.signup_signal import SignupSignal
from src.services import account_deletion, account_purge, cm_jobs, cm_waitlist_purge, email_service, memberships
from src.services.crypto import encrypt_secret

EMAIL = "attente@test.dev"


@pytest.fixture(autouse=True)
def beta(monkeypatch):
    """cm en bêta privée, sans équipe déclarée dans le .env ; propriétaire de la plateforme à une autre adresse."""
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "")
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "")
    monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAIL", "proprietaire@test.dev")


@pytest.fixture
def mails(monkeypatch, sent):
    """Tout e-mail noté au moment de l'appel, y compris ceux lancés en tâche de fond : ceux de email_service et ceux
    de account_purge à l'adresse RGPD (`sent`)."""
    out: list[dict] = []

    def record(to, subject, body, **kw):
        out.append({"to": to, "subject": subject})

        async def done():
            return True
        return done()

    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(email_service, "send_email", record)
    monkeypatch.setattr(email_service, "_send_sync", lambda to, subject, *a, **kw: out.append({"to": to}))
    return out, sent


async def waiting_user(db, email: str = EMAIL, *, days_ago: float = 8, deadline=None, row: bool = True,
                       step: int = 1, reminded_days_ago=3, row_days_ago=None, **kw) -> User:
    """Compte inscrit depuis cm par e-mail il y a `days_ago` jours, jamais confirmé, en liste d'attente, sans rien
    d'autre ; ligne cm_waitlist créée en même temps (sinon il y a `row_days_ago` jours), questionnaire commencé et
    rappel de confirmation envoyé il y a `reminded_days_ago` jours (None : pas de rappel)."""
    now = utcnow()
    fields = dict(email=email, name=email.split("@")[0], hashed_password="x", is_active=True, email_verified=False,
                  auth_source="local", signup_app="cm", created_at=now - timedelta(days=days_ago))
    fields.update(kw)
    u = User(**fields)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm", status="waitlist", role="member"))
    if row:
        reminded = None if reminded_days_ago is None else now - timedelta(days=reminded_days_ago)
        created = u.created_at if row_days_ago is None else now - timedelta(days=row_days_ago)
        db.add(CmWaitlist(user_id=u.id, step=step, confirm_deadline=deadline, confirm_reminded_at=reminded,
                          created_at=created))
    await db.commit()
    return u


async def count(db, model, *where) -> int:
    return (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


# ------------------------------------------------------------------ CA17 ---


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_expired_unconfirmed_account_is_purged_by_housekeeping_without_email(pg_session, remote, mails, files,
                                                                                    monkeypatch, caplog):
    db = pg_session
    out, sent = mails
    u = await waiting_user(db)
    user_id = u.id
    past_deadline = await waiting_user(db, "echeance@test.dev", days_ago=1, deadline=utcnow() - timedelta(minutes=1))
    past_id = past_deadline.id
    monkeypatch.setattr(cm_jobs, "_housekeeping_at", 0.0)

    with caplog.at_level(logging.INFO, logger=cm_waitlist_purge.__name__):
        await cm_jobs.housekeeping(db)

    for uid in (user_id, past_id):
        assert not await exists(db, uid)
        assert await rows_citing(db, uid) == {}
        assert await count(db, CmWaitlist, CmWaitlist.user_id == uid) == 0
        assert await count(db, UserApp, UserApp.user_id == uid) == 0
    assert out == [] and sent == []
    assert "2 compte(s) non confirmé(s) purgé(s)" in caplog.text
    assert EMAIL not in caplog.text and "echeance@test.dev" not in caplog.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_purge_leaves_the_account_closed_and_account_purge_takes_it_in_the_same_pass(
        pg_session, remote, mails, files, monkeypatch):
    db = pg_session
    out, sent = mails
    u = await waiting_user(db)
    user_id = u.id
    real = account_purge.purge_user
    calls = {"n": 0}

    async def flaky(session, uid, now=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("panne simulée")
        return await real(session, uid, now)

    monkeypatch.setattr(account_purge, "purge_user", flaky)
    assert await cm_waitlist_purge.purge_due(db) == 0
    closed = (await db.execute(select(User).where(User.id == user_id).execution_options(populate_existing=True))
              ).scalar_one()
    assert closed.deletion_requested_at is not None and closed.is_active is False

    assert await account_purge.purge_due(db) == 1
    assert not await exists(db, user_id)
    assert out == [] and sent == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_batch_per_pass_then_the_rest_at_the_next_pass(pg_session, remote, mails, files, monkeypatch):
    db = pg_session
    monkeypatch.setattr(cm_waitlist_purge, "BATCH", 2)
    ids = [(await waiting_user(db, f"attente{i}@test.dev")).id for i in range(3)]

    assert await cm_waitlist_purge.purge_due(db) == 2
    assert [await exists(db, i) for i in ids] == [False, False, True]
    assert await cm_waitlist_purge.purge_due(db) == 1
    assert not await exists(db, ids[2])


# ------------------------------------------------------------------ CA18 ---


async def _set(db, user, **values):
    for k, v in values.items():
        setattr(user, k, v)
    await db.commit()


async def _membership(db, user, **values):
    row = (await db.execute(select(UserApp).where(UserApp.user_id == user.id, UserApp.app == "cm"))).scalar_one()
    for k, v in values.items():
        setattr(row, k, v)
    await db.commit()


async def _entry(db, user, **values):
    row = await db.get(CmWaitlist, user.id)
    for k, v in values.items():
        setattr(row, k, v)
    await db.commit()


async def _add(db, *rows):
    db.add_all(rows)
    await db.commit()


async def _other_team(db):
    other = await make_user(db, "omar@test.dev")
    team = Organization(name="Omar", owner_user_id=other.id)
    group = CmGroup(owner_user_id=other.id, name="Groupe d'Omar")
    db.add_all([team, group])
    await db.flush()
    return other, team, group


async def _member_of_team(db, user):
    _, team, _ = await _other_team(db)
    await _add(db, Membership(user_id=user.id, organization_id=team.id, role="member", permissions={}))


async def _invited(db, user):
    _, _, group = await _other_team(db)
    await _add(db, CmGroupShare(group_id=group.id, email=EMAIL.upper(), status="pending"))


async def _invitation(db, user):
    _, team, _ = await _other_team(db)
    await _add(db, Invitation(organization_id=team.id, email=EMAIL.upper()))


async def _shared_to_account(db, user):
    _, _, group = await _other_team(db)
    await _add(db, CmGroupShare(group_id=group.id, email="autre@test.dev", user_id=user.id, status="accepted"))


def _transfer(status: str = "pending") -> CmTransfer:
    return CmTransfer(platform="instagram", account_id=1, to_email=EMAIL.upper(), status=status,
                      expires_at=utcnow() + timedelta(days=14))


async def _mcp_client(db, user):
    client = McpOAuthClient(client_id="client-1", redirect_uris=[])
    db.add(client)
    await db.flush()
    await _add(db, McpOAuthToken(client_pk=client.id, user_id=user.id, family_id="f-1", access_hash="a" * 64,
                                 access_expires_at=utcnow() + timedelta(hours=1)))


async def _mcp_off_by_admin(db, user):
    admin = await make_user(db, "admin@test.dev")
    await _add(db, CmMcpAccess(user_id=user.id, enabled=False, set_by_id=admin.id, updated_at=utcnow()))


async def _instagram(db, user, *, owner: bool):
    other = None if owner else await make_user(db, "omar@test.dev")
    await _add(db, InstagramAccount(owner_user_id=user.id if owner else other.id, connected_by_user_id=user.id,
                                    mode=IG_MODE_API, ig_user_id="1784", username="attente",
                                    access_token_enc=encrypt_secret("ig"),
                                    access_token_expires_at=utcnow() + timedelta(days=50)))


EXCLUSIONS = {
    "cm_ouvert": lambda db, u, mp: mp.setattr(settings, "CM_APP_AVAILABLE", True),
    "ouverture_programmee_passee": lambda db, u, mp: mp.setattr(settings, "CM_APP_OPEN_AT", "2020-01-01T00:00"),
    "maintenance": lambda db, u, mp: mp.setattr(settings, "CM_APP_MAINTENANCE", True),
    "adhesion_cm_active": lambda db, u, mp: _membership(db, u, status="active"),
    "admin_de_cm": lambda db, u, mp: _membership(db, u, role="admin"),
    "compte_de_service_cm": lambda db, u, mp: _membership(db, u, role="service"),
    "autre_adhesion": lambda db, u, mp: _add(db, UserApp(user_id=u.id, app="music", status="active")),
    "inscrit_ailleurs": lambda db, u, mp: _set(db, u, signup_app="music"),
    "inscription_ancienne_sans_app": lambda db, u, mp: _set(db, u, signup_app=None),
    "compte_google": lambda db, u, mp: _set(db, u, auth_source="google"),
    "compte_apple": lambda db, u, mp: _set(db, u, auth_source="apple"),
    "adresse_confirmee": lambda db, u, mp: _set(db, u, email_verified=True),
    "suppression_deja_demandee": lambda db, u, mp: _set(db, u, deletion_requested_at=utcnow()),
    "acces_beta_donne": lambda db, u, mp: _set(db, u, cm_access="beta"),
    "acces_donne_puis_retire": lambda db, u, mp: _entry(db, u, invited_at=utcnow() - timedelta(days=1)),
    "equipe_du_env": lambda db, u, mp: mp.setattr(settings, "CM_ACCESS_EMAILS", f"x@test.dev, {EMAIL.upper()}"),
    "compte_de_la_routine": lambda db, u, mp: mp.setattr(settings, "CM_SERVICE_USER_EMAIL", EMAIL),
    "superadmin": lambda db, u, mp: _set(db, u, is_superadmin=True),
    "proprietaire_plateforme": lambda db, u, mp: _set(db, u, is_platform_owner=True),
    "adresse_du_proprietaire": lambda db, u, mp: mp.setattr(settings, "PLATFORM_OWNER_EMAIL", EMAIL),
    "equipe_possedee": lambda db, u, mp: _add(db, Organization(name="Solo", owner_user_id=u.id)),
    "membre_d_une_equipe": lambda db, u, mp: _member_of_team(db, u),
    "bot": lambda db, u, mp: _add(db, Bot(name="Bot", owner_user_id=u.id)),
    "commande_music": lambda db, u, mp: _add(db, MusicOrder(public_id="ord-1", user_id=u.id, subtotal_cents=199,
                                                            amount_cents=199, consent_at=utcnow())),
    "commande_music_a_son_adresse": lambda db, u, mp: _add(db, MusicOrder(
        public_id="ord-2", email=EMAIL.upper(), subtotal_cents=199, amount_cents=199, consent_at=utcnow())),
    "abonnement_music": lambda db, u, mp: _add(db, MusicSubscription(user_id=u.id, status="canceled",
                                                                     weekly_cents=199, consent_at=utcnow())),
    "abonnement_chapote": lambda db, u, mp: _add(db, BillingSubscription(
        user_id=u.id, stripe_subscription_id="sub_1", grouping="total", scope_kind="user_all", status="canceled")),
    "client_stripe": lambda db, u, mp: _set(db, u, stripe_customer_id="cus_attente"),
    "compte_reseau_cm": lambda db, u, mp: _instagram(db, u, owner=True),
    "compte_reseau_connecte_ailleurs": lambda db, u, mp: _instagram(db, u, owner=False),
    "publication_cm": lambda db, u, mp: _add(db, CmPost(owner_user_id=u.id, user_id=u.id, title="Vidéo",
                                                        video_size=1, status=POST_READY)),
    "groupe_cm": lambda db, u, mp: _add(db, CmGroup(owner_user_id=u.id, name="Perso")),
    "invitee_par_un_partage": lambda db, u, mp: _invited(db, u),
    "drive_relie": lambda db, u, mp: _add(db, CmDriveLink(owner_user_id=u.id, connected_by_user_id=u.id,
                                                          email="attente@gmail.test",
                                                          refresh_token_enc=encrypt_secret("rt"))),
    "compte_provisoire": lambda db, u, mp: _add(db, CmProvisional(user_id=u.id, journey="planifier", visitor="v-1",
                                                                  expires_at=utcnow() + timedelta(hours=1))),
    "passkey": lambda db, u, mp: _add(db, WebAuthnCredential(user_id=u.id, credential_id="cred-1", public_key="pk")),
    "double_authentification": lambda db, u, mp: _set(db, u, totp_enabled=True),
    "identite_apple_reliee": lambda db, u, mp: _add(db, AppleIdentity(user_id=u.id, sub="s-1", email=EMAIL,
                                                                      is_private_email=False, client_id=BUNDLE)),
    "identite_google_reliee": lambda db, u, mp: _add(db, CmGoogleIdentity(user_id=u.id, email="a@gmail.test")),
    "avis_envoye": lambda db, u, mp: _add(db, CmFeedback(user_id=u.id, context="new_post_abandon")),
    "compte_desactive": lambda db, u, mp: _set(db, u, is_active=False),
    "partage_par_compte": lambda db, u, mp: _shared_to_account(db, u),
    "invitation_dans_une_equipe": lambda db, u, mp: _invitation(db, u),
    "transfert_en_attente": lambda db, u, mp: _add(db, _transfer()),
    "exception_de_fonctionnalite": lambda db, u, mp: _add(db, CmUserFeature(user_id=u.id, key="assistant",
                                                                            enabled=True)),
    "extension_wordpress_jeton": lambda db, u, mp: _add(db, OAuthToken(
        user_id=u.id, client_id="chapote_wp", refresh_token_hash="h-1", expires_at=utcnow() + timedelta(days=30))),
    "extension_wordpress_domaine": lambda db, u, mp: _add(db, OAuthRedirectDomain(user_id=u.id, domain="site.test")),
    "client_mcp": lambda db, u, mp: _mcp_client(db, u),
    "mcp_eteint_par_un_admin": lambda db, u, mp: _mcp_off_by_admin(db, u),
    "empreinte_de_l_app": lambda db, u, mp: _add(db, CmBiometricKey(user_id=u.id, secret_hash="0" * 64)),
}


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("case", list(EXCLUSIONS))
async def test_each_exclusion_keeps_the_account(pg_session, remote, mails, files, monkeypatch, case):
    db = pg_session
    out, sent = mails
    u = await waiting_user(db)
    user_id = u.id
    result = EXCLUSIONS[case](db, u, monkeypatch)
    if result is not None:
        await result

    assert await cm_waitlist_purge.purge_due(db) == 0
    assert await exists(db, user_id)
    assert await count(db, CmWaitlist, CmWaitlist.user_id == user_id) == 1
    assert out == [] and sent == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("available", [False, True], ids=["beta", "cm_ouvert"])
@pytest.mark.parametrize("case", ["echeance_future", "creation_recente_sans_echeance", "sans_ligne_cm_waitlist"])
async def test_account_kept_before_its_deadline_or_without_waitlist_row(pg_session, remote, mails, files, monkeypatch,
                                                                       case, available):
    db = pg_session
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", available)
    if case == "echeance_future":
        u = await waiting_user(db, days_ago=30, deadline=utcnow() + timedelta(hours=1))
    elif case == "creation_recente_sans_echeance":
        u = await waiting_user(db, days_ago=6.9)
    else:
        u = await waiting_user(db, days_ago=30, row=False)
    user_id = u.id

    assert await cm_waitlist_purge.purge_due(db) == 0
    assert await exists(db, user_id)
    assert await count(db, User, User.id == user_id, User.deletion_requested_at.is_(None)) == 1


async def _closed_at(db, user_id: int):
    return (await db.execute(select(User.deletion_requested_at, User.is_active).where(User.id == user_id)
                             .execution_options(populate_existing=True))).one()


def _at(monkeypatch, moment):
    monkeypatch.setattr(cm_waitlist_purge, "utcnow", lambda: moment)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_old_account_whose_waitlist_row_is_new_has_its_own_seven_days(pg_session, remote, mails, files,
                                                                            monkeypatch):
    db = pg_session
    now = utcnow()
    u = await waiting_user(db, days_ago=30, row_days_ago=0, step=0, reminded_days_ago=None)
    user_id = u.id

    _at(monkeypatch, now + timedelta(days=6, hours=23))
    assert await cm_waitlist_purge.purge_due(db) == 0
    assert await exists(db, user_id)
    _at(monkeypatch, now + timedelta(days=7, minutes=1))
    assert await cm_waitlist_purge.purge_due(db) == 1
    assert not await exists(db, user_id)


# ---------------------------------------------------- prévenu avant la purge ---


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("case,step,reminded_days_ago,purged", [
    ("questionnaire_commence_sans_rappel", 1, None, False),
    ("rappel_il_y_a_moins_de_48_h", 3, 1.9, False),
    ("rappel_il_y_a_48_h", 1, 2, True),
    ("questionnaire_pas_commence_sans_rappel", 0, None, True),
])
async def test_purge_waits_for_the_reminder_unless_the_questionnaire_was_never_started(
        pg_session, remote, mails, files, case, step, reminded_days_ago, purged):
    db = pg_session
    out, sent = mails
    u = await waiting_user(db, days_ago=10, step=step, reminded_days_ago=reminded_days_ago)
    user_id = u.id

    assert await cm_waitlist_purge.purge_due(db) == int(purged)
    assert await exists(db, user_id) is not purged
    assert out == [] and sent == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("days_ago", [5.5, 10], ids=["rappel_a_j_moins_2", "echeance_passee_sans_rappel"])
async def test_reminded_account_becomes_purgeable_two_days_after_its_reminder(pg_session, remote, files, monkeypatch,
                                                                              days_ago):
    """Le rappel (cm_waitlist_purge.confirm_reminders_due) vise les comptes que la purge supprimera deux jours plus
    tard."""
    db = pg_session
    monkeypatch.setattr(cm_waitlist_purge, "send_account_email", lambda *a, **kw: None)
    now = utcnow()
    u = await waiting_user(db, days_ago=days_ago, reminded_days_ago=None)
    user_id = u.id

    _at(monkeypatch, now)
    assert await cm_waitlist_purge.purge_due(db) == 0
    assert await cm_waitlist_purge.confirm_reminders_due(db, now=now) == 1
    _at(monkeypatch, now + timedelta(days=1, hours=23))
    assert await cm_waitlist_purge.purge_due(db) == 0
    assert await exists(db, user_id)
    _at(monkeypatch, now + timedelta(days=2, minutes=1))
    assert await cm_waitlist_purge.purge_due(db) == 1
    assert not await exists(db, user_id)


# ------------------------------------------------------ partages et transferts ---


async def _declined_share(db, user):
    _, _, group = await _other_team(db)
    await _add(db, CmGroupShare(group_id=group.id, email=EMAIL.upper(), user_id=user.id, status="declined"))


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["partage_refuse", "transfert_refuse", "transfert_accepte_ailleurs"])
async def test_declined_share_or_settled_transfer_does_not_keep_the_account(pg_session, remote, mails, files, case):
    db = pg_session
    u = await waiting_user(db)
    user_id = u.id
    if case == "partage_refuse":
        await _declined_share(db, u)
    else:
        await _add(db, _transfer("declined" if case == "transfert_refuse" else "accepted"))

    assert await cm_waitlist_purge.purge_due(db) == 1
    assert not await exists(db, user_id)


# ---------------------------------------------------------- revérifications ---


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("change", [{"email_verified": True}, {"cm_access": "beta"}], ids=["confirme", "acces_donne"])
async def test_change_between_selection_and_lock_keeps_the_account(pg_session, remote, mails, files, monkeypatch,
                                                                   change):
    db = pg_session
    u = await waiting_user(db)
    user_id = u.id
    real = cm_waitlist_purge._candidates

    async def then_changed(session, now, after):
        ids = await real(session, now, after)
        await session.execute(update(User).where(User.id == user_id).values(**change))
        await session.commit()
        return ids

    monkeypatch.setattr(cm_waitlist_purge, "_candidates", then_changed)
    assert await cm_waitlist_purge.purge_due(db) == 0
    assert await _closed_at(db, user_id) == (None, True)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("change", [{"email_verified": True}, {"cm_access": "beta"}], ids=["confirme", "acces_donne"])
async def test_change_during_closing_reopens_the_account(pg_session, remote, mails, files, monkeypatch, caplog,
                                                         change):
    db = pg_session
    out, sent = mails
    u = await waiting_user(db)
    user_id = u.id
    real = account_deletion.close_account

    async def closed_then_changed(session, user):
        await real(session, user)
        await session.execute(update(User).where(User.id == user_id).values(**change))
        await session.commit()

    monkeypatch.setattr(account_deletion, "close_account", closed_then_changed)
    with caplog.at_level(logging.INFO, logger=cm_waitlist_purge.__name__):
        assert await cm_waitlist_purge.purge_due(db) == 0
    assert await _closed_at(db, user_id) == (None, True)
    assert await count(db, CmWaitlist, CmWaitlist.user_id == user_id) == 1
    assert "rouvert" in caplog.text and EMAIL not in caplog.text
    assert await account_purge.purge_due(db) == 0
    assert await exists(db, user_id)
    assert out == [] and sent == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_candidate_rejected_in_python_does_not_hide_a_later_eligible_one(pg_session, remote, mails, files,
                                                                               monkeypatch):
    db = pg_session
    monkeypatch.setattr(cm_waitlist_purge, "BATCH", 1)
    team = await waiting_user(db, "equipe@test.dev")
    team_id = team.id
    u = await waiting_user(db)
    user_id = u.id
    assert team_id < user_id
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "equipe@test.dev")

    assert await cm_waitlist_purge.purge_due(db) == 1
    assert await _closed_at(db, team_id) == (None, True)
    assert not await exists(db, user_id)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_closing_changes_nothing_and_the_next_accounts_go_on(pg_session, remote, mails, files,
                                                                          monkeypatch):
    db = pg_session
    first = await waiting_user(db, "premier@test.dev")
    first_id = first.id
    second = await waiting_user(db)
    second_id = second.id
    real = account_deletion.close_account

    async def flaky(session, user):
        if user.id == first_id:
            user.is_active = False
            user.deletion_requested_at = utcnow()
            await session.flush()
            raise RuntimeError("panne simulée")
        await real(session, user)

    monkeypatch.setattr(account_deletion, "close_account", flaky)
    assert await cm_waitlist_purge.purge_due(db) == 1
    assert await _closed_at(db, first_id) == (None, True)
    assert await count(db, CmWaitlist, CmWaitlist.user_id == first_id) == 1
    assert not await exists(db, second_id)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_time_left_in_the_pass_leaves_the_account_untouched(pg_session, remote, mails, files):
    db = pg_session
    u = await waiting_user(db)
    user_id = u.id

    assert await cm_waitlist_purge.purge_due(db, budget=0) == 0
    assert await _closed_at(db, user_id) == (None, True)
    assert await cm_waitlist_purge.purge_due(db) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_housekeeping_runs_the_closed_accounts_purge_even_if_the_waitlist_purge_fails(pg_session, monkeypatch,
                                                                                         caplog):
    """Les deux purges partagent le budget du ménage (account_purge.PASS_BUDGET_SECONDS) : le temps pris par celle de
    la liste d'attente, même en échec, est retiré à celle des comptes fermés."""
    db = pg_session
    budgets = {}

    async def boom(session, budget):
        budgets["liste_d_attente"] = budget
        await asyncio.sleep(0.3)
        raise RuntimeError("panne simulée avec attente@test.dev")

    async def record(session, budget):
        budgets["comptes_fermes"] = budget
        return 0

    monkeypatch.setattr(account_purge, "PASS_BUDGET_SECONDS", 1.0)
    monkeypatch.setattr(cm_waitlist_purge, "PASS_BUDGET_SECONDS", 30.0)
    monkeypatch.setattr(cm_waitlist_purge, "purge_due", boom)
    monkeypatch.setattr(account_purge, "purge_due", record)
    monkeypatch.setattr(cm_jobs, "_housekeeping_at", 0.0)
    with caplog.at_level(logging.ERROR, logger=cm_jobs.__name__):
        await cm_jobs.housekeeping(db)
    assert 0.9 < budgets["liste_d_attente"] <= 1.0
    assert 0 < budgets["comptes_fermes"] <= 0.7
    assert "purge de la liste d'attente en échec (RuntimeError)" in caplog.text and EMAIL not in caplog.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_waitlist_purge_keeps_its_share_of_the_housekeeping_budget(pg_session, monkeypatch):
    db = pg_session
    budgets = {}

    def record(name):
        async def purge(session, budget):
            budgets[name] = budget
            return 0
        return purge

    monkeypatch.setattr(cm_waitlist_purge, "purge_due", record("liste_d_attente"))
    monkeypatch.setattr(account_purge, "purge_due", record("comptes_fermes"))
    monkeypatch.setattr(cm_jobs, "_housekeeping_at", 0.0)
    await cm_jobs.housekeeping(db)
    assert budgets["liste_d_attente"] == cm_waitlist_purge.PASS_BUDGET_SECONDS
    assert account_purge.PASS_BUDGET_SECONDS - 5 < budgets["comptes_fermes"] <= account_purge.PASS_BUDGET_SECONDS


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_beta_access_given_then_withdrawn_gets_no_reminder(pg_session, remote, files, monkeypatch):
    db = pg_session
    out = []
    monkeypatch.setattr(cm_waitlist_purge, "send_account_email", lambda to, *a, **kw: out.append(to))
    now = utcnow()
    kept = await waiting_user(db, days_ago=5.5, reminded_days_ago=None)
    await _entry(db, kept, invited_at=now - timedelta(days=1))
    due = await waiting_user(db, "due@test.dev", days_ago=5.5, reminded_days_ago=None)
    due_email = due.email

    assert await cm_waitlist_purge.confirm_reminders_due(db, now=now) == 1
    assert out == [[due_email]]


# ------------------------------------------------------- « Retirer » (/admin/beta) ---


async def _sso_or_email(db, method: str) -> User:
    """Compte seulement sur la liste d'attente, avec son relevé d'inscription : e-mail confirmé inscrit ailleurs,
    Google ou Apple (identité reliée), créé à l'instant, sans échéance ni rappel."""
    fields = {"email": dict(signup_app="music", email_verified=True),
              "google": dict(auth_source="google", email_verified=True, signup_app=None),
              "apple": dict(auth_source="apple", email_verified=True)}[method]
    u = await waiting_user(db, days_ago=0, step=0, reminded_days_ago=None, **fields)
    db.add(SignupSignal(user_id=u.id, kind="signup", method=method, score=0, reasons=[], created_at=utcnow()))
    if method == "apple":
        db.add(AppleIdentity(user_id=u.id, sub="s-retirer", email=EMAIL, is_private_email=False, client_id=BUNDLE))
    await db.commit()
    return u


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["email", "google", "apple"])
async def test_remove_closes_a_waiting_only_account_then_housekeeping_purges_it(pg_session, remote, mails, files,
                                                                                method):
    db = pg_session
    out, sent = mails
    u = await _sso_or_email(db, method)
    user_id = u.id

    assert await cm_waitlist_purge.remove(db, user_id) is True
    requested, active = await _closed_at(db, user_id)
    assert requested is not None and active is False
    assert await cm_waitlist_purge.remove(db, user_id) is False

    assert await account_purge.purge_due(db) == 1
    assert not await exists(db, user_id)
    for model in (CmWaitlist, UserApp, SignupSignal, AppleIdentity):
        assert await count(db, model, model.user_id == user_id) == 0
    assert out == [] and sent == []


REMOVE_EXCLUSIONS = ["equipe_possedee", "membre_d_une_equipe", "compte_reseau_cm", "compte_reseau_connecte_ailleurs",
                     "publication_cm", "commande_music", "abonnement_music", "acces_beta_donne",
                     "acces_donne_puis_retire", "equipe_du_env", "admin_de_cm", "superadmin", "autre_adhesion",
                     "compte_desactive", "suppression_deja_demandee", "cm_ouvert", "mcp_eteint_par_un_admin"]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("case", REMOVE_EXCLUSIONS)
async def test_remove_refuses_an_account_with_anything_else(pg_session, remote, mails, files, monkeypatch, case):
    db = pg_session
    out, sent = mails
    u = await _sso_or_email(db, "google")
    user_id = u.id
    before = await _closed_at(db, user_id)
    result = EXCLUSIONS[case](db, u, monkeypatch)
    if result is not None:
        await result
    before = await _closed_at(db, user_id) if case in ("compte_desactive", "suppression_deja_demandee") else before

    assert await cm_waitlist_purge.remove(db, user_id) is False
    assert await _closed_at(db, user_id) == before
    assert await count(db, CmWaitlist, CmWaitlist.user_id == user_id) == 1
    assert out == [] and sent == []


# ------------------------------------------------------ « MCP disponible » ---


async def _activated_then_back_on_waitlist(db, user) -> None:
    """Adhésion à cm activée par un admin hors de /admin/beta (`invited_at` reste nul), ce qui allume « MCP
    disponible » d'office, puis remise en liste d'attente."""
    admin = await make_user(db, "admin@test.dev")
    await memberships.set_membership(db, user, "cm", status="active", by_id=admin.id)
    await db.commit()
    await memberships.set_membership(db, user, "cm", status="waitlist", by_id=admin.id)
    await db.commit()
    mcp = await db.get(CmMcpAccess, user.id)
    assert mcp is not None and mcp.enabled is True
    assert (await db.get(CmWaitlist, user.id)).invited_at is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_mcp_switched_on_by_an_activation_does_not_keep_the_account_from_the_purge(pg_session, remote, mails,
                                                                                         files):
    db = pg_session
    u = await waiting_user(db)
    user_id = u.id
    await _activated_then_back_on_waitlist(db, u)

    assert await cm_waitlist_purge.purge_due(db) == 1
    assert not await exists(db, user_id)
    assert await count(db, CmMcpAccess, CmMcpAccess.user_id == user_id) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_mcp_switched_on_by_an_activation_does_not_keep_the_account_from_remove(pg_session, remote, mails,
                                                                                      files):
    db = pg_session
    u = await _sso_or_email(db, "google")
    user_id = u.id
    await _activated_then_back_on_waitlist(db, u)

    assert await cm_waitlist_purge.remove(db, user_id) is True
    assert await account_purge.purge_due(db) == 1
    assert not await exists(db, user_id)
