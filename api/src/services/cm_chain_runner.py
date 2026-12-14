"""Exécution d'une automatisation déjà réservée par le moteur (cm_chain_engine) : briques vérifiées, conditions,
étapes dans l'ordre avec les blocs de contrôle, attente et reprise, journal (`cm_chain_steps`), objets produits,
garde-fous de la règle et notifications. Valeurs du journal bornées et masquées par cm_chain_journal.

`ctx.vars` : `{"trigger": {sortie: valeur}, "steps": [sorties de l'étape 1, …, de l'étape N]}` (étapes de premier
niveau), plus `"hook": {nom: valeur}` pour un webhook reçu et `"last_post"`, le `post.id` de la dernière action qui en
rend un, à tout niveau ; les gabarits sont rendus sur les noms complets à plat
(`trigger.video.id`, `steps.1.post.id`, `hook.titre`). Une
exécution en attente garde dans `resume_on` le chemin du bloc qui attend (`[2, "then", 0]`, `[1, "steps", 3, 0]`
pour le 4ᵉ élément d'une boucle), l'événement déclencheur et les listes des boucles ; seules ces listes et les données
de l'événement sont bornées, le chemin jamais. Contrat : docs/CM_CHAIN.md."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Iterable, Optional, Union

from sqlalchemy import select, update

from src.core.time import utcnow
from src.i18n import tr, trf
from src.models.cm_chain import CmChainProduced, CmChainRule, CmChainRuleVersion, CmChainRun, CmChainStep
from src.models.user import User
from src.services import cm_bricks, cm_chain, cm_chain_limits, cm_push, cm_tenant, memberships
from src.services.bricks import chain as chain_bricks
from src.services.cm_bricks import Emitted, Outcome, Reason, RunContext
from src.services.cm_chain_journal import TRUNCATED, bounded, redact
from src.services.cm_chain_vars import parse_iso, render

logger = logging.getLogger(__name__)

MAX_FAILURES = 5
CONDITION_FALSE = "condition_false"
STATE_LOST = "state_lost"
FLOW_IF = "chain.flow.if"
FLOW_EACH = "chain.flow.for_each"
FLOW_STOP = "chain.flow.stop"
FLOW_WAIT_EVENT = "chain.flow.wait_event"
SLOTS = ("then", "else", "steps")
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


def _step_blocks(nodes: list, top: Optional[int] = None) -> Iterable[tuple[int, dict]]:
    for i, node in enumerate(nodes, start=1):
        if isinstance(node, dict):
            yield top or i, node
            for slot in SLOTS:
                yield from _step_blocks(node.get(slot) or [], top or i)


def problem(definition: dict, catalog: Bricks) -> Optional[tuple[int, dict, str]]:
    """Premier bloc dont la brique manque ou a changé sans `migrate` : (n° de l'étape de premier niveau, 0 hors des
    étapes, bloc, raison)."""
    blocks = [(0, definition.get("trigger") or {})]
    blocks += [(0, b) for c in definition.get("conditions") or [] for b in _condition_blocks(c)]
    blocks += list(_step_blocks(definition.get("steps") or []))
    for idx, block in blocks:
        reason = resolve(block, catalog)[2]
        if reason:
            return idx, block, reason
    return None


async def may_run(db, owner: User) -> bool:
    """Chain Maker toujours ouvert à la personne (admin de CM, `app_chain`), adhésions relues en base."""
    await memberships.load(db, owner, refresh=True)
    return await cm_chain.allowed(db, owner)


async def who(db, rule: CmChainRule) -> tuple[Optional[User], Optional[cm_tenant.Tenant]]:
    """Personne de l'automatisation et son tiroir relu par cm_tenant ; tiroir None si elle n'y a plus accès ou n'a
    plus Chain Maker."""
    user_id = rule.user_id or rule.owner_user_id
    owner = await db.get(User, user_id, populate_existing=True) if user_id else None
    if owner is None or not owner.is_active or not await may_run(db, owner):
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
          reason: Optional[str], params: Optional[dict] = None, output: Optional[dict] = None,
          attempts: int = 1) -> CmChainStep:
    now = utcnow()
    return CmChainStep(run_id=run.id, idx=idx, brick_key=str(block.get("key"))[:80],
                       brick_version=brick.version if brick else int(block.get("version") or 0), status=status,
                       reason_code=reason[:80] if reason else None, input=bounded(redact(params or {})),
                       output=bounded(redact(output or {})), attempts=attempts if status != "skipped" else 0,
                       started_at=now, finished_at=None if status == "waiting" else now)


async def _finish(db, run: CmChainRun, status: str, error: Optional[str]) -> None:
    run.status, run.error = status, error
    if status != "waiting":
        run.finished_at, run.resume_at = utcnow(), None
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


async def count_run(db, rule: CmChainRule, status: str, run_id: int) -> None:
    """N échecs de suite arrêtent la règle (une notification) ; une réussite remet le compte à zéro."""
    rule_id, user_id, title = rule.id, rule.user_id or rule.owner_user_id, rule.title
    keep = {"updated_at": CmChainRule.updated_at}
    if status == "succeeded":
        await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id).values(failures_in_row=0, **keep))
    elif status == "failed":
        n = (await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id)
                              .values(failures_in_row=CmChainRule.failures_in_row + 1, **keep)
                              .returning(CmChainRule.failures_in_row))).scalar()
        if n is None:                        # règle supprimée pendant l'exécution : plus rien à compter ni à arrêter
            await db.commit()
            return
        if n >= MAX_FAILURES:
            stopped = (await db.execute(update(CmChainRule).where(CmChainRule.id == rule_id,
                                                                  CmChainRule.status == "active")
                                        .values(status="stopped").returning(CmChainRule.id))).first()
            await db.commit()
            if stopped:
                await notify(db, rule_id, user_id, title, run_id, "stopped")
            return
    await db.commit()


def _lost(state: dict, saved_vars: Any) -> bool:
    """L'état d'une attente ne permet plus de reprendre au bon endroit : chemin absent, variables coupées, ou liste
    d'une boucle coupée alors que l'attente est dans cette boucle."""
    at = state.get("at")
    if not isinstance(at, list) or not at or saved_vars == TRUNCATED:
        return True
    return "steps" in at and state.get("loops") == TRUNCATED


def _event_json(event: Emitted) -> dict:
    return {"key": event.key, "drawer": list(event.drawer), "subject": list(event.subject) if event.subject else None,
            "data": event.data, "dedup": event.dedup}


def _event_of(data: dict) -> Emitted:
    subject = data.get("subject")
    return Emitted(key=data.get("key", ""), drawer=tuple(data.get("drawer") or (None, None)),
                   subject=tuple(subject) if subject else None, data=dict(data.get("data") or {}),
                   dedup=data.get("dedup"))


MAX_CALLS_PER_RUN = 1000


@dataclass
class _Play:
    """Étapes d'une exécution ; une étape rend None pour continuer, sinon (statut, raison) qui finit l'exécution."""
    db: Any
    run: CmChainRun
    ctx: RunContext
    catalog: Bricks
    opened: Bricks
    event: Emitted
    values: dict = field(default_factory=dict)
    loops: dict = field(default_factory=dict)
    idx: int = 0
    again: Optional[dict] = None
    retry_step: Optional[CmChainStep] = None
    calls: int = 0

    async def trigger_vars(self, definition: dict) -> None:
        trigger, params, _ = resolve(definition["trigger"], self.catalog)
        tvars = dict(await trigger.run(self.ctx, params, self.event)) if trigger.run else dict(self.event.data)
        self.ctx.vars["trigger"] = tvars
        self.values.update({f"trigger.{k}": v for k, v in tvars.items()})
        hook = chain_bricks.hook_values(trigger.key, params, self.event)
        if hook:
            self.ctx.vars["hook"] = hook
        self.values.update({f"hook.{k}": v for k, v in hook.items()})

    def output(self, n: int, output: dict) -> None:
        self.ctx.vars["steps"][n:n + 1] = [dict(output)]
        self.values.update({f"steps.{n + 1}.{k}": v for k, v in output.items()})

    def journal(self, node: dict, brick: cm_bricks.Brick, status: str, reason: Optional[str],
                params: Optional[dict] = None, output: Optional[dict] = None, attempts: int = 1) -> None:
        """Une ligne par étape ; une action rejouée met à jour la sienne et compte ses essais."""
        step = _step(self.run, self.idx + 1, node, brick, status, reason, params, output, attempts)
        if self.retry_step is None:
            self.idx += 1
            self.db.add(step)
            return
        kept, self.retry_step = self.retry_step, None
        for name in ("status", "reason_code", "input", "output", "finished_at"):
            setattr(kept, name, getattr(step, name))
        kept.attempts = (kept.attempts or 0) + step.attempts

    async def seq(self, nodes: list, path: list, resume: Optional[list] = None) -> Optional[tuple]:
        start = resume[0] if resume else 0
        for i in range(start, len(nodes)):
            end = await self.block(nodes[i], [*path, i], resume[1:] if resume and i == start else None)
            if end:
                return end
        return None

    async def block(self, node: dict, path: list, resume: Optional[list]) -> Optional[tuple]:
        """`resume` : None pour jouer le bloc ; [] pour le bloc qui attendait, rejoué s'il a laissé `again` ; sinon le
        chemin dans ses sous-étapes."""
        brick, params, _ = resolve(node, self.catalog)
        outcome = None
        replay = resume == [] and self.again is not None
        if resume is None or replay:
            again, self.again = (self.again if replay else None), None
            if brick.key not in self.opened:
                self.journal(node, brick, "skipped", Reason.BRICK_CUT, params)
                return "skipped", f"{Reason.BRICK_CUT}:{brick.key}"
            params = render(params, self.values)
            if brick.effect == "external" and not self.ctx.dry and self.ctx.deadline is not None \
                    and time.monotonic() >= self.ctx.deadline:
                return self.defer(path, again or {})
            # Boucles imbriquées : une exécution peut multiplier les étapes, le tick partagé reste borné.
            self.calls += 1
            if self.calls > MAX_CALLS_PER_RUN:
                return "failed", Reason.QUOTA
            outcome = await self.call(brick, params, again, path)
            self.journal(node, brick, outcome.status, outcome.reason, params, outcome.output, outcome.attempts)
            for kind, object_id in outcome.produced:
                self.db.add(CmChainProduced(object_kind=str(kind)[:20], object_id=int(object_id), run_id=self.run.id,
                                            rule_id=self.run.rule_id))
            if outcome.produced and brick.effect == "publish":
                # La publication est déjà commitée par la brique : sa trace l'est aussitôt, pour que l'anti-boucle
                # la voie même si la suite de l'exécution échoue ou est annulée.
                await self.db.commit()
            if len(path) == 1:
                self.output(path[0], outcome.output)
            if "post.id" in outcome.output:
                self.ctx.vars["last_post"] = outcome.output["post.id"]
            if outcome.status == "waiting":
                return await self.wait(path, brick, params, outcome)
            if outcome.status != "ok":
                return outcome.status, outcome.reason
            if brick.key == FLOW_STOP:
                return "succeeded", None
        elif not resume:
            return None
        if brick.key == FLOW_IF:
            slot = resume[0] if resume else "then" if outcome.output.get("result") else "else"
            return await self.seq(node.get(slot) or [], [*path, slot], resume[1:] if resume else None)
        if brick.key == FLOW_EACH:
            return await self.each(node, path, outcome.output.get("items") if outcome else None, resume)
        return None

    async def each(self, node: dict, path: list, items: Optional[list], resume: Optional[list]) -> Optional[tuple]:
        name = ".".join(map(str, path))
        if items is not None:
            self.loops[name] = items
        items = self.loops.get(name) or []
        first = resume[1] if resume else 0
        for k in range(first, len(items)):
            self.values.update({f"steps.{path[0] + 1}.item": items[k], f"steps.{path[0] + 1}.index": k})
            end = await self.seq(node.get("steps") or [], [*path, "steps", k],
                                 resume[2:] if resume and k == first else None)
            if end:
                return end
        return None

    async def call(self, brick: cm_bricks.Brick, params: dict, again: Optional[dict], path: list) -> Outcome:
        self.ctx.again, self.ctx.path = again, tuple(path)
        try:
            return await (brick.dry_run if self.ctx.dry else brick.run)(self.ctx, params)
        except Exception as e:  # noqa: BLE001 - une brique qui lève échoue seule, le moteur continue
            logger.exception("Chain : brique %s en échec (règle %s)", brick.key, self.run.rule_id)
            return Outcome("failed", reason=type(e).__name__)
        finally:
            self.ctx.again, self.ctx.path = None, ()

    def state(self, path: list) -> dict:
        event = {**_event_json(self.event), "data": bounded(self.event.data)}
        return {"at": path, "idx": self.idx, "loops": bounded(self.loops), "event": event}

    def defer(self, path: list, again: dict) -> tuple:
        """Action à effet externe qui commencerait après l'échéance du tick : rejouée au tick suivant."""
        if self.retry_step is not None:
            self.retry_step.status, self.retry_step.finished_at, self.retry_step = "waiting", None, None
        self.run.resume_at, self.run.resume_on = utcnow(), {**self.state(path), "again": again}
        return "waiting", None

    async def wait(self, path: list, brick: cm_bricks.Brick, params: dict, outcome: Outcome) -> tuple:
        state = self.state(path)
        if outcome.again is not None:
            state["again"] = outcome.again
        if brick.key == FLOW_WAIT_EVENT:
            state["wait"] = {"key": params.get("event"), "since": utcnow().isoformat(),
                             "subjects": await self.subjects(params.get("same") or "subject")}
        self.run.resume_at = parse_iso(outcome.output["until"])
        self.run.resume_on = state
        return "waiting", None

    async def subjects(self, same: str) -> Optional[list]:
        """Sujets acceptés pour l'événement attendu ; None : tout événement de cette clé dans le tiroir."""
        if same == "subject":
            return [list(self.event.subject)] if self.event.subject else []
        if same == "produced":
            await self.db.flush()
            return [list(r) for r in (await self.db.execute(
                select(CmChainProduced.object_kind, CmChainProduced.object_id)
                .where(CmChainProduced.run_id == self.run.id))).all()]
        return None


