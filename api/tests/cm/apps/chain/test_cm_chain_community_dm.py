"""Message privé d'une automatisation de bout en bout (services/bricks/_community_dm.py) : webhook Instagram signé sur
la vraie route, événement `community.dm.received`, tick du moteur, `community.dm.send`. Un seul envoi pour une rafale,
fenêtre de 24 h, refus d'Instagram, issue incertaine jamais refaite, permission absente, essai sur 7 jours sans appel
ni écriture. Vraie base jetable ; API Graph simulée au niveau HTTP."""
import hashlib
import hmac
import json
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from chain_helpers import block, make_rule, make_user, runs_of, steps_of
from messages_helpers import IG_ID, FakeGraph, graph_error, ig_account, message
from src.core.config import settings
from src.main import app
from src.models.cm_chain import CmChainRule
from src.models.cm_events import CmEvent
from src.services import ig_live
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import trial as cm_chain_trial
from src.cm.core import push as cm_push
from src.cm.core import tenant as cm_tenant
from src.cm.apps.community.inbox import actions
from src.cm.apps.community.inbox import auto_messages as auto
from src.services import instagram_service as ig
from src.services.rate_limit import RateLimiter

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

RECEIVED_KEY = "community.dm.received"
SEND = "community.dm.send"
P = "26000000000000042"
TEXT = "Merci, je reviens vers vous"
RECEIVED = "Mon numéro de commande secret"


@pytest.fixture
def world(pg_session, monkeypatch):
    """Secret du webhook tiré au hasard, tâches de fond du webhook sur la base de test, signaux et notifications
    coupés, limiteur neuf, propre au test, API Graph simulée."""
    secret = secrets.token_hex(32)
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", secret)

    @asynccontextmanager
    async def same_session():
        yield pg_session
    monkeypatch.setattr(ig_live, "AsyncSessionLocal", same_session)

    async def nothing(*_a, **_k):
        return None
    monkeypatch.setattr(ig_live, "mark", nothing)
    monkeypatch.setattr(cm_push, "direct_messages", nothing)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    limiter = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", limiter)
    graph = FakeGraph.install(monkeypatch)
    graph.secret = secret
    return graph


def _ms(minutes_ago: float) -> int:
    return int((datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).timestamp() * 1000)


async def _webhook(graph, mid: str, minutes_ago: float = 1) -> None:
    """Message de P au compte, signé avec le secret de l'app, posté sur la vraie route."""
    body = json.dumps({"object": "instagram", "entry": [{"id": IG_ID, "time": _ms(minutes_ago), "messaging": [
        {"sender": {"id": P}, "recipient": {"id": IG_ID}, "timestamp": _ms(minutes_ago),
         "message": {"mid": mid, "text": RECEIVED}}]}]}).encode()
    signature = "sha256=" + hmac.new(graph.secret.encode(), body, hashlib.sha256).hexdigest()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/api/cm/instagram/webhook", content=body,
                         headers={"x-hub-signature-256": signature, "content-type": "application/json"})
    assert r.status_code == 200 and r.json() == {"ok": True}


async def _drawer(db, graph, *, with_messages: bool = True, last_minutes: int = 1):
    """Admin de CM, son compte Instagram en mode API, règle « message reçu sur ce compte → message privé » ; P a écrit
    au compte il y a `last_minutes` minutes (conversation lue par Instagram)."""
    u = await make_user(db, f"{uuid.uuid4().hex[:8]}@example.test")
    acc = await ig_account(db, u, messages=with_messages)
    rule = await make_rule(db, u, block(RECEIVED_KEY, accounts=[f"instagram:{acc.id}"]), [block(SEND, text=TEXT)])
    graph.conversations[P] = {"id": "conv-1", "messages": [message("m1", P, last_minutes, RECEIVED)]}
    return u, acc, rule


