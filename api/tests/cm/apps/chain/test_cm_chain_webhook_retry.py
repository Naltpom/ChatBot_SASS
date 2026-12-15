"""Chain Maker, action « appeler une URL » dans le tick : nouveaux essais sur place tant qu'ils tiennent dans le
budget, sinon reportés au tick suivant, comme les étapes à effet externe (cm_chain_runner, cm_chain_engine), y compris
depuis un webhook reçu. Destinataire simulé à la place de `safe_fetch.signed_post`, résolution DNS remplacée,
attentes entre essais enregistrées sans être faites. Vraie base jetable."""
import asyncio
import json
import socket
import time
from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chain_helpers import block, make_rule, make_user, runs_of, steps_of, use_bricks
from src.core.time import utcnow
from src.models.cm_chain import CmChainRun
from src.services import background, cm_bricks, cm_events, safe_fetch
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain.hooks import service as cm_chain_hooks
from src.cm.core import tenant as cm_tenant
from src.services.bricks import webhook

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

URL = "https://partner.example.test/inbox"
CHAIN = [b for b in cm_bricks.catalog() if b.provider == "chain"]
CALL = next(b for b in cm_bricks.catalog() if b.key == webhook.KEY)
BUDGET_S, ATTEMPT_S, CALL_S = 0.3, 0.3, 0.2
SLACK_S = 0.25
# Plus court que la première attente entre deux essais : chaque nouvel essai passe au tick suivant.
SHORT_BUDGET_S = 0.9


class SlowRecipient:
    """Chaque envoi dure `durations[n]` (CALL_S ensuite) ; un envoi plus long que l'essai est coupé par le délai."""

    def __init__(self, monkeypatch, durations):
        self.calls: list[dict] = []
        self.durations = list(durations)

        async def resolve(url):
            return "93.184.216.34"

        async def post(url, body, secret, *, delivery, **kw):
            sent = json.loads(body)
            self.calls.append({"delivery": delivery, "body_delivery": sent["delivery"], "i": sent["data"]["i"]})
            await asyncio.sleep(self.durations.pop(0) if self.durations else CALL_S)
            return safe_fetch.SignedResponse(200, "ok")

        monkeypatch.setattr(safe_fetch, "resolve_public_ip", resolve)
        monkeypatch.setattr(safe_fetch, "signed_post", post)


async def _loop_rule(db):
    u = await make_user(db, "a@example.test")
    trigger = block("chain.hook.received")
    loop = {**block("chain.flow.for_each", items=[{"n": 1}, {"n": 2}, {"n": 3}]),
            "steps": [block(webhook.KEY, url=URL, fields={"i": "{{steps.1.index}}"})]}
    rule = await make_rule(db, u, trigger, [loop])
    await cm_events.emit(db, "chain.hook.received", drawer=(None, u.id), subject=("chain_hook", 7),
                         data={"rule_id": rule.id, "hook_id": 7, "vars": {}})
    await db.commit()
    return rule


async def _warm(db, monkeypatch):
    """Premier tick à froid (connexions, imports) joué hors du budget mesuré, par le même chemin."""
    SlowRecipient(monkeypatch, [0])
    u = await make_user(db, "chaud@example.test")
    rule = await make_rule(db, u, block("chain.hook.received"),
                           [block(webhook.KEY, url=URL, fields={"i": 0})])
    await cm_events.emit(db, "chain.hook.received", drawer=(None, u.id), subject=("chain_hook", 7),
                         data={"rule_id": rule.id, "hook_id": 7, "vars": {}})
    await db.commit()
    await cm_chain_engine.tick(db)


async def _timed_tick(db) -> float:
    started = time.monotonic()
    await cm_chain_engine.tick(db)
    return time.monotonic() - started


async def _due_now(db, run_id):
    await db.execute(update(CmChainRun).where(CmChainRun.id == run_id, CmChainRun.status == "waiting")
                     .values(resume_at=utcnow() - timedelta(seconds=5)))
    await db.commit()


