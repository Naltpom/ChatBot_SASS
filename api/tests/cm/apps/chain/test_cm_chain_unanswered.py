"""Commentaires sans réponse depuis X h (cm/apps/community/inbox/waiting.py) et leur déclencheur Poll
`community.comment.unanswered` (services/bricks/community_triggers.py) : paliers, commentaires écartés, arrivée
tardive, une seule notification par palier, essai sur 7 jours. Vraie base jetable."""
import asyncio
import itertools
import re
from datetime import timedelta
from typing import get_args, get_type_hints

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import block, make_rule, make_user
from src.core.time import utcnow
from src.models.cm import CmComment, InstagramAccount
from src.models.cm_chain import CmChainRun
from src.models.cm_events import CmEvent
from src.cm.apps.community.inbox import router as inbox_router
from src.models.cm_admin import CmFeatureDefault
from src.services import cm_bricks
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import trial as cm_chain_trial
from src.cm.apps.community.flags import service as cm_flags
from src.cm.core import push as cm_push
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.cm.apps.community.inbox import waiting
from src.services.bricks.content_sources import account_value
from src.services.cm_bricks_check import check

cm_bricks.discover()

KEY = "community.comment.unanswered"
OWN_ID = "17841400000000001"
_ids = itertools.count(1)


def _brick() -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == KEY)


@pytest.fixture
def notified(monkeypatch):
    calls = []

    async def fake(db, user_id, key, **kw):
        calls.append(user_id)
        return 0
    monkeypatch.setattr(cm_push, "notify_person", fake)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    return calls


async def _owner(db, email: str):
    u = await make_user(db, email)
    if await db.get(CmFeatureDefault, "flags") is None:
        db.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))
    acc = InstagramAccount(owner_user_id=u.id, mode="api", username=f"ghost.{u.id}", ig_user_id=f"{OWN_ID}{u.id}")
    db.add(acc)
    await db.flush()
    return u, acc


async def _comment(db, acc, published_ago: timedelta, arrived_ago=None, **kw) -> CmComment:
    """Commentaire `new` publié il y a `published_ago`, arrivé dans cm il y a `arrived_ago` (même instant par
    défaut)."""
    now = utcnow()
    fields = {"author": "alice", "author_id": "a1", "text": "c'est quoi le prix ?", "status": "new",
              "published_at": now - published_ago, **kw}
    c = CmComment(owner_user_id=acc.owner_user_id, platform="instagram", account_id=acc.id,
                  external_id=f"x{next(_ids)}", created_at=now - (arrived_ago or published_ago),
                  updated_at=now, **fields)
    db.add(c)
    await db.flush()
    return c


async def _events(db, since_ago: timedelta, until_ago=timedelta(0)) -> list[cm_bricks.Emitted]:
    now = utcnow()
    return await waiting.unanswered_events(db, now - since_ago, now - until_ago)


TWO_HOURS = timedelta(hours=2, minutes=2)
WINDOW = timedelta(minutes=15)


