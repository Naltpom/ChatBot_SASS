"""Actions de Community exécutées par une automatisation sur Threads et Facebook (services/bricks/_community_run.py,
cm/apps/community/inbox/actions.py) : réponse et masquage Threads par l'adaptateur, réponse privée Facebook, commentaire du
compte Threads du tiroir, permission en attente et réponse trop longue pour Threads sautées sans arrêter la règle.
Vraie base jetable ; catalogue réel ; clients des plateformes simulés."""
import uuid

import pytest
from sqlalchemy import select

from chain_helpers import block, make_rule, make_user, runs_of, steps_of
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmComment, FacebookPage, ThreadsAccount
from src.models.youtube import YouTubeAccount
from src.services import cm_bricks
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.services import facebook_service as fb
from src.services import threads_service as th
from src.services import youtube_service as yt
from src.services.bricks import _community_run as community_run
from src.cm.apps.chain.runner import MAX_FAILURES
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

REPLY, PRIVATE, HIDE, UNHIDE = (community_run.KEYS[k] for k in ("reply", "private_reply", "hide", "unhide"))
RECEIVED = "community.comment.received"
TOO_LONG = "Réponse trop longue pour Threads : 500 caractères au plus."


class _Calls:
    """Appels aux clients Threads, Facebook et YouTube notés, et `inbox.call_platform` compté."""

    def __init__(self):
        self.client: list[tuple] = []
        self.inbox: list[tuple] = []


@pytest.fixture
def calls(monkeypatch):
    monkeypatch.setattr(settings, "YOUTUBE_COMMENTS_ENABLED", True)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600))
    seen = _Calls()
    real = inbox.call_platform

    async def call_platform(db, c, acc, kind, text):
        seen.inbox.append((c.external_id, kind, text))
        await real(db, c, acc, kind, text)

    async def token(db, acc):
        return "tok"

    async def th_reply(tok, user_id, ext, text):
        seen.client.append(("threads", "reply", ext, text))
        return {"id": "th-reply"}

    async def th_hide(tok, ext, hidden):
        seen.client.append(("threads", "hide" if hidden else "unhide", ext, None))

    async def fb_private(tok, page_id, ext, text):
        seen.client.append(("facebook", "private_reply", ext, text))
        return {"recipient_id": "x"}

    async def yt_reply(db, acc, c, text):
        seen.client.append(("youtube", "reply", c.external_id, text))

    monkeypatch.setattr(inbox, "call_platform", call_platform)
    monkeypatch.setattr(th, "valid_token", token)
    monkeypatch.setattr(th, "reply", th_reply)
    monkeypatch.setattr(th, "hide_reply", th_hide)
    monkeypatch.setattr(fb, "valid_token", token)
    monkeypatch.setattr(fb, "private_reply", fb_private)
    monkeypatch.setattr(platforms.get("youtube"), "reply_comment", yt_reply)
    return seen


class _Space:
    """Admin de CM, son compte Threads (avec ou sans la permission de répondre), sa Page Facebook, sa chaîne YouTube."""

    async def make(self, db, granted=True):
        self.db = db
        self.user = await make_user(db, f"{uuid.uuid4().hex[:8]}@example.test")
        self.th = ThreadsAccount(owner_user_id=self.user.id, threads_user_id="th1", username="ghost.th",
                                 scopes=th.SCOPES if granted else th.SCOPE_BASIC)
        self.fb = FacebookPage(owner_user_id=self.user.id, page_id="p1", name="Ghost", scopes=fb.SCOPES)
        self.yt = YouTubeAccount(owner_user_id=self.user.id, channel_id="UC-ghost", title="Ghost",
                                 scopes=yt.SCOPE_FORCE_SSL)
        db.add_all([self.th, self.fb, self.yt])
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    async def read(self, ext, platform="threads", text="c'est quoi le prix ?", author="alice", author_id="a1"):
        """Commentaire relu sur la plateforme, comme au relevé (événement « reçu »)."""
        acc = {"threads": self.th, "facebook": self.fb, "youtube": self.yt}[platform]
        item = {"id": ext, "text": text, "username": author, "user_id": author_id,
                "timestamp": utcnow().isoformat() + "Z"}
        c = await inbox.upsert(self.db, acc, platform, item, media_id="v1", title="Clair de lune",
                               url="https://example.test/v")
        await self.db.commit()
        return c

    def ctx(self, c, rule_id=1, dry=False):
        return cm_bricks.RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=rule_id, run_id=None,
                                    vars={"trigger": {"comment.id": c.id}, "steps": []}, dry=dry)

    async def run(self, key, c, rule_id=1, dry=False, **params):
        brick = next(b for b in cm_bricks.catalog() if b.key == key)
        return await (brick.dry_run if dry else brick.run)(self.ctx(c, rule_id, dry), params)