async def test_slow_recipient_in_a_loop_never_holds_the_tick(pg_session, monkeypatch):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    await _warm(pg_session, monkeypatch)
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=BUDGET_S))
    monkeypatch.setattr(webhook, "ATTEMPT_S", ATTEMPT_S)
    rcpt = SlowRecipient(monkeypatch, [1.0])
    rule = await _loop_rule(pg_session)

    assert await _timed_tick(pg_session) < BUDGET_S + ATTEMPT_S + SLACK_S
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and len(rcpt.calls) == 1
    assert run.resume_on["again"] == {"delivery": rcpt.calls[0]["delivery"], "attempts": 1}
    assert run.resume_on["at"] == [0, "steps", 0, 0]
    assert 0 < (run.resume_at - utcnow()).total_seconds() <= 1
    (loop_step, call_step) = await steps_of(pg_session, run.id)
    assert (call_step.status, call_step.reason_code, call_step.attempts) == ("waiting", "http_failed:timeout", 1)

    ticks = 1
    while run.status == "waiting" and ticks < 6:
        await _due_now(pg_session, run.id)
        assert await _timed_tick(pg_session) < BUDGET_S + ATTEMPT_S + SLACK_S
        ticks += 1
        (run,) = await runs_of(pg_session, rule.id)
        if run.status == "waiting":
            assert run.resume_on["again"] == {} and run.resume_at <= utcnow()

    assert run.status == "succeeded" and ticks >= 3
    assert [c["i"] for c in rcpt.calls] == [0, 0, 1, 2]
    assert all(c["delivery"] == c["body_delivery"] for c in rcpt.calls)
    assert rcpt.calls[0]["delivery"] == rcpt.calls[1]["delivery"]
    assert len({c["delivery"] for c in rcpt.calls[1:]}) == 3
    steps = await steps_of(pg_session, run.id)
    calls = [s for s in steps if s.brick_key == webhook.KEY]
    assert [(s.status, s.attempts) for s in calls] == [("ok", 2), ("ok", 1), ("ok", 1)]
    assert [s.output["delivery"] for s in calls] == [rcpt.calls[0]["delivery"], *(c["delivery"] for c in rcpt.calls[2:])]
    assert [s.idx for s in steps] == list(range(1, len(steps) + 1))


async def test_third_failed_attempt_ends_the_step(pg_session, monkeypatch):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    await _warm(pg_session, monkeypatch)
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=SHORT_BUDGET_S))
    monkeypatch.setattr(webhook, "ATTEMPT_S", 0.05)
    rcpt = SlowRecipient(monkeypatch, [1.0] * 10)
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, block("chain.hook.received"),
                           [block(webhook.KEY, url=URL, fields={"i": 0})])
    await cm_events.emit(pg_session, "chain.hook.received", drawer=(None, u.id), subject=("chain_hook", 7),
                         data={"rule_id": rule.id, "hook_id": 7, "vars": {}})
    await pg_session.commit()

    await cm_chain_engine.tick(pg_session)
    for _ in range(2):
        (run,) = await runs_of(pg_session, rule.id)
        assert run.status == "waiting"
        await _due_now(pg_session, run.id)
        await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error, len(rcpt.calls)) == ("failed", "http_failed:timeout", 3)
    assert len({c["delivery"] for c in rcpt.calls}) == 1
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.reason_code, step.attempts) == ("failed", "http_failed:timeout", 3)


async def _one_call_rule(db):
    u = await make_user(db, "a@example.test")
    rule = await make_rule(db, u, block("chain.hook.received", text_vars=["titre"]),
                           [block(webhook.KEY, url=URL, fields={"i": "{{hook.titre}}"})])
    await db.commit()
    return u, rule


