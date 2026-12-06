"""Purge des comptes fermés (services/account_purge.py) : verrou par compte entre workers, budget de temps par passage
et reprise là où le passage précédent s'est arrêté, purge reprise après un échec, alertes de repli à l'adresse RGPD,
journal sans donnée personnelle. DB réelle."""
import logging
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from purge_helpers import BUNDLE, close_user, exists, make_user, rows_citing, tiktok_account
from purge_helpers import files, fresh_pass, remote, sent  # noqa: F401 — fixtures pytest
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity
from src.models.bot import Bot
from src.models.tiktok import TikTokAccount
from src.models.user import Membership, Organization, User
from src.services import account_purge
from src.services import tiktok_service as tt
from src.services.crypto import encrypt_secret


# ------------------------------------------------------------------ échecs et reprise ---


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_member_added_after_closure_blocks_the_purge_without_erasing_anything(pg_session, remote, sent, files,
                                                                                   caplog):
    db = pg_session
    lea, omar = await make_user(db, "lea@test.dev"), await make_user(db, "omar@test.dev")
    solo = Organization(name="Solo", owner_user_id=lea.id)
    db.add(solo)
    await db.flush()
    db.add_all([Membership(user_id=lea.id, organization_id=solo.id, role="admin", permissions={}),
                Bot(name="Bot d'équipe", organization_id=solo.id),
                TikTokAccount(organization_id=solo.id, connected_by_user_id=lea.id, open_id="oid-solo",
                              display_name="solo", scopes=tt.SCOPES, access_token_enc=encrypt_secret("a"),
                              refresh_token_enc=encrypt_secret("r"),
                              access_token_expires_at=utcnow() + timedelta(hours=1))])
    await db.commit()
    lea_id, solo_id = lea.id, solo.id
    await close_user(db, lea, days_ago=4.9)
    db.add(Membership(user_id=omar.id, organization_id=solo_id, role="member", permissions={}))
    await db.commit()

    with caplog.at_level(logging.INFO, logger=account_purge.__name__):
        assert await account_purge.purge_due(db) == 0
    assert sent == []
    [blocked] = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert blocked.levelno == logging.WARNING and blocked.exc_info is None
    assert blocked.getMessage() == (f"Purge du compte {lea_id} bloquée : équipe dont la personne est propriétaire "
                                    "avec d'autres membres")
    await db.execute(update(User).where(User.id == lea_id).values(deletion_requested_at=utcnow() - timedelta(days=5.1)))
    await db.commit()
    assert await account_purge.purge_due(db) == 0

    assert await exists(db, lea_id)
    assert remote.log == []
    assert (await db.execute(select(func.count()).select_from(TikTokAccount))).scalar_one() == 1
    assert (await db.execute(select(Bot.name))).scalars().all() == ["Bot d'équipe"]
    assert len(sent) == 1 and f"Compte : {lea_id}\n" in sent[0]["body"]
    assert "équipe dont la personne est propriétaire avec d'autres membres" in sent[0]["body"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_resumes_after_a_failure_once_the_network_accounts_are_erased(pg_session, remote, sent, files,
                                                                                monkeypatch):
    db = pg_session
    lea = await make_user(db, "lea@test.dev")
    db.add_all([tiktok_account(lea.id, "oid-1", "acc-1", "rft-1", timedelta(hours=1)),
                tiktok_account(lea.id, "oid-2", "acc-2", "rft-2", timedelta(hours=1)),
                Bot(name="Perso", owner_user_id=lea.id)])
    await db.commit()
    lea_id = lea.id
    await close_user(db, lea)
    real = account_purge._delete_rows

    async def broken(db_, user_id, email, org_ids):
        raise RuntimeError("panne")

    monkeypatch.setattr(account_purge, "_delete_rows", broken)
    assert await account_purge.purge_due(db) == 0
    assert await exists(db, lea_id)
    assert (await db.execute(select(func.count()).select_from(TikTokAccount))).scalar_one() == 0
    assert (await db.execute(select(Bot.name))).scalars().all() == ["Perso"]
    assert sorted(remote.log) == [("tiktok", "acc-1|False"), ("tiktok", "acc-2|False")]

    monkeypatch.setattr(account_purge, "_delete_rows", real)
    assert await account_purge.purge_due(db) == 1
    assert not await exists(db, lea_id)
    assert await rows_citing(db, lea_id) == {}
    assert len(remote.log) == 2
    assert sent == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_accounts_stuck_at_the_head_never_starve_the_others(pg_session, remote, sent, files):
    db = pg_session
    remote.apple_ok = False
    now = utcnow()
    for i in range(account_purge.BATCH + 1):
        stuck = User(email=f"bloque{i}@test.dev", name="b", hashed_password="x", is_active=False,
                     deletion_requested_at=now - timedelta(days=2, minutes=i))
        db.add(stuck)
        await db.flush()
        db.add(AppleIdentity(user_id=stuck.id, sub=f"s-{i}", email=stuck.email, is_private_email=False,
                             client_id=BUNDLE, refresh_token=encrypt_secret(f"rt-{i}")))
    normal = User(email="normal@test.dev", name="n", hashed_password="x", is_active=False,
                  deletion_requested_at=now - timedelta(hours=1))
    db.add(normal)
    await db.commit()
    normal_id = normal.id

    assert await account_purge.purge_due(db) == 1
    assert not await exists(db, normal_id)
    assert (await db.execute(select(func.count()).select_from(User))).scalar_one() == account_purge.BATCH + 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_pass_out_of_time_is_resumed_where_it_stopped(pg_session, remote, sent, files, monkeypatch):
    db = pg_session
    ana, ben = await make_user(db, "ana@test.dev"), await make_user(db, "ben@test.dev")
    await db.commit()
    ana_id, ben_id = ana.id, ben.id
    await close_user(db, ana)
    await close_user(db, ben)
    ticks = iter(range(1, 100))
    monkeypatch.setattr(account_purge, "time", SimpleNamespace(monotonic=lambda: next(ticks)))

    assert await account_purge.purge_due(db, budget=1.5) == 1
    assert not await exists(db, ana_id) and await exists(db, ben_id)
    assert account_purge._resume_after == ana_id
    assert await account_purge.purge_due(db, budget=1.5) == 1
    assert not await exists(db, ben_id)
    assert account_purge._resume_after == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_an_account_locked_by_another_worker_is_left_to_it(pg_session, pg_engine, remote, sent, files):
    db = pg_session
    lea = await make_user(db, "lea@test.dev")
    await db.commit()
    lea_id = lea.id
    await close_user(db, lea)
    async with pg_engine.connect() as other_worker:
        await other_worker.execute(text("SELECT pg_advisory_xact_lock(:k, :id)"),
                                   {"k": account_purge.LOCK_CLASS, "id": lea_id})
        assert await account_purge.purge_user(db, lea_id) == "busy"
        assert await exists(db, lea_id)
    assert await account_purge.purge_user(db, lea_id) == "purged"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failure_alert_date_is_claimed_once_and_given_back_if_the_mail_fails(pg_session, monkeypatch):
    db = pg_session
    dan = await make_user(db, "dan@test.dev")
    await db.commit()
    dan_id = dan.id
    await close_user(db, dan, days_ago=5.5)
    outcomes = [False, True]
    mails = []

    async def send(to, subject, body, **kw):
        mails.append(body)
        return outcomes.pop(0)

    monkeypatch.setattr(account_purge, "send_email", send)

    async def alerted():
        return (await db.execute(select(User.deletion_alerted_at).where(User.id == dan_id)
                                 .execution_options(populate_existing=True))).scalar_one()

    now = utcnow()
    await account_purge._on_failure(db, dan_id, "RuntimeError", now)
    assert len(mails) == 1 and await alerted() is None

    await account_purge._on_failure(db, dan_id, "RuntimeError", now)
    assert len(mails) == 2 and await alerted() == now
    await account_purge._on_failure(db, dan_id, "RuntimeError", now + timedelta(minutes=1))
    assert len(mails) == 2 and await alerted() == now


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_still_failing_from_the_fifth_day_alerts_at_most_once_a_day(pg_session, remote, sent, files,
                                                                                monkeypatch):
    db = pg_session
    dan, eva = await make_user(db, "dan@test.dev"), await make_user(db, "eva@test.dev")
    await db.commit()
    dan_id, eva_id = dan.id, eva.id
    await close_user(db, dan, days_ago=5.1)
    await close_user(db, eva, days_ago=4.9)

    async def broken(db_, user_id, email, org_ids):
        raise RuntimeError("panne")

    monkeypatch.setattr(account_purge, "_delete_rows", broken)
    assert await account_purge.purge_due(db) == 0
    assert len(sent) == 1 and f"Compte : {dan_id}\n" in sent[0]["body"] and "RuntimeError" in sent[0]["body"]
    alerted = (await db.execute(select(User.deletion_alerted_at).where(User.id == dan_id))).scalar_one()
    assert alerted is not None

    assert await account_purge.purge_due(db) == 0
    assert len(sent) == 1

    await db.execute(update(User).where(User.id == dan_id).values(deletion_alerted_at=utcnow() - timedelta(hours=25)))
    await db.commit()
    assert await account_purge.purge_due(db) == 0
    assert len(sent) == 2 and f"Compte : {dan_id}\n" in sent[1]["body"]
    assert all(f"Compte : {eva_id}\n" not in m["body"] for m in sent)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_pass_resumed_past_the_head_comes_back_to_the_first_accounts(pg_session, remote, sent, files,
                                                                            monkeypatch):
    db = pg_session
    ana, ben, cy = (await make_user(db, "ana@test.dev"), await make_user(db, "ben@test.dev"),
                    await make_user(db, "cy@test.dev"))
    await db.commit()
    ids = [ana.id, ben.id, cy.id]
    for u in (ana, ben, cy):
        await close_user(db, u)
    seen = []
    real = account_purge.purge_user

    async def spy(db_, user_id, now=None):
        seen.append(user_id)
        return await real(db_, user_id, now)

    monkeypatch.setattr(account_purge, "purge_user", spy)
    monkeypatch.setattr(account_purge, "_resume_after", ids[1])

    assert await account_purge.purge_due(db) == 3
    assert seen == [ids[2], ids[0], ids[1]]
    assert account_purge._resume_after == 0
    for user_id in ids:
        assert not await exists(db, user_id)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sql_failure_is_logged_with_its_class_and_trace_but_never_the_address(pg_session, remote, sent, files,
                                                                                   monkeypatch, caplog):
    db = pg_session
    lea = await make_user(db, "lea.secret@test.dev")
    await db.commit()
    lea_id = lea.id
    await close_user(db, lea, days_ago=5.5)

    async def broken(db_, user_id, email, org_ids):
        raise IntegrityError("DELETE FROM invitations WHERE lower(invitations.email) = $1", (email,),
                             Exception(f"Key (email)=({email}) is still referenced"))

    monkeypatch.setattr(account_purge, "_delete_rows", broken)
    with caplog.at_level(logging.INFO, logger=account_purge.__name__):
        assert await account_purge.purge_due(db) == 0

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and errors[0].exc_info is None
    message = errors[0].getMessage()
    assert f"compte {lea_id} " in message and "IntegrityError" in message and "account_purge.py" in message
    assert "lea.secret" not in caplog.text
    assert len(sent) == 1 and "IntegrityError" in sent[0]["body"] and "lea.secret" not in sent[0]["body"]