async def _rule(space, step, words, title="r"):
    return await make_rule(space.db, space.user, block(RECEIVED), [step],
                           conditions=[block("community.comment.contains", words=words)], title=title)


async def _reload(db, row):
    return (await db.execute(select(type(row)).where(type(row).id == row.id)
                             .execution_options(populate_existing=True))).scalar_one()


async def test_threads_reply_and_hide_by_rules_go_through_the_adapter(pg_session, calls):
    db = pg_session
    space = await _Space().make(db)
    replier = await _rule(space, block(REPLY, text="{{trigger.comment.author}} : music.chapote.fr"), ["prix"], "rép")
    hider = await _rule(space, block(HIDE), ["arnaque"], "masque")
    asked = await space.read("th-1")
    spam = await space.read("th-2", text="arnaque ici", author="bob", author_id="b1")
    await cm_chain_engine.tick(db)

    assert calls.client == [("threads", "reply", "th-1", "alice : music.chapote.fr"),
                            ("threads", "hide", "th-2", None)]
    asked, spam = await _reload(db, asked), await _reload(db, spam)
    assert (asked.status, asked.reply_text) == ("replied", "alice : music.chapote.fr")
    assert (asked.agent_action, asked.agent_processed_by, asked.agent_note) == ("replied", f"chain:{replier.id}", None)
    assert spam.status == "hidden"
    assert (spam.agent_action, spam.agent_processed_by, spam.agent_note) == ("hidden", f"chain:{hider.id}", None)
    for rule in (replier, hider):
        # L'autre commentaire ne remplit pas la condition : son exécution est sautée, sans étape.
        assert sorted(r.status for r in await runs_of(db, rule.id)) == ["skipped", "succeeded"]
        (run,) = [r for r in await runs_of(db, rule.id) if r.status == "succeeded"]
        (step,) = await steps_of(db, run.id)
        assert (step.status, step.attempts) == ("ok", 1)


async def test_comment_written_by_the_threads_account_is_own_comment(pg_session, calls):
    db = pg_session
    space = await _Space().make(db)
    mine = CmComment(owner_user_id=space.user.id, platform="threads", account_id=space.th.id, external_id="th-own",
                     author="@Ghost.TH", author_id=None, text="Merci à tous", status="new", media_id="v1",
                     published_at=utcnow())
    db.add(mine)
    await db.commit()
    for key, params in ((REPLY, {"text": "Merci"}), (HIDE, {})):
        for dry in (True, False):
            got = await space.run(key, mine, dry=dry, **params)
            assert (got.status, got.reason) == ("skipped", "own_comment"), (key, dry)
    assert calls.client == [] and calls.inbox == []
    mine = await _reload(db, mine)
    assert mine.agent_action is None and mine.reply_text is None


async def test_facebook_private_reply_by_a_rule_contacts_the_person(pg_session, calls):
    db = pg_session
    space = await _Space().make(db)
    rule = await _rule(space, block(PRIVATE, text="Le lien : music.chapote.fr"), ["prix"])
    c = await space.read("fb-1", platform="facebook")
    await cm_chain_engine.tick(db)

    assert calls.client == [("facebook", "private_reply", "fb-1", "Le lien : music.chapote.fr")]
    c = await _reload(db, c)
    assert c.status == "contacted" and c.private_replied_at is not None
    assert (c.agent_action, c.agent_processed_by, c.agent_note) == ("private_replied", f"chain:{rule.id}", None)
    (run,) = await runs_of(db, rule.id)
    (step,) = await steps_of(db, run.id)
    assert (run.status, step.status) == ("succeeded", "ok")


