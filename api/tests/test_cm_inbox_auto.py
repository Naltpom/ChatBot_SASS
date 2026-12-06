"""cm.chapote.fr : actions d'une automatisation sur un commentaire (services/cm_inbox_actions.auto_guard et
auto_perform) : gardes, envoi réservé, envois concurrents. Vraie base jetable ; plateforme simulée. Erreurs des
plateformes, permissions et transactions : test_cm_inbox_auto_errors.py."""
import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, not_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.time import utcnow
from src.models.cm import CmComment, CmKeywordRule, InstagramAccount
from src.models.cm_admin import CmFeatureDefault
from src.models.user import User
from src.services import cm_flags
from src.services import cm_inbox as inbox
from src.services import cm_inbox_actions as actions
from src.services import cm_keywords
from src.services import cm_tenant
from src.services import instagram_service as ig
from src.services.rate_limit import RateLimiter

RULE = 7
CHAIN = f"chain:{RULE}"


@pytest.fixture
def limiter(monkeypatch):
    """Limiteur neuf à chaque test (préfixe propre : Redis partagé ou mémoire du processus)."""
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


class _Platform:
    """Appels à la plateforme notés ; `error` levée à chaque appel si posée."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.error = None

    async def __call__(self, db, c, acc, kind, text):
        self.calls.append((c.external_id, kind, text))
        if self.error is not None:
            raise self.error


@pytest.fixture
def platform(monkeypatch):
    fake = _Platform()
    monkeypatch.setattr(inbox, "call_platform", fake)
    return fake


async def _user(db):
    u = User(email=f"{uuid.uuid4().hex[:8]}@t.dev", hashed_password="x", is_active=True, email_verified=True, name="a")
    db.add(u)
    await db.flush()
    return u


async def _drawer(db, mode="routine"):
    u = await _user(db)
    acc = InstagramAccount(owner_user_id=u.id, mode=mode, username="ghosthands.music")
    if mode == "api":
        acc.ig_user_id = "17841400000000001"
        acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    db.add(acc)
    await db.flush()
    return u, acc, await cm_tenant.tenant(db, u, None)


async def _closed(engine, db):
    """Aucune transaction laissée ouverte : ni par la session, ni vue de Postgres."""
    assert not db.in_transaction()
    async with engine.connect() as conn:
        n = (await conn.execute(text(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() "
            "AND state LIKE 'idle in transaction%'"))).scalar()
    assert n == 0


async def _age(db, c, minutes=10):
    await db.execute(update(CmComment).where(CmComment.id == c.id)
                     .values(agent_processed_at=utcnow() - timedelta(minutes=minutes)))
    await db.commit()
    await db.refresh(c)
    await db.commit()


def _c(u, acc, ext, author="lea", **kw):
    return CmComment(owner_user_id=u.id, platform=kw.pop("platform", "instagram"), account_id=acc.id, external_id=ext,
                     text=kw.pop("text", "Bravo"), author=author, author_id=kw.pop("author_id", f"id-{author}"),
                     status=kw.pop("status", "new"), published_at=kw.pop("published_at", utcnow() - timedelta(minutes=5)),
                     media_id="m1", **kw)


async def _add(db, *rows):
    db.add_all(rows)
    await db.commit()
    return rows


async def _flags(db, enabled: bool):
    await db.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
    db.add(CmFeatureDefault(key="flags", enabled=enabled, updated_at=utcnow()))
    await cm_flags.ensure_system_flags(db)
    await db.commit()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_own_comment_is_skipped(pg_session, limiter, platform):
    u, acc, t = await _drawer(pg_session)
    (x,) = await _add(pg_session, _c(u, acc, "c1", author="@GhostHands.music", author_id=None))
    for kind in ("reply", "private_reply", "hide"):
        assert await actions.auto_guard(pg_session, x, kind) == "own_comment"
    got = await actions.auto_perform(pg_session, t, x, acc, "reply", "Merci", rule_id=RULE)
    assert got == actions.AutoResult("skipped", "own_comment")
    assert x.pending_action is None and x.agent_action is None and platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_already_replied_reasons_and_answered_sql(pg_session, limiter):
    u, acc, t = await _drawer(pg_session)
    rows = await _add(
        pg_session, _c(u, acc, "fresh"), _c(u, acc, "noted", replied_at=utcnow(), reply_text="Merci"),
        _c(u, acc, "queued", pending_action={"type": "hide", "via": "service"}),
        _c(u, acc, "agent", agent_action="replied", agent_processed_by="claude-cloud", agent_processed_at=utcnow()),
        _c(u, acc, "thread"), _c(u, acc, "thread-r", author="ghosthands.music", parent_external_id="thread",
                                 status="ignored"),
        _c(u, acc, "other"), _c(u, acc, "other-r", author="tom", parent_external_id="other"),
        _c(u, acc, "skipped", agent_action="skipped", agent_processed_by="claude-cloud", agent_processed_at=utcnow()))
    by = {r.external_id: r for r in rows}
    want = {"noted", "queued", "agent", "thread"}
    for ext in ("fresh", "noted", "queued", "agent", "thread", "other", "skipped"):
        assert await actions.answered(pg_session, by[ext]) is (ext in want)
        assert await actions.auto_guard(pg_session, by[ext], "reply") == ("already_replied" if ext in want else None)
    drawer = cm_flags.row_drawer(by["fresh"])
    idents = await cm_flags.own_identities(pg_session, drawer)
    accounts = await actions.drawer_accounts(pg_session, drawer)
    assert accounts == {"instagram": {acc.id}}

    async def pick(cond):
        return set((await pg_session.execute(select(CmComment.external_id).where(
            CmComment.owner_user_id == u.id, CmComment.parent_external_id.is_(None), cond))).scalars())
    assert await pick(actions.answered_sql(idents, accounts)) == want
    # Forme niée : agent_action NULL compris (« fresh », « other »), jamais perdu dans un NULL.
    assert await pick(not_(actions.answered_sql(idents, accounts))) == {"fresh", "other", "skipped"}
    # Réponses cherchées seulement dans les comptes donnés.
    assert await pick(actions.answered_sql(idents, {"instagram": {acc.id + 1000}})) == want - {"thread"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_private_reply_and_hide_guards(pg_session, limiter):
    u, acc, t = await _drawer(pg_session)
    sent, public, queued, agent, hidden, held = await _add(
        pg_session, _c(u, acc, "sent", private_replied_at=utcnow()), _c(u, acc, "public", replied_at=utcnow()),
        _c(u, acc, "queued", pending_action={"type": "reply", "via": CHAIN}),
        _c(u, acc, "agent", agent_action="private_replied", agent_processed_by="claude-cloud",
           agent_processed_at=utcnow()),
        _c(u, acc, "hidden", status="hidden"),
        _c(u, acc, "held", agent_action="hidden", agent_processed_by="claude-cloud", agent_processed_at=utcnow()))
    for row in (sent, queued, agent):
        assert await actions.auto_guard(pg_session, row, "private_reply") == "already_replied"
    # Une réponse publique n'empêche pas la réponse privée (répondre puis écrire en privé dans la même règle).
    assert await actions.auto_guard(pg_session, public, "private_reply") is None
    assert await actions.auto_guard(pg_session, public, "hide") is None
    for row in (hidden, held):
        assert await actions.auto_guard(pg_session, row, "hide") == "already_present"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_never_flag_blocks_replies_when_drawer_open(pg_session, limiter, platform):
    await _flags(pg_session, True)
    u, acc, t = await _drawer(pg_session)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"))
    await cm_flags.set_flags(pg_session, x, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await pg_session.commit()
    for kind in ("reply", "private_reply"):
        assert await actions.auto_guard(pg_session, x, kind) == "reply_blocked_by_flag"
        got = await actions.auto_perform(pg_session, t, x, acc, kind, "Merci", rule_id=RULE)
        assert got == actions.AutoResult("skipped", "reply_blocked_by_flag")
    assert await actions.auto_guard(pg_session, x, "hide") is None
    assert await actions.auto_guard(pg_session, y, "reply") is None
    assert x.pending_action is None and x.agent_action is None
    # Tiroir fermé : les étiquettes ne s'appliquent pas.
    await _flags(pg_session, False)
    assert await actions.auto_guard(pg_session, x, "reply") is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_keyword_rule_that_sends_blocks_manual_does_not(pg_session, limiter, platform, monkeypatch):
    u, acc, t = await _drawer(pg_session)
    (x,) = await _add(pg_session, _c(u, acc, "c1", text="c'est quoi le prix ?"))
    rule = CmKeywordRule(owner_user_id=u.id, words=["prix"], messages=["Le lien"], accounts=[f"instagram:{acc.id}"],
                         auto=True)
    await _add(pg_session, rule)
    assert (await cm_keywords.states(pg_session, [x]))[x.id]["state"] == "will_send"
    assert await actions.auto_guard(pg_session, x, "reply") == "keyword_rule"
    assert await actions.auto_guard(pg_session, x, "private_reply") == "keyword_rule"
    rule.auto = False
    await pg_session.commit()
    assert (await cm_keywords.states(pg_session, [x]))[x.id]["state"] == "manual"
    got = await actions.auto_perform(pg_session, t, x, acc, "reply", "Le prix est…", rule_id=RULE)
    assert got == actions.AutoResult("queued") and x.pending_action["via"] == CHAIN
    (y,) = await _add(pg_session, _c(u, acc, "c2"))
    for state, reason in (("queued", "keyword_rule"), ("sent", "keyword_rule"),
                          ("missing_reference:url_music", "keyword_rule"), ("failed:boom", None),
                          ("reply_never", None), ("already_sent", None), ("manual", None)):
        async def states(db, comments, state=state):
            return {y.id: {"rule_id": rule.id, "state": state}}
        monkeypatch.setattr(cm_keywords, "states", states)
        assert await actions.auto_guard(pg_session, y, "reply") == reason, state


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_done_once_then_already_replied(pg_session, limiter, platform):
    u, acc, t = await _drawer(pg_session, "api")
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    got = await actions.auto_perform(pg_session, t, x, acc, "reply", "  Le prix est 2 €  ", rule_id=RULE)
    assert got == actions.AutoResult("ok", called=True)
    await pg_session.refresh(x)
    assert (x.status, x.reply_text, x.replied_by_user_id) == ("replied", "Le prix est 2 €", u.id)
    assert (x.agent_action, x.agent_processed_by, x.agent_note, x.pending_action) == ("replied", CHAIN, None, None)
    for rule_id in (RULE, RULE + 1):
        got = await actions.auto_perform(pg_session, t, x, acc, "reply", "Encore", rule_id=rule_id)
        assert got == actions.AutoResult("skipped", "already_replied")
    assert platform.calls == [("c1", "reply", "Le prix est 2 €")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unfinished_reservation_is_never_sent_again(pg_session, limiter, platform):
    u, acc, t = await _drawer(pg_session, "api")
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"))
    for row in (x, y):
        inbox.mark_agent(row, "replied", CHAIN, note=actions.RESERVED)
    await pg_session.commit()
    # Réservation récente : un envoi est en cours ailleurs.
    for kind, reason in (("reply", "already_replied"), ("private_reply", "already_replied"),
                         ("hide", "already_present")):
        assert await actions.auto_perform(pg_session, t, x, acc, kind, "Merci", rule_id=RULE + 1) == \
            actions.AutoResult("skipped", reason)
    # Plus ancienne que RESERVATION_FRESH : le processus s'est arrêté pendant l'appel.
    await _age(pg_session, x)
    for kind in ("reply", "private_reply", "hide"):
        got = await actions.auto_perform(pg_session, t, x, acc, kind, "Merci", rule_id=RULE + 1)
        assert got == actions.AutoResult("skipped", "send_uncertain")
    assert x.agent_note == actions.RESERVED and x.reply_text is None
    # Réponse du compte relue dans le fil : la réservation a abouti, répondre est « déjà répondu ».
    await _add(pg_session, _c(u, acc, "c2-r", author="ghosthands.music", parent_external_id="c2"))
    await _age(pg_session, y)
    assert await actions.auto_perform(pg_session, t, y, acc, "reply", "Merci", rule_id=RULE + 1) == \
        actions.AutoResult("skipped", "already_replied")
    assert await actions.auto_guard(pg_session, y, "hide") == "send_uncertain"
    assert platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reservation_note_counts_only_from_a_chain_with_a_strong_action(pg_session, limiter):
    u, acc, t = await _drawer(pg_session, "api")
    weak, other, agent = await _add(
        pg_session,
        _c(u, acc, "weak", agent_action="skipped", agent_processed_by=CHAIN, agent_note=actions.RESERVED,
           agent_processed_at=utcnow() - timedelta(hours=1)),
        _c(u, acc, "other", agent_action="skipped", agent_processed_by="claude-cloud", agent_note=actions.RESERVED,
           agent_processed_at=utcnow() - timedelta(hours=1)),
        _c(u, acc, "agent", agent_action="replied", agent_processed_by="claude-cloud", agent_note=actions.RESERVED,
           agent_processed_at=utcnow() - timedelta(hours=1)))
    for row in (weak, other):
        for kind in ("reply", "private_reply", "hide"):
            assert await actions.auto_guard(pg_session, row, kind) is None
    assert await actions.auto_guard(pg_session, agent, "reply") == "already_replied"
    assert await actions.auto_guard(pg_session, agent, "hide") is None


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("kind, loser", [("reply", "already_replied"), ("hide", "already_present")])
async def test_two_rules_in_parallel_send_once(pg_engine, pg_session, limiter, monkeypatch, kind, loser):
    u, acc, t = await _drawer(pg_session, "api")
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    calls = []

    async def slow(db, c, acc, kind, text):
        calls.append(c.external_id)
        await asyncio.sleep(0.3)
    monkeypatch.setattr(inbox, "call_platform", slow)
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as a, factory() as b:
        xa, xb = await a.get(CmComment, x.id), await b.get(CmComment, x.id)
        await a.commit()
        await b.commit()
        got = await asyncio.gather(actions.auto_perform(a, t, xa, acc, kind, "Merci", rule_id=RULE),
                                   actions.auto_perform(b, t, xb, acc, kind, "Merci", rule_id=RULE + 1))
        await _closed(pg_engine, a)
        await _closed(pg_engine, b)
    assert sorted(got, key=lambda r: r.status) == [actions.AutoResult("ok", called=True),
                                                    actions.AutoResult("skipped", loser)]
    assert calls == ["c1"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_two_rules_in_parallel_queue_once_on_routine_account(pg_engine, pg_session, limiter, platform):
    u, acc, t = await _drawer(pg_session)
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as a, factory() as b:
        xa, xb = await a.get(CmComment, x.id), await b.get(CmComment, x.id)
        await a.commit()
        await b.commit()
        got = await asyncio.gather(actions.auto_perform(a, t, xa, acc, "reply", "Un", rule_id=RULE),
                                   actions.auto_perform(b, t, xb, acc, "reply", "Deux", rule_id=RULE + 1))
    assert sorted(got, key=lambda r: r.status) == [actions.AutoResult("queued"),
                                                    actions.AutoResult("skipped", "already_replied")]
    await pg_session.refresh(x)
    winner = CHAIN if got[0].status == "queued" else f"chain:{RULE + 1}"
    assert x.pending_action["via"] == winner and x.agent_processed_by == winner and platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_full_reply_limiter_gives_quota(pg_session, platform, monkeypatch):
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600))
    u, acc, t = await _drawer(pg_session, "api")
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"))
    assert (await actions.auto_perform(pg_session, t, x, acc, "reply", "Merci", rule_id=RULE)).status == "ok"
    got = await actions.auto_perform(pg_session, t, y, acc, "hide", None, rule_id=RULE)
    assert got == actions.AutoResult("skipped", "quota")
    assert len(platform.calls) == 1 and y.agent_action is None and y.status == "new"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_account_queues_once(pg_session, limiter, platform):
    u, acc, t = await _drawer(pg_session)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2", author="tom"))
    got = await actions.auto_perform(pg_session, t, x, acc, "reply", " Merci ! ", rule_id=RULE)
    assert got == actions.AutoResult("queued")
    assert x.pending_action["via"] == CHAIN and x.pending_action["text"] == "Merci !" and x.pending_action["by"] == u.id
    assert (x.status, x.agent_action, x.agent_processed_by, x.agent_note) == ("new", "replied", CHAIN, None)
    assert await actions.auto_perform(pg_session, t, x, acc, "reply", "Merci", rule_id=RULE + 1) == \
        actions.AutoResult("skipped", "already_replied")
    # Une seule action en file par commentaire : un masquage demandé ensuite ne la remplace pas.
    assert await actions.auto_perform(pg_session, t, x, acc, "hide", None, rule_id=RULE) == \
        actions.AutoResult("skipped", "already_present")
    assert (await actions.auto_perform(pg_session, t, y, acc, "hide", None, rule_id=RULE)).status == "queued"
    assert y.pending_action["type"] == "hide" and x.pending_action["type"] == "reply" and platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_viewer_or_missing_account(pg_session, limiter, platform):
    u, acc, t = await _drawer(pg_session)
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    t.cm_role = "viewer"
    assert await actions.auto_perform(pg_session, t, x, acc, "reply", "Merci", rule_id=RULE) == \
        actions.AutoResult("skipped", "access_removed")
    t.cm_role = "admin"
    assert await actions.auto_perform(pg_session, t, x, None, "reply", "Merci", rule_id=RULE) == \
        actions.AutoResult("skipped", "access_removed")
    got = await actions.auto_perform(pg_session, t, x, acc, "reply", "   ", rule_id=RULE)
    assert (got.status, got.reason) == ("failed", "invalid")
    got = await actions.auto_perform(pg_session, t, x, acc, "private_reply", "a" * (actions.MAX_TEXT + 1), rule_id=RULE)
    assert (got.status, got.reason, got.called) == ("failed", "invalid", False)
    assert x.pending_action is None and platform.calls == []
    assert (await actions.auto_perform(pg_session, t, x, acc, "reply", "a" * actions.MAX_TEXT, rule_id=RULE)).status \
        == "queued"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_vanished_comment_is_not_found(pg_session, limiter, platform):
    u, acc, t = await _drawer(pg_session, "api")
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    await pg_session.execute(delete(CmComment).where(CmComment.id == x.id))
    await pg_session.commit()
    assert await actions.auto_perform(pg_session, t, x, acc, "reply", "Merci", rule_id=RULE) == \
        actions.AutoResult("skipped", "not_found")
    assert platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_hide_respects_an_unhide_by_a_person(pg_session, limiter, platform):
    u, acc, t = await _drawer(pg_session)
    (x,) = await _add(pg_session, _c(u, acc, "c1", status="hidden", agent_action="hidden",
                                     agent_processed_by="claude-cloud", agent_processed_at=utcnow()))
    await actions.perform(pg_session, t, x, acc, "reopen", None, actor=u.id)
    assert (x.status, x.agent_processed_by, x.agent_note) == ("new", "human", "unhidden")
    assert await actions.auto_guard(pg_session, x, "hide") == "already_present"
    got = await actions.auto_perform(pg_session, t, x, acc, "hide", None, rule_id=RULE)
    assert got == actions.AutoResult("skipped", "already_present")
    assert x.pending_action is None and platform.calls == []