def _route_send(monkeypatch, graph, response: httpx.Response) -> None:
    """Envoi (POST …/messages) répondu par `response` ; le reste par `graph`, qui note chaque appel."""
    def handler(request):
        got = graph.handler(request)
        if request.method == "POST" and request.url.path.endswith(f"/{IG_ID}/messages"):
            return response
        return got
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))


async def _events(db, key=None) -> list[CmEvent]:
    q = select(CmEvent).order_by(CmEvent.id).execution_options(populate_existing=True)
    return list((await db.execute(q.where(CmEvent.key == key) if key else q)).scalars())


async def _steps(db, rule) -> list[tuple]:
    out = []
    for run in await runs_of(db, rule.id):
        (step,) = await steps_of(db, run.id)
        out.append((run.status, step.brick_key, step.status, step.reason_code))
    return out


async def _rule(db, rule) -> CmChainRule:
    return (await db.execute(select(CmChainRule).where(CmChainRule.id == rule.id)
                             .execution_options(populate_existing=True))).scalar_one()


def _posts(graph) -> int:
    return sum(1 for m, *_ in graph.calls if m == "POST")


async def test_message_received_gets_one_reply_without_any_text_kept(pg_session, world):
    """P écrit, un message part avec le texte de la règle ; ni le message de P ni le texte envoyé dans les
    variables de l'exécution, les sorties de l'étape ou le bus d'événements."""
    db = pg_session
    _u, acc, rule = await _drawer(db, world)
    await _webhook(world, "mid-1")
    await cm_chain_engine.tick(db)

    assert world.sent() == [{"recipient": {"id": P}, "message": {"text": TEXT}}]
    (run,) = await runs_of(db, rule.id)
    assert run.status == "succeeded", run.error
    (step,) = await steps_of(db, run.id)
    assert (step.brick_key, step.status, step.reason_code, step.attempts, step.output) == (SEND, "ok", None, 1, {})
    assert run.vars["trigger"]["dm.sender_id"] == P and run.vars["trigger"]["dm.account"] == f"instagram:{acc.id}"
    events = await _events(db)
    assert [e.key for e in events] == [RECEIVED_KEY, auto.SENT]
    assert events[1].data == {"platform": "instagram", "account_id": acc.id, "recipient_id": P, "rule_id": rule.id,
                              "run_id": run.id}
    kept = json.dumps([run.vars, step.output, [[e.key, e.data, e.dedup] for e in events]], ensure_ascii=False)
    assert RECEIVED not in kept and TEXT not in kept
    assert RECEIVED not in json.dumps(step.input, ensure_ascii=False)
    assert (await _rule(db, rule)).failures_in_row == 0


async def test_burst_of_messages_gets_a_single_reply(pg_session, world):
    """3 messages en 2 min, sur deux ticks : un seul envoi, les 2 autres exécutions sautées."""
    db = pg_session
    _u, _acc, rule = await _drawer(db, world)
    await _webhook(world, "mid-1", minutes_ago=2)
    await _webhook(world, "mid-2", minutes_ago=1.5)
    await cm_chain_engine.tick(db)
    await _webhook(world, "mid-3", minutes_ago=0.1)
    await cm_chain_engine.tick(db)

    assert len(world.sent()) == 1
    assert await _steps(db, rule) == [("succeeded", SEND, "ok", None),
                                      ("skipped", SEND, "skipped", "already_replied"),
                                      ("skipped", SEND, "skipped", "already_replied")]
    assert len(await _events(db, auto.SENT)) == 1
    assert (await _rule(db, rule)).failures_in_row == 0


async def test_message_older_than_a_day_fails_without_any_call(pg_session, world):
    """Message daté de 25 h : `failed dm_window_closed`, Instagram jamais appelé, jamais rejoué."""
    db = pg_session
    _u, _acc, rule = await _drawer(db, world, last_minutes=25 * 60)
    await _webhook(world, "mid-old", minutes_ago=25 * 60)
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)

    assert await _steps(db, rule) == [("failed", SEND, "failed", "dm_window_closed")]
    assert world.calls == [] and await _events(db, auto.SENT) == []
    assert (await _rule(db, rule)).failures_in_row == 1


