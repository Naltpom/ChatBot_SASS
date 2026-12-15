"""Chain Maker, action « appeler une URL » (services/bricks/webhook.py) : contrôles de l'adresse, essais, signature,
secrets du tiroir, journal et essai sur 7 jours. Destinataire simulé par httpx.MockTransport sous le vrai
`safe_fetch.signed_post` ; résolution DNS remplacée. Vraie base jetable pour les secrets et l'exécution."""
import asyncio
import hashlib
import hmac
import json
import logging
import time
from datetime import timedelta

import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException

from chain_helpers import block, make_rule, make_user, runs_of, steps_of, use_bricks
from src.models.cm_chain import CmChainSecret
from src.core.time import utcnow
from src.services import cm_bricks
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import secrets as cm_chain_secrets
from src.cm.apps.chain import trial as cm_chain_trial
from src.cm.apps.chain import vars as cm_chain_vars
from src.services import cm_events, crypto, safe_fetch
from src.cm.core import tenant as cm_tenant
from src.services.bricks import webhook
from src.services.cm_bricks_check import check, check_template

PUBLIC_IP = "93.184.216.34"
URL = "https://partner.example.test/inbox"
SIGN = "signature-partenaire-0123456789"
AUTH = "jeton-partenaire-abcdef"
CHAIN = [b for b in cm_bricks.catalog() if b.provider == "chain"]
CALL = next(b for b in cm_bricks.catalog() if b.key == webhook.KEY)
TRIGGER = block("chain.hook.received", text_vars=["titre"])


async def _once(data: bytes):
    yield data


def _streamed(resp: httpx.Response) -> httpx.Response:
    """Réponse servie en flux comme sur le réseau : `aiter_raw` refuse un corps donné en mémoire, déjà lu. Ce corps
    est déjà décodé : ni son codage ni sa longueur ne le suivent."""
    if not resp.is_stream_consumed:
        return resp
    headers = [(k, v) for k, v in resp.headers.raw if k.lower() not in (b"content-encoding", b"content-length")]
    return httpx.Response(resp.status_code, headers=headers, content=_once(resp.content))


@pytest.mark.parametrize("url, code", [
    ("http://partner.example.test/x", "not_https"),
    ("https://localhost/x", "private_ip"),
    ("https://api.localhost./x", "private_ip"),
    ("https://169.254.169.254/latest/meta-data", "private_ip"),
    ("https://10.0.0.1/", "private_ip"),
    ("https://[::1]/", "private_ip"),
    ("https://partner.example.test:8443/x", "port"),
    ("https://cm.chapote.fr/api/cm/hooks/x", "hooks_path"),
    ("https://autre.example.test/api/cm/hooks/x", "hooks_path"),
    ("https://autre.example.test/API//cm/%68ooks/x", "hooks_path"),
    ("https://autre.example.test/x/../api/cm/hooks", "hooks_path"),
    ("https://user:pass@partner.example.test/x", "invalid"),
    ("https://partner.example.test/a b", "invalid"),
    ("https://partner.example.test:99999/x", "invalid"),
    ("https:///x", "invalid"),
    (None, "invalid"),
    ("https://partner.example.test/" + "a" * webhook.URL_MAX, "invalid"),
])
def test_url_refused_before_any_resolution(url, code):
    assert webhook.url_refusal(url) == code


@pytest.mark.parametrize("url", [URL, "https://partner.example.test:443/api/cm/hookshot", "https://93.184.216.34/x"])
def test_public_https_url_is_accepted(url):
    assert webhook.url_refusal(url) is None


def test_three_attempts_under_30_s_and_brick_passes_registry():
    assert webhook.ATTEMPTS == 3 and webhook.BACKOFF_S == (1, 2) and webhook.ATTEMPT_S <= 8
    assert webhook.ATTEMPTS * webhook.ATTEMPT_S + sum(webhook.BACKOFF_S) < 30
    assert check(CALL) == [] and CALL.effect == "external" and CALL.cost.units == {"http_out": 1}


