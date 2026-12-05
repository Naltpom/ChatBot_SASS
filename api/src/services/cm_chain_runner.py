"""Exécution d'une automatisation déjà réservée par le moteur (cm_chain_engine) : briques vérifiées, conditions,
étapes dans l'ordre, journal (`cm_chain_steps`), objets produits, garde-fous de la règle et notifications.

`ctx.vars` : `{"trigger": {sortie: valeur}, "steps": [sorties de l'étape 1, …, de l'étape N]}` ; les gabarits sont
rendus sur les noms complets à plat (`trigger.video.id`, `steps.1.post.id`). Contrat : docs/CM_CHAIN.md."""
from __future__ import annotations

import json
import logging
from typing import Any, Awaitable, Callable, Iterable, Optional, Union

from sqlalchemy import update

from src.core.time import utcnow
from src.i18n import tr, trf
from src.models.cm_chain import CmChainProduced, CmChainRule, CmChainRun, CmChainStep
from src.models.user import User
from src.services import cm_bricks, cm_push, cm_tenant
from src.services.cm_bricks import Emitted, Outcome, Reason, RunContext
from src.services.cm_chain_vars import render

logger = logging.getLogger(__name__)

MAX_FAILURES = 5
VARS_MAX = 20_000
TEXT_MAX = 500
LIST_MAX = 50
SECRET_WORDS = ("token", "secret", "password", "authorization", "api_key", "signature")
CONDITION_FALSE = "condition_false"
NOTICE = {
    "blocked": ("Automatisation bloquée : « {} »",
                "Une brique de cette automatisation n'est plus disponible. Ouvrez-la pour la réactiver."),
    "stopped": ("Automatisation arrêtée : « {} »",
                "Elle a échoué plusieurs fois de suite. Ouvrez son journal pour voir ce qui s'est passé."),
}

Bricks = dict[str, cm_bricks.Brick]
OpenedOf = Callable[[User], Awaitable[Bricks]]


def resolve(block: dict, catalog: Bricks) -> tuple[Optional[cm_bricks.Brick], dict, Optional[str]]:
    """(brique, paramètres mis à sa version, raison d'un blocage) d'un bloc de la définition."""
    key, version, params = block.get("key"), block.get("version"), dict(block.get("params") or {})
    brick = catalog.get(key)
    if brick is None or not cm_bricks.usable(brick):
        return None, params, f"{Reason.BRICK_MISSING}:{key}"
    if not isinstance(version, int) or version > brick.version or (version < brick.version and brick.migrate is None):
        return brick, params, f"{Reason.BRICK_OUTDATED}:{key}"
    if version < brick.version:
        params = brick.migrate(params, version)
    return brick, params, None


def _condition_blocks(node: Any) -> Iterable[dict]:
    if isinstance(node, dict) and len(node) == 1 and ("all" in node or "any" in node):
        for child in next(iter(node.values())):
            yield from _condition_blocks(child)
    elif isinstance(node, dict) and len(node) == 1 and "not" in node:
        yield from _condition_blocks(node["not"])
    elif isinstance(node, dict):
        yield node


def problem(definition: dict, catalog: Bricks) -> Optional[tuple[int, dict, str]]:
    """Premier bloc dont la brique manque ou a changé sans `migrate` : (n° de l'étape, 0 hors des étapes, bloc,
    raison)."""
    blocks = [(0, definition.get("trigger") or {})]
    blocks += [(0, b) for c in definition.get("conditions") or [] for b in _condition_blocks(c)]
    blocks += list(enumerate(definition.get("steps") or [], start=1))
    for idx, block in blocks:
        reason = resolve(block, catalog)[2]
        if reason:
            return idx, block, reason
    return None


def _clip(value: Any) -> Any:
    if isinstance(value, str):
        return value[:TEXT_MAX]
    if isinstance(value, list):
        return [_clip(v) for v in value[:LIST_MAX]]
    if isinstance(value, dict):
        return {str(k)[:TEXT_MAX]: _clip(v) for k, v in list(value.items())[:LIST_MAX]}
    return value


