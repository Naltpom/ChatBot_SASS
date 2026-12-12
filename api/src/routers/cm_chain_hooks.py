"""Chain Maker, webhooks entrants et secrets du tiroir : gestion du webhook d'une automatisation et des secrets (mêmes
gardes que routers/cm_chain.py, jamais avec le jeton de service : 403 `chain_forbidden`) et réception, sans session.
Contrat : docs/CM_CHAIN_HOOKS.md.

  GET|POST {mode}|PATCH {enabled?, mode?}|DELETE /api/cm/chain/rules/{id}/hook
  POST /api/cm/chain/rules/{id}/hook/rotate ; GET /api/cm/chain/rules/{id}/hook/calls?before=
  GET /api/cm/chain/secrets ; PUT {value}|DELETE /api/cm/chain/secrets/{name}   noms seulement, jamais la valeur
  POST /api/cm/hooks/{public_id}                      réception (jeton ou signature)"""
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.user import User
from src.services import cm_chain, cm_chain_hooks as hooks, cm_chain_secrets as chain_secrets, user_apps
from src.services.cm_launch import gate as cm_launch_gate
from src.services.cm_deps import bearer, get_cm_user

router = APIRouter(prefix="/api/cm", tags=["cm-chain"], dependencies=[Depends(cm_launch_gate)])


class HookIn(BaseModel):
    mode: Any = "token"


class HookPatch(BaseModel):
    enabled: Optional[bool] = None
    mode: Any = None


class SecretIn(BaseModel):
    value: Any = None


async def _drawer(request: Request, org_id: Optional[int], db: AsyncSession, user: User):
    cm_chain.person_only(bearer(request))
    return await cm_chain.own_tenant(db, user, org_id, cm_chain.rule_not_found)


@router.get("/chain/rules/{rule_id}/hook")
async def read_hook(rule_id: int, request: Request, org_id: Optional[int] = Query(None),
                    db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    return hooks.hook_out(await hooks.get_hook(db, await _drawer(request, org_id, db, user), rule_id))


@router.post("/chain/rules/{rule_id}/hook", status_code=201)
async def create_hook(rule_id: int, body: HookIn, request: Request, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    hook, shown = await hooks.create(db, await _drawer(request, org_id, db, user), rule_id, body.mode)
    return hooks.hook_out(hook, shown)


@router.patch("/chain/rules/{rule_id}/hook")
async def update_hook(rule_id: int, body: HookPatch, request: Request, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _drawer(request, org_id, db, user)
    return hooks.hook_out(await hooks.update(db, tenant, rule_id, enabled=body.enabled, mode=body.mode))


@router.delete("/chain/rules/{rule_id}/hook")
async def delete_hook(rule_id: int, request: Request, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    await hooks.delete(db, await _drawer(request, org_id, db, user), rule_id)
    return {"ok": True}


@router.post("/chain/rules/{rule_id}/hook/rotate")
async def rotate_hook(rule_id: int, request: Request, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    hook, shown = await hooks.rotate(db, await _drawer(request, org_id, db, user), rule_id)
    return hooks.hook_out(hook, shown)


@router.get("/chain/rules/{rule_id}/hook/calls")
async def hook_calls(rule_id: int, request: Request, before: Optional[int] = Query(None, ge=1),
                     org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    tenant = await _drawer(request, org_id, db, user)
    return [hooks.call_out(c) for c in await hooks.calls(db, tenant, rule_id, before)]


async def _secrets_drawer(request: Request, org_id: Optional[int], db: AsyncSession, user: User):
    cm_chain.person_only(bearer(request))
    return await cm_chain.own_tenant(db, user, org_id)


@router.get("/chain/secrets")
async def list_secrets(request: Request, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    tenant = await _secrets_drawer(request, org_id, db, user)
    return [chain_secrets.secret_out(s) for s in await chain_secrets.list_names(db, tenant)]


@router.put("/chain/secrets/{name}")
async def put_secret(name: str, body: SecretIn, request: Request, org_id: Optional[int] = Query(None),
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _secrets_drawer(request, org_id, db, user)
    return chain_secrets.secret_out(await chain_secrets.put(db, tenant, name, body.value))


@router.delete("/chain/secrets/{name}")
async def delete_secret(name: str, request: Request, org_id: Optional[int] = Query(None),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    await chain_secrets.delete(db, await _secrets_drawer(request, org_id, db, user), name)
    return {"ok": True}


@router.post("/hooks/{public_id}", status_code=202)
async def receive(public_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await hooks.receive(db, public_id, headers=request.headers, token=request.query_params.get("token"),
                               body=request.stream(), ip=user_apps.client_ip(request))
