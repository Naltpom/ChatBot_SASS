"""Commentaire d'appel d'une automatisation (services/bricks/_community_media.py) : `content.target.published` →
tick du moteur → `community.media.comment`. Un seul commentaire par cible toutes règles confondues, épinglage refusé,
cibles hors Instagram ou sans média, compte en mode routine, permission absente, refus certain ou issue incertaine,
limite de débit, cible d'un autre tiroir, catalogue, essai sans appel ni écriture. Vraie base jetable ; API Graph
simulée au niveau HTTP."""
import json
import uuid
from datetime import timedelta

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from chain_helpers import block, make_rule, make_user, runs_of, steps_of
from messages_helpers import IG_ID, FakeGraph, graph_error, ig_account
from src.core.time import utcnow
from src.models.cm import (POST_KIND_STORY, POST_KIND_VIDEO, POST_READY, T_CANCELLED, T_PUBLISHED, CmComment, CmPost,
                           CmTarget)
from src.models.cm_chain import CmChainProduced
from src.models.cm_events import CmEvent
from src.services import cm_bricks, cm_events
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import trial as cm_chain_trial
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.cm.apps.community.inbox import auto_messages as auto
from src.cm.apps.community.inbox import messages
from src.services import instagram_service as ig
from src.services.bricks import _community_media, community
from src.services.cm_bricks_check import check
from src.cm.platforms import instagram as ig_platform
from src.services.rate_limit import RateLimiter

cm_bricks.discover()

PUBLISHED = "content.target.published"
KEY = "community.media.comment"
MEDIA = "17900000000000042"
TEXT = "Commentez SHEET pour recevoir la partition, repère-7f3a"


@pytest.fixture
def world(monkeypatch):
    """Limiteur neuf, propre au test, index du moteur vidé, API Graph simulée."""
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    limiter = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", limiter)
    return FakeGraph.install(monkeypatch)


def _brick() -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == KEY)


async def _target(db, u, acc_id: int, *, platform: str = "instagram", media: str | None = MEDIA,
                  kind: str = POST_KIND_VIDEO, emit: bool = False) -> int:
    """Cible publiée il y a 10 minutes ; `emit` : son événement `content.target.published`."""
    now = utcnow()
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Clair de lune", video_size=10, status=POST_READY,
                  kind=kind)
    db.add(post)
    await db.flush()
    t = CmTarget(post_id=post.id, platform=platform, account_id=acc_id, scheduled_at=now - timedelta(minutes=12),
                 status=T_PUBLISHED, external_id=media, published_at=now - timedelta(minutes=10))
    db.add(t)
    await db.flush()
    if emit:
        cm_events.emit_target(t, "published")
    await db.commit()
    return t.id


async def _drawer(db, *, pin: bool = False, rules: int = 1):
    """Admin de CM, son compte Instagram officiel, `rules` règles « publication en ligne → commentaire d'appel »."""
    u = await make_user(db, f"{uuid.uuid4().hex[:8]}@example.test")
    acc = await ig_account(db, u, messages=False)
    made = [await make_rule(db, u, block(PUBLISHED), [block(KEY, text=TEXT, pin=pin)], title=f"r{i}")
            for i in range(rules)]
    return u, acc, made


async def _events(db, key=None) -> list[CmEvent]:
    q = select(CmEvent).order_by(CmEvent.id).execution_options(populate_existing=True)
    return list((await db.execute(q.where(CmEvent.key == key) if key else q)).scalars())


async def _steps(db, rule) -> list[tuple]:
    out = []
    for run in await runs_of(db, rule.id):
        (step,) = await steps_of(db, run.id)
        out.append((step.status, step.reason_code))
    return out


def _comments(graph) -> int:
    return sum(1 for m, p, *_ in graph.calls if m == "POST" and p.endswith("/comments"))


def _route_comment(monkeypatch, graph, response) -> None:
    """Commentaire (POST /<média>/comments) : `response` (httpx.Response, ou exception levée) ; le reste à `graph`."""
    def handler(request):
        got = graph.handler(request)
        if request.method == "POST" and request.url.path.endswith("/comments"):
            if isinstance(response, Exception):
                raise response
            return response
        return got
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))


