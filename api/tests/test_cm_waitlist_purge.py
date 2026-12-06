"""Purge des comptes e-mail jamais confirmés de la liste d'attente de cm (services/cm_waitlist_purge.py), au ménage
horaire de cm_jobs : compte échu supprimé sans e-mail, chaque exclusion garde le compte, purge en échec reprise par
account_purge, lots par passage. Vraie base jetable."""
import logging
from datetime import timedelta

import pytest
from sqlalchemy import func, select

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
    InstagramAccount,
)
from src.models.cm_journey import CmProvisional
from src.models.cm_launch import CmWaitlist
from src.models.cm_mobile import CmFeedback
from src.models.music import MusicOrder, MusicSubscription
from src.models.user import Membership, Organization, User, UserApp, WebAuthnCredential
from src.services import account_purge, cm_jobs, cm_waitlist_purge, email_service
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
                       **kw) -> User:
    """Compte inscrit depuis cm par e-mail, jamais confirmé, en liste d'attente, sans rien d'autre."""
    fields = dict(email=email, name=email.split("@")[0], hashed_password="x", is_active=True, email_verified=False,
                  auth_source="local", signup_app="cm", created_at=utcnow() - timedelta(days=days_ago))
    fields.update(kw)
    u = User(**fields)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm", status="waitlist", role="member"))
    if row:
        db.add(CmWaitlist(user_id=u.id, step=1, confirm_deadline=deadline))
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
