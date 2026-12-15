"""Message privé d'une automatisation à l'auteur d'un commentaire (services/bricks/_community_dm.py) : fenêtre de
24 h lue dans la conversation (le commentaire n'a pas l'heure d'un message reçu), commentaire introuvable ou d'un autre
tiroir, plateforme sans message par id, gardes de la réponse privée, compte en mode routine, déclencheur sans
destinataire, texte refusé, essai. Au niveau de la brique, déclencheur message : plateforme autre qu'Instagram, compte
d'un autre tiroir, compte à reconnecter, limite de débit. Vraie base jetable ; API Graph simulée au niveau HTTP."""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete

from chain_helpers import block, make_rule, make_user, runs_of, steps_of
from messages_helpers import IG_ID, FakeGraph, ig_account, message
from src.core.time import utcnow
from src.models.cm import CmComment
from src.services import cm_bricks, ig_live
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.cm.apps.community.inbox import auto_messages as auto
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

RECEIVED = "community.comment.received"
SEND = "community.dm.send"
P = "26000000000000042"
TEXT = "Bonjour, voici le lien de la partition"


@pytest.fixture
def graph(monkeypatch):
    async def nothing(*_a, **_k):
        return None
    monkeypatch.setattr(ig_live, "mark", nothing)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600))
    return FakeGraph.install(monkeypatch)


class _Space:
    """Admin de CM et son compte Instagram en mode API (permissions commentaires et messages)."""

    async def make(self, db):
        self.db = db
        self.user = await make_user(db, f"{uuid.uuid4().hex[:8]}@example.test")
        self.ig = await ig_account(db, self.user)
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    async def rule(self):
        return await make_rule(self.db, self.user, block(RECEIVED, platforms=["instagram"]), [block(SEND, text=TEXT)])

    async def read(self, ext="ig1", author_id=P):
        """Commentaire relu sur Instagram, comme au relevé (événement « reçu » s'il est nouveau)."""
        item = {"id": ext, "text": "le lien ?", "username": "lea", "user_id": author_id,
                "timestamp": utcnow().isoformat() + "Z"}
        c = await inbox.upsert(self.db, self.ig, "instagram", item, media_id="m1", title="Clair de lune",
                               url="https://example.test/v")
        await self.db.commit()
        return c

    async def comment(self, platform="instagram", author_id=P, **fields):
        c = CmComment(owner_user_id=self.user.id, platform=platform, account_id=self.ig.id,
                      external_id=f"c-{uuid.uuid4().hex[:8]}", author="lea", author_id=author_id, text="le lien ?",
                      status="new", media_id="m1", published_at=utcnow(), **fields)
        self.db.add(c)
        await self.db.commit()
        return c

    async def run(self, trigger: dict, dry=False, **params):
        brick = next(b for b in cm_bricks.catalog() if b.key == SEND)
        ctx = cm_bricks.RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=1, run_id=None,
                                   vars={"trigger": trigger, "steps": []}, dry=dry)
        got = await (brick.dry_run if dry else brick.run)(ctx, {"text": TEXT, **params})
        return got.status, got.reason


async def _steps(db, rule) -> list[tuple]:
    out = []
    for run in await runs_of(db, rule.id):
        (step,) = await steps_of(db, run.id)
        out.append((step.status, step.reason_code))
    return out


def _gets(graph) -> int:
    return sum(1 for m, *_ in graph.calls if m == "GET")


async def test_author_who_never_wrote_fails_after_reading_the_conversation(pg_session, graph):
    db = pg_session
    space = await _Space().make(db)
    rule = await space.rule()
    await space.read()
    await cm_chain_engine.tick(db)

    assert await _steps(db, rule) == [("failed", "dm_window_closed")]
    assert _gets(graph) == 1 and graph.sent() == []


async def test_author_who_wrote_an_hour_ago_gets_one_message(pg_session, graph):
    db = pg_session
    space = await _Space().make(db)
    rule = await space.rule()
    graph.conversations[P] = {"id": "conv-1", "messages": [message("m1", P, 60)]}
    await space.read()
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)

    assert await _steps(db, rule) == [("ok", None)]
    assert graph.sent() == [{"recipient": {"id": P}, "message": {"text": TEXT}}]


async def test_deleted_comment_is_not_found(pg_session, graph):
    db = pg_session
    space = await _Space().make(db)
    rule = await space.rule()
    c = await space.read()
    await db.execute(delete(CmComment).where(CmComment.id == c.id))
    await db.commit()
    await cm_chain_engine.tick(db)

    assert await _steps(db, rule) == [("skipped", "not_found")]
    assert graph.calls == []


async def test_comment_of_another_drawer_or_without_author_is_not_found(pg_session, graph):
    db = pg_session
    space, other = await _Space().make(db), await _Space().make(db)
    theirs = await other.comment()
    assert await space.run({"comment.id": theirs.id}) == ("skipped", "not_found")
    assert await space.run({"comment.id": theirs.id}, dry=True) == ("skipped", "not_found")
    anonymous = await space.comment(author_id=None)
    assert await space.run({"comment.id": anonymous.id}) == ("skipped", "not_found")
    assert graph.calls == []


async def test_platform_without_message_by_id_is_not_supported(pg_session, graph):
    space = await _Space().make(pg_session)
    for platform in ("youtube", "facebook", "threads"):
        c = await space.comment(platform=platform)
        assert await space.run({"comment.id": c.id}) == ("skipped", "not_supported"), platform
    assert graph.calls == []


