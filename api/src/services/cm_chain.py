"""Chain Maker : accès, catalogue de la personne, règles (automatisations) et leurs versions.

Une règle n'enregistre que des briques ouvertes à la personne : utilisables (`cm_bricks.usable`), droit
`brick.<clé>` et droit `feature` de la brique. Chaque enregistrement de la définition ajoute une ligne
`CmChainRuleVersion`. Contrat des briques : docs/CM_CHAIN.md."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update

from src.core.time import utcnow
from src.models.cm_chain import CmChainRule, CmChainRuleVersion, CmChainRun, CmChainStep
from src.services import cm_bricks, cm_chain_limits, cm_features, cm_tenant, memberships
from src.services.bricks import chain as chain_bricks
from src.services.cm_chain_vars import MESSAGES, check_params, invalid, iso, variables

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
VIAS = ("site", "app", "routine")
TITLE_MAX = 200
BLOCK_FIELDS = ("key", "version", "params", "then", "else", "steps")
CHILD_LISTS = ("then", "else", "steps")
FORBIDDEN = "Chain Maker est réservé aux admins de CM."
NOT_FOUND = "Automatisation introuvable."
RUN_NOT_FOUND = "Exécution introuvable."
RUNS_PAGE = 50

Bricks = dict[str, cm_bricks.Brick]


def forbidden() -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, {"code": "chain_forbidden", "message": FORBIDDEN})


def rule_not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, {"code": "rule_not_found", "message": NOT_FOUND})


def run_not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, {"code": "run_not_found", "message": RUN_NOT_FOUND})


async def allowed(db, user) -> bool:
    """Chain Maker ouvert à la personne : admin de CM et droit `app_chain`."""
    await memberships.load(db, user)
    return cm_bricks.cm_admin(user) and await cm_features.has(db, user, "app_chain")


async def require_access(db, user) -> None:
    if not await allowed(db, user):
        raise forbidden()


def own_drawer(tenant, user) -> bool:
    """Le tiroir entier de la personne. Un tiroir partagé n'ouvre que certains groupes, alors qu'une automatisation et
    son journal couvrent tout le tiroir : Chain Maker n'y lit ni n'écrit rien."""
    return (getattr(tenant, "org_id", None) is None and getattr(tenant, "owner_user_id", None) == user.id
            and getattr(tenant, "allowed", None) is None)


async def own_tenant(db, user, org_id: Optional[int], refuse: Callable[[], HTTPException] = forbidden
                     ) -> cm_tenant.Tenant:
    """Tiroir de la requête, seulement s'il est entièrement à la personne ; sinon l'erreur `refuse()`."""
    await require_access(db, user)
    tenant = await cm_tenant.tenant(db, user, org_id)
    if not own_drawer(tenant, user):
        raise refuse()
    return tenant


def person_only(bearer: Optional[str]) -> None:
    """Refuse le jeton de service : `bearer` est le jeton `Authorization: Bearer` de la requête, None sans lui."""
    if bearer is not None:
        raise forbidden()


async def _has(db, user, key: str, cache: dict) -> bool:
    try:
        return await cm_features.has(db, user, key, cache)
    except cm_features.UnknownFeature:
        return False


async def open_bricks(db, user, cache: Optional[dict] = None) -> Bricks:
    """Briques que la personne peut utiliser, par clé ; `cache` : celui de `cm_features.has`, partagé par l'appelant
    (le plan de la personne y est lu une fois)."""
    cache = {} if cache is None else cache
    out: Bricks = {}
    for b in cm_bricks.catalog():
        if not cm_bricks.usable(b) or not await _has(db, user, f"{cm_bricks.FEATURE_PREFIX}{b.key}", cache):
            continue
        if b.feature and not await _has(db, user, b.feature, cache):
            continue
        out[b.key] = b
    return out


def _sources(schema: dict) -> set[str]:
    names = set()
    for prop in schema.get("properties", {}).values():
        name = prop.get("x-source") or (prop.get("items") or {}).get("x-source")
        if name:
            names.add(name)
    return names


def localized(schema: dict, en: bool) -> dict:
    """Schéma de paramètres dans la langue de la personne : `title` et `x-labels` en anglais si `en`, sans les
    variantes `title_en` et `x-labels_en`."""
    out = {k: v for k, v in schema.items() if k not in ("title_en", "x-labels_en")}
    if en:
        out.update({fr: schema[f"{fr}_en"] for fr in ("title", "x-labels") if f"{fr}_en" in schema})
    if isinstance(schema.get("items"), dict):
        out["items"] = localized(schema["items"], en)
    if isinstance(schema.get("properties"), dict):
        out["properties"] = {name: localized(p, en) if isinstance(p, dict) else p
                             for name, p in schema["properties"].items()}
    return out


def _brick_out(b: cm_bricks.Brick, en: bool) -> dict:
    return {"key": b.key, "kind": b.kind, "version": b.version, "provider": b.provider,
            "label": b.label_en if en else b.label, "summary": b.summary_en if en else b.summary,
            "params": localized(b.params, en), "outputs": dict(b.outputs), "effect": b.effect,
            "needs": list(b.needs)}


def _template_out(t: cm_bricks.Template, en: bool, missing: list[tuple[str, str]]) -> dict:
    return {"key": t.key, "provider": t.provider, "jobs": list(t.jobs),
            "title": t.title_en if en else t.title, "description": t.description_en if en else t.description,
            "gain": t.gain_en if en else t.gain, "definition": t.definition,
            "missing": [{"key": k, "reason": r} for k, r in missing]}


async def catalog_for(db, user, tenant, lang: str = "fr") -> dict:
    """Catalogue de la personne : briques ouvertes, choix de leurs `x-source` pour le tiroir, modèles avec les
    briques qui lui manquent."""
    bricks = await open_bricks(db, user)
    en = lang == "en"
    choices: dict[str, list] = {}
    for name in sorted({n for b in bricks.values() for n in _sources(b.params)}):
        try:
            choices[name] = await cm_bricks.choices_for(name, db, tenant)
        except Exception:
            logger.exception("Source de choix %s illisible", name)
            choices[name] = []
    return {
        "bricks": [_brick_out(b, en) for b in bricks.values()],
        "templates": [_template_out(t, en, cm_bricks.template_missing(t, bricks)) for t in cm_bricks.templates()],
        "choices": choices,
    }


def _block(node: Any, kind: str, bricks: Bricks, known: dict[str, str], activating: bool, path: str,
           inner: Optional[Callable[[cm_bricks.Brick], dict[str, str]]] = None) -> tuple[dict, cm_bricks.Brick]:
    """Bloc vérifié et mis à la version de sa brique (`migrate`), avec ses sous-étapes. `inner(brique)` : variables
    des sous-étapes, qui voient les sorties du bloc parent (`item` et `index` d'une boucle) ; sinon `known`."""
    if not isinstance(node, dict) or not isinstance(node.get("key"), str):
        raise invalid("block", f"Bloc invalide : {path}.", path)
    extra = set(node) - set(BLOCK_FIELDS)
    if extra:
        raise invalid("block", f"Champ inconnu dans le bloc {path} : {min(extra)}.", path)
    key = node["key"]
    brick = bricks.get(key)
    if brick is None:
        raise invalid("brick_unavailable", f"Brique indisponible ou coupée : {key}.", path)
    if brick.kind != kind:
        raise invalid("block", f"La brique {key} n'est pas à sa place ({path}).", path)
    version, params = node.get("version"), node.get("params", {})
    if not isinstance(version, int) or isinstance(version, bool) or version < 1 or version > brick.version:
        raise invalid("brick_version", f"Version inconnue de la brique {key} : {version}.", path)
    if not isinstance(params, dict):
        raise invalid("type", f"Paramètres invalides : {path}.", f"{path}.params")
    if version < brick.version:
        if brick.migrate is None:
            raise invalid("brick_outdated", f"La brique {key} a changé : refaites ce bloc.", path)
        params = brick.migrate(dict(params), version)
    check_params(brick, params, known, activating=activating, path=f"{path}.params")
    bad = chain_bricks.bad_param(key, params)
    if bad:
        raise invalid("type", MESSAGES["type"].format(name=bad), f"{path}.params.{bad}")
    refused = brick.validate(params) if brick.validate else None
    if refused:
        raise invalid("invalid", refused[1], f"{path}.params.{refused[0]}")
    out = {"key": key, "version": brick.version, "params": params}
    children = inner(brick) if inner else known
    for name in CHILD_LISTS:
        if name in node:
            if not isinstance(node[name], list):
                raise invalid("block", f"Liste attendue : {path}.{name}.", f"{path}.{name}")
            out[name] = [_block(child, "action", bricks, children, activating, f"{path}.{name}.{i}")[0]
                         for i, child in enumerate(node[name])]
    return out, brick


def _condition(node: Any, bricks: Bricks, known: dict[str, str], activating: bool, path: str) -> dict:
    if isinstance(node, dict) and len(node) == 1 and ("all" in node or "any" in node):
        op = next(iter(node))
        if not isinstance(node[op], list):
            raise invalid("block", f"Liste attendue : {path}.{op}.", f"{path}.{op}")
        return {op: [_condition(c, bricks, known, activating, f"{path}.{op}.{i}") for i, c in enumerate(node[op])]}
    if isinstance(node, dict) and len(node) == 1 and "not" in node:
        return {"not": _condition(node["not"], bricks, known, activating, f"{path}.not")}
    return _block(node, "condition", bricks, known, activating, path)[0]


MAX_BLOCKS = 200
MAX_DEPTH = 8


def _size(nodes: Any, depth: int = 1) -> tuple[int, int]:
    """(blocs, profondeur) d'une liste brute d'étapes ou de conditions, sous-listes et all/any/not compris."""
    count, deepest = 0, 0
    for node in nodes if isinstance(nodes, list) else [nodes]:
        if not isinstance(node, dict):
            continue
        count += 1
        deepest = max(deepest, depth)
        subs = [node[k] for k in (*CHILD_LISTS, "all", "any", "not") if k in node]
        for sub in subs:
            n, d = _size(sub, depth + 1)
            count, deepest = count + n, max(deepest, d)
        if count > MAX_BLOCKS or deepest > MAX_DEPTH:
            break
    return count, deepest


def check_definition(definition: Any, bricks: Bricks, *, activating: bool) -> dict:
    """Définition vérifiée contre les briques `bricks`, blocs mis à la version de leur brique ; 422 au premier écart.
    `activating` : aucun champ à compléter, un déclencheur et au moins une étape. Les variables `hook.<nom>` sont
    celles que déclare un déclencheur `chain.hook.received`."""
    if not isinstance(definition, dict):
        raise invalid("definition", "Définition invalide.")
    extra = set(definition) - {"schema_version", "trigger", "conditions", "steps"}
    if extra:
        raise invalid("definition", f"Champ inconnu dans la définition : {min(extra)}.")
    conditions, steps = definition.get("conditions") or [], definition.get("steps") or []
    if not isinstance(conditions, list) or not isinstance(steps, list):
        raise invalid("definition", "Conditions et étapes sont des listes.")
    # Une règle se joue dans le tick partagé de Chain Maker : sa taille est bornée avant toute vérification.
    (n_steps, d_steps), (n_conds, d_conds) = _size(steps), _size(conditions)
    if n_steps + n_conds > MAX_BLOCKS or max(d_steps, d_conds) > MAX_DEPTH:
        raise invalid("too_big", f"Règle trop grande : {MAX_BLOCKS} blocs et {MAX_DEPTH} niveaux au plus.")
    trigger, trigger_brick = None, None
    if definition.get("trigger") is not None:
        trigger, trigger_brick = _block(definition["trigger"], "trigger", bricks, {}, activating, "trigger")
    elif activating:
        raise invalid("trigger_missing", "Choisissez un déclencheur avant d'activer.", "trigger")
    if activating and not steps:
        raise invalid("steps_missing", "Ajoutez au moins une action avant d'activer.", "steps")
    hook = None
    if trigger and trigger["key"] == chain_bricks.HOOK_RECEIVED:
        hook = chain_bricks.hook_vars(trigger["params"])
    known = variables(trigger_brick, [], hook)
    out_conditions = [_condition(c, bricks, known, activating, f"conditions.{i}") for i, c in enumerate(conditions)]
    out_steps, played = [], []
    for i, node in enumerate(steps):
        block, brick = _block(node, "action", bricks, variables(trigger_brick, played, hook), activating,
                              f"steps.{i + 1}", lambda parent: variables(trigger_brick, played + [parent], hook))
        out_steps.append(block)
        played.append(brick)
    return {"schema_version": SCHEMA_VERSION, "trigger": trigger, "conditions": out_conditions, "steps": out_steps}


def _title(title: Any) -> str:
    text = title.strip() if isinstance(title, str) else ""
    if not text or len(text) > TITLE_MAX:
        raise invalid("title", f"Titre obligatoire, {TITLE_MAX} caractères au plus.", "title")
    return text


def writable(tenant) -> None:
    if getattr(tenant, "cm_role", "admin") != "admin":
        raise forbidden()


async def list_rules(db, tenant) -> list[CmChainRule]:
    return list((await db.execute(
        select(CmChainRule).where(tenant.where(CmChainRule)).order_by(CmChainRule.id))).scalars())


async def get_rule(db, tenant, rule_id: int) -> CmChainRule:
    rule = (await db.execute(
        select(CmChainRule).where(CmChainRule.id == rule_id, tenant.where(CmChainRule)))).scalar_one_or_none()
    if rule is None:
        raise rule_not_found()
    return rule


def _add_version(db, rule: CmChainRule, user) -> None:
    db.add(CmChainRuleVersion(rule_id=rule.id, version=rule.version, definition=rule.definition,
                              by_user_id=getattr(user, "id", None), at=utcnow()))


async def create_rule(db, user, tenant, *, title: Any, definition: Any, enabled: bool = False,
                      via: str = "site") -> CmChainRule:
    """Règle neuve en version 1 ; créée par la routine, elle reste inactive. 403 `plan_limit` au plafond `chain_rules`
    du plan de la personne du tiroir."""
    writable(tenant)
    if via not in VIAS:
        raise invalid("created_via", "Origine inconnue.", "created_via")
    enabled = bool(enabled) and via != "routine"
    checked = check_definition(definition, await open_bricks(db, user), activating=enabled)
    await cm_chain_limits.check_rules(db, None if tenant.org_id else tenant.owner_user_id)
    rule = CmChainRule(
        organization_id=tenant.org_id, owner_user_id=None if tenant.org_id else tenant.owner_user_id,
        user_id=getattr(user, "id", None), title=_title(title), enabled=enabled, status="active",
        definition=checked, version=1, created_via=via)
    db.add(rule)
    await db.flush()
    _add_version(db, rule, user)
    await db.commit()
    return rule


async def update_rule(db, user, tenant, rule_id: int, *, title: Any = None, definition: Any = None,
                      via: str = "site") -> CmChainRule:
    """Titre ou définition ; une définition changée passe la règle à la version suivante. Changée par la routine,
    la règle repasse inactive : une personne doit la revoir avant qu'elle joue."""
    writable(tenant)
    rule = await get_rule(db, tenant, rule_id)
    if title is not None:
        rule.title = _title(title)
    if definition is not None:
        by_routine = via == "routine"
        checked = check_definition(definition, await open_bricks(db, user), activating=rule.enabled and not by_routine)
        if checked != rule.definition:
            rule.definition, rule.version = checked, rule.version + 1
            rule.enabled = rule.enabled and not by_routine
            _add_version(db, rule, user)
    await db.commit()
    return rule


def _cancel_waits(*where):
    """Attentes annulées par la suppression de leur règle, marquées pour rester dans le compte du mois."""
    return (update(CmChainRun).where(CmChainRun.status == "waiting", *where)
            .values(status="cancelled", error=cm_chain_limits.RULE_DELETED, finished_at=utcnow(), resume_at=None)
            .execution_options(synchronize_session=False))


async def delete_rule(db, tenant, rule_id: int) -> None:
    """Ses exécutions restent, sans règle ; celles qui attendaient passent `cancelled` (`RULE_DELETED`)."""
    writable(tenant)
    rule = await get_rule(db, tenant, rule_id)
    await db.execute(_cancel_waits(CmChainRun.rule_id == rule.id))
    await db.delete(rule)
    await db.commit()


async def sweep_orphans(db, now: datetime, limit: int) -> None:
    """Exécutions sans règle : une attente restée ouverte (règle supprimée pendant qu'elle se mettait en attente) passe
    `cancelled` comme à la suppression ; celles d'avant le mois civil précédent ne servent plus à aucun compte et
    sont effacées, leurs étapes avec elles (au plus `limit` par passage). Ne commite pas."""
    await db.execute(_cancel_waits(CmChainRun.rule_id.is_(None)))
    kept_from = cm_chain_limits.month_start(cm_chain_limits.month_start(now) - timedelta(days=1))
    old = select(CmChainRun.id).where(CmChainRun.rule_id.is_(None), CmChainRun.started_at < kept_from).limit(limit)
    await db.execute(delete(CmChainRun).where(CmChainRun.id.in_(old)).execution_options(synchronize_session=False))


async def set_enabled(db, user, tenant, rule_id: int, enabled: bool) -> CmChainRule:
    """Activer vérifie la définition (briques ouvertes, champs complétés) ; désactiver ne vérifie rien."""
    writable(tenant)
    rule = await get_rule(db, tenant, rule_id)
    if enabled:
        check_definition(rule.definition, await open_bricks(db, user), activating=True)
    rule.enabled = bool(enabled)
    await db.commit()
    return rule


async def reactivate(db, user, tenant, rule_id: int) -> CmChainRule:
    """Règle bloquée ou arrêtée remise en marche, seulement si toutes ses briques sont de nouveau ouvertes."""
    writable(tenant)
    rule = await get_rule(db, tenant, rule_id)
    if rule.status in ("blocked", "stopped"):
        check_definition(rule.definition, await open_bricks(db, user), activating=rule.enabled)
        rule.status, rule.blocked_reason, rule.blocked_notified_at = "active", None, None
        rule.failures_in_row = 0
        await db.commit()
    return rule


async def versions(db, tenant, rule_id: int) -> list[CmChainRuleVersion]:
    await get_rule(db, tenant, rule_id)
    return list((await db.execute(select(CmChainRuleVersion).where(CmChainRuleVersion.rule_id == rule_id)
                                  .order_by(CmChainRuleVersion.version.desc()))).scalars())


async def runs(db, tenant, rule_id: int, before: Optional[int] = None) -> list[CmChainRun]:
    """Exécutions de la règle, des plus récentes aux plus anciennes, par pages de RUNS_PAGE ; `before` : id de la
    dernière reçue."""
    await get_rule(db, tenant, rule_id)
    query = select(CmChainRun).where(CmChainRun.rule_id == rule_id)
    if before is not None:
        query = query.where(CmChainRun.id < before)
    return list((await db.execute(query.order_by(CmChainRun.id.desc()).limit(RUNS_PAGE))).scalars())


async def get_run(db, tenant, run_id: int) -> tuple[CmChainRun, list[CmChainStep]]:
    run = await db.get(CmChainRun, run_id)
    if run is None or run.rule_id is None:
        raise run_not_found()
    await get_rule(db, tenant, run.rule_id)
    steps = (await db.execute(select(CmChainStep).where(CmChainStep.run_id == run_id)
                              .order_by(CmChainStep.idx, CmChainStep.id))).scalars()
    return run, list(steps)


def run_out(run: CmChainRun, steps: Optional[list[CmChainStep]] = None) -> dict:
    """Exécution ; `reason_code` est le code de `error` (« brick_missing:chain.clock.daily » → « brick_missing »)."""
    out = {"id": run.id, "rule_id": run.rule_id, "rule_version": run.rule_version, "trigger_key": run.trigger_key,
           "parent_run_id": run.parent_run_id, "depth": run.depth, "status": run.status,
           "reason_code": run.error.split(":")[0] if run.error else None, "resume_at": iso(run.resume_at),
           "error": run.error, "started_at": iso(run.started_at), "finished_at": iso(run.finished_at)}
    if steps is not None:
        out["steps"] = [step_out(s) for s in steps]
    return out


def step_out(step: CmChainStep) -> dict:
    return {"idx": step.idx, "brick_key": step.brick_key, "brick_version": step.brick_version, "status": step.status,
            "reason_code": step.reason_code, "input": step.input, "output": step.output, "attempts": step.attempts,
            "started_at": iso(step.started_at), "finished_at": iso(step.finished_at)}


def rule_out(rule: CmChainRule) -> dict:
    return {"id": rule.id, "title": rule.title, "enabled": rule.enabled, "status": rule.status,
            "blocked_reason": rule.blocked_reason, "definition": rule.definition, "version": rule.version,
            "failures_in_row": rule.failures_in_row, "muted_count": rule.muted_count, "muted_at": iso(rule.muted_at),
            "last_trial": rule.last_trial, "created_via": rule.created_via, "created_at": iso(rule.created_at),
            "updated_at": iso(rule.updated_at)}


def version_out(v: CmChainRuleVersion) -> dict:
    return {"version": v.version, "definition": v.definition, "by_user_id": v.by_user_id, "at": iso(v.at)}
