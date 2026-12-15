"""cm.chapote.fr : message privé d'une automatisation (services/cm_inbox_auto_messages) : ordre des refus, réservation
de 24 h par règle, personne et compte, lecture de la conversation, refus certain ou issue incertaine de l'envoi,
envois concurrents, essai sans écriture. API Graph Instagram simulée au niveau HTTP. Vraie base jetable."""
import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.time import utcnow
from src.models.cm_events import CmEvent
from src.services import cm_events
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.cm.apps.community.inbox import auto_messages as auto
from src.cm.apps.community.inbox import messages
from src.cm.core import tenant as cm_tenant
from src.services import ig_live
from src.services import instagram_service as ig
from src.cm.platforms import instagram as ig_platform
from src.services.rate_limit import RateLimiter

from messages_helpers import IG_ID, FakeGraph, graph_error, ig_account, make_user, message

RULE = 7
RUN = 41
P = "555"
TEXT = "Merci, je reviens vers vous"
RECEIVED = "Mon numéro de commande secret"
Result = actions.AutoResult
ALREADY = Result("skipped", "already_replied", auto.ALREADY_SENT)
WINDOW = Result("failed", "dm_window_closed", ig_platform.DM_WINDOW_MESSAGE)


@pytest.fixture
def limiter(monkeypatch):
    """Limiteur neuf à chaque test (préfixe propre : Redis partagé ou mémoire du processus)."""
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


@pytest.fixture
def graph(monkeypatch):
    async def mark(_ids):
        return None
    monkeypatch.setattr(ig_live, "mark", mark)
    return FakeGraph.install(monkeypatch)


def _iso(minutes_ago: float) -> str:
    """Heure du message reçu comme la sortie `trigger.dm.received_at` : ISO 8601 en UTC terminé par « Z »."""
    at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=minutes_ago)
    return at.isoformat() + "Z"


async def _drawer(db, graph, *, with_messages: bool = True, last_minutes: int = 30):
    """Personne, compte Instagram et tiroir ; P a écrit au compte il y a `last_minutes` minutes."""
    u = await make_user(db, f"{uuid.uuid4().hex[:8]}@t.dev")
    acc = await ig_account(db, u, messages=with_messages)
    graph.conversations[P] = {"id": "conv-1", "messages": [message("m1", P, last_minutes, RECEIVED)]}
    return u, acc, await cm_tenant.tenant(db, u, None)


async def _send(db, t, acc, at="fresh", *, rule=RULE, run=RUN, text=TEXT, who=P):
    """`at` : heure du message reçu ; par défaut il y a 5 minutes."""
    return await auto.send_dm(db, t, acc.id, who, text, _iso(5) if at == "fresh" else at, rule_id=rule, run_id=run)


async def _events(db) -> list[CmEvent]:
    return list((await db.execute(select(CmEvent).order_by(CmEvent.id))).scalars())


async def _reserve(db, acc, hours_ago: float, rule=RULE):
    """Réservation posée il y a `hours_ago` heures (même forme que celle du service)."""
    at = utcnow() - timedelta(hours=hours_ago)
    dedup = f"dm:{rule}:instagram:{acc.id}:{P}:{uuid.uuid4().hex[:6]}"
    await cm_events.emit(db, auto.SENT, drawer=acc, subject=(auto.SUBJECT, acc.id), dedup=dedup,
                         data={"platform": "instagram", "account_id": acc.id, "recipient_id": P, "rule_id": rule,
                               "run_id": 1})
    await db.commit()
    await db.execute(update(CmEvent).where(CmEvent.dedup == dedup).values(occurred_at=at))
    await db.commit()


def _route_send(monkeypatch, graph, response):
    """Envoi (POST …/messages) : `response` (httpx.Response, ou exception levée) ; le reste à `graph`."""
    def handler(request):
        got = graph.handler(request)
        if request.method == "POST" and request.url.path.endswith(f"/{IG_ID}/messages"):
            if isinstance(response, Exception):
                raise response
            return response
        return got
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))


def _posts(graph) -> int:
    return sum(1 for m, *_ in graph.calls if m == "POST")


