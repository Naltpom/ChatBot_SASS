"""Étiqueter, retirer une étiquette et changer le statut d'un commentaire par une automatisation
(services/bricks/_community_run.py) : pose en source « rule », pierre tombale respectée, poses d'une personne ou d'une
IA jamais retirées, porte des étiquettes, statut « Lu » et « contacté », essai sans écriture, anti-boucle et
profondeur. Vraie base jetable ; catalogue réel ; aucune API externe."""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from chain_helpers import block, make_rule, make_user, runs_of, steps_of
from src.core.time import utcnow
from src.models.cm import CmComment, CmCommentFlag, CmFlag, InstagramAccount
from src.models.cm_admin import CmFeatureDefault, CmUserFeature
from src.models.cm_chain import CmChainProduced
from src.models.cm_events import CmEvent
from src.services import cm_bricks, cm_events
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import tenant as cm_tenant
from src.cm.apps.community.flags import service as fl
from src.services.bricks import _community_run as community_run

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

FLAG, UNFLAG, MARK = "community.comment.flag", "community.comment.unflag", "community.comment.mark"
FLAGGED, RECEIVED = "community.comment.flagged", "community.comment.received"


@pytest.fixture(autouse=True)
def fresh_index(monkeypatch):
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))


class _Space:
    """Admin de CM aux étiquettes ouvertes (ou fermées pour lui) et son compte Instagram."""

    async def make(self, db, flags=True):
        self.db = db
        await db.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
        db.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))
        await fl.ensure_system_flags(db)
        self.user = await make_user(db, f"{uuid.uuid4().hex[:8]}@example.test")
        if not flags:
            db.add(CmUserFeature(user_id=self.user.id, key="flags", enabled=False))
        self.ig = InstagramAccount(owner_user_id=self.user.id, mode="routine", username="ghosthands.music")
        db.add(self.ig)
        await db.commit()
        self.tenant = await cm_tenant.tenant(db, self.user, None)
        return self

    async def comment(self, ext="c1", author="lea", status="new", received=False):
        c = CmComment(owner_user_id=self.user.id, platform="instagram", account_id=self.ig.id, external_id=ext,
                      author=author, author_id=f"id-{author}", text="Bravo", status=status, media_id="m1",
                      published_at=utcnow() - timedelta(minutes=5))
        self.db.add(c)
        await self.db.flush()
        if received:
            await cm_events.emit(self.db, RECEIVED, drawer=c, subject=("comment", c.id),
                                 data={"platform": "instagram", "account_id": self.ig.id},
                                 dedup=f"comment:{c.id}:received")
        await self.db.commit()
        return c

    def ctx(self, comment_id, rule_id=1, dry=False):
        return cm_bricks.RunContext(db=self.db, tenant=self.tenant, owner=self.user, rule_id=rule_id, run_id=None,
                                    vars={"trigger": {"comment.id": comment_id}, "steps": []}, dry=dry)

    async def run(self, key, comment_id, rule_id=1, dry=False, **params):
        brick = next(b for b in cm_bricks.catalog() if b.key == key)
        got = await (brick.dry_run if dry else brick.run)(self.ctx(comment_id, rule_id, dry), params)
        await self.db.commit()
        return got


async def _pose(db, c, key):
    return (await db.execute(select(CmCommentFlag).join(CmFlag, CmFlag.id == CmCommentFlag.flag_id).where(
        CmCommentFlag.comment_id == c.id, CmFlag.key == key).execution_options(populate_existing=True))
    ).scalar_one_or_none()


async def _flagged(db, c):
    rows = (await db.execute(select(CmEvent).where(CmEvent.key == FLAGGED, CmEvent.subject_id == c.id)
                             .order_by(CmEvent.id))).scalars().all()
    return [(e.data["source"], e.data["flags"]) for e in rows]


async def _reload(db, c):
    return (await db.execute(select(CmComment).where(CmComment.id == c.id)
                             .execution_options(populate_existing=True))).scalar_one()


async def test_flag_poses_as_rule_with_its_client(pg_session):
    space = await _Space().make(pg_session)
    c = await space.comment()
    got = await space.run(FLAG, c.id, rule_id=7, flags=["Question", "demande_contenu"], value="Vivaldi")
    assert (got.status, got.reason, got.output, got.produced) == ("ok", None, {"comment.id": c.id},
                                                                  (("comment", c.id),))
    pose = await _pose(pg_session, c, "question")
    assert (pose.source, pose.client, pose.confirmed_at, pose.by_user_id) == ("rule", "chain:7", None, space.user.id)
    assert (await _pose(pg_session, c, "demande_contenu")).value == "Vivaldi" and pose.value is None
    assert await _flagged(pg_session, c) == [("rule", ["question", "demande_contenu"])]
    c = await _reload(pg_session, c)
    assert (c.classified_at, c.agent_processed_at, c.agent_action, c.status) == (None, None, None, "new")

    again = await space.run(FLAG, c.id, rule_id=8, flags=["question"])
    assert (again.status, again.reason, again.produced) == ("skipped", "already_present", ())
    assert len(await _flagged(pg_session, c)) == 1


