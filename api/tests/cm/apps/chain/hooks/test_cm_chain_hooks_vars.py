"""Chain Maker : déclencheur `chain.hook.received` (services/bricks/chain.py) et variables `hook.<nom>` vérifiées à
l'enregistrement (cm_chain), rendues à l'exécution et à la reprise (cm_chain_runner) et pendant l'essai
(cm_chain_trial). Validation sans base ; exécution et essai sur une vraie base jetable."""
import pytest
from fastapi import HTTPException
from sqlalchemy import update

from chain_helpers import NOTE, NOTES, block, brick, make_rule, make_user, runs_of, steps_of, use_bricks
from src.core.time import utcnow
from src.models.cm_chain import CmChainRun
from src.services import cm_bricks, cm_events
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.apps.chain import trial as cm_chain_trial
from src.cm.core import tenant as cm_tenant
from src.services.bricks import chain as chain_bricks

CHAIN = [b for b in cm_bricks.catalog() if b.provider == "chain"]
HOOK = next(b for b in CHAIN if b.key == "chain.hook.received")
ADD = brick("test.post.add", "action", params={"type": "object", "properties": {
    "account": {"type": "integer", "x-source": "accounts"}}}, outputs={"post.id": "post"}, effect="write",
    run=NOTE.run, dry_run=NOTE.dry_run)
SEEN: list = []


async def _seen_condition(ctx, params):
    SEEN.append(("condition", ctx.vars.get("hook")))
    return True


async def _seen_action(ctx, params):
    SEEN.append(("action", ctx.vars.get("hook")))
    return cm_bricks.Outcome("ok")


SEEN_IF = brick("test.hook.seen_if", "condition", params={"type": "object", "properties": {}}, outputs={},
                evaluate=_seen_condition)
SEEN_DO = brick("test.hook.seen", "action", params={"type": "object", "properties": {}}, outputs={},
                effect="notify", run=_seen_action, dry_run=_seen_action)
BRICKS = {b.key: b for b in (*CHAIN, NOTE, ADD)}


def _hook(**names):
    return block("chain.hook.received", **names)


def _definition(trigger, steps, conditions=None):
    return {"trigger": trigger, "steps": steps, "conditions": conditions or []}


def _refused(definition) -> dict:
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(definition, BRICKS, activating=True)
    assert e.value.status_code == 422
    return e.value.detail


def test_declared_text_variable_accepted_in_a_text():
    checked = cm_chain.check_definition(
        _definition(_hook(text_vars=["titre"]), [block("test.thing.note", text="Nouveau : {{hook.titre}}")]),
        BRICKS, activating=True)
    assert checked["steps"][0]["params"]["text"] == "Nouveau : {{hook.titre}}"


@pytest.mark.parametrize("step", [
    {**block("chain.flow.if", value="1", op="=", than="1"),
     "then": [block("test.thing.note", text="Si : {{hook.titre}}")]},
    {**block("chain.flow.for_each", items=[{"a": 1}]),
     "steps": [block("test.thing.note", text="Pour : {{hook.titre}}")]},
])
def test_declared_variable_accepted_in_a_sub_step(step):
    checked = cm_chain.check_definition(_definition(_hook(text_vars=["titre"]), [step]), BRICKS, activating=True)
    children = checked["steps"][0].get("then") or checked["steps"][0].get("steps")
    assert "{{hook.titre}}" in children[0]["params"]["text"]


def test_undeclared_hook_variable_refused():
    detail = _refused(_definition(_hook(text_vars=["titre"]), [block("test.thing.note", text="{{hook.autre}}")]))
    assert detail["code"] == "unknown_variable" and detail["path"] == "steps.1.params.text"


def test_hook_variable_unknown_with_another_trigger():
    detail = _refused(_definition(block("chain.clock.daily", time="07:30"),
                                  [block("test.thing.note", text="{{hook.titre}}")]))
    assert detail["code"] == "unknown_variable"


def test_number_variable_refused_in_an_account_param():
    detail = _refused(_definition(_hook(number_vars=["vues"]), [block("test.post.add", account="{{hook.vues}}")]))
    assert detail["code"] == "variable_type" and detail["path"] == "steps.1.params.account"


@pytest.mark.parametrize("names", [
    {"text_vars": ["Titre"]}, {"text_vars": ["1titre"]}, {"text_vars": ["mon-titre"]}, {"text_vars": ["a" * 41]},
    {"text_vars": ["titre", "titre"]}, {"text_vars": ["titre"], "url_vars": ["titre"]},
    {"number_vars": [f"n{i}" for i in range(21)]},
])
def test_bad_hook_variable_names_refused(names):
    detail = _refused(_definition(_hook(**names), [block("test.thing.note", text="x")]))
    assert detail["code"] in ("type", "max_length") and detail["path"].startswith("trigger.params.")


def test_hook_variables_limited_to_twenty_in_total():
    names = {"text_vars": [f"t{i}" for i in range(10)], "number_vars": [f"n{i}" for i in range(10)]}
    cm_chain.check_definition(_definition(_hook(**names), [block("test.thing.note", text="x")]), BRICKS,
                              activating=True)
    detail = _refused(_definition(_hook(**names, url_vars=["lien"]), [block("test.thing.note", text="x")]))
    assert detail["code"] == "type" and detail["path"] == "trigger.params.url_vars"