async def test_retry_deferred_by_the_deadline_keeps_one_line_and_its_delivery(pg_session, monkeypatch):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    await _warm(pg_session, monkeypatch)
    monkeypatch.setattr(webhook, "ATTEMPT_S", 0.05)
    rcpt = SlowRecipient(monkeypatch, [1.0, 0])
    u, rule = await _one_call_rule(pg_session)
    await cm_events.emit(pg_session, "chain.hook.received", drawer=(None, u.id), subject=("chain_hook", 7),
                         data={"rule_id": rule.id, "hook_id": 7, "vars": {"titre": "x"}})
    await pg_session.commit()
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=SHORT_BUDGET_S))
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    first = {"delivery": rcpt.calls[0]["delivery"], "attempts": 1}
    assert run.status == "waiting" and run.resume_on["again"] == first

    await _due_now(pg_session, run.id)
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(0))
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.resume_on["again"], len(rcpt.calls)) == ("waiting", first, 1)
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.attempts, step.finished_at) == ("waiting", 1, None)

    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=40))
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and [c["delivery"] for c in rcpt.calls] == [first["delivery"]] * 2
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.attempts, step.output["delivery"]) == ("ok", 2, first["delivery"])


async def test_step_deferred_during_a_tick_waits_for_the_next_one(pg_session, monkeypatch):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(0))
    rcpt = SlowRecipient(monkeypatch, [])
    resumed = []
    resume = cm_chain_engine.runner.resume

    async def counted(db, run, *a, **k):
        resumed.append(run.id)
        return await resume(db, run, *a, **k)

    monkeypatch.setattr(cm_chain_engine.runner, "resume", counted)
    u, rule = await _one_call_rule(pg_session)
    await cm_events.emit(pg_session, "chain.hook.received", drawer=(None, u.id), subject=("chain_hook", 7),
                         data={"rule_id": rule.id, "hook_id": 7, "vars": {"titre": "x"}})
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.resume_on["again"], resumed, rcpt.calls) == ("waiting", {}, [], [])

    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=40))
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, resumed, len(rcpt.calls)) == ("succeeded", [run.id], 1)


async def test_webhook_received_leaves_external_steps_to_the_tick(pg_session, pg_engine, monkeypatch):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    monkeypatch.setattr(cm_chain_hooks, "LIMITERS", cm_chain_hooks.make_limiters())
    monkeypatch.setattr(cm_chain_hooks, "AsyncSessionLocal",
                        async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False))
    rcpt = SlowRecipient(monkeypatch, [])
    u, rule = await _one_call_rule(pg_session)
    hook, shown = await cm_chain_hooks.create(pg_session, await cm_tenant.tenant(pg_session, u, None), rule.id, "token")
    public_id = hook.public_id

    async def body():
        yield json.dumps({"titre": "bonjour"}).encode()

    answer = await cm_chain_hooks.receive(pg_session, public_id, token=None, body=body(), ip="203.0.113.7",
                                          headers={"authorization": f"Bearer {shown['token']}"})
    while background._background_tasks:
        await asyncio.gather(*list(background._background_tasks), return_exceptions=True)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.id, run.status, run.resume_on["again"], run.resume_on["at"]) == (answer["run_id"], "waiting", {}, [0])
    assert rcpt.calls == [] and await steps_of(pg_session, run.id) == []

    await cm_chain_engine.tick(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and [c["i"] for c in rcpt.calls] == ["bonjour"]
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.attempts) == ("ok", 1)


class Answers:
    """Destinataire qui répond après `delay` : rend les statuts dans l'ordre, le dernier ensuite ; une classe d'erreur
    est levée."""

    def __init__(self, monkeypatch, *answers, delay=0.0):
        self.deliveries: list[str] = []
        self.answers = list(answers)

        async def resolve(url):
            return "93.184.216.34"

        async def post(url, body, secret, *, delivery, **kw):
            self.deliveries.append(delivery)
            await asyncio.sleep(delay)
            answer = self.answers[min(len(self.deliveries), len(self.answers)) - 1]
            if isinstance(answer, type):
                raise answer("injoignable")
            return safe_fetch.SignedResponse(answer, "réponse")

        monkeypatch.setattr(safe_fetch, "resolve_public_ip", resolve)
        monkeypatch.setattr(safe_fetch, "signed_post", post)


@pytest.fixture
def sleeps(monkeypatch):
    waited = []

    async def recorded(delay):
        waited.append(delay)
        await asyncio.sleep(0)

    monkeypatch.setattr(webhook, "_pause", recorded)
    return waited


