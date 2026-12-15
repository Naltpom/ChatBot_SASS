"""Déclencheur `community.dm.received` (services/bricks/community_triggers.py) : contrôle de la brique, plateformes
tirées du registre, filtres, tiroir et comptes visibles, sorties sans le texte, heure du message, essai sur 7 jours."""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from chain_helpers import block, make_rule, make_user
from src.core.time import utcnow
from src.models.cm import CmGroup, CmGroupAccount, InstagramAccount
from src.models.cm_events import CmEvent
from src.services import cm_bricks, cm_events, ig_live
from src.cm.apps.chain import trial as cm_chain_trial
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.services.bricks import community_triggers
from src.services.bricks.content_sources import account_value
from src.services.cm_bricks_check import check

cm_bricks.discover()

KEY = "community.dm.received"
IG_ID = "17841400000000001"
SENDER = "26000000000000042"
PRIVATE_TEXT = "mon numéro est le 06 00 00 00 00"
YT = 41


def _brick() -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == KEY)


def _same_session(monkeypatch, db):
    @asynccontextmanager
    async def same_session():
        yield db
    monkeypatch.setattr(ig_live, "AsyncSessionLocal", same_session)


def _sent_at(minutes_ago: int) -> datetime:
    return (utcnow() - timedelta(minutes=minutes_ago)).replace(microsecond=0)


def _received(mid: str, at: datetime, ig_id: str = IG_ID) -> list[dict]:
    return [{"ig_id": ig_id, "mid": mid, "text": PRIVATE_TEXT, "sender_id": SENDER, "at": at.isoformat()}]


async def _ig(db, owner, ig_user_id: str = IG_ID) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id, mode="api", ig_user_id=ig_user_id, username=f"ig.{ig_user_id}")
    db.add(acc)
    await db.flush()
    return acc


async def _rows(db) -> list[CmEvent]:
    return list((await db.execute(select(CmEvent).where(CmEvent.key == KEY).order_by(CmEvent.id))).scalars())


async def _ctx(db, owner) -> cm_bricks.RunContext:
    tenant = await cm_tenant.tenant(db, owner, None)
    return cm_bricks.RunContext(db=db, tenant=tenant, owner=owner, rule_id=None, run_id=None, vars={})


def _event(owner, platform: str, account_id: int, **data) -> cm_bricks.Emitted:
    return cm_bricks.Emitted(key=KEY, drawer=(None, owner.id), subject=("instagram_account", account_id),
                             data={"platform": platform, "account_id": account_id, "sender_id": SENDER, **data})


def test_brick_is_valid_usable_outbox_without_subject():
    brick = _brick()
    assert check(brick) == []
    assert brick.kind == "trigger" and brick.version == 1 and brick.provider == "community"
    assert brick.needs == () and isinstance(brick.source, cm_bricks.Outbox) and cm_bricks.usable(brick)
    assert brick.outputs == {"dm.platform": "platform", "dm.account": "account", "dm.sender_id": "text",
                             "dm.received_at": "datetime"}
    props = brick.params["properties"]
    assert set(props) == {"platforms", "accounts", "groups"} and not brick.params.get("required")
    assert props["accounts"]["items"] == {"type": "string", "x-source": "accounts", "x-filter": "platforms"}
    assert props["groups"]["x-source"] == "groups"