def bounded(value: Any) -> Any:
    """Valeur JSON de VARS_MAX caractères au plus : textes et listes coupés, sinon `{"truncated": true}`."""
    data = json.loads(json.dumps(value, default=str))
    if len(json.dumps(data)) <= VARS_MAX:
        return data
    data = _clip(data)
    return data if len(json.dumps(data)) <= VARS_MAX else {"truncated": True}


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: "***" if any(w in str(k).lower() for w in SECRET_WORDS) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


async def who(db, rule: CmChainRule) -> tuple[Optional[User], Optional[cm_tenant.Tenant]]:
    """Personne de l'automatisation et son tiroir relu par cm_tenant ; tiroir None si elle n'y a plus accès."""
    user_id = rule.user_id or rule.owner_user_id
    owner = await db.get(User, user_id, populate_existing=True) if user_id else None
    if owner is None or not owner.is_active:
        return owner, None
    return owner, await cm_tenant.tenant_of(db, owner, rule)


async def _conditions(node: Any, ctx: RunContext, catalog: Bricks, opened: Bricks, values: dict
                      ) -> Union[bool, str]:
    """Vrai, faux, ou la raison qui arrête l'exécution (brique coupée)."""
    if isinstance(node, list):
        node = {"all": node}
    if "all" in node or "any" in node:
        want = "any" in node
        for child in node.get("any", node.get("all")):
            result = await _conditions(child, ctx, catalog, opened, values)
            if isinstance(result, str) or result is want:
                return result
        return not want
    if "not" in node:
        result = await _conditions(node["not"], ctx, catalog, opened, values)
        return result if isinstance(result, str) else not result
    brick, params, _ = resolve(node, catalog)
    if brick.key not in opened:
        return f"{Reason.BRICK_CUT}:{brick.key}"
    return bool(await brick.evaluate(ctx, render(params, values)))


def _step(run: CmChainRun, idx: int, block: dict, brick: Optional[cm_bricks.Brick], status: str,
          reason: Optional[str], params: Optional[dict] = None, output: Optional[dict] = None) -> CmChainStep:
    now = utcnow()
    return CmChainStep(run_id=run.id, idx=idx, brick_key=str(block.get("key"))[:80],
                       brick_version=brick.version if brick else int(block.get("version") or 0), status=status,
                       reason_code=reason[:80] if reason else None, input=bounded(redact(params or {})),
                       output=bounded(output or {}), attempts=1 if status != "skipped" else 0,
                       started_at=now, finished_at=now)


async def _finish(db, run: CmChainRun, status: str, error: Optional[str]) -> None:
    run.status, run.error = status, error
    if status != "waiting":
        run.finished_at = utcnow()
    await db.commit()


async def notify(db, rule_id: int, user_id: Optional[int], title: str, run_id: int, what: str) -> None:
    if not user_id:
        return
    head, body = NOTICE[what]
    await cm_push.notify_person(
        db, user_id, "chain", title=lambda lg: trf(head, lg, title), body=lambda lg: tr(body, lg),
        data={"rule_id": rule_id, "run_id": run_id}, link=f"/chain/{rule_id}",
        ref=f"chain:{rule_id}:{what}:{run_id}", group=f"chain:{rule_id}")


async def block(db, rule: CmChainRule, reason: str, run_id: int) -> None:
    """Règle bloquée ; la personne est prévenue une fois par blocage (Réactiver remet `blocked_notified_at` à vide)."""
    rule_id, user_id, title = rule.id, rule.user_id or rule.owner_user_id, rule.title
    await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id, CmChainRule.status == "active")
                     .values(status="blocked", blocked_reason=reason[:200]))
    first = (await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id,
                                                        CmChainRule.blocked_notified_at.is_(None))
                              .values(blocked_notified_at=utcnow()).returning(CmChainRule.id))).first()
    await db.commit()
    if first:
        await notify(db, rule_id, user_id, title, run_id, "blocked")


