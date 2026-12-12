"""Connexions IA de la personne connectée (MCP utilisateur de cm, docs/CM_MCP_UTILISATEUR.md) : liste, révocation,
journal. Session cm seulement (ni jeton de service ni appel ponté) ; servies même quand l'interrupteur global du MCP
est coupé, pour que la personne garde la main sur ses connexions.

- GET /api/cm/ai-connections : {mcp_enabled, mcp_global_enabled, connections: [{id, client_name, redirect_host,
  apps {app: read|write}, created_at, last_used_at, expires_at}]} ;
- DELETE /api/cm/ai-connections/{id} : {ok: true} ; connexion inconnue ou d'une autre personne : 404 ;
- DELETE /api/cm/ai-connections : {revoked: n} ;
- GET /api/cm/ai-connections/journal?cursor=&limit= : [{id, at, client, tool, status, error_code, duration_ms, items,
  object}], plus récentes d'abord ; page suivante : en-tête X-Next-Cursor (à repasser en `cursor`).
"""
from dataclasses import asdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.user import User
from src.services import cm_ai_connections as connections
from src.services import cm_features, cm_user_mcp_bridge
from src.services.cm_launch import gate as cm_launch_gate
from src.services.cm_deps import get_cm_user

router = APIRouter(prefix="/api/cm/ai-connections", tags=["cm-ai-connections"],
                   dependencies=[Depends(cm_launch_gate)])


async def session_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    if cm_user_mcp_bridge.PRINCIPAL.get() is not None or (request.headers.get("authorization") or "").strip():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé à une session Chapote CM.")
    return await get_cm_user(request, db)


@router.get("")
async def list_connections(user: User = Depends(session_user), db: AsyncSession = Depends(get_db)):
    items = await connections.connections(db, user.id)
    return {"mcp_enabled": await cm_features.mcp_enabled(db, user),
            "mcp_global_enabled": await connections.global_enabled(db),
            "connections": [asdict(c) for c in items]}


@router.delete("/{connection_id}")
async def revoke_connection(connection_id: int, user: User = Depends(session_user),
                            db: AsyncSession = Depends(get_db)):
    if not await connections.revoke(db, user.id, connection_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Connexion introuvable.")
    return {"ok": True}


@router.delete("")
async def revoke_all(user: User = Depends(session_user), db: AsyncSession = Depends(get_db)):
    return {"revoked": await connections.revoke_all(db, user.id)}


@router.get("/journal")
async def journal(response: Response, cursor: Optional[int] = Query(None, ge=1),
                  limit: int = Query(50, ge=1, le=connections.JOURNAL_MAX), user: User = Depends(session_user),
                  db: AsyncSession = Depends(get_db)):
    items, next_cursor = await connections.journal(db, user.id, cursor, limit)
    if next_cursor is not None:
        response.headers["X-Next-Cursor"] = str(next_cursor)
    return items
