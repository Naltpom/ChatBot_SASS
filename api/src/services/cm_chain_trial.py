"""Essai d'une automatisation sur les 7 derniers jours, sans effet.

Événements rejoués : lignes de cm_events du tiroir de la règle (déclencheur `Outbox`, `Hook`, ou `Poll` sans
`history`), `history` d'un déclencheur `Poll`, occurrences d'un déclencheur `Clock`. Pour chacun : filtre et variables
du déclencheur, puis conditions. Un passage est un événement dont les conditions sont remplies ; les étapes des
EXAMPLES derniers passages sont jouées par `dry_run`. Seule écriture : `rule.last_trial`. Contrat : docs/CM_CHAIN.md."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, update

from src.core.time import utcnow
from src.models.cm_chain import CmChainRule
from src.models.cm_events import CmEvent
from src.services import cm_bricks, cm_chain
from src.services import cm_chain_runner as runner
from src.services.bricks import chain as chain_bricks
from src.services.cm_bricks import Emitted, Outcome, RunContext
from src.services.cm_chain_vars import render

logger = logging.getLogger(__name__)

DAYS = 7
EXAMPLES = 10
MAX_EVENTS = 10_000
DAILY_MAX = "chain.runs.daily_max"
WINDOW = "chain.time.window"

Bricks = dict[str, cm_bricks.Brick]
Timed = tuple[Optional[datetime], Emitted]


def _mine(rule: CmChainRule, drawer: tuple) -> bool:
    org, owner = (tuple(drawer) + (None, None))[:2]
    return org == rule.organization_id and (rule.organization_id is not None or owner == rule.owner_user_id)


def _at(event: Emitted) -> Optional[datetime]:
    """Instant d'un événement de `history` : `data.at` (ISO), sinon inconnu."""
    try:
        at = datetime.fromisoformat(str(event.data.get("at")))
    except ValueError:
        return None
    return at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at


async def _events(db, rule: CmChainRule, brick: cm_bricks.Brick, params: dict, since: datetime, until: datetime
                  ) -> list[Timed]:
    """Événements de la fenêtre, du plus ancien au plus récent, avec leur instant quand il est connu."""
    drawer = (rule.organization_id, rule.owner_user_id)
    if isinstance(brick.source, cm_bricks.Clock):
        return [(at, Emitted(brick.key, drawer, data={"rule_id": rule.id, "at": at.isoformat()}))
                for at in chain_bricks.occurrences(brick.key, params, since, until)][:MAX_EVENTS]
    if isinstance(brick.source, cm_bricks.Poll) and brick.history is not None:
        found = [(_at(e), e) for e in await brick.history(db, since, until) if _mine(rule, e.drawer)]
        return sorted(found, key=lambda x: x[0] or until)[:MAX_EVENTS]
    query = select(CmEvent).where(CmEvent.key == brick.key, CmEvent.occurred_at > since, CmEvent.occurred_at <= until)
    if rule.organization_id is not None:
        query = query.where(CmEvent.organization_id == rule.organization_id)
    else:
        query = query.where(CmEvent.organization_id.is_(None), CmEvent.owner_user_id == rule.owner_user_id)
    rows = (await db.execute(query.order_by(CmEvent.occurred_at, CmEvent.id).limit(MAX_EVENTS))).scalars()
    return [(row.occurred_at, Emitted.from_row(row)) for row in rows]


def _in_window(params: dict, at: datetime) -> bool:
    """`chain.time.window` à l'instant de l'événement rejoué, et non à l'heure de l'essai."""
    now = chain_bricks.local(at)
    start, end = chain_bricks._hm(params.get("start")), chain_bricks._hm(params.get("end"))
    if start is None or end is None:
        return False
    if params.get("days") and chain_bricks.DAYS[now.weekday()] not in params["days"]:
        return False
    moment = now.time().replace(second=0, microsecond=0)
    return start <= moment < end if start <= end else moment >= start or moment < end


async def _check(node: Any, ctx: RunContext, bricks: Bricks, values: dict, at: Optional[datetime],
                 per_day: dict) -> bool:
    if isinstance(node, list):
        node = {"all": node}
    if "all" in node or "any" in node:
        want = "any" in node
        for child in node.get("any", node.get("all")):
            if await _check(child, ctx, bricks, values, at, per_day) is want:
                return want
        return not want
    if "not" in node:
        return not await _check(node["not"], ctx, bricks, values, at, per_day)
    brick, params = bricks[node["key"]], render(node.get("params") or {}, values)
    if at is not None and brick.key == DAILY_MAX:
        return per_day.get(chain_bricks.local(at).date(), 0) < int(params.get("max") or 0)
    if at is not None and brick.key == WINDOW:
        return _in_window(params, at)
    return bool(await brick.evaluate(ctx, params))


