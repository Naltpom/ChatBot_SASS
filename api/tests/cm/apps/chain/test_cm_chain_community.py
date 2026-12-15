"""Déclencheurs et conditions de Community (services/bricks/community_triggers.py, community_conditions.py) :
contrôle des briques, filtres, variables relues sur le commentaire, conditions sur le texte et les étiquettes."""
import itertools
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmComment, CmGroup, CmGroupAccount, CmKeywordRule, InstagramAccount
from src.models.cm_events import CmEvent
from src.models.user import User
from src.services import cm_bricks
from src.cm.apps.community.flags import service as cm_flags
from src.cm.apps.community.inbox import service as cm_inbox
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.services.bricks.content_sources import account_value
from src.services.cm_bricks_check import check

cm_bricks.discover()

TRIGGERS = ("community.comment.received", "community.comment.flagged", "community.keyword.sent")
CONDITIONS = ("community.comment.contains", "community.comment.has_flag")
YT = 41
_ids = itertools.count(1)


def _brick(key: str) -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == key)


def test_bricks_are_registered_valid_and_usable():
    for key in TRIGGERS + CONDITIONS:
        brick = _brick(key)
        assert check(brick) == [], key
        assert brick.provider == "community" and brick.needs == ("comment",), key
        assert cm_bricks.usable(brick), key
    for key in TRIGGERS:
        assert isinstance(_brick(key).source, cm_bricks.Outbox), key
    assert _brick("community.comment.flagged").feature == "flags"
    assert _brick("community.comment.has_flag").feature == "flags"
    assert _brick("community.comment.received").feature is None


def test_platform_filter_offers_inbox_platforms_never_tiktok():
    inbox = [a.name for a in platforms.ALL if a.has_inbox]
    for key in TRIGGERS:
        props = _brick(key).params["properties"]
        assert props["platforms"]["items"]["enum"] == inbox and "tiktok" not in inbox, key
        assert props["accounts"]["items"] == {"type": "string", "x-source": "accounts", "x-filter": "platforms"}, key
        assert props["groups"]["items"]["type"] == "integer" and props["groups"]["x-source"] == "groups", key
        assert not _brick(key).params.get("required"), key


def test_comment_outputs_are_shared():
    common = {"comment.id": "comment", "comment.text": "text", "comment.author": "text",
              "comment.author_id": "text", "comment.platform": "platform", "comment.account": "account",
              "comment.published_at": "datetime", "comment.is_reply": "bool", "video.title": "text",
              "video.url": "url"}
    assert _brick("community.comment.received").outputs == common
    assert _brick("community.comment.flagged").outputs == {**common, "flags": "json", "flag.source": "text"}
    assert _brick("community.keyword.sent").outputs == {**common, "keyword.rule_id": "integer"}
    flagged = _brick("community.comment.flagged").params["properties"]
    assert flagged["flags"]["x-source"] == "community.flags"
    assert flagged["sources"]["items"]["enum"] == ["human", "ai", "rule"]
    assert _brick("community.keyword.sent").params["properties"]["keyword_rule"]["x-source"] == \
        "community.keyword_rules"


