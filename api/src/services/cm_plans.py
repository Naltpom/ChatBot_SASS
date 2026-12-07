"""Plans de cm : briques permises et limites, un plan au plus par personne, attribué à la main
(docs/CM_CHAIN_PLANS.md).

- `create`, `update`, `delete` : un plan ; `assign` : le plan d'une personne (None : retiré) ;
- `plan_of(db, user, cache)` : plan de la personne, lu une fois par `cache` (le même que `cm_features.has`) ;
- `limit_of(db, user_id, key, cache)` : limite `key` de son plan, None = sans limite (ou sans plan).

Un plan ne décide que des clés `brick.*` (étape « plan » de `cm_features`). Les erreurs sont des `PlanError`
(`status`, `code`, `message`), à convertir par le routeur.
"""
from __future__ import annotations

import re
from typing import Any, Collection, Mapping, Optional

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm_plans import CmPlan, CmUserPlan
from src.models.user import User
from src.services import cm_bricks, cm_features

LIMITS = ("chain_rules", "chain_runs_month", "clip_jobs_month")
CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
LABEL_MAX = 120

_KEEP: Any = object()


class PlanError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra

    @property
    def detail(self) -> dict:
        return {"code": self.code, "message": self.message, **self.extra}


def _invalid(code: str, message: str, **extra: Any) -> PlanError:
    return PlanError(422, code, message, **extra)


def clean_code(code: Any) -> str:
    code = code.strip().lower() if isinstance(code, str) else ""
    if not CODE_RE.match(code):
        raise _invalid("plan_code_invalid", "Code : lettres minuscules, chiffres, « - » ou « _ », 40 caractères au plus.")
    return code


def clean_label(label: Any) -> str:
    label = label.strip() if isinstance(label, str) else ""
    if not label or len(label) > LABEL_MAX:
        raise _invalid("plan_label_invalid", f"Libellé obligatoire, {LABEL_MAX} caractères au plus.")
    return label


def clean_price(price_cents: Any) -> Optional[int]:
    if price_cents is None:
        return None
    if isinstance(price_cents, bool) or not isinstance(price_cents, int) or price_cents < 0:
        raise _invalid("plan_price_invalid", "Prix : un nombre entier de centimes, positif ou nul.")
    return price_cents


def clean_features(features: Any, kept: Collection[str] = ()) -> list[str]:
    """Clés `brick.<clé>` du catalogue, sans doublon, triées. Une clé de `kept` (déjà dans le plan) reste acceptée
    même sortie du catalogue : le plan reste modifiable, la brique absente n'ouvre rien."""
    if not isinstance(features, (list, tuple)) or not all(isinstance(k, str) for k in features):
        raise _invalid("plan_feature_invalid", "Briques : une liste de clés « brick.<clé> ».")
    known = {f"{cm_bricks.FEATURE_PREFIX}{b.key}" for b in cm_bricks.catalog()}
    for key in features:
        if not key.startswith(cm_features.BRICK_PREFIX):
            raise _invalid("plan_feature_invalid", "Un plan ne contient que des briques (« brick.<clé> »).", key=key)
        if key not in known and key not in kept:
            raise _invalid("plan_feature_unknown", "Brique inconnue.", key=key)
    return sorted(set(features))