def test_hook_vars_and_values():
    params = {"text_vars": ["titre"], "number_vars": ["vues"], "url_vars": ["lien"]}
    assert chain_bricks.hook_vars(params) == {"titre": "text", "vues": "number", "lien": "url"}
    assert chain_bricks.hook_vars({"text_vars": {"x-fill": True}}) == {}
    event = cm_bricks.Emitted("chain.hook.received", (None, 1), data={"vars": {"titre": "Live", "intrus": 1}})
    assert chain_bricks.hook_values("chain.hook.received", params, event) == {"titre": "Live"}
    assert chain_bricks.hook_values("chain.clock.daily", params, event) == {}


@pytest.fixture
def registry(monkeypatch):
    return use_bricks(monkeypatch, [*CHAIN, NOTE])


async def _receive(db, owner_id, rule_id, hook_id=7, **data):
    await cm_events.emit(db, "chain.hook.received", drawer=(None, owner_id), subject=("chain_hook", hook_id),
                         data={"rule_id": rule_id, "hook_id": hook_id, **data})
    await db.commit()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_received_hook_renders_its_variables_for_its_rule_only(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, _hook(text_vars=["titre"], number_vars=["vues"]),
                           [block("test.thing.note", text="{{hook.titre}} : {{hook.vues}} vues")])
    other = await make_rule(pg_session, u, _hook(text_vars=["titre"]), [block("test.thing.note", text="autre")])
    await _receive(pg_session, u.id, rule.id, vars={"titre": "Live", "vues": 12, "intrus": "x"},
                   at="2026-12-05T10:00:00Z")
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["Live : 12 vues"]
    assert run.vars["hook"] == {"titre": "Live", "vues": 12}
    assert run.vars["trigger"] == {"hook.id": 7, "received_at": "2026-12-05T10:00:00Z"}
    (step,) = await steps_of(pg_session, run.id)
    assert step.input == {"text": "Live : 12 vues"}
    assert await runs_of(pg_session, other.id) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_hook_variables_read_again_on_resume(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, _hook(text_vars=["titre"]), [
        block("chain.flow.wait", minutes=5), block("test.thing.note", text="après {{hook.titre}}"),
        block("chain.flow.wait", minutes=5), block("test.thing.note", text="encore {{hook.titre}}")])
    await _receive(pg_session, u.id, rule.id, vars={"titre": "Live"})
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and NOTES == []
    await pg_session.execute(update(CmChainRun).values(resume_at=utcnow()))
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "waiting" and NOTES == ["après Live"]
    run.resume_on = {**run.resume_on, "event": {**run.resume_on["event"], "data": {"truncated": True}}}
    run.resume_at = utcnow()
    await pg_session.commit()
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["après Live", "encore Live"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_counts_passages_with_hook_variables(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, _hook(text_vars=["titre"], number_vars=["vues"]),
                           [block("test.thing.note", text="{{hook.titre}} {{hook.vues}}")],
                           conditions=[block("chain.value.compare", value="{{hook.vues}}", op=">=", than=100)])
    other = await make_rule(pg_session, u, _hook(number_vars=["vues"]), [block("test.thing.note", text="x")])
    for i, views in enumerate((50, 150, 300)):
        await _receive(pg_session, u.id, rule.id, hook_id=1, vars={"titre": f"t{i}", "vues": views})
    await _receive(pg_session, u.id, other.id, hook_id=2, vars={"titre": "autre", "vues": 1000})
    tenant = await cm_tenant.tenant(pg_session, u, None)
    result = await cm_chain_trial.trial(pg_session, u, tenant, rule.id)
    assert result["count"] == 2 and NOTES == []
    assert [e["steps"][0]["input"]["text"] for e in result["examples"]] == ["t2 300", "t1 150"]
    assert await runs_of(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_declared_variable_missing_from_the_call_renders_empty_or_none(pg_session, registry):
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, _hook(text_vars=["titre", "absent"]), [
        block("test.thing.note", text="[{{hook.absent}}] {{hook.titre}}"),
        block("test.thing.note", text="{{hook.absent}}")])
    await _receive(pg_session, u.id, rule.id, vars={"titre": "Live"})
    await cm_chain_engine.tick(pg_session)
    (run,) = await runs_of(pg_session, rule.id)
    assert run.status == "succeeded" and NOTES == ["[] Live", None]
    assert run.vars["hook"] == {"titre": "Live"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_gives_hook_values_to_conditions_and_examples(pg_session, monkeypatch):
    use_bricks(monkeypatch, [*CHAIN, NOTE, SEEN_IF, SEEN_DO])
    SEEN.clear()
    u = await make_user(pg_session, "a@example.test")
    rule = await make_rule(pg_session, u, _hook(text_vars=["titre"]), [block("test.hook.seen")],
                           conditions=[block("test.hook.seen_if")])
    await _receive(pg_session, u.id, rule.id, vars={"titre": "Live"})
    tenant = await cm_tenant.tenant(pg_session, u, None)
    result = await cm_chain_trial.trial(pg_session, u, tenant, rule.id)
    assert result["count"] == 1
    assert SEEN == [("condition", {"titre": "Live"}), ("action", {"titre": "Live"})]