async def _definition(db, rule: CmChainRule, version: int) -> dict:
    if version == rule.version:
        return rule.definition or {}
    row = (await db.execute(select(CmChainRuleVersion.definition).where(
        CmChainRuleVersion.rule_id == rule.id, CmChainRuleVersion.version == version))).scalar_one_or_none()
    return row or {}


async def _prepare(db, run: CmChainRun, catalog: Bricks, opened_of: OpenedOf, fresh: bool,
                   deadline: Optional[float]):
    """(règle, définition, contexte, briques ouvertes) ; None si l'exécution vient d'être close (règle arrêtée ou
    supprimée, brique manquante, accès retiré)."""
    rule = await db.get(CmChainRule, run.rule_id, populate_existing=True) if run.rule_id is not None else None
    if rule is None or not rule.enabled or rule.status != "active":
        # Réservée puis règle supprimée : elle était comptée, elle le reste (cm_chain_limits).
        await _finish(db, run, "cancelled", cm_chain_limits.RULE_DELETED if rule is None else None)
        return None
    if fresh:
        run.rule_version = rule.version
    definition = await _definition(db, rule, run.rule_version)
    found = problem(definition, catalog)
    if found:
        idx, node, reason = found
        if idx:
            db.add(_step(run, idx, node, None, "skipped", reason.split(":")[0]))
        await _finish(db, run, "skipped", reason)
        await block(db, rule, reason, run.id)
        return None
    owner, tenant = await who(db, rule)
    if tenant is None:
        await _finish(db, run, "skipped", Reason.ACCESS_REMOVED)
        return None
    ctx = RunContext(db=db, tenant=tenant, owner=owner, rule_id=rule.id, run_id=run.id, depth=run.depth,
                     vars={"trigger": {}, "steps": []}, deadline=deadline)
    return rule, definition, ctx, await opened_of(owner)


