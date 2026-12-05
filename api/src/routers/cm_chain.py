"""Chain Maker : catalogue, automatisations, essai, versions et exécutions. Admins de CM avec le droit `app_chain`
seulement (403 `chain_forbidden` sinon), dans leur propre tiroir : un autre tiroir rend 403 `chain_forbidden`
(catalogue, liste, création) ou 404 `rule_not_found` / `run_not_found`. Activer, réactiver, essayer et supprimer
restent aux personnes : jamais avec le jeton de service. Contrat : docs/CM_CHAIN.md, « API ».

  GET  /api/cm/chain/catalog                          briques ouvertes, choix, modèles
  GET  /api/cm/chain/rules ; POST {title, definition, enabled?}
  GET|PATCH {title?, definition?}|DELETE /api/cm/chain/rules/{id}
  POST /api/cm/chain/rules/{id}/enabled {enabled} | /reactivate | /trial
  GET  /api/cm/chain/rules/{id}/runs?before= ; /versions ; GET /api/cm/chain/runs/{id}
Routine (jeton de service, docs/CM_ROUTINES.md « Automatisations (routine) ») : GET|POST /api/cm/routine/automations,
GET /api/cm/routine/automations/catalog, GET|PATCH …/{id}, GET …/{id}/runs."""
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.i18n import lang_of
from src.models.user import User
from src.routers.cm import _bearer, get_cm_user, get_routine_user
from src.services import cm_chain, cm_chain_trial, cm_tenant
from src.services.cm_launch import gate as cm_launch_gate

router = APIRouter(prefix="/api/cm", tags=["cm-chain"], dependencies=[Depends(cm_launch_gate)])
MOBILE_APP = "cm-mobile"


class RuleIn(BaseModel):
    title: Any = None
    definition: Any = None
    enabled: bool = False


class RulePatch(BaseModel):
    title: Any = None
    definition: Any = None


class EnabledIn(BaseModel):
    enabled: bool


async def _tenant(db: AsyncSession, user: User, org_id: Optional[int], refuse=cm_chain.forbidden) -> cm_tenant.Tenant:
    """Tiroir de la requête, seulement s'il est entièrement à la personne ; sinon l'erreur `refuse()`."""
    await cm_chain.require_access(db, user)
    tenant = await cm_tenant.tenant(db, user, org_id)
    if not cm_chain.own_drawer(tenant, user):
        raise refuse()
    return tenant


def _person(request: Request) -> None:
    if _bearer(request) is not None:
        raise cm_chain.forbidden()


def _via(request: Request) -> str:
    if _bearer(request) is not None:
        return "routine"
    return "app" if (request.headers.get("x-chapote-app") or "").strip().lower() == MOBILE_APP else "site"


async def _catalog(request: Request, org_id: Optional[int], db: AsyncSession, user: User) -> dict:
    tenant = await _tenant(db, user, org_id)
    return await cm_chain.catalog_for(db, user, tenant, lang_of(request.headers))


async def _list(org_id: Optional[int], db: AsyncSession, user: User) -> list[dict]:
    tenant = await _tenant(db, user, org_id)
    return [cm_chain.rule_out(r) for r in await cm_chain.list_rules(db, tenant)]


async def _create(body: RuleIn, via: str, org_id: Optional[int], db: AsyncSession, user: User) -> dict:
    tenant = await _tenant(db, user, org_id)
    return cm_chain.rule_out(await cm_chain.create_rule(db, user, tenant, title=body.title, definition=body.definition,
                                                        enabled=body.enabled, via=via))


async def _read(rule_id: int, org_id: Optional[int], db: AsyncSession, user: User) -> dict:
    tenant = await _tenant(db, user, org_id, cm_chain.rule_not_found)
    return cm_chain.rule_out(await cm_chain.get_rule(db, tenant, rule_id))


async def _update(rule_id: int, body: RulePatch, via: str, org_id: Optional[int], db: AsyncSession, user: User
                  ) -> dict:
    tenant = await _tenant(db, user, org_id, cm_chain.rule_not_found)
    return cm_chain.rule_out(await cm_chain.update_rule(db, user, tenant, rule_id, title=body.title,
                                                        definition=body.definition, via=via))