async def test_private_reply_guards(pg_session, graph):
    space = await _Space().make(pg_session)
    graph.conversations[P] = {"id": "conv-1", "messages": [message("m1", P, 60)]}
    own = await space.comment(author_id=IG_ID)
    assert await space.run({"comment.id": own.id}) == ("skipped", "own_comment")
    replied = await space.comment(private_replied_at=utcnow() - timedelta(hours=1))
    assert await space.run({"comment.id": replied.id}) == ("skipped", "already_replied")
    assert await space.run({"comment.id": replied.id}, dry=True) == ("skipped", "already_replied")
    assert graph.calls == []


async def test_routine_account_is_not_supported(pg_session, graph):
    db = pg_session
    space = await _Space().make(db)
    c = await space.comment()
    space.ig.mode = "routine"
    await db.commit()
    assert await space.run({"comment.id": c.id}) == ("skipped", "not_supported")
    assert await space.run({"comment.id": c.id}, dry=True) == ("skipped", "not_supported")
    assert graph.calls == []


async def test_trigger_without_recipient_and_bad_text_are_invalid(pg_session, graph):
    space = await _Space().make(pg_session)
    c = await space.comment()
    assert await space.run({}) == ("failed", "invalid")
    assert await space.run({"thing.id": 3}, dry=True) == ("failed", "invalid")
    assert await space.run({"dm.platform": "instagram", "dm.account": f"instagram:{space.ig.id}",
                            "dm.sender_id": None}) == ("skipped", "not_found")
    assert await space.run({"comment.id": c.id}, text="   ") == ("failed", "invalid")
    assert await space.run({"comment.id": c.id}, text="x" * (auto.MAX_TEXT + 1)) == ("failed", "invalid")
    assert graph.calls == []


async def test_dry_run_reads_and_writes_nothing(pg_session, graph):
    db = pg_session
    space = await _Space().make(db)
    c = await space.comment()
    assert await space.run({"comment.id": c.id}, dry=True) == ("ok", None)
    assert graph.calls == [] and await runs_of(db) == []


@pytest.mark.parametrize("reason", ["reply_blocked_by_flag", "keyword_rule"])
async def test_comment_guards_are_those_of_the_private_reply(pg_session, graph, monkeypatch, reason):
    """Étiquette « never » et règle de mot-clé qui envoie : gardes de `auto_guard` pour une réponse privée."""
    space = await _Space().make(pg_session)
    c = await space.comment()
    asked = []

    async def guard(db, comment, kind):
        asked.append((comment.id, kind))
        return reason
    monkeypatch.setattr(actions, "auto_guard", guard)
    assert await space.run({"comment.id": c.id}) == ("skipped", reason)
    assert await space.run({"comment.id": c.id}, dry=True) == ("skipped", reason)
    assert asked == [(c.id, "private_reply")] * 2 and graph.calls == []


def _dm_trigger(account: str, platform: str = "instagram") -> dict:
    return {"dm.platform": platform, "dm.account": account, "dm.sender_id": P, "dm.received_at": None}


async def test_platform_other_than_instagram_is_not_supported_even_sending_by_id(pg_session, graph, monkeypatch):
    """Compte, `dm.platform` ou commentaire d'une autre plateforme, même capable d'écrire par id : rien ne part sur
    Instagram, en exécution comme en essai."""
    space = await _Space().make(pg_session)
    monkeypatch.setattr(type(platforms.get("facebook")), "supports_dm_by_id", True)
    graph.conversations[P] = {"id": "conv-1", "messages": [message("m1", P, 60)]}
    c = await space.comment(platform="facebook")
    triggers = (_dm_trigger(f"instagram:{space.ig.id}", platform="youtube"),
                _dm_trigger(f"instagram:{space.ig.id}", platform="facebook"),
                _dm_trigger(f"facebook:{space.ig.id}", platform="facebook"),
                {"dm.account": f"facebook:{space.ig.id}", "dm.sender_id": P},
                {"comment.id": c.id})
    for trigger in triggers:
        for dry in (False, True):
            assert await space.run(trigger, dry=dry) == ("skipped", "not_supported"), (trigger, dry)
    assert graph.calls == []


async def test_dm_account_of_another_drawer_is_access_removed(pg_session, graph):
    db = pg_session
    space, other = await _Space().make(db), await _Space().make(db)
    graph.conversations[P] = {"id": "conv-1", "messages": [message("m1", P, 60)]}
    for dry in (False, True):
        assert await space.run(_dm_trigger(f"instagram:{other.ig.id}"), dry=dry) == ("skipped", "access_removed")
    assert graph.calls == []


async def test_dm_account_to_reconnect_fails_without_any_call(pg_session, graph):
    """Jeton expiré : refus à la lecture de la conversation, avant tout appel ; l'essai, qui ne lit rien, passe."""
    db = pg_session
    space = await _Space().make(db)
    space.ig.access_token_expires_at = utcnow() - timedelta(hours=1)
    await db.commit()
    trigger = _dm_trigger(f"instagram:{space.ig.id}")
    assert await space.run(trigger) == ("failed", "platform_refused:reconnect_required")
    assert await space.run(trigger, dry=True) == ("ok", None)
    assert graph.calls == []


async def test_dm_over_the_rate_limit_is_quota_without_any_call(pg_session, graph, monkeypatch):
    """Limite de débit du tiroir atteinte : `skipped quota` sans appel ; l'essai ne la consulte pas."""
    space = await _Space().make(pg_session)
    limiter = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600)
    monkeypatch.setattr(actions, "reply_limiter", limiter)
    assert await limiter.check(space.tenant.key)
    trigger = _dm_trigger(f"instagram:{space.ig.id}")
    assert await space.run(trigger) == ("skipped", "quota")
    assert await space.run(trigger, dry=True) == ("ok", None)
    assert graph.calls == []