def test_platforms_are_those_that_send_by_person_id():
    senders = [a.name for a in platforms.ALL if a.supports_dm_by_id]
    assert senders == ["instagram"]
    assert _brick().params["properties"]["platforms"]["items"]["enum"] == senders
    others = tuple(a for a in platforms.ALL if not a.supports_dm_by_id)
    keys = {b.key for b in community_triggers._made(others)}
    assert KEY not in keys and "community.comment.received" in keys


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_filters_accounts_groups_platforms_drawer_and_visibility(pg_session):
    db = pg_session
    u, other = await make_user(db, "a@t.dev"), await make_user(db, "b@t.dev")
    ig, ig2 = await _ig(db, u), await _ig(db, u, "17841400000000002")
    g = CmGroup(owner_user_id=u.id, name="Ghost Hands")
    db.add(g)
    await db.flush()
    db.add(CmGroupAccount(group_id=g.id, platform="instagram", account_id=ig.id))
    await db.commit()
    evaluate, ctx = _brick().evaluate, await _ctx(db, u)
    ev, ev2, ev_yt = _event(u, "instagram", ig.id), _event(u, "instagram", ig2.id), _event(u, "youtube", YT)

    assert await evaluate(ctx, {}, ev) and await evaluate(ctx, {}, ev2)
    assert not await evaluate(ctx, {}, ev_yt)
    assert await evaluate(ctx, {"platforms": ["instagram"]}, ev)
    assert not await evaluate(ctx, {"platforms": ["youtube"]}, ev)
    assert await evaluate(ctx, {"accounts": [account_value("instagram", ig.id)]}, ev)
    assert not await evaluate(ctx, {"accounts": [account_value("instagram", ig.id)]}, ev2)
    assert await evaluate(ctx, {"groups": [g.id]}, ev)
    assert not await evaluate(ctx, {"groups": [g.id]}, ev2)

    assert not await evaluate(await _ctx(db, other), {}, ev)
    ctx.tenant.allowed = {("instagram", ig2.id)}
    assert not await evaluate(ctx, {}, ev) and await evaluate(ctx, {}, ev2)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_received_message_gives_outputs_without_text(pg_session, monkeypatch):
    db = pg_session
    _same_session(monkeypatch, db)
    u = await make_user(db, "a@t.dev")
    ig = await _ig(db, u)
    await db.commit()
    at = _sent_at(2)
    await ig_live.record_dm_received(_received("mid-1", at))
    (row,) = await _rows(db)
    event = cm_bricks.Emitted.from_row(row)
    brick, ctx = _brick(), await _ctx(db, u)

    assert await brick.evaluate(ctx, {"accounts": [account_value("instagram", ig.id)]}, event)
    got = await brick.run(ctx, {}, event)
    assert got == {"dm.platform": "instagram", "dm.account": f"instagram:{ig.id}", "dm.sender_id": SENDER,
                   "dm.received_at": at.isoformat() + "Z"}
    assert PRIVATE_TEXT not in repr(got) and PRIVATE_TEXT not in repr(row.data)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_event_without_at_falls_back_on_row_time(pg_session):
    db = pg_session
    u = await make_user(db, "a@t.dev")
    ig = await _ig(db, u)
    await cm_events.emit(db, KEY, drawer=ig, subject=("instagram_account", ig.id), dedup=f"dm:{ig.id}:abc:received",
                         data={"platform": "instagram", "account_id": ig.id, "sender_id": SENDER, "mid": "m"})
    await db.commit()
    (row,) = await _rows(db)
    written = _sent_at(30)
    row.occurred_at = written
    await db.commit()
    brick, ctx = _brick(), await _ctx(db, u)

    assert (await brick.run(ctx, {}, cm_bricks.Emitted.from_row(row)))["dm.received_at"] == written.isoformat() + "Z"
    unreadable = cm_bricks.Emitted.from_row(row)
    unreadable.data["at"] = "hier"
    assert (await brick.run(ctx, {}, unreadable))["dm.received_at"] == written.isoformat() + "Z"
    other = await make_user(db, "b@t.dev")
    assert (await brick.run(await _ctx(db, other), {}, cm_bricks.Emitted.from_row(row)))["dm.received_at"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_on_seven_days_replays_messages(pg_session, monkeypatch):
    db = pg_session
    _same_session(monkeypatch, db)
    u, other = await make_user(db, "a@t.dev"), await make_user(db, "b@t.dev")
    ig = await _ig(db, u)
    await _ig(db, u, "17841400000000002")
    await _ig(db, other, "17841400000000003")
    await db.commit()
    await ig_live.record_dm_received(_received("mid-1", _sent_at(60)))
    await ig_live.record_dm_received(_received("mid-2", _sent_at(5)))
    await ig_live.record_dm_received(_received("mid-3", _sent_at(3), "17841400000000002"))
    await ig_live.record_dm_received(_received("mid-4", _sent_at(1), "17841400000000003"))
    rule = await make_rule(db, u, block(KEY, accounts=[account_value("instagram", ig.id)]),
                           [block("chain.notify.me", text="Message de {{trigger.dm.sender_id}}")])
    tenant = await cm_tenant.tenant(db, u, None)

    result = await cm_chain_trial.trial(db, u, tenant, rule.id)
    assert result["count"] == 2
    assert {x["trigger"]["dm.account"] for x in result["examples"]} == {f"instagram:{ig.id}"}
    assert all(x["trigger"]["dm.sender_id"] == SENDER for x in result["examples"])
    assert PRIVATE_TEXT not in repr(result)