def test_template_passes_checks_and_asks_for_the_url():
    t = next(t for t in cm_bricks.templates() if t.key == "webhook.notify_on_publish")
    assert check_template(t) == []
    bricks = {b.key: b for b in cm_bricks.catalog()}
    cm_chain.check_definition(t.definition, bricks, activating=False)
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(t.definition, bricks, activating=True)
    assert e.value.detail["code"] == "to_fill" and e.value.detail["path"] == "steps.1.params.url"


class Recipient:
    """Destinataire simulé : rend les réponses dans l'ordre, la dernière ensuite ; une exception est levée."""

    def __init__(self, monkeypatch, *responses):
        self.requests: list[httpx.Request] = []
        self.responses = list(responses) or [httpx.Response(200, text="ok")]
        self.resolved: list[str] = []
        real_client, real_sleep = httpx.AsyncClient, asyncio.sleep

        async def handler(request):
            self.requests.append(request)
            answer = self.responses[min(len(self.requests), len(self.responses)) - 1]
            if callable(answer):
                return _streamed(await answer(request, real_sleep))
            return _streamed(answer)

        async def resolve(url):
            self.resolved.append(url)
            return PUBLIC_IP

        monkeypatch.setattr(safe_fetch.signed.httpx, "AsyncClient",
                            lambda *a, **k: real_client(*a, transport=httpx.MockTransport(handler), **k))
        monkeypatch.setattr(safe_fetch, "resolve_public_ip", resolve)

    def bodies(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests]


@pytest_asyncio.fixture
async def ctx(pg_session):
    u = await make_user(pg_session, "a@example.test")
    tenant = await cm_tenant.tenant(pg_session, u, None)
    await cm_chain_secrets.put(pg_session, tenant, "partenaire", SIGN)
    await cm_chain_secrets.put(pg_session, tenant, "acces", AUTH)
    return cm_bricks.RunContext(db=pg_session, tenant=tenant, owner=u, rule_id=11, run_id=22, depth=1)


def _params(**extra):
    return {"url": URL, "fields": {"titre": "Live"}, "sign_secret": "partenaire", "auth_secret": "acces", **extra}


async def _passes(ctx, params) -> list:
    """Passages de l'étape jusqu'à son issue, chaque reprise avec l'état `again` du précédent, comme le moteur ;
    échéance du tick passée : aucun nouvel essai sur place."""
    ctx.deadline = time.monotonic()
    outs = []
    while len(outs) < webhook.ATTEMPTS + 1:
        outs.append(await CALL.run(ctx, params))
        ctx.again = outs[-1].again
        if outs[-1].status != "waiting":
            break
    return outs


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_signed_call_retried_on_5xx_with_the_same_delivery(ctx, monkeypatch):
    rcpt = Recipient(monkeypatch, httpx.Response(503), httpx.Response(503), httpx.Response(200, json={"ok": True}))
    t0 = utcnow()
    monkeypatch.setattr(webhook, "utcnow", lambda: t0)
    first, second, out = await _passes(ctx, _params())
    assert (first.status, first.reason, first.output["status"]) == ("waiting", "http_failed:503", 503)
    assert first.again == {"delivery": first.output["delivery"], "attempts": 1} and second.again["attempts"] == 2
    until = [cm_chain_vars.parse_iso(o.output["until"]) for o in (first, second)]
    assert until == [t0 + timedelta(seconds=1), t0 + timedelta(seconds=2)]
    assert out.status == "ok" and out.reason is None and out.output["status"] == 200 and out.again is None
    assert len(rcpt.requests) == 3 and rcpt.resolved == [URL] * 3
    deliveries = {r.headers["x-chapote-delivery"] for r in rcpt.requests}
    assert deliveries == {out.output["delivery"]}
    for r in rcpt.requests:
        assert r.url.host == PUBLIC_IP and r.headers["host"] == "partner.example.test"
        assert r.extensions["sni_hostname"] == "partner.example.test"
        ts = r.headers["x-chapote-timestamp"]
        expected = hmac.new(SIGN.encode(), ts.encode() + b"." + r.content, hashlib.sha256).hexdigest()
        assert r.headers["x-chapote-signature"] == f"sha256={expected}"
        assert r.headers["x-chapote-chain-depth"] == "2" and r.headers["authorization"] == f"Bearer {AUTH}"
    assert rcpt.bodies()[0] == {"rule_id": 11, "run_id": 22, "delivery": out.output["delivery"],
                                "data": {"titre": "Live"}}


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("answer, reason, sends", [
    (httpx.Response(503), "http_failed:503", 3),
    (httpx.Response(302, headers={"location": "https://10.0.0.1/"}), "url_refused:redirect", 1),
    (httpx.Response(404, text="absent"), "http_failed:404", 1),
])
async def test_final_failure_reasons(ctx, monkeypatch, answer, reason, sends):
    rcpt = Recipient(monkeypatch, answer)
    outs = await _passes(ctx, _params())
    out = outs[-1]
    assert (out.status, out.reason, len(rcpt.requests), len(outs)) == ("failed", reason, sends, sends)
    assert out.output["delivery"]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("coding, body", [("gzip", b"ceci n'est pas du gzip"), ("br", b"\x0b\x02\x80ok\x03")])
