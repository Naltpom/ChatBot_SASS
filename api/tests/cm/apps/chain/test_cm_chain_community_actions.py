"""Actions de Community exécutées par une automatisation (services/bricks/_community_run.py) : réponse de bout en
bout, une seule réponse pour plusieurs règles, ticks ou reprises, validation impossible après un envoi incertain,
plateformes, plafond YouTube, réponse privée (une seule tentative), réponse du compte relue, essai sans écriture.
Réafficher : test_cm_chain_community_unhide.py. Vraie base jetable ; catalogue réel ; plateformes simulées."""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text

from chain_helpers import block, make_rule, make_user, runs_of, steps_of
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmComment, InstagramAccount
from src.models.cm_chain import CmChainProduced, CmChainRun, CmChainStep
from src.models.cm_events import CmEvent
from src.models.youtube import YouTubeAccount
from src.services import cm_bricks, cm_events
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import trial as cm_chain_trial
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.services import instagram_service as ig
from src.services import youtube_service as yt
from src.services.bricks import _community_run as community_run
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

REPLY, PRIVATE, HIDE, UNHIDE = (community_run.KEYS[k] for k in ("reply", "private_reply", "hide", "unhide"))
RECEIVED = "community.comment.received"
CHANNEL = "UC-ghost"
TEXT = "{{trigger.comment.author}} le prix est sur music.chapote.fr"


class _Platform:
    """Appels à la plateforme notés (répondre, masquer, réponse privée, réafficher) ; `error` levée si posée."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.error = None

    async def __call__(self, db, c, acc, kind, text):
        self.calls.append((c.external_id, kind, text))
        if self.error is not None:
            raise self.error


@pytest.fixture
def platform(pg_session, monkeypatch):
    monkeypatch.setattr(settings, "YOUTUBE_COMMENTS_ENABLED", True)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600))
    fake = _Platform()
    monkeypatch.setattr(inbox, "call_platform", fake)

    async def unhide(db, acc, c, hidden):
        await fake(db, c, acc, "unhide" if not hidden else "hide", None)
    for name in ("youtube", "instagram"):
        monkeypatch.setattr(platforms.get(name), "hide_comment", unhide)
    return fake


class _Space:
    """Admin de CM, sa chaîne YouTube et son compte Instagram (API ou routine)."""

    async def make(self, db, ig_mode="api"):
        self.db = db
        self.user = await make_user(db, f"{uuid.uuid4().hex[:8]}@example.test")
        self.yt = YouTubeAccount(owner_user_id=self.user.id, channel_id=CHANNEL, title="Ghost",
                                 scopes=yt.SCOPE_FORCE_SSL)
        self.ig = InstagramAccount(owner_user_id=self.user.id, mode=ig_mode, username="ghosthands.music")
        if ig_mode == "api":
            self.ig.ig_user_id = "17841400000000001"
            self.ig.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
        db.add_all([self.yt, self.ig])
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    async def read(self, ext="yt1", text="c'est quoi le prix ?", author="alice", author_id="a1", parent=None,
                   platform="youtube"):
        """Commentaire relu sur la plateforme, comme au relevé (événement « reçu » s'il est nouveau)."""
        acc = self.yt if platform == "youtube" else self.ig
        item = {"id": ext, "text": text, "username": author, "user_id": author_id,
                "timestamp": utcnow().isoformat() + "Z", "parent_id": parent}
        c = await inbox.upsert(self.db, acc, platform, item, media_id="v1", title="Clair de lune",
                               url="https://example.test/v")
        await self.db.commit()
        return c

    async def old_comment(self, days=8):
        c = CmComment(owner_user_id=self.user.id, platform="instagram", account_id=self.ig.id, external_id="ig-old",
                      author="lea", author_id="id-lea", text="Le lien ?", status="new", media_id="m1",
                      published_at=utcnow() - timedelta(days=days))
        self.db.add(c)
        await self.db.flush()
        await cm_events.emit(self.db, RECEIVED, drawer=c, subject=("comment", c.id),
                             data={"platform": "instagram", "account_id": self.ig.id}, dedup=f"comment:{c.id}:received")
        await self.db.commit()
        return c

    def ctx(self, c, rule_id=1, dry=False):
        return cm_bricks.RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=rule_id, run_id=None,
                                    vars={"trigger": {"comment.id": c.id}, "steps": []}, dry=dry)

    async def run(self, key, c, rule_id=1, dry=False, **params):
        brick = next(b for b in cm_bricks.catalog() if b.key == key)
        return await (brick.dry_run if dry else brick.run)(self.ctx(c, rule_id, dry), params)