async def _dry(brick: cm_bricks.Brick, ctx: RunContext, params: dict) -> Outcome:
    fn = brick.dry_run or (brick.run if brick.effect == "none" else None)
    if fn is None:
        return Outcome("skipped", reason="no_dry_run")
    try:
        return await fn(ctx, params)
    except Exception as e:  # noqa: BLE001 - une brique qui lève échoue seule dans l'essai
        logger.exception("Chain : essai de la brique %s en échec", brick.key)
        return Outcome("failed", reason=type(e).__name__)


async def _steps(nodes: list, ctx: RunContext, bricks: Bricks, values: dict, out: list,
                 top: Optional[int] = None) -> bool:
    """Étapes jouées par `dry_run` et notées dans `out` ; faux quand l'exécution s'arrêterait."""
    for i, node in enumerate(nodes):
        brick, n = bricks[node["key"]], top or i + 1
        params = render(node.get("params") or {}, values)
        outcome = await _dry(brick, ctx, params)
        out.append({"key": brick.key, "status": outcome.status, "reason": outcome.reason,
                    "input": runner.redact(params), "output": outcome.output})
        if top is None:
            ctx.vars["steps"].append(dict(outcome.output))
            values.update({f"steps.{n}.{k}": v for k, v in outcome.output.items()})
        if outcome.status != "ok" or brick.key == runner.FLOW_STOP:
            return False
        if brick.key == runner.FLOW_IF:
            branch = node.get("then" if outcome.output.get("result") else "else") or []
            if not await _steps(branch, ctx, bricks, values, out, n):
                return False
        if brick.key == runner.FLOW_EACH:
            for k, item in enumerate(outcome.output.get("items") or []):
                values.update({f"steps.{n}.item": item, f"steps.{n}.index": k})
                if not await _steps(node.get("steps") or [], ctx, bricks, values, out, n):
                    return False
    return True


async def trial(db, user, tenant, rule_id: int) -> dict:
    """Rejoue la règle sur DAYS jours ; rend et garde dans `last_trial` `{version, count, examples, at}`. 422 si la
    règle ne pourrait pas être activée (brique indisponible, champ à compléter)."""
    cm_chain._writable(tenant)
    rule = await cm_chain.get_rule(db, tenant, rule_id)
    bricks = await cm_chain.open_bricks(db, user)
    definition = cm_chain.check_definition(rule.definition, bricks, activating=True)
    trigger = bricks[definition["trigger"]["key"]]
    tparams = definition["trigger"]["params"]
    until = utcnow()
    passages: list[tuple[Optional[datetime], dict, dict]] = []
    per_day: dict = {}
    for at, event in await _events(db, rule, trigger, tparams, until - timedelta(days=DAYS), until):
        ctx = RunContext(db=db, tenant=tenant, owner=user, rule_id=rule.id, run_id=None, dry=True,
                         vars={"trigger": {}, "steps": []})
        try:
            if trigger.evaluate is not None and not await trigger.evaluate(ctx, tparams, event):
                continue
            tvars = dict(await trigger.run(ctx, tparams, event)) if trigger.run else dict(event.data)
            ctx.vars["trigger"] = tvars
            values = {f"trigger.{k}": v for k, v in tvars.items()}
            if not await _check(definition["conditions"], ctx, bricks, values, at, per_day):
                continue
        except Exception:  # noqa: BLE001 - un événement illisible ne compte pas, l'essai continue
            logger.exception("Chain : essai de la règle %s, événement ignoré", rule.id)
            continue
        if at is not None:
            day = chain_bricks.local(at).date()
            per_day[day] = per_day.get(day, 0) + 1
        passages.append((at, tvars, values))
    examples = []
    for at, tvars, values in reversed(passages[-EXAMPLES:]):
        ctx = RunContext(db=db, tenant=tenant, owner=user, rule_id=rule.id, run_id=None, dry=True,
                         vars={"trigger": tvars, "steps": []})
        steps: list = []
        await _steps(definition["steps"], ctx, bricks, dict(values), steps)
        examples.append(runner.bounded({"at": at.isoformat() if at else None, "trigger": tvars, "steps": steps}))
    result = {"version": rule.version, "count": len(passages), "examples": examples, "at": until.isoformat()}
    await db.execute(update(CmChainRule).where(CmChainRule.id == rule.id)
                     .values(last_trial=result, updated_at=CmChainRule.updated_at))
    await db.commit()
    return result