async def test_flag_never_overrides_a_person_or_an_ai(pg_session):
    space = await _Space().make(pg_session)
    x, y = await space.comment("c1"), await space.comment("c2", author="tom")
    await fl.set_flags(pg_session, x, [{"key": "question"}], source="human", client=None, user_id=space.user.id)
    await fl.set_flags(pg_session, y, [{"key": "question"}], source="ai", client="routine", user_id=None)
    await pg_session.commit()
    for row, source in ((x, "human"), (y, "ai")):
        got = await space.run(FLAG, row.id, flags=["question"])
        assert (got.status, got.reason) == ("skipped", "already_present")
        assert (await _pose(pg_session, row, "question")).source == source


async def test_tombstone_of_a_person_is_respected(pg_session):
    space = await _Space().make(pg_session)
    c = await space.comment()
    await space.run(FLAG, c.id, flags=["question"])
    await fl.remove_flag(pg_session, c, "question", source="human", user_id=space.user.id)
    await pg_session.commit()
    for dry in (True, False):
        got = await space.run(FLAG, c.id, rule_id=2, dry=dry, flags=["question"])
        assert (got.status, got.reason, got.produced) == ("skipped", "removed", ()), dry
        assert got.output["message"].startswith(community_run.REMOVED_BY_PERSON)
    assert (await _pose(pg_session, c, "question")).removed_at is not None

    got = await space.run(FLAG, c.id, rule_id=2, flags=["question", "spam"])
    assert got.status == "ok" and "question" in got.output["message"]
    assert (await _pose(pg_session, c, "question")).removed_at is not None
    assert (await _pose(pg_session, c, "spam")).source == "rule"
    assert await _flagged(pg_session, c) == [("rule", ["question"]), ("rule", ["spam"])]


async def test_flag_keeps_the_client_of_a_pose_of_another_rule(pg_session):
    space = await _Space().make(pg_session)
    c = await space.comment()
    await space.run(FLAG, c.id, rule_id=1, flags=["question"])
    got = await space.run(FLAG, c.id, rule_id=2, flags=["question", "spam"])
    assert got.status == "ok"
    assert [(await _pose(pg_session, c, k)).client for k in ("question", "spam")] == ["chain:1", "chain:2"]
    assert await _flagged(pg_session, c) == [("rule", ["question"]), ("rule", ["spam"])]


async def test_flag_of_other_accounts_is_not_supported_unknown_is_invalid(pg_session):
    space = await _Space().make(pg_session)
    for key, status in (("vip", "active"), ("vieille", "archived")):
        pg_session.add(CmFlag(owner_user_id=space.user.id, key=key, label=key, created_by="user", status=status,
                              accounts=["instagram:999999"] if status == "active" else []))
    await pg_session.commit()
    c = await space.comment()
    for dry in (True, False):
        got = await space.run(FLAG, c.id, dry=dry, flags=["vip"])
        assert (got.status, got.reason, got.produced) == ("skipped", "not_supported", ()), dry
        assert got.output["message"] == f"{community_run.OTHER_ACCOUNTS} (vip)"
        got = await space.run(FLAG, c.id, dry=dry, flags=["vip", "vieille"])
        assert (got.status, got.reason) == ("failed", "invalid") and "vieille" in got.output["message"], dry
    got = await space.run(FLAG, c.id, flags=["vip", "question"])
    assert got.status == "ok" and got.output["message"] == f"{community_run.OTHER_ACCOUNTS} (vip)"
    assert await _pose(pg_session, c, "vip") is None and await _flagged(pg_session, c) == [("rule", ["question"])]


async def test_flag_is_committed_by_the_engine_only(pg_session):
    space = await _Space().make(pg_session)
    c = await space.comment()
    got = await community_run.functions("flag")["run"](space.ctx(c.id), {"flags": ["question"]})
    assert got.status == "ok" and await _pose(pg_session, c, "question") is not None
    await pg_session.rollback()
    await pg_session.refresh(c)
    assert await _pose(pg_session, c, "question") is None and await _flagged(pg_session, c) == []