async def _price_rule(space, title="r", step=None):
    return await make_rule(space.db, space.user, block(RECEIVED), [step or block(REPLY, text=TEXT)],
                           conditions=[block("community.comment.contains", words=["prix"])], title=title)


async def _reload(db, c):
    return (await db.execute(select(CmComment).where(CmComment.id == c.id)
                             .execution_options(populate_existing=True))).scalar_one()


async def test_bricks_are_usable_and_valid():
    for key in (REPLY, PRIVATE, HIDE, UNHIDE):
        brick = next(b for b in cm_bricks.catalog() if b.key == key)
        assert cm_bricks.usable(brick) and brick.run and brick.dry_run, key


async def test_youtube_price_question_is_answered_once_end_to_end(pg_session, platform):
    db = pg_session
    space = await _Space().make(db)
    rule = await _price_rule(space)
    c = await space.read()
    await cm_chain_engine.tick(db)

    assert platform.calls == [("yt1", "reply", "alice le prix est sur music.chapote.fr")]
    c = await _reload(db, c)
    assert (c.status, c.reply_text) == ("replied", "alice le prix est sur music.chapote.fr")
    assert (c.agent_action, c.agent_processed_by, c.agent_note) == ("replied", f"chain:{rule.id}", None)
    (run,) = await runs_of(db, rule.id)
    assert run.status == "succeeded", run.error
    (step,) = await steps_of(db, run.id)
    assert (step.brick_key, step.status, step.attempts) == (REPLY, "ok", 1)
    assert step.output == {"comment.id": c.id, "queued": False}
    produced = (await db.execute(select(CmChainProduced.object_kind, CmChainProduced.object_id)
                                 .where(CmChainProduced.run_id == run.id))).all()
    assert produced == [("comment", c.id)]


async def test_own_reply_read_back_triggers_nothing(pg_session, platform):
    db = pg_session
    space = await _Space().make(db)
    rule = await _price_rule(space)
    c = await space.read()
    await cm_chain_engine.tick(db)
    reply = await space.read(ext="yt1-r", text="alice le prix est sur music.chapote.fr", author="Ghost",
                             author_id=CHANNEL, parent="yt1")
    assert reply.status == "ignored"
    events = (await db.execute(select(CmEvent.subject_id).where(CmEvent.key == RECEIVED))).scalars().all()
    assert events == [c.id]
    await cm_chain_engine.tick(db)
    assert len(await runs_of(db, rule.id)) == 1 and len(platform.calls) == 1


async def test_two_rules_two_ticks_and_a_replay_reply_once(pg_session, platform):
    db = pg_session
    space = await _Space().make(db)
    first, second = await _price_rule(space, "a"), await _price_rule(space, "b")
    c = await space.read()
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)

    assert len(platform.calls) == 1
    statuses = []
    for rule in (first, second):
        (run,) = await runs_of(db, rule.id)
        (step,) = await steps_of(db, run.id)
        statuses.append((step.status, step.reason_code))
    assert sorted(statuses, key=str) == sorted([("ok", None), ("skipped", "already_replied")], key=str)
    again = await space.run(REPLY, c, rule_id=first.id, text="encore")
    assert (again.status, again.reason, again.produced) == ("skipped", "already_replied", ())
    assert len(platform.calls) == 1