async def _count(db, rule: CmChainRule, status: str, run_id: int) -> None:
    """N échecs de suite arrêtent la règle (une notification) ; une réussite remet le compte à zéro."""
    rule_id, user_id, title = rule.id, rule.user_id or rule.owner_user_id, rule.title
    keep = {"updated_at": CmChainRule.updated_at}
    if status == "succeeded":
        await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id).values(failures_in_row=0, **keep))
    elif status == "failed":
        n = (await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id)
                              .values(failures_in_row=CmChainRule.failures_in_row + 1, **keep)
                              .returning(CmChainRule.failures_in_row))).scalar_one()
        if n >= MAX_FAILURES:
            stopped = (await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id,
                                                                  CmChainRule.status == "active")
                                        .values(status="stopped").returning(CmChainRule.id))).first()
            await db.commit()
            if stopped:
                await notify(db, rule_id, user_id, title, run_id, "stopped")
            return
    await db.commit()


async def _play(db, run: CmChainRun, ctx: RunContext, definition: dict, catalog: Bricks, opened: Bricks,
                event: Emitted) -> tuple[str, Optional[str]]:
    trigger, tparams, _ = resolve(definition["trigger"], catalog)
    tvars = dict(await trigger.run(ctx, tparams, event)) if trigger.run else dict(event.data)
    ctx.vars["trigger"] = tvars
    values = {f"trigger.{k}": v for k, v in tvars.items()}
    checked = await _conditions(definition.get("conditions") or [], ctx, catalog, opened, values)
    if checked is not True:
        return "skipped", checked or CONDITION_FALSE
    for idx, node in enumerate(definition.get("steps") or [], start=1):
        brick, params, _ = resolve(node, catalog)
        if brick.key not in opened:
            reason = f"{Reason.BRICK_CUT}:{brick.key}"
            db.add(_step(run, idx, node, brick, "skipped", Reason.BRICK_CUT, params))
            return "skipped", reason
        params = render(params, values)
        try:
            outcome = await (brick.dry_run if ctx.dry else brick.run)(ctx, params)
        except Exception as e:  # noqa: BLE001 - une brique qui lève échoue seule, le moteur continue
            logger.exception("Chain : brique %s en échec (règle %s)", brick.key, run.rule_id)
            outcome = Outcome("failed", reason=type(e).__name__)
        db.add(_step(run, idx, node, brick, outcome.status, outcome.reason, params, outcome.output))
        for kind, object_id in outcome.produced:
            db.add(CmChainProduced(object_kind=str(kind)[:20], object_id=int(object_id), run_id=run.id,
                                   rule_id=run.rule_id))
        ctx.vars["steps"].append(dict(outcome.output))
        values.update({f"steps.{idx}.{k}": v for k, v in outcome.output.items()})
        if outcome.status != "ok":
            return {"failed": "failed", "skipped": "skipped", "waiting": "waiting"}[outcome.status], outcome.reason
    return "succeeded", None


async def execute(db, run: CmChainRun, event: Emitted, catalog: Bricks, opened_of: OpenedOf) -> str:
    """Joue l'exécution `run` (statut « running ») de sa règle ; rend son statut final."""
    rule = await db.get(CmChainRule, run.rule_id, populate_existing=True)
    if rule is None or not rule.enabled or rule.status != "active":
        await _finish(db, run, "cancelled", None)
        return run.status
    definition = rule.definition or {}
    run.rule_version = rule.version
    found = problem(definition, catalog)
    if found:
        idx, node, reason = found
        if idx:
            db.add(_step(run, idx, node, None, "skipped", reason.split(":")[0]))
        await _finish(db, run, "skipped", reason)
        await block(db, rule, reason, run.id)
        return run.status
    owner, tenant = await who(db, rule)
    if tenant is None:
        await _finish(db, run, "skipped", Reason.ACCESS_REMOVED)
        return run.status
    opened = await opened_of(owner)
    ctx = RunContext(db=db, tenant=tenant, owner=owner, rule_id=rule.id, run_id=run.id, depth=run.depth,
                     vars={"trigger": {}, "steps": []})
    try:
        status, reason = await _play(db, run, ctx, definition, catalog, opened, event)
    except Exception as e:  # noqa: BLE001 - déclencheur ou condition qui lève : l'exécution échoue
        logger.exception("Chain : exécution %s en échec", run.id)
        status, reason = "failed", type(e).__name__
    run.vars = bounded(ctx.vars)
    await _finish(db, run, status, reason)
    await _count(db, rule, status, run.id)
    return status