async def _user(db, email: str) -> User:
    u = User(email=email, name=email.split("@")[0], hashed_password="x", is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    return u


async def _ig(db, owner: User) -> InstagramAccount:
    acc = InstagramAccount(owner_user_id=owner.id, mode="routine", username=f"ig.{owner.id}")
    db.add(acc)
    await db.flush()
    return acc


async def _comment(db, owner: User, platform: str, account_id: int, text: str = "c'est quoi le prix ?",
                   **kw) -> CmComment:
    c = CmComment(owner_user_id=owner.id, platform=platform, account_id=account_id, external_id=f"x{next(_ids)}",
                  author="alice", author_id="a1", text=text, status="new", video_title="Clair de lune",
                  video_url="https://example.test/v", published_at=utcnow() - timedelta(minutes=5), **kw)
    db.add(c)
    await db.flush()
    return c


async def _ctx(db, owner: User, **trigger) -> cm_bricks.RunContext:
    tenant = await cm_tenant.tenant(db, owner, None)
    return cm_bricks.RunContext(db=db, tenant=tenant, owner=owner, rule_id=None, run_id=None,
                                vars={"trigger": trigger})


def _event(key: str, owner: User, c: CmComment, **data) -> cm_bricks.Emitted:
    return cm_bricks.Emitted(key=key, drawer=(None, owner.id), subject=("comment", c.id),
                             data={"platform": c.platform, "account_id": c.account_id, **data})


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_received_filters_platforms_accounts_groups_and_drawer(pg_session):
    db = pg_session
    u, other = await _user(db, "a@t.dev"), await _user(db, "b@t.dev")
    ig = await _ig(db, u)
    c_ig, c_yt = await _comment(db, u, "instagram", ig.id), await _comment(db, u, "youtube", YT)
    c_tt = await _comment(db, u, "tiktok", 7)
    g = CmGroup(owner_user_id=u.id, name="Ghost Hands")
    db.add(g)
    await db.flush()
    db.add(CmGroupAccount(group_id=g.id, platform="instagram", account_id=ig.id))
    await db.commit()
    key = "community.comment.received"
    evaluate, ctx = _brick(key).evaluate, await _ctx(db, u)
    ev_ig, ev_yt, ev_tt = _event(key, u, c_ig), _event(key, u, c_yt), _event(key, u, c_tt)

    assert await evaluate(ctx, {}, ev_ig) and await evaluate(ctx, {}, ev_yt)
    assert not await evaluate(ctx, {}, ev_tt)
    assert not await evaluate(await _ctx(db, other), {}, ev_ig)
    assert await evaluate(ctx, {"platforms": ["youtube"]}, ev_yt)
    assert not await evaluate(ctx, {"platforms": ["youtube"]}, ev_ig)
    assert await evaluate(ctx, {"accounts": [account_value("instagram", ig.id)]}, ev_ig)
    assert not await evaluate(ctx, {"accounts": [account_value("instagram", ig.id)]}, ev_yt)
    assert await evaluate(ctx, {"groups": [g.id]}, ev_ig)
    assert not await evaluate(ctx, {"groups": [g.id]}, ev_yt)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_received_event_of_upsert_gives_comment_variables(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    when = utcnow() - timedelta(minutes=3)
    c = await cm_inbox.upsert(db, ig, "instagram", {"id": "c1", "text": "prix ?", "username": "alice",
                                                     "from": {"id": "a1"}, "timestamp": when.isoformat() + "Z"},
                              media_id="m1", title="Clair de lune", url="https://example.test/v", parent="p0")
    await db.commit()
    row = (await db.execute(select(CmEvent).where(CmEvent.key == "community.comment.received"))).scalar_one()
    event = cm_bricks.Emitted.from_row(row)
    brick, ctx = _brick("community.comment.received"), await _ctx(db, u)
    assert await brick.evaluate(ctx, {"platforms": ["instagram"]}, event)
    got = await brick.run(ctx, {}, event)
    assert got == {"comment.id": c.id, "comment.text": "prix ?", "comment.author": "alice",
                   "comment.author_id": "a1", "comment.platform": "instagram",
                   "comment.account": f"instagram:{ig.id}", "comment.published_at": got["comment.published_at"],
                   "comment.is_reply": True, "video.title": "Clair de lune", "video.url": "https://example.test/v"}
    assert got["comment.published_at"].startswith(when.isoformat()[:19])
    assert set(got) == set(brick.outputs)

    c.text = "prix modifié"
    await db.commit()
    assert (await brick.run(ctx, {}, event))["comment.text"] == "prix modifié"
    await db.delete(c)
    await db.commit()
    gone = await brick.run(ctx, {}, event)
    assert gone["comment.text"] is None and gone["comment.account"] == f"instagram:{ig.id}"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flagged_filtered_by_flag_and_source(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    c = await _comment(db, u, "instagram", ig.id)
    await db.commit()
    await cm_flags.set_flags(db, c, [{"key": "question"}, {"key": "spam"}], source="ai", client="routine",
                             user_id=None)
    await db.commit()
    row = (await db.execute(select(CmEvent).where(CmEvent.key == "community.comment.flagged"))).scalar_one()
    event = cm_bricks.Emitted.from_row(row)
    brick, ctx = _brick("community.comment.flagged"), await _ctx(db, u)

    assert await brick.evaluate(ctx, {}, event)
    assert await brick.evaluate(ctx, {"flags": ["spam"], "sources": ["ai"]}, event)
    assert not await brick.evaluate(ctx, {"flags": ["remerciement"]}, event)
    assert not await brick.evaluate(ctx, {"sources": ["human", "rule"]}, event)
    out = await brick.run(ctx, {"flags": ["spam"]}, event)
    assert out["flags"] == ["spam"] and out["flag.source"] == "ai" and out["comment.id"] == c.id
    assert sorted((await brick.run(ctx, {}, event))["flags"]) == ["question", "spam"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_keyword_sent_filtered_by_rule_and_rules_source(pg_session):
    db = pg_session
    u, other = await _user(db, "a@t.dev"), await _user(db, "b@t.dev")
    ig = await _ig(db, u)
    c = await _comment(db, u, "instagram", ig.id)
    rules = [CmKeywordRule(owner_user_id=u.id, words=["sheet", "partition", "notes", "pdf", "score", "tab"],
                           messages=["m"]),
             CmKeywordRule(owner_user_id=u.id, words=["prix"], messages=["m"]),
             CmKeywordRule(owner_user_id=other.id, words=["ailleurs"], messages=["m"])]
    db.add_all(rules)
    await db.commit()
    brick, ctx = _brick("community.keyword.sent"), await _ctx(db, u)
    event = _event("community.keyword.sent", u, c, rule_id=rules[1].id)

    assert await brick.evaluate(ctx, {}, event)
    assert await brick.evaluate(ctx, {"keyword_rule": rules[1].id}, event)
    assert not await brick.evaluate(ctx, {"keyword_rule": rules[0].id}, event)
    assert (await brick.run(ctx, {}, event))["keyword.rule_id"] == rules[1].id
    tenant = await cm_tenant.tenant(db, u, None)
    assert await cm_bricks.choices_for("community.keyword_rules", db, tenant) == [
        {"value": rules[0].id, "label": "sheet, partition, notes, pdf, score…"},
        {"value": rules[1].id, "label": "prix"}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_contains_word_against_exact(pg_session):
    db = pg_session
    u, other = await _user(db, "a@t.dev"), await _user(db, "b@t.dev")
    question = await _comment(db, u, "youtube", YT, text="C'est quoi le PRIX ?")
    alone = await _comment(db, u, "youtube", YT, text="Prix svp")
    foreign = await _comment(db, other, "youtube", YT, text="prix")
    await db.commit()
    contains = _brick("community.comment.contains").evaluate

    async def run(c, **params):
        return await contains(await _ctx(db, u, **{"comment.id": c.id}), params)

    assert await run(question, words=["prix"])
    assert await run(question, words=["prix"], match="word")
    assert not await run(question, words=["pri"])
    assert not await run(question, words=["prix"], match="exact")
    assert await run(alone, words=["prix"], match="exact")
    assert not await run(foreign, words=["prix"])
    assert not await contains(await _ctx(db, u), {"words": ["prix"]})


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_has_flag_active_pose_against_removed(pg_session):
    db = pg_session
    u = await _user(db, "a@t.dev")
    ig = await _ig(db, u)
    c = await _comment(db, u, "instagram", ig.id)
    await db.commit()
    has_flag = _brick("community.comment.has_flag").evaluate
    ctx = await _ctx(db, u, **{"comment.id": c.id})

    assert not await has_flag(ctx, {"flags": ["question"]})
    await cm_flags.set_flags(db, c, [{"key": "question"}], source="human", client=None, user_id=u.id)
    await db.commit()
    assert await has_flag(ctx, {"flags": ["question", "spam"]})
    assert not await has_flag(ctx, {"flags": ["spam"]})
    await cm_flags.remove_flag(db, c, "question", source="human", user_id=u.id)
    await db.commit()
    assert not await has_flag(ctx, {"flags": ["question"]})