def _reading_token(monkeypatch) -> None:
    """Jeton lu après une relecture du compte, qui ouvre une transaction pendant l'envoi."""
    valid_token = ig.valid_token

    async def reading_token(db, account):
        await db.refresh(account)
        return await valid_token(db, account)
    monkeypatch.setattr(ig, "valid_token", reading_token)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sends_once_and_reserves_without_any_text(pg_session, graph, limiter):
    u, acc, t = await _drawer(pg_session, graph)
    assert await _send(pg_session, t, acc) == Result("ok", called=True)
    assert graph.sent() == [{"recipient": {"id": P}, "message": {"text": TEXT}}]
    assert not pg_session.in_transaction()
    (ev,) = await _events(pg_session)
    assert (ev.key, ev.subject_kind, ev.subject_id, ev.owner_user_id) == (auto.SENT, "instagram_account", acc.id, u.id)
    assert ev.data == {"platform": "instagram", "account_id": acc.id, "recipient_id": P, "rule_id": RULE,
                       "run_id": RUN}
    assert ev.dedup.startswith(f"dm:{RULE}:instagram:{acc.id}:{P}:")
    dump = json.dumps([[e.key, e.data, e.dedup] for e in await _events(pg_session)])
    assert TEXT not in dump and RECEIVED not in dump
    # Un 2ᵉ message de P : réservation trouvée avant tout appel à Instagram.
    n = len(graph.calls)
    assert await _send(pg_session, t, acc, run=RUN + 1) == ALREADY
    assert len(graph.calls) == n and len(await _events(pg_session)) == 1
    # Une autre règle, ou une autre personne, n'est pas concernée par cette réservation.
    assert await _send(pg_session, t, acc, rule=RULE + 1) == Result("ok", called=True)
    graph.conversations["777"] = {"id": "conv-2", "messages": [message("m2", "777", 10)]}
    assert await _send(pg_session, t, acc, who="777") == Result("ok", called=True)
    assert len(graph.sent()) == 3


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refusals_in_order_without_any_call(pg_session, graph, monkeypatch):
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    u, acc, t = await _drawer(pg_session, graph)
    other = await cm_tenant.tenant(pg_session, await make_user(pg_session, "b@t.dev"), None)
    assert await lim.check(t.key)          # seule place du limiteur prise
    await _reserve(pg_session, acc, 1)
    acc.mode, acc.scopes, acc.revoked_at = "routine", ig.SCOPES, utcnow()
    await pg_session.commit()
    old = _iso(24 * 60)
    assert await _send(pg_session, other, acc, old) == Result("skipped", "access_removed")
    assert await _send(pg_session, t, acc, old) == Result("skipped", "access_removed")
    acc.revoked_at = None
    await pg_session.commit()
    assert await _send(pg_session, t, acc, old) == Result("skipped", "not_supported", inbox.PENDING["routine_dm"])
    acc.mode = "api"
    await pg_session.commit()
    assert await _send(pg_session, t, acc, old) == Result("skipped", "platform_refused:permission_pending",
                                                          inbox.PENDING["messages_ig"])
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    await pg_session.commit()
    assert await _send(pg_session, t, acc, old) == WINDOW
    assert await _send(pg_session, t, acc) == ALREADY
    await pg_session.execute(update(CmEvent).values(occurred_at=utcnow() - timedelta(hours=25)))
    await pg_session.commit()
    assert await _send(pg_session, t, acc) == Result("skipped", "quota", messages.TOO_MANY_MESSAGES)
    assert not pg_session.in_transaction()
    assert graph.calls == [] and len(await _events(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_invalid_text_or_recipient(pg_session, graph, limiter):
    _u, acc, t = await _drawer(pg_session, graph)
    assert (await _send(pg_session, t, acc, text="   ")).reason == "invalid"
    assert (await _send(pg_session, t, acc, text="x" * (auto.MAX_TEXT + 1))).reason == "invalid"
    assert await _send(pg_session, t, acc, who="") == Result("failed", "invalid", auto.NO_RECIPIENT)
    assert graph.calls == [] and await _events(pg_session) == []
    assert await _send(pg_session, t, acc, text="x" * auto.MAX_TEXT) == Result("ok", called=True)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reservation_lasts_24_hours(pg_session, graph, limiter):
    _u, acc, t = await _drawer(pg_session, graph)
    await _reserve(pg_session, acc, 23.9)
    assert await _send(pg_session, t, acc) == ALREADY
    await pg_session.execute(update(CmEvent).values(occurred_at=utcnow() - timedelta(hours=24, minutes=1)))
    await pg_session.commit()
    assert await _send(pg_session, t, acc) == Result("ok", called=True)
    assert len(graph.sent()) == 1 and len(await _events(pg_session)) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_received_24_hours_ago_closes_the_window_without_any_call(pg_session, graph, limiter):
    _u, acc, t = await _drawer(pg_session, graph, last_minutes=10)
    assert await _send(pg_session, t, acc, _iso(24 * 60)) == WINDOW
    assert await _send(pg_session, t, acc, datetime.now(timezone.utc) - timedelta(hours=30)) == WINDOW
    assert graph.calls == [] and await _events(pg_session) == []
    assert await _send(pg_session, t, acc, _iso(23 * 60 + 59)) == Result("ok", called=True)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("conversation", ["old", "none"])
async def test_closed_window_in_conversation_sends_nothing(pg_session, graph, limiter, conversation):
    _u, acc, t = await _drawer(pg_session, graph, last_minutes=25 * 60)
    if conversation == "none":
        graph.conversations.clear()
    assert await _send(pg_session, t, acc, None) == WINDOW
    assert not pg_session.in_transaction()
    assert _posts(graph) == 0 and await _events(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("at", ["fresh", None])
async def test_account_wrote_after_the_person(pg_session, graph, limiter, at):
    _u, acc, t = await _drawer(pg_session, graph)
    # Reçu il y a 5 minutes (ou heure inconnue : P a écrit il y a 30 minutes) ; le compte a écrit il y a 2 minutes.
    graph.conversations[P]["messages"].insert(0, message("m2", IG_ID, 2, "Je regarde"))
    assert await _send(pg_session, t, acc, at) == Result("skipped", "already_replied", auto.ANSWERED)
    assert _posts(graph) == 0 and await _events(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_known_reception_opens_the_window_the_conversation_does_not_show_yet(pg_session, graph, limiter):
    _u, acc, t = await _drawer(pg_session, graph)
    graph.conversations.clear()
    assert await _send(pg_session, t, acc) == Result("ok", called=True)
    assert len(graph.sent()) == 1
    # Conversation sans le nouveau message : ancien message de P (30 h), puis réponse du compte (29 h).
    graph.conversations[P] = {"id": "conv-1", "messages": [message("m2", IG_ID, 29 * 60, "Bonjour"),
                                                           message("m1", P, 30 * 60, RECEIVED)]}
    assert await _send(pg_session, t, acc, rule=RULE + 1) == Result("ok", called=True)
    assert len(graph.sent()) == 2 and not pg_session.in_transaction()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unreadable_time_of_the_account_message_does_not_block_a_known_reception(pg_session, graph, limiter):
    _u, acc, t = await _drawer(pg_session, graph)
    unreadable = dict(message("m2", IG_ID, 2, "Je regarde"), created_time="n'importe quand")
    graph.conversations[P]["messages"].insert(0, unreadable)
    assert await _send(pg_session, t, acc) == Result("ok", called=True)
    assert len(graph.sent()) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("person_wrote, expected", [(True, Result("ok", called=True)), (False, WINDOW)])
async def test_unreadable_reception_time_falls_back_on_the_conversation(pg_session, graph, limiter, person_wrote,
                                                                        expected):
    _u, acc, t = await _drawer(pg_session, graph, last_minutes=60)
    if not person_wrote:
        graph.conversations[P]["messages"] = []
    assert await _send(pg_session, t, acc, "hier") == expected
    assert _posts(graph) == (1 if person_wrote else 0) and not pg_session.in_transaction()


def test_received_time_formats():
    utc = datetime(2026, 3, 10, 12, 0)
    assert auto._received("2026-03-10T12:00:00Z") == utc
    assert auto._received("2026-03-10T13:00:00+0100") == utc
    assert auto._received(datetime(2026, 3, 10, 14, 0, tzinfo=timezone(timedelta(hours=2)))) == utc
    assert auto._received(utc) == utc
    assert auto._received("hier") is None and auto._received("") is None and auto._received(None) is None


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("status_code, code, expected", [
    (403, 10, Result("skipped", "platform_refused:permission_pending", inbox.PENDING["messages_ig"])),
    (401, 190, Result("failed", "platform_refused:reconnect_required", "Compte à reconnecter (page Comptes).")),
    (500, 2, None),
])
async def test_conversation_read_errors_send_nothing(pg_session, graph, limiter, monkeypatch, status_code, code,
                                                     expected):
    _u, acc, t = await _drawer(pg_session, graph)

    def handler(request):
        graph.calls.append((request.method, request.url.path, {}, {}))
        return graph_error(status_code, code, "Service indisponible")
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))
    got = await _send(pg_session, t, acc)
    assert not pg_session.in_transaction()
    if expected is None:
        assert (got.status, got.reason, got.called) == ("failed", "platform_refused:ig_2", False)
    else:
        assert got == expected
    assert _posts(graph) == 0 and await _events(pg_session) == []
    await pg_session.refresh(acc)
    assert bool(acc.needs_reconnect) is (code == 190)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_send_withdraws_the_reservation(pg_session, graph, limiter, monkeypatch):
    _u, acc, t = await _drawer(pg_session, graph)
    _route_send(monkeypatch, graph, graph_error(400, 100, "(#100) No matching user found"))
    got = await _send(pg_session, t, acc)
    assert (got.status, got.reason, got.called) == ("failed", "platform_refused:ig_100", True)
    assert got.message.endswith(ig_platform.MESSAGE_REQUEST_HINT) and not pg_session.in_transaction()
    assert await _events(pg_session) == []
    # Rien n'est parti : un message suivant de P donne un nouvel envoi.
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(graph.handler))
    assert await _send(pg_session, t, acc, run=RUN + 1) == Result("ok", called=True)
    assert _posts(graph) == 2 and len(await _events(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_token_at_send_withdraws_and_marks_the_account(pg_session, graph, limiter, monkeypatch):
    _u, acc, t = await _drawer(pg_session, graph)
    _route_send(monkeypatch, graph, graph_error(401, 190, "Session expirée"))
    assert await _send(pg_session, t, acc) == Result("failed", "platform_refused:reconnect_required",
                                                     "Compte à reconnecter (page Comptes).", called=True)
    assert await _events(pg_session) == []
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is True


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("response", [
    graph_error(502, 2, "Bad gateway"),
    httpx.ReadTimeout("délai"),
    httpx.Response(200, json={"recipient_id": P}),
])
async def test_uncertain_send_keeps_the_reservation(pg_session, graph, limiter, monkeypatch, response):
    _u, acc, t = await _drawer(pg_session, graph)
    _route_send(monkeypatch, graph, response)
    _reading_token(monkeypatch)
    got = await _send(pg_session, t, acc)
    assert (got.status, got.reason, got.called) == ("failed", "send_uncertain", True)
    assert not pg_session.in_transaction()
    assert len(await _events(pg_session)) == 1
    # Jamais de nouvel essai : le message suivant de P trouve la réservation, sans rien appeler.
    n = len(graph.calls)
    assert await _send(pg_session, t, acc, run=RUN + 1) == ALREADY
    assert len(graph.calls) == n and _posts(graph) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sent_message_leaves_no_transaction_open(pg_session, graph, limiter, monkeypatch):
    _u, acc, t = await _drawer(pg_session, graph)
    _reading_token(monkeypatch)
    assert await _send(pg_session, t, acc) == Result("ok", called=True)
    assert not pg_session.in_transaction()
    assert len(await _events(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["refused", "uncertain", "unexpected"])
async def test_send_logs_neither_text(pg_session, graph, limiter, monkeypatch, caplog, failure):
    caplog.set_level(logging.DEBUG)
    _u, acc, t = await _drawer(pg_session, graph)
    if failure == "unexpected":
        async def boom(*_args, **_kwargs):
            raise RuntimeError("panne")
        monkeypatch.setattr(ig_platform.Adapter, "dm_send_raw", boom)
    else:
        _route_send(monkeypatch, graph, graph_error(400, 100, "(#100) No matching user found") if failure == "refused"
                    else graph_error(502, 2, "Bad gateway"))
    got = await _send(pg_session, t, acc)
    assert TEXT not in caplog.text and RECEIVED not in caplog.text
    assert TEXT not in (got.message or "") and RECEIVED not in (got.message or "")
    assert not pg_session.in_transaction()
    if failure == "refused":
        assert got.reason == "platform_refused:ig_100" and await _events(pg_session) == []
        return
    # Issue inconnue : comme une issue incertaine, la réservation reste et rien n'est rejoué.
    assert (got.status, got.reason, got.called) == ("failed", "send_uncertain", True)
    assert len(await _events(pg_session)) == 1
    assert await _send(pg_session, t, acc, run=RUN + 1) == ALREADY
    if failure == "unexpected":
        assert got.message == "RuntimeError" and "RuntimeError" in caplog.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_error_after_the_post_logs_no_text(pg_session, graph, limiter, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    _u, acc, t = await _drawer(pg_session, graph)

    async def post_then_fail(_self, db, account, recipient_id, text, _attachment=None):
        assert await ig.send_message(await ig.valid_token(db, account), account.ig_user_id, recipient_id, text)
        raise RuntimeError(f"enregistrement impossible : {text}")
    monkeypatch.setattr(ig_platform.Adapter, "dm_send_raw", post_then_fail)
    got = await _send(pg_session, t, acc)
    assert got == Result("failed", "send_uncertain", "RuntimeError", called=True) and _posts(graph) == 1
    assert TEXT not in caplog.text and "RuntimeError" in caplog.text and not pg_session.in_transaction()
    (ev,) = await _events(pg_session)
    assert ev.data["run_id"] == RUN
    assert await _send(pg_session, t, acc, run=RUN + 1) == ALREADY and _posts(graph) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_row_of_the_same_key_from_another_run_blocks_the_send(pg_session, graph, limiter, monkeypatch):
    now = utcnow()
    monkeypatch.setattr(auto, "utcnow", lambda: now)
    _u, acc, t = await _drawer(pg_session, graph)
    dedup = auto._dedup(RULE, acc.id, P, now)
    await cm_events.emit(pg_session, auto.SENT, drawer=acc, subject=(auto.SUBJECT, acc.id), dedup=dedup,
                         data={"platform": "instagram", "account_id": acc.id, "recipient_id": P, "rule_id": RULE,
                               "run_id": 1})
    await pg_session.commit()
    await pg_session.execute(update(CmEvent).values(occurred_at=now - timedelta(hours=25)))
    await pg_session.commit()
    assert await _send(pg_session, t, acc) == ALREADY
    assert _posts(graph) == 0 and not pg_session.in_transaction()
    (ev,) = await _events(pg_session)
    assert ev.data["run_id"] == 1


def test_dedup_changes_with_the_utc_day():
    day = datetime(2026, 3, 10)
    late = day + timedelta(hours=23, minutes=59, seconds=59)
    assert auto._dedup(RULE, 3, P, late) != auto._dedup(RULE, 3, P, late + timedelta(hours=24))
    assert auto._dedup(RULE, 3, P, day + timedelta(seconds=1)) == auto._dedup(RULE, 3, P, day + timedelta(hours=23,
                                                                                                        minutes=59))
    assert auto._dedup(RULE, 3, P, late) != auto._dedup(RULE, 3, P, late + timedelta(seconds=2))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_next_utc_day_is_blocked_by_the_24_hour_search(pg_session, graph, limiter, monkeypatch):
    late = datetime(2026, 3, 10, 23, 59, 59)
    _u, acc, t = await _drawer(pg_session, graph)
    monkeypatch.setattr(auto, "utcnow", lambda: late)
    assert await _send(pg_session, t, acc, late - timedelta(minutes=5)) == Result("ok", called=True)
    await pg_session.execute(update(CmEvent).values(occurred_at=late))
    await pg_session.commit()
    nxt = late + timedelta(seconds=2)
    monkeypatch.setattr(auto, "utcnow", lambda: nxt)
    assert await _send(pg_session, t, acc, nxt - timedelta(minutes=1), run=RUN + 1) == ALREADY
    assert len(graph.sent()) == 1 and len(await _events(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_two_sessions_send_once(pg_engine, pg_session, graph, limiter, monkeypatch):
    _u, acc, t = await _drawer(pg_session, graph)

    async def slow(request):
        # Les deux lectures de la conversation se chevauchent : chaque session a passé ses gardes avant le verrou.
        await asyncio.sleep(0.2)
        return graph.handler(request)
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(slow))
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as a, factory() as b:
        got = await asyncio.gather(auto.send_dm(a, t, acc.id, P, TEXT, _iso(5), rule_id=RULE, run_id=RUN),
                                   auto.send_dm(b, t, acc.id, P, TEXT, _iso(5), rule_id=RULE, run_id=RUN + 1))
        assert not a.in_transaction() and not b.in_transaction()
    assert sorted(got, key=lambda r: r.status) == [Result("ok", called=True), ALREADY]
    assert len(graph.sent()) == 1
    assert (await pg_session.execute(select(func.count()).select_from(CmEvent))).scalar_one() == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dry_run_writes_and_calls_nothing(pg_session, graph, monkeypatch):
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    _u, acc, t = await _drawer(pg_session, graph)
    for _ in range(3):
        assert await auto.dm_refusal(pg_session, t, acc.id, P, _iso(5), rule_id=RULE) is None
    assert await auto.dm_refusal(pg_session, t, acc.id, P, _iso(24 * 60), rule_id=RULE) == WINDOW
    assert graph.calls == [] and await _events(pg_session) == []
    await _reserve(pg_session, acc, 2)
    assert await auto.dm_refusal(pg_session, t, acc.id, P, None, rule_id=RULE) == ALREADY
    assert await auto.dm_refusal(pg_session, t, acc.id, P, None, rule_id=RULE + 1) is None
    acc.mode = "routine"
    await pg_session.commit()
    assert (await auto.dm_refusal(pg_session, t, acc.id, P, None, rule_id=RULE)).reason == "not_supported"
    assert len(await _events(pg_session)) == 1 and graph.calls == []
    # Le limiteur n'a pas été consommé par les essais.
    assert await lim.check(t.key)