@pytest.mark.parametrize("status, outcome, reason, sends", [(503, "failed", "http_failed:503", 3),
                                                            (200, "ok", None, 1)])
async def test_unreadable_answer_body_keeps_its_status(ctx, monkeypatch, coding, body, status, outcome, reason, sends):
    async def answer(request, sleep):
        return httpx.Response(status, headers={"content-encoding": coding}, content=_once(body))

    rcpt = Recipient(monkeypatch, answer)
    out = (await _passes(ctx, _params()))[-1]
    assert (out.status, out.reason, out.output["status"], out.output["response"]) == (outcome, reason, status, "")
    assert len(rcpt.requests) == sends


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unreachable_host_is_retried_three_times(ctx, monkeypatch):
    async def down(request, sleep):
        raise httpx.ConnectError("refusé", request=request)

    rcpt = Recipient(monkeypatch, down)
    out = (await _passes(ctx, _params()))[-1]
    assert (out.status, out.reason, len(rcpt.requests)) == ("failed", "http_failed:unreachable", 3)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_timeout_is_retried_then_fails(ctx, monkeypatch):
    async def slow(request, sleep):
        await sleep(1)
        return httpx.Response(200)

    monkeypatch.setattr(webhook, "ATTEMPT_S", 0.05)
    rcpt = Recipient(monkeypatch, slow)
    outs = await _passes(ctx, _params())
    assert [o.reason for o in outs] == ["http_failed:timeout"] * 3 and len(rcpt.requests) == 3
    assert outs[-1].status == "failed"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_slow_resolution_counts_in_the_attempt_deadline(ctx, monkeypatch):
    async def slow_503(request, sleep):
        await sleep(0.2)
        return httpx.Response(503)

    rcpt = Recipient(monkeypatch, slow_503)

    async def slow_resolve(url):
        await asyncio.sleep(0.2)
        return PUBLIC_IP

    monkeypatch.setattr(safe_fetch, "resolve_public_ip", slow_resolve)
    monkeypatch.setattr(webhook, "ATTEMPT_S", 0.3)
    ctx.deadline = time.monotonic()
    loop = asyncio.get_running_loop()
    started = loop.time()
    out = await CALL.run(ctx, _params())
    assert loop.time() - started < 0.35 and len(rcpt.requests) == 1
    assert (out.status, out.reason, out.output["status"]) == ("waiting", "http_failed:timeout", None)

    monkeypatch.setattr(webhook, "ATTEMPT_S", 0.15)
    out = await CALL.run(ctx, _params())
    assert (out.status, out.reason, len(rcpt.requests)) == ("waiting", "http_failed:timeout", 1)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("url, code", [
    ("http://partner.example.test/x", "not_https"), ("https://localhost/x", "private_ip"),
    ("https://169.254.169.254/latest", "private_ip"), ("https://10.0.0.1/x", "private_ip"),
    ("https://partner.example.test:8443/x", "port"), ("https://cm.chapote.fr/api/cm/hooks/x", "hooks_path"),
])
async def test_refused_url_sends_nothing(ctx, monkeypatch, url, code):
    rcpt = Recipient(monkeypatch)
    out = await CALL.run(ctx, _params(url=url))
    assert (out.status, out.reason) == ("failed", f"url_refused:{code}")
    assert rcpt.requests == [] and rcpt.resolved == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("error, code", [(safe_fetch.NotPublic, "private_ip"), (safe_fetch.HostNotFound, "unresolvable"),
                                         (safe_fetch.UrlRefused, "invalid"), (safe_fetch.FetchError, "invalid")])