async def _received(db):
    u, rule = await _one_call_rule(db)
    await cm_events.emit(db, "chain.hook.received", drawer=(None, u.id), subject=("chain_hook", 7),
                         data={"rule_id": rule.id, "hook_id": 7, "vars": {"titre": "x"}})
    await db.commit()
    return rule


async def test_two_transient_failures_then_success_in_the_same_tick(pg_session, monkeypatch, sleeps):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    rcpt = Answers(monkeypatch, 503, safe_fetch.Unreachable, 200)
    rule = await _received(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and sleeps == [1, 2]
    assert len(rcpt.deliveries) == 3 and len(set(rcpt.deliveries)) == 1
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.reason_code, step.attempts) == ("ok", None, 3)
    assert (step.output["status"], step.output["delivery"]) == (200, rcpt.deliveries[0])


async def test_three_transient_failures_in_the_same_tick_fail_on_one_line(pg_session, monkeypatch, sleeps):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    rcpt = Answers(monkeypatch, 503)
    rule = await _received(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error, sleeps) == ("failed", "http_failed:503", [1, 2])
    assert len(rcpt.deliveries) == 3 and len(set(rcpt.deliveries)) == 1
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.reason_code, step.attempts, step.output["status"]) == ("failed", "http_failed:503", 3, 503)


async def test_last_attempt_without_answer_keeps_no_earlier_status(pg_session, monkeypatch, sleeps):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    rcpt = Answers(monkeypatch, 503, 503, safe_fetch.Unreachable)
    rule = await _received(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error, sleeps, len(rcpt.deliveries)) == ("failed", "http_failed:unreachable", [1, 2], 3)
    (step,) = await steps_of(pg_session, run.id)
    assert step.attempts == 3 and step.output["status"] is None and step.output["response"] is None


async def test_client_error_is_not_retried(pg_session, monkeypatch, sleeps):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    rcpt = Answers(monkeypatch, 422, 200)
    rule = await _received(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert (run.status, run.error, sleeps, len(rcpt.deliveries)) == ("failed", "http_failed:422", [], 1)
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.attempts) == ("failed", 1)


async def test_retry_without_budget_left_waits_for_the_next_tick(pg_session, monkeypatch, sleeps):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    await _warm(pg_session, monkeypatch)
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=SHORT_BUDGET_S))
    rcpt = Answers(monkeypatch, 503, 503, 200)
    rule = await _received(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and sleeps == [] and len(rcpt.deliveries) == 1
    assert run.resume_on["again"] == {"delivery": rcpt.deliveries[0], "attempts": 1}
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.reason_code, step.attempts) == ("waiting", "http_failed:503", 1)

    await _due_now(pg_session, run.id)
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=40))
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and sleeps == [webhook.BACKOFF_S[1]]
    assert rcpt.deliveries == [rcpt.deliveries[0]] * 3
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.attempts, step.output["delivery"]) == ("ok", 3, rcpt.deliveries[0])


async def test_in_place_retry_needs_its_pause_and_a_whole_attempt_before_the_deadline(pg_session, monkeypatch, sleeps):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    await _warm(pg_session, monkeypatch)
    monkeypatch.setattr(webhook, "ATTEMPT_S", 2.0)
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=webhook.BACKOFF_S[0] + webhook.ATTEMPT_S + 0.9))
    rcpt = Answers(monkeypatch, 503)
    rule = await _received(pg_session)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and sleeps == [webhook.BACKOFF_S[0]] and len(rcpt.deliveries) == 2
    assert run.resume_on["again"] == {"delivery": rcpt.deliveries[0], "attempts": 2}
    assert 1 < (run.resume_at - utcnow()).total_seconds() <= webhook.BACKOFF_S[1]
    (step,) = await steps_of(pg_session, run.id)
    assert (step.status, step.attempts) == ("waiting", 2)