def _uncertain_send_then_failed_commit(db, platform, monkeypatch):
    """L'adaptateur ouvre une transaction puis échoue en 503 ; la validation qui suit l'appel échoue une fois."""
    async def adapter_in_a_transaction(db_, c_, acc, kind, text_):
        platform.calls.append((c_.external_id, kind, text_))
        await db_.execute(text("SELECT 1"))
        raise yt.YouTubeError("backendError", "", 503)
    monkeypatch.setattr(inbox, "call_platform", adapter_in_a_transaction)
    commit = db.commit

    async def commit_fails_after_the_call():
        if platform.calls:
            monkeypatch.setattr(db, "commit", commit)
            raise RuntimeError("base injoignable")
        await commit()
    monkeypatch.setattr(db, "commit", commit_fails_after_the_call)


async def test_brick_reads_nothing_expired_after_a_failed_commit(pg_session, platform, monkeypatch):
    space = await _Space().make(pg_session)
    c = await space.read()
    c_id = c.id
    _uncertain_send_then_failed_commit(pg_session, platform, monkeypatch)
    got = await space.run(REPLY, c, text="Merci")
    assert (got.status, got.reason, got.output["comment.id"], got.produced) == \
        ("failed", "send_uncertain", c_id, (("comment", c_id),))
    assert len(platform.calls) == 1


async def test_failed_commit_after_an_uncertain_send_keeps_the_reservation(pg_session, platform, monkeypatch):
    db = pg_session
    space = await _Space().make(db)
    first, second = await _price_rule(space, "a"), await _price_rule(space, "b")
    c = await space.read()
    _uncertain_send_then_failed_commit(db, platform, monkeypatch)
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)

    runs = dict((await db.execute(select(CmChainRun.rule_id, CmChainRun.status))).all())
    assert runs == {first.id: "failed", second.id: "skipped"}
    (failed,) = await runs_of(db, first.id)
    (skipped,) = await runs_of(db, second.id)
    assert failed.error == "internal" and await steps_of(db, failed.id) == []
    (step,) = await steps_of(db, skipped.id)
    assert (step.status, step.reason_code) == ("skipped", "already_replied")
    c = await _reload(db, c)
    assert (c.agent_processed_by, c.agent_note) == (f"chain:{first.id}", actions.RESERVED) and c.reply_text is None
    again = await space.run(REPLY, c, rule_id=second.id, text="encore")
    assert (again.status, again.reason) == ("skipped", "already_replied")
    assert len(platform.calls) == 1


async def test_platform_offer_and_only_on(pg_session, platform):
    space = await _Space().make(pg_session)
    c_ig = await space.read(ext="ig1", platform="instagram")
    c_yt = await space.read(ext="yt2")
    for key, c, params in ((REPLY, c_ig, {"platforms": ["youtube"], "text": "Merci"}),
                           (HIDE, c_ig, {"platforms": ["youtube"]}),
                           (PRIVATE, c_yt, {"text": "Le lien"})):
        got = await space.run(key, c, **params)
        assert (got.status, got.reason, got.output["comment.id"]) == ("skipped", "not_supported", c.id), key
    got = await space.run(REPLY, c_ig, platforms=["instagram", "youtube"], text="Merci")
    assert got.status == "ok" and platform.calls == [("ig1", "reply", "Merci")]


async def test_empty_or_too_long_text_is_invalid(pg_session, platform):
    space = await _Space().make(pg_session)
    c = await space.read()
    for body in ("   ", "x" * (actions.MAX_TEXT + 1)):
        got = await space.run(REPLY, c, text=body)
        assert (got.status, got.reason) == ("failed", "invalid") and got.output["message"]
    assert platform.calls == []


async def _step(db, run_id, c_id, status="ok", reason=None, key=REPLY, age=timedelta(minutes=5)):
    db.add(CmChainStep(run_id=run_id, idx=1, brick_key=key, brick_version=1, status=status, reason_code=reason,
                       output={"comment.id": c_id, "queued": False}, attempts=1, started_at=utcnow() - age))