async def _runs(rule_id: int, before: Optional[int], org_id: Optional[int], db: AsyncSession, user: User
                ) -> list[dict]:
    tenant = await _tenant(db, user, org_id, cm_chain.rule_not_found)
    return [cm_chain.run_out(r) for r in await cm_chain.runs(db, tenant, rule_id, before)]


@router.get("/chain/catalog")
async def catalog(request: Request, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                  user: User = Depends(get_cm_user)):
    return await _catalog(request, org_id, db, user)


@router.get("/chain/rules")
async def list_rules(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    return await _list(org_id, db, user)


@router.post("/chain/rules", status_code=201)
async def create_rule(body: RuleIn, request: Request, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    return await _create(body, _via(request), org_id, db, user)


@router.get("/chain/rules/{rule_id}")
async def read_rule(rule_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_cm_user)):
    return await _read(rule_id, org_id, db, user)


@router.patch("/chain/rules/{rule_id}")
async def update_rule(rule_id: int, body: RulePatch, request: Request, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    return await _update(rule_id, body, _via(request), org_id, db, user)


@router.delete("/chain/rules/{rule_id}")
async def delete_rule(rule_id: int, request: Request, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    _person(request)
    await cm_chain.delete_rule(db, await _tenant(db, user, org_id, cm_chain.rule_not_found), rule_id)
    return {"ok": True}


@router.post("/chain/rules/{rule_id}/enabled")
async def set_enabled(rule_id: int, body: EnabledIn, request: Request, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    _person(request)
    tenant = await _tenant(db, user, org_id, cm_chain.rule_not_found)
    return cm_chain.rule_out(await cm_chain.set_enabled(db, user, tenant, rule_id, body.enabled))


@router.post("/chain/rules/{rule_id}/reactivate")
async def reactivate(rule_id: int, request: Request, org_id: Optional[int] = Query(None),
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    _person(request)
    tenant = await _tenant(db, user, org_id, cm_chain.rule_not_found)
    return cm_chain.rule_out(await cm_chain.reactivate(db, user, tenant, rule_id))


@router.post("/chain/rules/{rule_id}/trial")
async def trial(rule_id: int, request: Request, org_id: Optional[int] = Query(None),
                db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    _person(request)
    return await cm_chain_trial.trial(db, user, await _tenant(db, user, org_id, cm_chain.rule_not_found), rule_id)


@router.get("/chain/rules/{rule_id}/runs")
async def rule_runs(rule_id: int, before: Optional[int] = Query(None, ge=1), org_id: Optional[int] = Query(None),
                    db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    return await _runs(rule_id, before, org_id, db, user)


@router.get("/chain/rules/{rule_id}/versions")
async def rule_versions(rule_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id, cm_chain.rule_not_found)
    return [cm_chain.version_out(v) for v in await cm_chain.versions(db, tenant, rule_id)]


@router.get("/chain/runs/{run_id}")
async def read_run(run_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_cm_user)):
    run, steps = await cm_chain.get_run(db, await _tenant(db, user, org_id, cm_chain.run_not_found), run_id)
    return cm_chain.run_out(run, steps)


@router.get("/routine/automations")
async def routine_list(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_routine_user)):
    return await _list(org_id, db, user)


@router.post("/routine/automations", status_code=201)
async def routine_create(body: RuleIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_routine_user)):
    return await _create(body, "routine", org_id, db, user)


@router.get("/routine/automations/catalog")
async def routine_catalog(request: Request, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_routine_user)):
    return await _catalog(request, org_id, db, user)


@router.get("/routine/automations/{rule_id}")
async def routine_read(rule_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_routine_user)):
    return await _read(rule_id, org_id, db, user)


@router.patch("/routine/automations/{rule_id}")
async def routine_update(rule_id: int, body: RulePatch, org_id: Optional[int] = Query(None),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    return await _update(rule_id, body, "routine", org_id, db, user)


@router.get("/routine/automations/{rule_id}/runs")
async def routine_runs(rule_id: int, before: Optional[int] = Query(None, ge=1), org_id: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    return await _runs(rule_id, before, org_id, db, user)