async def test_resolved_address_refused_sends_nothing(ctx, monkeypatch, error, code):
    rcpt = Recipient(monkeypatch)

    async def refuse(url):
        raise error("refus")

    monkeypatch.setattr(safe_fetch, "resolve_public_ip", refuse)
    out = await CALL.run(ctx, _params())
    assert (out.status, out.reason, rcpt.requests) == ("failed", f"url_refused:{code}", [])


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("error, reason, sends", [(safe_fetch.FetchTimeout, "http_failed:timeout", 3),
                                                 (safe_fetch.Unreachable, "http_failed:unreachable", 3),
                                                 (safe_fetch.FetchError, "url_refused:invalid", 1)])
async def test_send_errors_are_told_apart_by_their_class(ctx, monkeypatch, error, reason, sends):
    Recipient(monkeypatch)
    tries = []

    async def fail(*a, **k):
        tries.append(a[0])
        raise error("délai dépassé, hôte injoignable")

    monkeypatch.setattr(safe_fetch, "signed_post", fail)
    out = (await _passes(ctx, _params()))[-1]
    assert (out.status, out.reason, len(tries)) == ("failed", reason, sends)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_quotes_in_values_keep_the_body_valid_json(ctx, monkeypatch):
    rcpt = Recipient(monkeypatch)
    title = 'Il a dit "salut" \\ puis }{'
    out = await CALL.run(ctx, _params(fields={"titre": title, "vues": 12}, sign_secret=None, auth_secret=None))
    assert out.status == "ok"
    assert rcpt.bodies()[0]["data"] == {"titre": title, "vues": 12}
    assert "x-chapote-signature" not in rcpt.requests[0].headers and "authorization" not in rcpt.requests[0].headers


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_body_too_large_is_not_sent(ctx, monkeypatch):
    rcpt = Recipient(monkeypatch)
    out = await CALL.run(ctx, _params(fields={"texte": "x" * webhook.BODY_MAX}))
    assert (out.status, out.reason, rcpt.requests) == ("failed", "http_failed:too_large", [])


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("value", [float("nan"), float("inf")])
async def test_body_not_strict_json_is_not_sent(ctx, monkeypatch, value):
    rcpt = Recipient(monkeypatch)
    out = await CALL.run(ctx, _params(fields={"vues": value}))
    assert (out.status, out.reason, rcpt.requests, rcpt.resolved) == ("failed", "http_failed:invalid_body", [], [])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_missing_or_unusable_secret_fails_without_sending(ctx, monkeypatch):
    rcpt = Recipient(monkeypatch)
    await cm_chain_secrets.delete(ctx.db, ctx.tenant, "partenaire")
    out = await CALL.run(ctx, _params())
    assert (out.status, out.reason) == ("failed", "secret_missing:sign_secret")
    assert (await CALL.dry_run(ctx, _params())).reason == "secret_missing:sign_secret"

    ctx.db.add_all([CmChainSecret(owner_user_id=ctx.owner.id, name="accent", value_enc=crypto.encrypt_secret("clé")),
                    CmChainSecret(owner_user_id=ctx.owner.id, name="perdu", value_enc="illisible")])
    await ctx.db.commit()
    out = await CALL.run(ctx, _params(sign_secret=None, auth_secret="accent"))
    assert (out.status, out.reason) == ("failed", "secret_missing:auth_secret")
    out = await CALL.run(ctx, _params(sign_secret="perdu", auth_secret=None))
    assert (out.status, out.reason) == ("failed", "secret_missing:sign_secret")
    assert rcpt.requests == [] and rcpt.resolved == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dry_run_checks_without_network(ctx, monkeypatch):
    rcpt = Recipient(monkeypatch)
    assert (await CALL.dry_run(ctx, _params())).status == "ok"
    assert (await CALL.dry_run(ctx, _params(url="http://x.example.test/"))).reason == "url_refused:not_https"
    assert rcpt.requests == [] and rcpt.resolved == []