async def _play(db, u, tid, *, dry: bool = False, **params) -> cm_bricks.Outcome:
    """La brique jouée seule sur la cible `tid`, dans le tiroir de `u` (exécution 1 d'une règle 1)."""
    tenant = await cm_tenant.tenant(db, u, None)
    ctx = cm_bricks.RunContext(db=db, tenant=tenant, owner=u, rule_id=1, run_id=1, vars={"trigger": {"target.id": tid}},
                               dry=dry)
    brick = _brick()
    return await (brick.dry_run if dry else brick.run)(ctx, {"text": TEXT, **params})


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("pin_ok", [True, False])
async def test_published_target_gets_one_top_level_comment(pg_session, world, pin_ok):
    """Un commentaire de premier niveau sous le média, écrit par le compte (statut « Lu »), épinglé ou non ; aucun
    « commentaire reçu », aucun texte dans les sorties ni dans le bus d'événements."""
    db = pg_session
    world.pin_ok = pin_ok
    u, acc, (rule,) = await _drawer(db, pin=True)
    tid = await _target(db, u, acc.id, emit=True)
    await cm_chain_engine.tick(db)

    (form,) = [f for m, p, _q, f in world.calls if m == "POST" and p.endswith(f"/{MEDIA}/comments")]
    assert form["message"] == TEXT and world.pins() == 1
    (run,) = await runs_of(db, rule.id)
    assert run.status == "succeeded", run.error
    (step,) = await steps_of(db, run.id)
    expected = {"comment.id": step.output["comment.id"], "pinned": pin_ok}
    if not pin_ok:
        expected["message"] = ig_platform.PIN_REFUSED
    assert (step.brick_key, step.status, step.reason_code, step.attempts, step.output) == (KEY, "ok", None, 1,
                                                                                          expected)
    row = await db.get(CmComment, step.output["comment.id"])
    assert (row.external_id, row.media_id, row.status, row.author_id, row.parent_external_id, row.account_id) == \
        ("cta-1", MEDIA, "ignored", IG_ID, None, acc.id)
    produced = (await db.execute(select(CmChainProduced.object_kind, CmChainProduced.object_id)
                                 .where(CmChainProduced.run_id == run.id))).all()
    assert [tuple(p) for p in produced] == [("comment", row.id)]
    events = await _events(db)
    assert [e.key for e in events] == [PUBLISHED, auto.CALL_COMMENT]
    assert (events[1].subject_kind, events[1].subject_id) == ("target", tid)
    assert events[1].data == {"platform": "instagram", "account_id": acc.id, "media_id": MEDIA, "rule_id": rule.id,
                              "run_id": run.id}
    assert TEXT not in json.dumps([step.output, run.vars, [[e.key, e.data, e.dedup] for e in events]],
                                  ensure_ascii=False)
    await cm_chain_engine.tick(db)
    assert _comments(world) == 1 and len(await runs_of(db, rule.id)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_second_rule_on_the_same_target_posts_nothing(pg_session, world):
    db = pg_session
    u, acc, rules = await _drawer(db, rules=2)
    await _target(db, u, acc.id, emit=True)
    await cm_chain_engine.tick(db)

    assert sorted([*await _steps(db, rules[0]), *await _steps(db, rules[1])]) == [
        ("ok", None), ("skipped", "already_present")]
    assert _comments(world) == 1 and len(await _events(db, auto.CALL_COMMENT)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_already_posted_by_the_route_is_present(pg_session, world):
    db = pg_session
    u, acc, (rule,) = await _drawer(db)
    assert await platforms.get("instagram").comment_own_media(db, acc, MEDIA, "Lien en bio", False) == \
        {"id": "cta-1", "pinned": False}
    await _target(db, u, acc.id, emit=True)
    await cm_chain_engine.tick(db)

    assert await _steps(db, rule) == [("skipped", "already_present")]
    assert _comments(world) == 1 and await _events(db, auto.CALL_COMMENT) == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("platform, kind", [("tiktok", POST_KIND_VIDEO), ("youtube", POST_KIND_VIDEO),
                                            ("instagram", POST_KIND_STORY)])
async def test_target_off_instagram_or_story_is_not_supported(pg_session, world, platform, kind):
    db = pg_session
    u, acc, _rules = await _drawer(db)
    tid = await _target(db, u, acc.id, platform=platform, kind=kind)
    for dry in (False, True):
        got = await _play(db, u, tid, dry=dry)
        assert (got.status, got.reason, got.output) == ("skipped", "not_supported", {})
    assert world.calls == [] and await _events(db) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_absent_foreign_or_without_media_is_skipped(pg_session, world):
    db = pg_session
    u, acc, _rules = await _drawer(db)
    stranger, other, _ = await _drawer(db)
    no_media = await _target(db, u, acc.id, media=None)
    foreign = await _target(db, stranger, other.id)
    for dry in (False, True):
        got = await _play(db, u, no_media, dry=dry)
        assert (got.status, got.reason, got.output.get("message")) == ("skipped", "not_found", auto.NO_MEDIA)
        assert (got := await _play(db, u, foreign, dry=dry)).status == "skipped" and got.reason == "not_found"
        for wrong in (None, True, "1"):
            got = await _play(db, u, wrong, dry=dry)
            assert (got.status, got.reason) == ("skipped", "no_target"), wrong
    assert world.calls == [] and await _events(db) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_removed_or_not_published_is_not_found(pg_session, world):
    """Une cible retirée du planning ou annulée n'est jamais commentée, même avec son média encore en ligne."""
    db = pg_session
    u, acc, _rules = await _drawer(db)
    removed, cancelled = await _target(db, u, acc.id), await _target(db, u, acc.id, media="17900000000000043")
    (await db.get(CmTarget, removed)).removed_at = utcnow()
    (await db.get(CmTarget, cancelled)).status = T_CANCELLED
    await db.commit()
    for dry in (False, True):
        for tid in (removed, cancelled):
            got = await _play(db, u, tid, dry=dry)
            assert (got.status, got.reason, got.output) == ("skipped", "not_found",
                                                            {"message": _community_media.NOT_PUBLISHED})
    assert world.calls == [] and await _events(db) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_account_of_another_drawer_or_revoked_is_access_removed(pg_session, world):
    """Cible du tiroir dont le compte Instagram est celui d'un autre tiroir, ou dont les droits ont été retirés."""
    db = pg_session
    u, acc, _rules = await _drawer(db)
    _stranger, other, _ = await _drawer(db)
    borrowed = await _target(db, u, other.id)
    own = await _target(db, u, acc.id, media="17900000000000043")
    acc.revoked_at = utcnow()
    await db.commit()
    for dry in (False, True):
        for tid in (borrowed, own):
            got = await _play(db, u, tid, dry=dry)
            assert (got.status, got.reason, got.output) == ("skipped", "access_removed", {})
    assert world.calls == [] and await _events(db) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_account_refusals_skip_without_any_call(pg_session, world, monkeypatch):
    """Mode routine : not_supported ; permission des commentaires absente : permission_pending ; limiteur plein :
    quota. Rien d'appelé ni de réservé, échecs de suite inchangés."""
    db = pg_session
    u, acc, (rule,) = await _drawer(db)
    acc.mode = "routine"
    await db.commit()
    await _target(db, u, acc.id, emit=True)
    await cm_chain_engine.tick(db)
    assert await _steps(db, rule) == [("skipped", "not_supported")]

    tid = await _target(db, u, acc.id, media="17900000000000043")
    acc.mode, acc.scopes = "api", ig.SCOPES
    await db.commit()
    got = await _play(db, u, tid)
    assert (got.status, got.reason, got.output["message"]) == ("skipped", "platform_refused:permission_pending",
                                                               inbox.PENDING["comments_ig"])
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS])
    await db.commit()
    full = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600)
    monkeypatch.setattr(actions, "reply_limiter", full)
    assert await full.check((await cm_tenant.tenant(db, u, None)).key)
    got = await _play(db, u, tid)
    assert (got.status, got.reason, got.output["message"]) == ("skipped", "quota", messages.TOO_MANY_REPLIES)
    assert world.calls == [] and await _events(db, auto.CALL_COMMENT) == []
    assert (await db.get(type(rule), rule.id, populate_existing=True)).failures_in_row == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_comment_fails_and_withdraws_the_reservation(pg_session, world, monkeypatch):
    db = pg_session
    u, acc, (rule,) = await _drawer(db)
    _route_comment(monkeypatch, world, graph_error(400, 100, "(#100) Media not found"))
    await _target(db, u, acc.id, emit=True)
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)

    (run,) = await runs_of(db, rule.id)
    (step,) = await steps_of(db, run.id)
    assert (run.status, step.status, step.reason_code, step.attempts) == ("failed", "failed",
                                                                          "platform_refused:ig_100", 1)
    assert set(step.output) == {"message"} and step.output["message"]
    assert _comments(world) == 1 and await _events(db, auto.CALL_COMMENT) == []
    assert (await db.execute(select(func.count()).select_from(CmComment))).scalar_one() == 0


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("response", [graph_error(502, 2, "Bad gateway"), httpx.ReadTimeout("délai")])
async def test_uncertain_comment_keeps_the_reservation_and_is_never_redone(pg_session, world, monkeypatch,
                                                                           response):
    db = pg_session
    u, acc, (rule,) = await _drawer(db, pin=True)
    _route_comment(monkeypatch, world, response)
    tid = await _target(db, u, acc.id, emit=True)
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)

    assert await _steps(db, rule) == [("failed", "send_uncertain")]
    assert _comments(world) == 1 and world.pins() == 0
    (run,) = await runs_of(db, rule.id)
    (reserved,) = await _events(db, auto.CALL_COMMENT)
    assert reserved.subject_id == tid and reserved.data["run_id"] == run.id
    # Aucune règle ne repostera : la réservation gardée est trouvée sans rien appeler.
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(world.handler))
    got = await _play(db, u, tid)
    assert (got.status, got.reason) == ("skipped", "already_present") and _comments(world) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_invalid_text_fails_without_any_call(pg_session, world):
    db = pg_session
    u, acc, _rules = await _drawer(db)
    tid = await _target(db, u, acc.id)
    for dry in (False, True):
        for text in ("   ", "x" * (auto.MAX_COMMENT + 1)):
            got = await _play(db, u, tid, dry=dry, text=text)
            assert (got.status, got.reason) == ("failed", "invalid") and got.output["message"]
    assert world.calls == [] and await _events(db) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dry_run_and_trial_call_and_write_nothing(pg_session, world, monkeypatch):
    """Essai de la brique et « Tester sur 7 jours » : aucun appel, aucune réservation, limiteur non consommé ;
    les refus de la brique y sont rendus."""
    db = pg_session
    limiter = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600)
    monkeypatch.setattr(actions, "reply_limiter", limiter)
    u, acc, (rule,) = await _drawer(db, pin=True)
    tid = await _target(db, u, acc.id, emit=True)
    tenant = await cm_tenant.tenant(db, u, None)

    for _ in range(2):
        got = await _play(db, u, tid, dry=True, pin=True)
        assert (got.status, got.output) == ("ok", {"comment.id": None, "pinned": False})
    result = await cm_chain_trial.trial(db, u, tenant, rule.id)
    (example,) = result["examples"]
    assert [(s["key"], s["status"]) for s in example["steps"]] == [(KEY, "ok")]
    assert TEXT not in json.dumps(example["steps"][0].get("output") or {}, ensure_ascii=False)
    assert await platforms.get("instagram").comment_own_media(db, acc, MEDIA, "Lien en bio", False)
    calls = len(world.calls)
    assert (await _play(db, u, tid, dry=True)).reason == "already_present"
    acc.mode = "routine"
    await db.commit()
    assert (await _play(db, u, tid, dry=True)).reason == "not_supported"
    assert len(world.calls) == calls and await _events(db, auto.CALL_COMMENT) == []
    assert await runs_of(db, rule.id) == []
    assert await limiter.check(tenant.key)