def clean_limits(limits: Any) -> dict[str, Optional[int]]:
    """Toutes les clés de LIMITS ; absente ou null = sans limite."""
    if limits is None:
        limits = {}
    if not isinstance(limits, Mapping):
        raise _invalid("plan_limit_invalid", "Limites : un objet {clé: nombre}.")
    for key, value in limits.items():
        if key not in LIMITS:
            raise _invalid("plan_limit_unknown", "Limite inconnue.", key=key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
            raise _invalid("plan_limit_invalid", "Limite : un nombre entier positif ou nul, ou vide pour aucune.",
                           key=key)
    return {key: limits.get(key) for key in LIMITS}


def _code_taken() -> PlanError:
    return PlanError(409, "plan_code_taken", "Ce code est déjà pris par un autre plan.")


def _not_found() -> PlanError:
    return PlanError(404, "plan_not_found", "Plan introuvable.")


async def _code_used(db: AsyncSession, code: str, but: Optional[int] = None) -> bool:
    q = select(exists().where(CmPlan.code == code, *(() if but is None else (CmPlan.id != but,))))
    return bool(await db.scalar(q))


async def _commit_code(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as e:              # deux enregistrements simultanés du même code : l'index unique tranche
        await db.rollback()
        raise _code_taken() from e


async def create(db: AsyncSession, *, code: Any, label: Any, price_cents: Any = None, features: Any = (),
                 limits: Any = None) -> CmPlan:
    plan = CmPlan(code=clean_code(code), label=clean_label(label), price_cents=clean_price(price_cents),
                  features=clean_features(features), limits=clean_limits(limits))
    if await _code_used(db, plan.code):
        raise _code_taken()
    db.add(plan)
    await _commit_code(db)
    return plan


async def update(db: AsyncSession, plan_id: int, *, code: Any = _KEEP, label: Any = _KEEP, price_cents: Any = _KEEP,
                 features: Any = _KEEP, limits: Any = _KEEP) -> CmPlan:
    """Champs absents (_KEEP) gardés ; `limits` donné remplace toutes les limites."""
    plan = await db.get(CmPlan, plan_id)
    if plan is None:
        raise _not_found()
    values = {}
    if code is not _KEEP:
        values["code"] = clean_code(code)
        if await _code_used(db, values["code"], but=plan.id):
            raise _code_taken()
    if label is not _KEEP:
        values["label"] = clean_label(label)
    if price_cents is not _KEEP:
        values["price_cents"] = clean_price(price_cents)
    if features is not _KEEP:
        values["features"] = clean_features(features, kept=plan.features or ())
    if limits is not _KEEP:
        values["limits"] = clean_limits(limits)
    for name, value in values.items():
        setattr(plan, name, value)
    plan.updated_at = utcnow()
    await _commit_code(db)
    return plan


async def delete(db: AsyncSession, plan_id: int) -> None:
    plan = await db.get(CmPlan, plan_id)
    if plan is None:
        raise _not_found()
    in_use = PlanError(409, "plan_in_use", "Ce plan est attribué : retirez-le d'abord à ses titulaires.")
    if await db.scalar(select(exists().where(CmUserPlan.plan_id == plan_id))):
        raise in_use
    await db.delete(plan)
    try:
        await db.commit()
    except IntegrityError as e:              # attribué entre la vérification et la suppression (RESTRICT)
        await db.rollback()
        raise in_use from e


async def assign(db: AsyncSession, user_id: int, plan_id: Optional[int], by_id: Optional[int] = None) -> None:
    """Attribue le plan `plan_id` à la personne (remplace le précédent) ; None : retire son plan."""
    if await db.get(User, user_id) is None:
        raise PlanError(404, "user_not_found", "Personne introuvable.")
    if plan_id is None:
        row = await db.get(CmUserPlan, user_id)
        if row is not None:
            await db.delete(row)
        await db.commit()
        return
    if await db.get(CmPlan, plan_id) is None:
        raise _not_found()
    now = utcnow()
    try:
        await db.execute(insert(CmUserPlan).values(user_id=user_id, plan_id=plan_id, set_by_id=by_id, updated_at=now)
                         .on_conflict_do_update(index_elements=["user_id"],
                                                set_={"plan_id": plan_id, "set_by_id": by_id, "updated_at": now}))
        await db.commit()
    except IntegrityError as e:              # plan supprimé entre la vérification et l'enregistrement
        await db.rollback()
        raise _not_found() from e


async def plan_of(db: AsyncSession, user, cache: Optional[dict] = None) -> Optional[cm_features.UserPlan]:
    uid = getattr(user, "id", None)
    if uid is None:
        return None
    return await cm_features.user_plan(db, uid, cache)


async def limit_of(db: AsyncSession, user_id: int, key: str, cache: Optional[dict] = None) -> Optional[int]:
    if key not in LIMITS:
        raise ValueError(f"cm_plans : limite inconnue {key!r}")
    plan = await cm_features.user_plan(db, user_id, cache)
    return None if plan is None else plan.limits.get(key)