async def test_without_deadline_attempts_stay_bounded(pg_session, monkeypatch, sleeps):
    rcpt = Answers(monkeypatch, safe_fetch.FetchTimeout)
    u = await make_user(pg_session, "a@example.test")
    ctx = cm_bricks.RunContext(db=pg_session, tenant=await cm_tenant.tenant(pg_session, u, None), owner=u,
                               rule_id=1, run_id=2)
    out = await CALL.run(ctx, {"url": URL, "fields": {"i": 0}})
    assert (out.status, out.reason, out.attempts, out.again) == ("failed", "http_failed:timeout", 3, None)
    assert sleeps == list(webhook.BACKOFF_S) and len(rcpt.deliveries) == webhook.ATTEMPTS
    assert len(set(rcpt.deliveries)) == 1


async def test_budget_used_by_a_first_run_defers_the_retry_of_the_second(pg_session, monkeypatch, sleeps):
    use_bricks(monkeypatch, [*CHAIN, CALL])
    await _warm(pg_session, monkeypatch)
    attempt_s, answer_s, budget_s = 0.6, 0.4, 2.4
    monkeypatch.setattr(webhook, "ATTEMPT_S", attempt_s)
    monkeypatch.setattr(cm_chain_engine, "BUDGET", timedelta(seconds=budget_s))
    rcpt = Answers(monkeypatch, 503, delay=answer_s)
    u = await make_user(pg_session, "a@example.test")
    rules = [await make_rule(pg_session, u, block("chain.hook.received"),
                             [block(webhook.KEY, url=URL, fields={"i": i})]) for i in range(2)]
    for rule in rules:
        await cm_events.emit(pg_session, "chain.hook.received", drawer=(None, u.id), subject=("chain_hook", 7),
                             data={"rule_id": rule.id, "hook_id": 7, "vars": {}})
    await pg_session.commit()

    assert await _timed_tick(pg_session) <= budget_s + attempt_s
    first, second = rcpt.deliveries[0], rcpt.deliveries[-1]
    assert rcpt.deliveries == [first, first, second] and first != second and sleeps == [webhook.BACKOFF_S[0]]
    for rule, delivery, attempts in ((rules[0], first, 2), (rules[1], second, 1)):
        (run,) = await runs_of(pg_session, rule.id)
        assert run.status == "waiting" and run.resume_on["again"] == {"delivery": delivery, "attempts": attempts}
        (step,) = await steps_of(pg_session, run.id)
        assert (step.status, step.reason_code, step.attempts) == ("waiting", "http_failed:503", attempts)


async def test_temporary_dns_failure_is_unresolvable_without_retry_or_request(monkeypatch):
    lookups, posts = [], []

    async def getaddrinfo(host, port, *a, **k):
        lookups.append(host)
        raise socket.gaierror(socket.EAI_AGAIN, "réessayer")

    async def post(*a, **k):
        posts.append(a)
        return safe_fetch.SignedResponse(200, "ok")

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(safe_fetch, "signed_post", post)
    attempt = await webhook._attempt(url=URL, body=b"{}", secrets={"sign_secret": None}, headers={}, delivery="d",
                                     deadline=time.monotonic() + 5)
    assert attempt == (None, "url_refused:unresolvable", False)
    assert lookups == ["partner.example.test"] and posts == []


@pytest.mark.parametrize("url", ["https://a..b/inbox", "https://" + "a" * 70 + ".example.test/x"])
async def test_name_rejected_by_the_resolver_is_refused_without_retry_or_request(monkeypatch, url):
    """Le getaddrinfo du système encode le nom en IDNA : une étiquette vide ou de plus de 63 caractères y lève
    UnicodeError, rendue en adresse invalide."""
    posts = []

    async def getaddrinfo(host, port, *a, **k):
        host.encode("idna")
        raise socket.gaierror(socket.EAI_NONAME, "aucune résolution DNS attendue")

    async def post(*a, **k):
        posts.append(a)
        return safe_fetch.SignedResponse(200, "ok")

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(safe_fetch, "signed_post", post)
    assert webhook.url_refusal(url) is None
    attempt = await webhook._attempt(url=url, body=b"{}", secrets={"sign_secret": None}, headers={}, delivery="d",
                                     deadline=time.monotonic() + 5)
    assert attempt == (None, "url_refused:invalid", False) and posts == []
