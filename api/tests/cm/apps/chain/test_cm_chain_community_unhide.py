"""Réafficher un commentaire par une automatisation (services/bricks/_community_run.py) : masquer puis réafficher, une
seule tentative, compte de la routine, commentaire masqué par une personne jamais réaffiché, masquage réservé jamais
réaffiché, statut et « Remettre à traiter » d'une personne pendant l'appel gardés, copie périmée de la session relue.
Vraie base jetable ; catalogue réel ; plateforme simulée."""
import uuid

import pytest
from sqlalchemy import select, update

from chain_helpers import make_user
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmComment, InstagramAccount
from src.models.youtube import YouTubeAccount
from src.services import cm_bricks
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.services import youtube_service as yt
from src.services.bricks import _community_run as community_run
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

HIDE, UNHIDE = community_run.KEYS["hide"], community_run.KEYS["unhide"]


class _Platform:
    """Appels à la plateforme notés ; `error` levée si posée, `during` jouée pendant l'appel si posée."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.error = None
        self.during = None

    async def __call__(self, db, c, acc, kind):
        self.calls.append((c.external_id, kind))
        if self.during is not None:
            await self.during(db, c)
        if self.error is not None:
            raise self.error


@pytest.fixture
def platform(monkeypatch):
    monkeypatch.setattr(settings, "YOUTUBE_COMMENTS_ENABLED", True)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600))
    fake = _Platform()

    async def call(db, c, acc, kind, text):
        await fake(db, c, acc, kind)

    async def hide_comment(db, acc, c, hidden):
        await fake(db, c, acc, "hide" if hidden else "unhide")
    monkeypatch.setattr(inbox, "call_platform", call)
    for name in ("youtube", "instagram"):
        monkeypatch.setattr(platforms.get(name), "hide_comment", hide_comment)
    return fake


async def _space(db, ig_mode="api"):
    user = await make_user(db, f"{uuid.uuid4().hex[:8]}@example.test")
    db.add_all([YouTubeAccount(owner_user_id=user.id, channel_id="UC-ghost", title="Ghost",
                               scopes=yt.SCOPE_FORCE_SSL),
                InstagramAccount(owner_user_id=user.id, mode=ig_mode, username="ghosthands.music")])
    await db.commit()
    return user, await cm_tenant.tenant(db, user, None)


async def _comment(db, user, platform="youtube", **fields):
    model = YouTubeAccount if platform == "youtube" else InstagramAccount
    acc = (await db.execute(select(model).where(model.owner_user_id == user.id))).scalar_one()
    c = CmComment(owner_user_id=user.id, platform=platform, account_id=acc.id, external_id=f"{platform}-1",
                  author="alice", author_id="a1", text="spam spam", media_id="v1", published_at=utcnow(),
                  **{"status": "new", **fields})
    db.add(c)
    await db.commit()
    return c


def _by_chain(rule_id=9) -> dict:
    return {"status": "hidden", "agent_action": "hidden", "agent_processed_by": f"chain:{rule_id}",
            "agent_processed_at": utcnow()}


async def _run(db, user, tenant, key, c, rule_id=1, dry=False):
    brick = next(b for b in cm_bricks.catalog() if b.key == key)
    ctx = cm_bricks.RunContext(db=db, tenant=tenant, owner=user, rule_id=rule_id, run_id=None,
                               vars={"trigger": {"comment.id": c.id}, "steps": []}, dry=dry)
    return await (brick.dry_run if dry else brick.run)(ctx, {})


async def _reload(db, c):
    return (await db.execute(select(CmComment).where(CmComment.id == c.id)
                             .execution_options(populate_existing=True))).scalar_one()


async def test_hide_then_unhide(pg_session, platform):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user)
    got = await _run(db, user, tenant, HIDE, c, rule_id=5)
    assert (got.status, got.produced) == ("ok", (("comment", c.id),))
    c = await _reload(db, c)
    assert (c.status, c.agent_action, c.agent_processed_by) == ("hidden", "hidden", "chain:5")
    assert (await _run(db, user, tenant, HIDE, c, rule_id=6)).reason == "already_present"

    got = await _run(db, user, tenant, UNHIDE, c, rule_id=6)
    assert (got.status, got.attempts, got.produced) == ("ok", 1, (("comment", c.id),))
    c = await _reload(db, c)
    assert (c.status, c.agent_action, c.agent_processed_by, c.agent_note) == ("new", "skipped", "chain:6", "unhidden")
    assert (await _run(db, user, tenant, UNHIDE, c, rule_id=6)).reason == "already_present"
    assert platform.calls == [("youtube-1", "hide"), ("youtube-1", "unhide")]


@pytest.mark.parametrize("error, reason, produced", [
    (yt.YouTubeError("forbidden", "Accès refusé", 403), "platform_refused:forbidden", ()),
    (yt.YouTubeError("backendError", "", 503), "send_uncertain", True),
])
async def test_unhide_is_tried_once(pg_session, platform, error, reason, produced):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user, **_by_chain())
    platform.error = error
    got = await _run(db, user, tenant, UNHIDE, c)
    assert (got.status, got.reason, len(platform.calls)) == ("failed", reason, 1)
    assert got.produced == ((("comment", c.id),) if produced else ())
    assert not db.in_transaction()
    assert (await _reload(db, c)).status == "hidden"


async def test_unhide_on_routine_account_is_not_supported(pg_session, platform):
    db = pg_session
    user, tenant = await _space(db, ig_mode="routine")
    c = await _comment(db, user, platform="instagram", **_by_chain())
    for dry in (False, True):
        got = await _run(db, user, tenant, UNHIDE, c, dry=dry)
        assert (got.status, got.reason) == ("skipped", "not_supported") and got.output["message"]
    assert platform.calls == []


@pytest.mark.parametrize("fields", [
    {"status": "hidden"},
    {"status": "hidden", "agent_action": "skipped", "agent_processed_by": "chain:9"},
    {"status": "hidden", "agent_action": "hidden", "agent_processed_by": "human"},
])
async def test_comment_hidden_by_a_person_is_never_unhidden(pg_session, platform, fields):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user, **fields)
    for dry in (False, True):
        got = await _run(db, user, tenant, UNHIDE, c, dry=dry)
        assert (got.status, got.reason, got.produced) == ("skipped", "already_present", ()), dry
        assert got.output["message"] == community_run.HIDDEN_ELSEWHERE
        assert "par une personne" not in got.output["message"]
    assert platform.calls == [] and (await _reload(db, c)).status == "hidden"


async def test_comment_hidden_by_the_service_token_is_unhidden(pg_session, platform):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user, agent_action="hidden", agent_processed_by=inbox.agent_client(),
                       agent_processed_at=utcnow())
    got = await _run(db, user, tenant, UNHIDE, c, rule_id=4)
    assert got.status == "ok" and platform.calls == [("youtube-1", "unhide")]
    c = await _reload(db, c)
    assert (c.status, c.agent_action, c.agent_processed_by) == ("new", "skipped", "chain:4")


async def test_status_changed_by_a_person_during_the_call_is_kept(pg_session, platform):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user, **_by_chain())

    async def person_marks_it_read(db_, c_):
        await db_.execute(update(CmComment).where(CmComment.id == c_.id).values(status="ignored")
                          .execution_options(synchronize_session=False))
        await db_.commit()
    platform.during = person_marks_it_read
    got = await _run(db, user, tenant, UNHIDE, c, rule_id=4)
    assert got.status == "ok" and len(platform.calls) == 1
    c = await _reload(db, c)
    assert (c.status, c.agent_action, c.agent_processed_by) == ("ignored", "skipped", "chain:4")


async def test_hiding_reserved_by_an_automation_is_never_unhidden(pg_session, platform):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user, agent_action="hidden", agent_processed_by="chain:9", agent_processed_at=utcnow(),
                       agent_note=actions.RESERVED)
    for dry in (False, True):
        got = await _run(db, user, tenant, UNHIDE, c, dry=dry)
        assert (got.status, got.reason, got.produced) == ("skipped", "already_present", ()), dry
        assert got.output["message"] == community_run.HIDING
    c = await _reload(db, c)
    assert platform.calls == [] and (c.agent_action, c.agent_note) == ("hidden", actions.RESERVED)


async def test_reopen_by_a_person_during_the_call_is_kept(pg_session, platform):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user, **_by_chain())

    async def person_reopens_it(db_, c_):
        await db_.execute(update(CmComment).where(CmComment.id == c_.id).values(
            status="new", agent_action="skipped", agent_processed_by="human", agent_note="unhidden")
            .execution_options(synchronize_session=False))
        await db_.commit()
    platform.during = person_reopens_it
    got = await _run(db, user, tenant, UNHIDE, c, rule_id=4)
    assert got.status == "ok" and len(platform.calls) == 1
    c = await _reload(db, c)
    assert (c.status, c.agent_action, c.agent_processed_by, c.agent_note) == ("new", "skipped", "human", "unhidden")


async def _changed_behind_the_session(db, c, **fields):
    """Ligne changée en base sans toucher la copie de la session (une autre requête du même moteur)."""
    await db.execute(update(CmComment).where(CmComment.id == c.id).values(**fields)
                     .execution_options(synchronize_session=False))


async def test_guard_reads_the_reopened_comment_not_the_session_copy(pg_session, platform):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user, **_by_chain())
    await _changed_behind_the_session(db, c, status="new", agent_action="skipped", agent_processed_by="human",
                                      agent_note="unhidden")
    assert c.status == "hidden"
    for dry in (True, False):
        got = await _run(db, user, tenant, UNHIDE, c, dry=dry)
        assert (got.status, got.reason) == ("skipped", "already_present"), dry
    assert platform.calls == []


async def test_guard_reads_the_hidden_comment_not_the_session_copy(pg_session, platform):
    db = pg_session
    user, tenant = await _space(db)
    c = await _comment(db, user)
    await _changed_behind_the_session(db, c, **_by_chain())
    assert c.status == "new"
    got = await _run(db, user, tenant, UNHIDE, c, rule_id=4)
    assert got.status == "ok" and platform.calls == [("youtube-1", "unhide")]