async def _run_of(db, space):
    rule = await _price_rule(space)
    run = CmChainRun(rule_id=rule.id, rule_version=1, owner_user_id=space.user.id, trigger_key=RECEIVED,
                     source_key="test", status="succeeded")
    db.add(run)
    await db.flush()
    return run


async def test_youtube_writes_are_capped_at_40_a_day(pg_session, platform):
    db = pg_session
    space = await _Space().make(db)
    other = await _Space().make(db)
    run, their_run = await _run_of(db, space), await _run_of(db, other)
    mine, theirs = await space.read(ext="yt-old"), await other.read(ext="yt-other")
    c_ig = await space.read(ext="ig1", platform="instagram")
    for i in range(38):
        await _step(db, run.id, mine.id, key=(REPLY, HIDE, UNHIDE)[i % 3])
    await _step(db, run.id, mine.id, "failed", "platform_refused:forbidden")
    for status, reason, c_id, age in (("skipped", "already_replied", mine.id, timedelta(minutes=5)),
                                      ("skipped", "platform_refused:permission_pending", mine.id, timedelta(0)),
                                      ("failed", "platform_refused:reconnect_required", mine.id, timedelta(0)),
                                      ("failed", "invalid", mine.id, timedelta(0)),
                                      ("ok", None, mine.id, timedelta(hours=25)),
                                      ("ok", None, theirs.id, timedelta(0)), ("ok", None, c_ig.id, timedelta(0))):
        await _step(db, run.id, c_id, status, reason, age=age)
    await _step(db, their_run.id, mine.id)
    await db.commit()

    assert await community_run.youtube_writes(space.ctx(mine)) == 39
    c = await space.read(ext="yt-new")
    assert (await space.run(REPLY, c, text="Merci")).status == "ok"
    await _step(db, run.id, mine.id, "failed", "send_uncertain")
    await db.commit()
    assert await community_run.youtube_writes(space.ctx(mine)) == 40

    fresh = await space.read(ext="yt-fresh")
    hidden = await space.read(ext="yt-hidden")
    hidden.status, hidden.agent_action, hidden.agent_processed_by = "hidden", "hidden", "chain:9"
    await db.commit()
    for key, target, params in ((REPLY, fresh, {"text": "Merci"}), (HIDE, fresh, {}), (UNHIDE, hidden, {})):
        for dry in (False, True):
            got = await space.run(key, target, dry=dry, **params)
            assert (got.status, got.reason) == ("skipped", "quota"), (key, dry)
    for dry in (False, True):
        got = await space.run(REPLY, c, dry=dry, text="Encore")
        assert (got.status, got.reason) == ("skipped", "already_replied"), dry
    assert (await space.run(REPLY, c_ig, text="Merci")).status == "ok"
    assert platform.calls == [("yt-new", "reply", "Merci"), ("ig1", "reply", "Merci")]


@pytest.mark.parametrize("case, error, reason", [
    ("expired", None, "private_reply_expired"),
    ("refused", ig.InstagramError("ig_10", "Permission refusée", 400), "platform_refused:ig_10"),
    ("bad_gateway", ig.InstagramError("http_502", "Bad gateway", 502, transient=True), "send_uncertain"),
    ("timeout", ig.InstagramError("network", "ReadTimeout", 0, transient=True), "send_uncertain"),
])
async def test_private_reply_is_tried_once_and_never_replayed(pg_session, platform, case, error, reason):
    db = pg_session
    space = await _Space().make(db)
    rule = await make_rule(db, space.user, block(RECEIVED), [block(PRIVATE, text="Le lien : music.chapote.fr")])
    c = await space.old_comment(days=8 if case == "expired" else 1)
    platform.error = error
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)

    (run,) = await runs_of(db, rule.id)
    (step,) = await steps_of(db, run.id)
    assert (run.status, step.status, step.reason_code, step.attempts) == ("failed", "failed", reason, 1)
    assert step.output["comment.id"] == c.id and step.output["message"]
    assert platform.calls == ([] if case == "expired" else [("ig-old", "private_reply", "Le lien : music.chapote.fr")])
    if case == "refused":
        assert step.output["message"] == error.describe()
    if reason == "send_uncertain":
        again = await space.run(PRIVATE, c, rule_id=rule.id, text="Le lien")
        assert (again.status, again.reason, len(platform.calls)) == ("skipped", "already_replied", 1)
    c = await _reload(db, c)
    assert c.private_replied_at is None and c.status == "new"


