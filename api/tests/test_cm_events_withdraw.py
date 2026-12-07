"""Retrait d'une réservation du bus d'événements (cm_events.withdraw), sur une vraie base."""
import pytest
from sqlalchemy import select

from src.models.cm_events import CmEvent
from src.services import cm_events

SENT = "community.dm.sent"


async def _reserve(db, dedup, account_id=5, recipient="55"):
    await cm_events.emit(db, SENT, drawer=(None, None), subject=("instagram_account", account_id),
                         data={"platform": "instagram", "account_id": account_id, "recipient_id": recipient,
                               "rule_id": 1, "run_id": 2},
                         dedup=dedup)


async def _dedups(db) -> list:
    return [e.dedup for e in (await db.execute(select(CmEvent).order_by(CmEvent.id))).scalars()]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_withdraw_removes_only_that_row_without_commit(pg_session):
    db = pg_session
    await _reserve(db, "dm:5:a:sent")
    await _reserve(db, "dm:5:b:sent")
    await cm_events.emit(db, "content.test", drawer=(None, None), data={})
    await db.commit()

    await cm_events.withdraw(db, "dm:5:a:sent")
    assert await _dedups(db) == ["dm:5:b:sent", None]
    await db.rollback()
    assert await _dedups(db) == ["dm:5:a:sent", "dm:5:b:sent", None]

    await cm_events.withdraw(db, "dm:5:a:sent")
    await db.commit()
    assert await _dedups(db) == ["dm:5:b:sent", None]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_withdraw_unknown_key_changes_nothing(pg_session):
    db = pg_session
    await _reserve(db, "dm:5:a:sent")
    await db.commit()
    await cm_events.withdraw(db, "dm:5:absent:sent")
    await db.commit()
    assert await _dedups(db) == ["dm:5:a:sent"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_withdraw_reaches_a_reservation_still_queued(pg_session):
    """Réservation émise puis retirée avant tout flush : aucune ligne au commit."""
    db = pg_session
    await _reserve(db, "dm:5:a:sent")
    await cm_events.withdraw(db, "dm:5:a:sent")
    await db.commit()
    assert await _dedups(db) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_withdraw_refuses_an_empty_key(pg_session):
    db = pg_session
    await cm_events.emit(db, "content.test", drawer=(None, None), data={})
    await db.commit()
    for bad in (None, ""):
        with pytest.raises(ValueError):
            await cm_events.withdraw(db, bad)
    assert await _dedups(db) == [None]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erase_for_account_erases_reservations(pg_session):
    db = pg_session
    await _reserve(db, "dm:5:a:sent")
    await _reserve(db, "dm:6:a:sent", account_id=6)
    await db.commit()
    await cm_events.erase_for_account(db, "instagram", 5)
    await db.commit()
    assert await _dedups(db) == ["dm:6:a:sent"]