async def _close(db, rule: CmChainRule, run: CmChainRun, ctx: RunContext, status: str, reason: Optional[str]) -> str:
    run.vars = bounded(ctx.vars)
    await _finish(db, run, status, reason)
    await count_run(db, rule, status, run.id)
    return status


async def execute(db, run: CmChainRun, event: Emitted, catalog: Bricks, opened_of: OpenedOf,
                  deadline: Optional[float] = None) -> str:
    """Joue l'exécution `run` (statut « running ») de sa règle ; rend son statut, « waiting » si elle attend.
    `deadline` : échéance du tick, après laquelle une action à effet externe attend le tick suivant."""
    ready = await _prepare(db, run, catalog, opened_of, fresh=True, deadline=deadline)
    if ready is None:
        return run.status
    rule, definition, ctx, opened = ready
    play = _Play(db, run, ctx, catalog, opened, event)
    try:
        await play.trigger_vars(definition)
        checked = await _conditions(definition.get("conditions") or [], ctx, catalog, opened, play.values)
        if checked is not True:
            status, reason = "skipped", checked or CONDITION_FALSE
        else:
            status, reason = await play.seq(definition.get("steps") or [], []) or ("succeeded", None)
    except Exception as e:  # noqa: BLE001 - déclencheur ou condition qui lève : l'exécution échoue
        logger.exception("Chain : exécution %s en échec", run.id)
        status, reason = "failed", type(e).__name__
    return await _close(db, rule, run, ctx, status, reason)


