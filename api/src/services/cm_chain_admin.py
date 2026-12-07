"""Administration de Chain Maker (docs/CM_CHAIN_PLANS.md §4) : fiche de chaque brique du catalogue, plans avec leurs
titulaires et leur consommation du mois.

Lectures groupées : une requête pour toutes les règles (briques comptées en mémoire, une fois par règle, sous-étapes
comprises), une pour les exceptions `brick.*` avec les personnes, une pour les plans ; la consommation de tous les
titulaires en trois requêtes."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import select

from src.models.cm_admin import CmUserFeature
from src.models.cm_chain import CmChainRule
from src.models.cm_plans import CmPlan, CmUserPlan
from src.models.user import User
from src.services import cm_bricks, cm_chain_limits, cm_features, cm_plans


def _iso(at: Optional[datetime]) -> Optional[str]:
    return at.isoformat() if at else None


def inputs_of(params: dict) -> list[dict]:
    """Entrées d'une brique tirées de son schéma de paramètres : nom, type, requis, libellé, source de choix."""
    required = set(params.get("required") or ())
    out = []
    for name, prop in (params.get("properties") or {}).items():
        items = prop.get("items") or {}
        out.append({"name": name, "type": prop.get("type") or "json", "required": name in required,
                    "title": prop.get("title"), "source": prop.get("x-source") or items.get("x-source")})
    return out


async def rule_counts(db) -> dict[str, int]:
    """Nombre de règles (tous tiroirs) qui citent chaque brique."""
    counts: dict[str, int] = {}
    for definition in (await db.execute(select(CmChainRule.definition))).scalars():
        for key in cm_bricks.definition_bricks(definition or {}):
            counts[key] = counts.get(key, 0) + 1
    return counts


async def _exceptions(db) -> dict[str, list[dict]]:
    rows = await db.execute(
        select(CmUserFeature, User.name, User.email).join(User, User.id == CmUserFeature.user_id)
        .where(CmUserFeature.key.startswith(cm_features.BRICK_PREFIX)).order_by(CmUserFeature.key, User.id))
    out: dict[str, list[dict]] = {}
    for ov, name, email in rows.all():
        out.setdefault(ov.key, []).append({"user_id": ov.user_id, "name": name, "email": email,
                                           "enabled": bool(ov.enabled), "note": ov.note,
                                           "updated_at": _iso(ov.updated_at)})
    return out


async def _plans(db) -> list[CmPlan]:
    return list((await db.execute(select(CmPlan).order_by(CmPlan.code))).scalars())


async def bricks(db) -> list[dict]:
    """Toutes les briques du catalogue, utilisables ou non, avec leur état global, leurs exceptions, le nombre de
    règles qui les citent et les plans qui les permettent."""
    defaults = await cm_features.defaults(db)
    exceptions = await _exceptions(db)
    counts = await rule_counts(db)
    plans = await _plans(db)
    out = []
    for b in cm_bricks.catalog():
        key = f"{cm_bricks.FEATURE_PREFIX}{b.key}"
        feature = cm_features.get(key)
        out.append({
            "key": b.key, "feature": key, "kind": b.kind, "provider": b.provider, "version": b.version,
            "label": b.label, "label_en": b.label_en, "summary": b.summary, "summary_en": b.summary_en,
            "usable": cm_bricks.usable(b), "inputs": inputs_of(b.params),
            "outputs": [{"name": name, "type": kind} for name, kind in b.outputs.items()],
            "cost": dict(b.cost.units), "effect": b.effect,
            "default": defaults.get(key), "auto": feature.auto_text,
            "exceptions": exceptions.get(key, []), "rules": counts.get(b.key, 0),
            "plans": [{"id": p.id, "code": p.code, "label": p.label} for p in plans if key in (p.features or ())],
        })
    return out


def plan_out(plan: CmPlan) -> dict:
    return {"id": plan.id, "code": plan.code, "label": plan.label, "price_cents": plan.price_cents,
            "features": list(plan.features or ()), "limits": cm_plans.clean_limits(plan.limits or {}),
            "created_at": _iso(plan.created_at), "updated_at": _iso(plan.updated_at)}


async def used_by(db, user_ids) -> dict[int, dict[str, int]]:
    """Consommation de chaque personne de `user_ids`, {id: {limite: utilisé}}, en trois requêtes en tout."""
    rules = await cm_chain_limits.rules_count_by_user(db, user_ids)
    runs = await cm_chain_limits.runs_month_by_user(db, user_ids)
    clips = await cm_chain_limits.clip_jobs_month_by_user(db, user_ids)
    return {uid: {"chain_rules": rules[uid], "chain_runs_month": runs[uid], "clip_jobs_month": clips[uid]}
            for uid in rules}


def usage(used: dict[str, int], limits: dict) -> dict:
    """{limite: {used, max}} face aux limites `limits`."""
    return {key: {"used": used[key], "max": limits.get(key)} for key in cm_plans.LIMITS}


async def plans(db) -> list[dict]:
    """Plans avec leurs titulaires (nom, e-mail, attribué le) et la consommation de chacun."""
    found = await _plans(db)
    rows = (await db.execute(
        select(CmUserPlan.plan_id, CmUserPlan.updated_at, User.id, User.name, User.email)
        .join(User, User.id == CmUserPlan.user_id).order_by(User.email))).all()
    holders: dict[int, list] = {}
    for plan_id, at, user_id, name, email in rows:
        holders.setdefault(plan_id, []).append((user_id, name, email, at))
    used = await used_by(db, [row[2] for row in rows])
    out = []
    for plan in found:
        item = plan_out(plan)
        item["holders"] = [{"user_id": uid, "name": name, "email": email, "since": _iso(at),
                            "usage": usage(used[uid], item["limits"])}
                           for uid, name, email, at in holders.get(plan.id, [])]
        out.append(item)
    return out


async def user_plan(db, user_id: int) -> dict:
    """Plan d'une personne et sa consommation ; `plan` et `usage` null sans plan."""
    row = (await db.execute(select(CmPlan).join(CmUserPlan, CmUserPlan.plan_id == CmPlan.id)
                            .where(CmUserPlan.user_id == user_id))).scalar_one_or_none()
    if row is None:
        return {"user_id": user_id, "plan": None, "usage": None}
    out = plan_out(row)
    used = await used_by(db, [user_id])
    return {"user_id": user_id, "plan": out, "usage": usage(used[user_id], out["limits"])}