def test_thread_search_covers_every_comment_status():
    documented = re.search(r"status : ([a-z_ |]+)\.", CmComment.__doc__).group(1)
    in_model = {s.strip() for s in documented.split("|")}
    in_inbox_filter = set(get_args(get_type_hints(inbox_router.list_comments)["status_"])) - {"todo", "all"}
    assert set(waiting.STATUSES) == in_model == in_inbox_filter


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_brick_is_a_five_minute_poll_with_hours_and_waiting_output(pg_session):
    brick = _brick()
    assert check(brick) == [] and cm_bricks.usable(brick)
    assert brick.provider == "community" and brick.needs == ("comment",) and brick.feature is None
    assert isinstance(brick.source, cm_bricks.Poll) and brick.source.every == timedelta(minutes=5)
    assert brick.source.fn is waiting.unanswered_events and brick.history is waiting.unanswered_events
    props = brick.params["properties"]
    assert brick.params["required"] == ["hours"] and props["hours"]["enum"] == [1, 2, 6, 24, 72]
    assert props["platforms"]["items"]["enum"] == [a.name for a in platforms.ALL if a.has_inbox]
    assert "tiktok" not in props["platforms"]["items"]["enum"]
    assert brick.outputs["comment.waiting_hours"] == "number" and brick.outputs["comment.id"] == "comment"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_event_of_a_waiting_comment_filters_and_variables(pg_session):
    db = pg_session
    u, acc = await _owner(db, "a@t.dev")
    c = await _comment(db, acc, TWO_HOURS)
    await db.commit()
    (event,) = await _events(db, WINDOW)
    assert event.key == KEY and event.drawer == (None, u.id) and event.subject == ("comment", c.id)
    assert event.dedup == f"comment:{c.id}:unanswered:2"
    assert {k: event.data[k] for k in ("platform", "account_id", "hours")} == \
        {"platform": "instagram", "account_id": acc.id, "hours": 2}

    brick = _brick()
    ctx = cm_bricks.RunContext(db=db, tenant=await cm_tenant.tenant(db, u, None), owner=u, rule_id=None,
                               run_id=None, vars={"trigger": {}})
    assert await brick.evaluate(ctx, {"hours": 2}, event)
    assert not await brick.evaluate(ctx, {"hours": 1}, event)
    assert not await brick.evaluate(ctx, {"hours": 2, "platforms": ["youtube"]}, event)
    assert await brick.evaluate(ctx, {"hours": 2, "accounts": [account_value("instagram", acc.id)]}, event)
    out = await brick.run(ctx, {"hours": 2}, event)
    assert out["comment.waiting_hours"] == 2 and out["comment.id"] == c.id and out["comment.author"] == "alice"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_each_step_once_in_its_window(pg_session):
    db = pg_session
    _, acc = await _owner(db, "a@t.dev")
    c = await _comment(db, acc, timedelta(hours=80))
    await db.commit()
    events = await _events(db, timedelta(hours=81))
    assert [(e.data["hours"], e.dedup) for e in events] == \
        [(h, f"comment:{c.id}:unanswered:{h}") for h in waiting.UNANSWERED_HOURS]
    assert await _events(db, timedelta(hours=5), timedelta(hours=3)) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_answered_handled_own_or_old_comments_give_nothing(pg_session, monkeypatch):
    db = pg_session
    u, acc = await _owner(db, "a@t.dev")
    own = acc.ig_user_id
    kept = [await _comment(db, acc, TWO_HOURS),
            await _comment(db, acc, TWO_HOURS, agent_action="skipped", agent_processed_by="routine",
                           agent_processed_at=utcnow())]
    stranger_reply = await _comment(db, acc, TWO_HOURS)
    await _comment(db, acc, timedelta(minutes=30), author="bob", author_id="b1",
                   parent_external_id=stranger_reply.external_id)
    kept.append(stranger_reply)
    replied_in_cm = await _comment(db, acc, TWO_HOURS, reply_text="Merci !", replied_at=utcnow())
    replied_on_platform = await _comment(db, acc, TWO_HOURS)
    await _comment(db, acc, timedelta(hours=1), author=acc.username, author_id=own, status="ignored",
                   parent_external_id=replied_on_platform.external_id)
    await _comment(db, acc, TWO_HOURS, status="ignored")
    await _comment(db, acc, TWO_HOURS, status="hidden")
    await _comment(db, acc, TWO_HOURS, pending_action={"type": "reply", "text": "Merci", "via": "service"})
    await _comment(db, acc, TWO_HOURS, agent_action="replied", agent_processed_by="routine",
                   agent_processed_at=utcnow())
    await _comment(db, acc, TWO_HOURS, author="someone", author_id=own)
    await _comment(db, acc, timedelta(days=waiting.FRESH_DAYS, hours=1), arrived_ago=TWO_HOURS)
    await db.commit()
    assert replied_in_cm.status == "new"

    calls = []
    real = cm_flags.own_identities

    async def counted(db_, drawer):
        calls.append(drawer)
        return await real(db_, drawer)
    monkeypatch.setattr(cm_flags, "own_identities", counted)
    events = await _events(db, WINDOW)
    assert sorted(e.subject[1] for e in events) == sorted(c.id for c in kept)
    assert calls == [(u.id, None)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_late_comment_waits_from_its_arrival(pg_session):
    db = pg_session
    _, acc = await _owner(db, "a@t.dev")
    arrived = timedelta(hours=2, minutes=1)
    c = await _comment(db, acc, arrived + timedelta(hours=3), arrived_ago=arrived)
    await db.commit()
    assert await _events(db, arrived + timedelta(minutes=30), arrived - timedelta(minutes=30)) == []
    assert await _events(db, arrived + timedelta(hours=2), arrived + timedelta(hours=1)) == []
    (event,) = await _events(db, WINDOW)
    assert event.data["hours"] == 2 and event.data["at"] == (c.created_at + timedelta(hours=2)).isoformat() + "Z"
    (first,) = await _events(db, timedelta(hours=1, minutes=5), timedelta(minutes=55))
    assert first.data["hours"] == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comments_of_each_drawer_go_to_their_drawer(pg_session):
    db = pg_session
    u, acc = await _owner(db, "a@t.dev")
    v, other = await _owner(db, "b@t.dev")
    mine, theirs = await _comment(db, acc, TWO_HOURS), await _comment(db, other, TWO_HOURS, author_id=acc.ig_user_id)
    await db.commit()
    events = {e.subject[1]: e.drawer for e in await _events(db, WINDOW)}
    assert events == {mine.id: (None, u.id), theirs.id: (None, v.id)}


async def _question_rule(db):
    u, acc = await _owner(db, "a@t.dev")
    question = await _comment(db, acc, TWO_HOURS)
    await _comment(db, acc, TWO_HOURS, text="bravo")
    await cm_flags.set_flags(db, question, [{"key": "question"}], source="human", client=None, user_id=u.id)
    await db.commit()
    rule = await make_rule(db, u, block(KEY, hours=2), [block("chain.notify.me", text="Question sans réponse")],
                           conditions=[block("community.comment.has_flag", flags=["question"])])
    return u, question, rule


async def _rewind_poll(db, minutes: int) -> None:
    await cm_chain_engine._set_cursor(db, cm_chain_engine.POLL_CURSOR.format(KEY),
                                      utcnow() - timedelta(minutes=minutes))
    await db.commit()


async def _succeeded(db, rule_id: int) -> int:
    return (await db.execute(select(func.count()).select_from(CmChainRun).where(
        CmChainRun.rule_id == rule_id, CmChainRun.status == "succeeded"))).scalar_one()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_notifies_once_whatever_the_ticks(pg_engine, pg_session, notified):
    db = pg_session
    u, question, rule = await _question_rule(db)

    await cm_chain_engine.tick(db)
    assert notified == [u.id] and await _succeeded(db, rule.id) == 1
    await cm_chain_engine.tick(db)
    await _rewind_poll(db, 6)
    await cm_chain_engine.tick(db)
    await _rewind_poll(db, 6)
    sessions = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with sessions() as one, sessions() as two:
        await asyncio.gather(cm_chain_engine.tick(one), cm_chain_engine.tick(two))
    await cm_chain_engine.tick(db)

    assert notified == [u.id] and await _succeeded(db, rule.id) == 1
    dedups = (await db.execute(select(CmEvent.dedup).where(CmEvent.key == KEY))).scalars().all()
    assert sorted(dedups).count(f"comment:{question.id}:unanswered:2") == 1 and len(dedups) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_stays_silent_when_answered_before_the_step(pg_session, notified):
    db = pg_session
    _, question, rule = await _question_rule(db)
    question.status = "replied"
    await db.commit()
    await cm_chain_engine.tick(db)
    assert notified == [] and await _succeeded(db, rule.id) == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_over_seven_days_counts_and_shows_examples_without_notifying(pg_session, notified):
    db = pg_session
    u, acc = await _owner(db, "a@t.dev")
    questions = [await _comment(db, acc, timedelta(days=d), text=f"question {d}") for d in (2, 4)]
    await _comment(db, acc, timedelta(days=3), text="bravo")
    for c in questions:
        await cm_flags.set_flags(db, c, [{"key": "question"}], source="human", client=None, user_id=u.id)
    await db.commit()
    rule = await make_rule(db, u, block(KEY, hours=6), [block("chain.notify.me", text="Question sans réponse")],
                           conditions=[block("community.comment.has_flag", flags=["question"])])
    events_before = (await db.execute(select(func.count()).select_from(CmEvent))).scalar_one()

    result = await cm_chain_trial.trial(db, u, await cm_tenant.tenant(db, u, None), rule.id)

    assert result["count"] == 2 and len(result["examples"]) == 2
    latest = result["examples"][0]
    assert latest["trigger"]["comment.waiting_hours"] == 6 and latest["trigger"]["comment.author"] == "alice"
    assert latest["trigger"]["comment.text"] == "question 2"
    assert latest["at"] == (questions[0].created_at + timedelta(hours=6)).isoformat() + "Z"
    assert [s["key"] for s in latest["steps"]] == ["chain.notify.me"] and latest["steps"][0]["status"] == "ok"
    assert notified == []
    assert (await db.execute(select(func.count()).select_from(CmEvent))).scalar_one() == events_before
    assert await _succeeded(db, rule.id) == 0