async def test_refused_send_fails_and_withdraws_the_reservation(pg_session, world, monkeypatch):
    """Instagram refuse l'envoi (4xx) : `failed platform_refused:<code>`, réservation retirée, une seule tentative."""
    db = pg_session
    _u, _acc, rule = await _drawer(db, world)
    _route_send(monkeypatch, world, graph_error(400, 100, "(#100) No matching user found"))
    await _webhook(world, "mid-1")
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)

    (run,) = await runs_of(db, rule.id)
    (step,) = await steps_of(db, run.id)
    assert (run.status, step.status, step.reason_code, step.attempts) == ("failed", "failed",
                                                                          "platform_refused:ig_100", 1)
    assert step.output.get("message")
    assert _posts(world) == 1 and await _events(db, auto.SENT) == []


async def test_uncertain_send_keeps_the_reservation_and_is_never_redone(pg_session, world, monkeypatch):
    """Instagram répond 502 à l'envoi : `failed send_uncertain`, réservation gardée ; un nouveau message de P ensuite
    est sauté (`already_replied`) sans second envoi."""
    db = pg_session
    _u, _acc, rule = await _drawer(db, world)
    _route_send(monkeypatch, world, graph_error(502, 2, "Service temporarily unavailable"))
    await _webhook(world, "mid-1", minutes_ago=2)
    await cm_chain_engine.tick(db)
    await cm_chain_engine.tick(db)
    await _webhook(world, "mid-2", minutes_ago=1)
    await cm_chain_engine.tick(db)

    assert await _steps(db, rule) == [("failed", SEND, "failed", "send_uncertain"),
                                      ("skipped", SEND, "skipped", "already_replied")]
    assert _posts(world) == 1
    first = (await runs_of(db, rule.id))[0]
    (reserved,) = await _events(db, auto.SENT)
    assert reserved.data["run_id"] == first.id and reserved.data["recipient_id"] == P


async def test_missing_messages_permission_skips_without_any_call(pg_session, world):
    """Permission « messages » absente : `skipped platform_refused:permission_pending`, rien d'appelé, échecs de
    suite inchangés."""
    db = pg_session
    _u, _acc, rule = await _drawer(db, world, with_messages=False)
    await _webhook(world, "mid-1")
    await cm_chain_engine.tick(db)

    assert await _steps(db, rule) == [("skipped", SEND, "skipped", "platform_refused:permission_pending")]
    assert world.calls == [] and await _events(db, auto.SENT) == []
    assert (await _rule(db, rule)).failures_in_row == 0


async def test_trial_on_seven_days_calls_and_writes_nothing(pg_session, world, monkeypatch):
    """« Tester sur 7 jours » : passages et exemples, message de plus de 24 h compris ; aucun appel Instagram,
    aucune réservation, limiteur non consommé."""
    db = pg_session
    limiter = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600)
    monkeypatch.setattr(actions, "reply_limiter", limiter)
    u, _acc, rule = await _drawer(db, world)
    await _webhook(world, "mid-old", minutes_ago=30 * 60)
    await _webhook(world, "mid-new", minutes_ago=5)
    tenant = await cm_tenant.tenant(db, u, None)

    result = await cm_chain_trial.trial(db, u, tenant, rule.id)
    assert result["count"] == 2 and len(result["examples"]) == 2
    for example in result["examples"]:
        assert example["trigger"]["dm.sender_id"] == P
        assert [(s["key"], s["status"]) for s in example["steps"]] == [(SEND, "ok")]
    assert RECEIVED not in json.dumps(result, ensure_ascii=False)
    assert world.calls == [] and await _events(db, auto.SENT) == []
    assert await runs_of(db, rule.id) == []
    assert await limiter.check(tenant.key)