def test_catalog_offers_the_brick_with_text_and_pin_only():
    brick = _brick()
    assert check(brick) == [] and cm_bricks.usable(brick)
    assert brick.run is not None and brick.dry_run is not None
    assert (brick.version, brick.provider, brick.needs, brick.effect) == (1, "community", ("target",), "publish")
    assert brick.cost == cm_bricks.Cost({"reply": 1})
    assert brick.outputs == {"comment.id": "comment", "pinned": "bool"}
    props = brick.params["properties"]
    assert brick.params["required"] == ["text"] and set(props) == {"text", "pin"}
    assert props["text"]["maxLength"] == auto.MAX_COMMENT == 2200
    assert props["pin"]["type"] == "boolean" and props["pin"]["default"] is False


def test_brick_is_offered_by_platforms_commenting_their_own_media():
    assert [a.name for a in platforms.ALL if a.supports_media_comment] == ["instagram"]
    without = tuple(a for a in platforms.ALL if not a.supports_media_comment)
    assert KEY not in {b.key for b in community._made(without)}
    assert KEY in {b.key for b in community._made(platforms.ALL)}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_is_saved_with_text_and_pin_only(pg_session):
    u = await make_user(pg_session, f"{uuid.uuid4().hex[:8]}@example.test")
    tenant = await cm_tenant.tenant(pg_session, u, None)
    trigger = block(PUBLISHED)
    rule = await cm_chain.create_rule(pg_session, u, tenant, title="r", enabled=True,
                                      definition={"trigger": trigger, "steps": [block(KEY, text="Commentez SHEET")]})
    assert rule.enabled
    for step in (block(KEY), block(KEY, text="x" * (auto.MAX_COMMENT + 1)), block(KEY, text="a", pin="oui"),
                 block(KEY, text="a", platforms=["instagram"])):
        with pytest.raises(HTTPException) as e:
            await cm_chain.create_rule(pg_session, u, tenant, title="r", definition={"trigger": trigger,
                                                                                    "steps": [step]})
        assert e.value.status_code == 422 and e.value.detail["path"].startswith("steps.1"), step