async def test_flag_refusals_are_the_same_in_the_trial(pg_session):
    space = await _Space().make(pg_session)
    own = await space.comment("c1", author="ghosthands.music")
    c = await space.comment("c2")
    for dry in (True, False):
        got = await space.run(FLAG, own.id, dry=dry, flags=["question"])
        assert (got.status, got.reason) == ("skipped", "own_comment"), dry
        got = await space.run(FLAG, c.id, dry=dry, flags=["inconnue"])
        assert (got.status, got.reason) == ("failed", "invalid") and "inconnue" in got.output["message"], dry
        for key in (FLAG, UNFLAG, MARK):
            got = await space.run(key, 999_999, dry=dry, flags=["question"], status="ignored")
            assert (got.status, got.reason, got.output) == ("skipped", "not_found", {"comment.id": 999_999}), key
    assert await _flagged(pg_session, own) == [] and await _flagged(pg_session, c) == []


async def test_unflag_removes_only_poses_of_an_automation(pg_session):
    space = await _Space().make(pg_session)
    x, y, z = await space.comment("c1"), await space.comment("c2", author="tom"), await space.comment("c3", "eva")
    await fl.set_flags(pg_session, x, [{"key": "question"}], source="human", client=None, user_id=space.user.id)
    await fl.set_flags(pg_session, y, [{"key": "question"}], source="ai", client="routine", user_id=None)
    await pg_session.commit()
    await space.run(FLAG, z.id, rule_id=3, flags=["question"])
    for row in (x, y):
        for dry in (True, False):
            got = await space.run(UNFLAG, row.id, dry=dry, flags=["question"])
            assert (got.status, got.reason, got.produced) == ("skipped", "flag_locked", ()), dry
            assert got.output["message"].startswith(community_run.FLAG_LOCKED)
            assert got.output["message"] != fl.MESSAGES["flag_locked"]
        assert (await _pose(pg_session, row, "question")).removed_at is None

    got = await space.run(UNFLAG, z.id, rule_id=4, dry=True, flags=["question"])
    assert got.status == "ok" and await _pose(pg_session, z, "question") is not None
    got = await space.run(UNFLAG, z.id, rule_id=4, flags=["question", "spam"])
    assert (got.status, got.produced) == ("ok", (("comment", z.id),))
    assert await _pose(pg_session, z, "question") is None
    got = await space.run(UNFLAG, z.id, rule_id=4, flags=["question"])
    assert (got.status, got.reason) == ("skipped", "already_present")


async def test_unflag_confirmed_pose_of_an_automation_is_locked(pg_session):
    space = await _Space().make(pg_session)
    c = await space.comment()
    await space.run(FLAG, c.id, flags=["question", "spam"])
    await fl.confirm_flag(pg_session, c, "question", user_id=space.user.id)
    await pg_session.commit()
    got = await space.run(UNFLAG, c.id, flags=["question", "spam"])
    assert got.status == "ok" and "question" in got.output["message"]
    assert (await _pose(pg_session, c, "question")).removed_at is None
    assert await _pose(pg_session, c, "spam") is None


async def test_unflag_keeps_removals_done_when_a_later_key_fails(pg_session, monkeypatch):
    space = await _Space().make(pg_session)
    c = await space.comment()
    await space.run(FLAG, c.id, flags=["question", "spam"])
    remove = fl.remove_flag

    async def vanished(db, row, key, **kw):
        if key == "spam":
            raise fl.FlagError("unknown_flag", key)
        await remove(db, row, key, **kw)

    monkeypatch.setattr(fl, "remove_flag", vanished)
    got = await space.run(UNFLAG, c.id, flags=["question", "spam"])
    assert (got.status, got.output["message"]) == ("ok", f"{fl.MESSAGES['unknown_flag']} (spam)")
    await pg_session.rollback()
    assert await _pose(pg_session, c, "question") is None and await _pose(pg_session, c, "spam") is not None


async def test_owner_without_flags_has_no_flag_bricks_and_closed_door_skips(pg_session):
    space = await _Space().make(pg_session, flags=False)
    keys = {b["key"] for b in (await cm_chain.catalog_for(pg_session, space.user, space.tenant))["bricks"]}
    assert FLAG not in keys and UNFLAG not in keys and MARK in keys
    c = await space.comment()
    for key in (FLAG, UNFLAG):
        for dry in (True, False):
            got = await space.run(key, c.id, dry=dry, flags=["question"])
            assert (got.status, got.reason, got.produced) == ("skipped", "flags_off", ()), (key, dry)
    assert await _pose(pg_session, c, "question") is None


async def test_mark_ignored_is_read_without_agent_mark(pg_session):
    space = await _Space().make(pg_session)
    c = await space.comment()
    got = await space.run(MARK, c.id, dry=True, status="ignored")
    assert got.status == "ok" and (await _reload(pg_session, c)).status == "new"
    got = await space.run(MARK, c.id, rule_id=5, status="ignored")
    assert (got.status, got.output, got.produced) == ("ok", {"comment.id": c.id}, (("comment", c.id),))
    c = await _reload(pg_session, c)
    assert (c.status, c.agent_processed_at, c.agent_processed_by, c.agent_action) == ("ignored", None, None, None)
    for dry in (True, False):
        got = await space.run(MARK, c.id, rule_id=5, dry=dry, status="ignored")
        assert (got.status, got.reason, got.produced) == ("skipped", "already_present", ()), dry