async def _skipped_runs(db, rule, n):
    runs = await runs_of(db, rule.id)
    assert len(runs) == n
    steps = [s for r in runs for s in await steps_of(db, r.id)]
    assert len(steps) == n and {r.status for r in runs} == {"skipped"}
    rule = await _reload(db, rule)
    assert (rule.status, rule.failures_in_row) == ("active", 0)
    return steps


async def test_missing_threads_permission_is_skipped_and_never_stops_the_rule(pg_session, calls):
    db = pg_session
    space = await _Space().make(db, granted=False)
    rule = await _rule(space, block(REPLY, text="Merci"), ["prix"])
    for i in range(MAX_FAILURES + 1):
        await space.read(f"th-{i}", author_id=f"a{i}")
    await cm_chain_engine.tick(db)

    steps = await _skipped_runs(db, rule, MAX_FAILURES + 1)
    assert {(s.status, s.reason_code, s.attempts) for s in steps} == {
        ("skipped", "platform_refused:permission_pending", 0)}
    assert {s.output["message"] for s in steps} == {inbox.PENDING["reconnect_th"]}
    c = await space.read("th-dry", author_id="a-dry")
    hidden = await space.read("th-hidden", text="bonjour", author_id="a-h")
    hidden.status, hidden.agent_action, hidden.agent_processed_by = "hidden", "hidden", f"chain:{rule.id}"
    await db.commit()
    for key, target, params in ((REPLY, c, {"text": "Merci"}), (HIDE, c, {}), (UNHIDE, hidden, {})):
        for dry in (True, False):
            got = await space.run(key, target, rule_id=rule.id, dry=dry, **params)
            assert (got.status, got.reason, got.output["message"]) == (
                "skipped", "platform_refused:permission_pending", inbox.PENDING["reconnect_th"]), (key, dry)
    assert calls.client == [] and calls.inbox == []
    assert (await _reload(db, c)).agent_action is None


async def test_reply_too_long_for_threads_is_skipped_and_the_rule_still_replies_elsewhere(pg_session, calls):
    db = pg_session
    space = await _Space().make(db)
    long_text = "a" * 501
    rule = await _rule(space, block(REPLY, text=long_text), ["prix"])
    for i in range(MAX_FAILURES + 1):
        await space.read(f"th-{i}", author_id=f"a{i}")
    await cm_chain_engine.tick(db)

    steps = await _skipped_runs(db, rule, MAX_FAILURES + 1)
    assert {(s.status, s.reason_code, s.output["message"]) for s in steps} == {("skipped", "not_supported", TOO_LONG)}
    assert calls.inbox == []
    await space.read("yt-1", platform="youtube")
    await cm_chain_engine.tick(db)
    assert calls.client == [("youtube", "reply", "yt-1", long_text)]
    assert (await _reload(db, rule)).status == "active"

    emojis = await space.read("th-emoji", author_id="a-e")
    for dry in (True, False):
        got = await space.run(REPLY, emojis, rule_id=rule.id, dry=dry, text="🎹" * 126)
        assert (got.status, got.reason, got.output["message"]) == ("skipped", "not_supported", TOO_LONG), dry
    assert len(calls.client) == 1
    got = await space.run(REPLY, emojis, rule_id=rule.id, text="b" * 500)
    assert got.status == "ok" and calls.client[-1] == ("threads", "reply", "th-emoji", "b" * 500)


async def test_threads_adapter_declares_its_reply_limit():
    assert (platforms.get("threads").reply_max, th.TEXT_MAX) == (500, 500)
    assert platforms.get("threads").reply_len("🎹a") == 5
    for name in ("instagram", "youtube", "facebook"):
        assert platforms.get(name).reply_max is None, name