async def test_routine_account_queues_the_reply(pg_session, platform):
    db = pg_session
    space = await _Space().make(db, ig_mode="routine")
    rule = await _price_rule(space)
    c = await space.read(ext="ig1", platform="instagram")
    await cm_chain_engine.tick(db)
    (run,) = await runs_of(db, rule.id)
    (step,) = await steps_of(db, run.id)
    assert (step.status, step.output) == ("ok", {"comment.id": c.id, "queued": True})
    c = await _reload(db, c)
    assert c.pending_action["via"] == f"chain:{rule.id}" and platform.calls == []


async def test_dry_run_refuses_like_run(pg_session, platform):
    db = pg_session
    space = await _Space().make(db)
    old = await space.old_comment()
    c = await space.read()
    space.yt.scopes = ""
    await db.commit()
    for key, target, text_, want in ((PRIVATE, old, "Le lien", ("failed", "private_reply_expired")),
                                     (REPLY, c, "Merci", ("skipped", "platform_refused:permission_pending"))):
        dry = await space.run(key, target, dry=True, text=text_)
        got = await space.run(key, target, text=text_)
        assert (dry.status, dry.reason, dry.output) == (got.status, got.reason, got.output), key
        assert (dry.status, dry.reason) == want and dry.output["message"], key
    assert platform.calls == []


class _Limiter:
    def __init__(self):
        self.keys: list[str] = []

    async def check(self, key):
        self.keys.append(key)
        return True


async def test_trial_spends_no_reply_and_writes_no_step(pg_session, platform, monkeypatch):
    db = pg_session
    space = await _Space().make(db)
    rule = await _price_rule(space)
    await space.read()
    limiter = _Limiter()
    monkeypatch.setattr(actions, "reply_limiter", limiter)
    result = await cm_chain_trial.trial(db, space.user, space.tenant, rule.id)

    (example,) = result["examples"]
    assert [(step["key"], step["status"]) for step in example["steps"]] == [(REPLY, "ok")]
    assert limiter.keys == [] and platform.calls == []
    assert (await db.execute(select(func.count()).select_from(CmChainStep))).scalar_one() == 0
    await cm_chain_engine.tick(db)
    assert limiter.keys == [space.tenant.key] and len(platform.calls) == 1


async def test_dry_run_writes_nothing(pg_session, platform):
    db = pg_session
    space = await _Space().make(db, ig_mode="routine")
    c_yt = await space.read()
    c_ig = await space.read(ext="ig1", platform="instagram")
    old = await space.old_comment()
    before = (await db.execute(select(func.count()).select_from(CmEvent))).scalar_one()

    got = await space.run(REPLY, c_yt, dry=True, text=TEXT)
    assert (got.status, got.output) == ("ok", {"comment.id": c_yt.id, "queued": False})
    got = await space.run(REPLY, c_ig, dry=True, text="Merci")
    assert (got.status, got.output["queued"]) == ("ok", True)
    assert (await space.run(PRIVATE, old, dry=True, text="Le lien")).reason == "private_reply_expired"
    assert (await space.run(HIDE, c_yt, dry=True)).status == "ok"
    assert (await space.run(UNHIDE, c_yt, dry=True)).reason == "already_present"
    assert (await space.run(REPLY, c_yt, dry=True, text="")).reason == "invalid"

    assert platform.calls == []
    for c in (c_yt, c_ig, old):
        c = await _reload(db, c)
        assert c.status == "new" and c.agent_action is None and c.pending_action is None and c.reply_text is None
    assert (await db.execute(select(func.count()).select_from(CmEvent))).scalar_one() == before
    assert (await db.execute(select(func.count()).select_from(CmChainProduced))).scalar_one() == 0