async def test_mark_changes_only_a_comment_to_handle(pg_session):
    space = await _Space().make(pg_session)
    hidden, replied = await space.comment("c1", status="hidden"), await space.comment("c2", status="replied")
    queued = await space.comment("c3")
    queued.pending_action = {"type": "reply", "text": "Merci", "via": "chain:9"}
    await pg_session.commit()
    for row, status in ((hidden, "hidden"), (replied, "replied"), (queued, "new")):
        for dry in (True, False):
            got = await space.run(MARK, row.id, dry=dry, status="contacted")
            assert (got.status, got.reason, got.produced) == ("skipped", "already_present", ()), (status, dry)
            assert got.output["message"] == community_run.DONE
        assert (await _reload(pg_session, row)).status == status


async def test_mark_contacted_spreads_to_the_new_comments_of_the_person(pg_session):
    space = await _Space().make(pg_session)
    c = await space.comment("c1")
    same = await space.comment("c2")
    read = await space.comment("c3", status="ignored")
    other = await space.comment("c4", author="tom")
    got = await space.run(MARK, c.id, status="contacted")
    assert got.status == "ok"
    statuses = [(await _reload(pg_session, row)).status for row in (c, same, read, other)]
    assert statuses == ["contacted", "contacted", "ignored", "new"]


async def test_trial_writes_nothing(pg_session):
    space = await _Space().make(pg_session)
    c = await space.comment()
    await fl.set_flags(pg_session, c, [{"key": "spam"}], source="rule", client="chain:1", user_id=None)
    await pg_session.commit()
    before = (await pg_session.execute(select(CmEvent.id))).scalars().all()
    for key, params in ((FLAG, {"flags": ["question"]}), (UNFLAG, {"flags": ["spam"]}), (MARK, {"status": "ignored"})):
        assert (await space.run(key, c.id, dry=True, **params)).status == "ok", key
    assert await _pose(pg_session, c, "question") is None
    assert (await _pose(pg_session, c, "spam")).removed_at is None
    assert (await _reload(pg_session, c)).status == "new"
    assert (await pg_session.execute(select(CmEvent.id))).scalars().all() == before


async def test_own_label_does_not_retrigger_the_rule_others_chain_to_depth_max(pg_session):
    """R0 « reçu → question » ; R1 « étiqueté (toute étiquette) → spam » ; R2 « étiqueté spam → insulte » ;
    R3 « étiqueté insulte → menace ». R1 n'est jamais redéclenché par les étiquettes posées ensuite sur ce
    commentaire ; chaque règle suivante le prend à la profondeur + 1, R3 est refusée à MAX_DEPTH."""
    space = await _Space().make(pg_session)
    db = pg_session
    r0 = await make_rule(db, space.user, block(RECEIVED), [block(FLAG, flags=["question"])], title="r0")
    r1 = await make_rule(db, space.user, block(FLAGGED), [block(FLAG, flags=["spam"])], title="r1")
    r2 = await make_rule(db, space.user, block(FLAGGED, flags=["spam"]), [block(FLAG, flags=["insulte"])],
                         title="r2")
    r3 = await make_rule(db, space.user, block(FLAGGED, flags=["insulte"]), [block(FLAG, flags=["menace"])],
                         title="r3")
    c = await space.comment(received=True)
    for _ in range(6):
        await cm_chain_engine.tick(db)

    runs = {r.rule_id: r for r in await runs_of(db)}
    assert [len(await runs_of(db, r.id)) for r in (r0, r1, r2, r3)] == [1, 1, 1, 1]
    assert [(runs[r.id].depth, runs[r.id].status, runs[r.id].error) for r in (r0, r1, r2, r3)] == [
        (0, "succeeded", None), (1, "succeeded", None), (2, "succeeded", None),
        (cm_chain_engine.MAX_DEPTH, "skipped", "depth_max")]
    assert runs[r1.id].parent_run_id == runs[r0.id].id
    (step,) = await steps_of(db, runs[r1.id].id)
    assert (step.brick_key, step.status, step.output) == (FLAG, "ok", {"comment.id": c.id})
    produced = (await db.execute(select(CmChainProduced.rule_id).where(CmChainProduced.object_kind == "comment",
                                                                       CmChainProduced.object_id == c.id))).all()
    assert sorted(rule_id for (rule_id,) in produced) == sorted([r0.id, r1.id, r2.id])
    assert await _flagged(db, c) == [("rule", ["question"]), ("rule", ["spam"]), ("rule", ["insulte"])]
    assert await _pose(db, c, "menace") is None
    assert (await _pose(db, c, "spam")).client == f"chain:{r1.id}"