@pytest.fixture
def registry(monkeypatch):
    return use_bricks(monkeypatch, [*CHAIN, CALL])


async def _hook_rule(db, steps_params: dict):
    u = await make_user(db, "a@example.test")
    tenant = await cm_tenant.tenant(db, u, None)
    await cm_chain_secrets.put(db, tenant, "partenaire", SIGN)
    await cm_chain_secrets.put(db, tenant, "acces", AUTH)
    rule = await make_rule(db, u, TRIGGER, [block(webhook.KEY, **steps_params)])
    await cm_events.emit(db, "chain.hook.received", drawer=(None, u.id), subject=("chain_hook", 7),
                         data={"rule_id": rule.id, "hook_id": 7, "vars": {"titre": 'Live "spécial"'}})
    await db.commit()
    return u, tenant, rule


STEP = {"url": URL, "fields": {"titre": "{{hook.titre}}"}, "sign_secret": "partenaire", "auth_secret": "acces"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_run_journal_never_holds_a_secret_value(pg_session, registry, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    rcpt = Recipient(monkeypatch, httpx.Response(200, text=f"reçu {AUTH} et {SIGN}"))
    _, _, rule = await _hook_rule(pg_session, STEP)
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded"
    assert rcpt.bodies()[0]["data"] == {"titre": 'Live "spécial"'} and rcpt.bodies()[0]["run_id"] == run.id
    (step,) = await steps_of(pg_session, run.id)
    assert step.status == "ok" and step.output["response"] == "reçu *** et ***"
    assert step.input["url"] == URL and step.input["fields"] == {"titre": 'Live "spécial"'}
    for text in (json.dumps(step.input), json.dumps(step.output), json.dumps(run.vars), caplog.text):
        assert SIGN not in text and AUTH not in text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_makes_no_call(pg_session, registry, monkeypatch):
    rcpt = Recipient(monkeypatch)
    u, tenant, rule = await _hook_rule(pg_session, STEP)
    result = await cm_chain_trial.trial(pg_session, u, tenant, rule.id)
    assert result["count"] == 1
    (step,) = result["examples"][0]["steps"]
    assert step["key"] == webhook.KEY and step["status"] == "ok"
    assert rcpt.requests == [] and rcpt.resolved == [] and await runs_of(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_secret_across_the_cut_is_masked_before_cutting(ctx, monkeypatch):
    Recipient(monkeypatch, httpx.Response(200, text="a" * (webhook.RESPONSE_MAX - 5) + SIGN + "b" * 100))
    out = await CALL.run(ctx, _params())
    assert out.output["response"] == ("a" * (webhook.RESPONSE_MAX - 5) + "***bb")
    assert len(out.output["response"]) == webhook.RESPONSE_MAX


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_secret_echoed_as_json_is_masked(ctx, monkeypatch):
    odd = 'cle"avec/barre\\fin'
    await cm_chain_secrets.put(ctx.db, ctx.tenant, "bizarre", odd)
    escaped = json.dumps(odd)[1:-1]
    echo = f'{{"a":"{escaped}","b":"{escaped.replace("/", chr(92) + "/")}","c":"{odd}"}}'
    Recipient(monkeypatch, httpx.Response(200, text=echo))
    out = await CALL.run(ctx, _params(sign_secret="bizarre"))
    assert out.output["response"] == '{"a":"***","b":"***","c":"***"}'


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_huge_response_is_read_in_part_and_never_leaks_a_secret_start(ctx, monkeypatch):
    served = []

    async def body():
        chunk = (SIGN * 2200).encode()
        for _ in range(10 * 1024 * 1024 // len(chunk) + 1):
            served.append(len(chunk))
            yield chunk

    async def huge(request, sleep):
        return httpx.Response(200, content=body())

    Recipient(monkeypatch, huge)
    out = await CALL.run(ctx, _params())
    assert out.status == "ok" and out.output["response"] == "***"
    assert sum(served) < 1024 * 1024
