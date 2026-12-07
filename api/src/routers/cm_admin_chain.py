"""Administration de Chain Maker : briques et plans (docs/CM_CHAIN_PLANS.md §4), réservée aux admins de cm comme le
reste de l'administration (`memberships.require_admin("cm")` : 403 sinon).

- `GET /api/cm/admin/chain/bricks` : toutes les briques du catalogue (`cm_chain_admin.bricks`).
- `GET /api/cm/admin/chain/plans` : `{plans, limits}`, chaque plan avec ses titulaires et leur consommation.
- `POST /api/cm/admin/chain/plans {code, label, price_cents?, features?, limits?}` : 201, le plan.
- `PATCH /api/cm/admin/chain/plans/{id}` : champs envoyés seulement ; `DELETE /api/cm/admin/chain/plans/{id}`.
- `PUT /api/cm/admin/chain/users/{id}/plan {plan_id}` : attribue, `null` retire ; rend `{user_id, plan, usage}`.

Refus des plans : `{detail: {code, message, key?}}`, 422 (`plan_*_invalid`, `plan_feature_unknown`,
`plan_limit_unknown`), 409 `plan_code_taken` ou `plan_in_use`, 404 `plan_not_found` ou `user_not_found`.
L'exception d'une personne pour une brique : `PUT /api/cm/admin/users/{id}/features/brick.<clé>` (routers/cm_admin.py).
"""
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.user import User
from src.services import cm_chain_admin, cm_plans, memberships

router = APIRouter(prefix="/api/cm/admin/chain", tags=["cm-admin-chain"])

require_cm_admin = memberships.require_admin("cm")
PLAN_FIELDS = ("code", "label", "price_cents", "features", "limits")


def _refused(e: cm_plans.PlanError) -> HTTPException:
    return HTTPException(e.status, e.detail)


class PlanIn(BaseModel):
    # Types libres : le service valide et répond avec ses codes (`plan_limit_invalid`…), pas la 422 générique.
    code: Any = None
    label: Any = None
    price_cents: Any = None
    features: Any = []
    limits: Any = None


class AssignIn(BaseModel):
    plan_id: Optional[int] = None


@router.get("/bricks")
async def list_bricks(db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return {"bricks": await cm_chain_admin.bricks(db)}


@router.get("/plans")
async def list_plans(db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return {"plans": await cm_chain_admin.plans(db), "limits": list(cm_plans.LIMITS)}


@router.post("/plans", status_code=201)
async def create_plan(body: PlanIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    try:
        plan = await cm_plans.create(db, **{name: getattr(body, name) for name in PLAN_FIELDS})
    except cm_plans.PlanError as e:
        raise _refused(e)
    return cm_chain_admin.plan_out(plan)


@router.patch("/plans/{plan_id}")
async def update_plan(plan_id: int, body: PlanIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_cm_admin)):
    sent = {name: getattr(body, name) for name in PLAN_FIELDS if name in body.model_fields_set}
    try:
        plan = await cm_plans.update(db, plan_id, **sent)
    except cm_plans.PlanError as e:
        raise _refused(e)
    return cm_chain_admin.plan_out(plan)


@router.delete("/plans/{plan_id}")
async def delete_plan(plan_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    try:
        await cm_plans.delete(db, plan_id)
    except cm_plans.PlanError as e:
        raise _refused(e)
    return {"ok": True}


@router.put("/users/{user_id}/plan")
async def assign_plan(user_id: int, body: AssignIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_cm_admin)):
    try:
        await cm_plans.assign(db, user_id, body.plan_id, user.id)
    except cm_plans.PlanError as e:
        raise _refused(e)
    return await cm_chain_admin.user_plan(db, user_id)