async def resume(db, run: CmChainRun, catalog: Bricks, opened_of: OpenedOf, woke: Optional[Emitted],
                 deadline: Optional[float] = None) -> str:
    """Reprend l'exécution en attente `run`, que le moteur vient de passer à « running » : délai écoulé, ou `woke`,
    l'événement attendu. Les variables du déclencheur sont relues avant de continuer (celles de l'exécution si les
    données de l'événement ont été coupées) ; un état d'attente inutilisable clôt l'exécution en `state_lost`, sans
    rien rejouer. Un bloc qui a laissé `again` est rejoué, sur sa ligne du journal."""
    state, run.resume_on = dict(run.resume_on or {}), None
    waiting = (await db.execute(select(CmChainStep).where(CmChainStep.run_id == run.id, CmChainStep.status == "waiting")
                                .order_by(CmChainStep.idx.desc()))).scalars().first()
    if waiting is not None:
        waiting.finished_at = utcnow()
        waiting.status = "skipped"
    ready = await _prepare(db, run, catalog, opened_of, fresh=False, deadline=deadline)
    if ready is None:
        return run.status
    rule, definition, ctx, opened = ready
    ctx.vars = {"trigger": dict((run.vars or {}).get("trigger") or {}),
                "steps": list((run.vars or {}).get("steps") or [])}
    if (run.vars or {}).get("hook"):
        ctx.vars["hook"] = dict(run.vars["hook"])
    if "last_post" in (run.vars or {}):
        ctx.vars["last_post"] = run.vars["last_post"]
    if state.get("wait") and woke is None:
        if waiting is not None:
            waiting.reason_code = Reason.TIMEOUT
        return await _close(db, rule, run, ctx, "skipped", Reason.TIMEOUT)
    if _lost(state, run.vars):
        if waiting is not None:
            waiting.reason_code = STATE_LOST
        return await _close(db, rule, run, ctx, "failed", STATE_LOST)
    path, event = state["at"], state.get("event") or {}
    again = state.get("again")
    play = _Play(db, run, ctx, catalog, opened, _event_of(event), loops=dict(state.get("loops") or {}),
                 idx=int(state.get("idx") or 0), again=again, retry_step=waiting if again is not None else None)
    output = {"subject.id": woke.subject[1] if woke.subject else None, "data": woke.data} if woke else {}
    if waiting is not None and again is None:
        waiting.status, waiting.output = "ok", bounded(redact({**(waiting.output or {}), **output}))
    try:
        if event.get("data") == TRUNCATED:
            play.values.update({f"trigger.{k}": v for k, v in ctx.vars["trigger"].items()})
            play.values.update({f"hook.{k}": v for k, v in (ctx.vars.get("hook") or {}).items()})
        else:
            await play.trigger_vars(definition)
        for n, out in enumerate(ctx.vars["steps"]):
            play.values.update({f"steps.{n + 1}.{k}": v for k, v in (out or {}).items()})
        if output and len(path) == 1:
            before = ctx.vars["steps"][path[0]] if path[0] < len(ctx.vars["steps"]) else {}
            play.output(path[0], {**before, **output})
        status, reason = await play.seq(definition.get("steps") or [], [], path) or ("succeeded", None)
    except Exception as e:  # noqa: BLE001 - déclencheur relu ou brique qui lève : l'exécution échoue
        logger.exception("Chain : reprise de l'exécution %s en échec", run.id)
        status, reason = "failed", type(e).__name__
    return await _close(db, rule, run, ctx, status, reason)
