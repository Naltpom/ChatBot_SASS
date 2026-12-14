"""Diagnostic pour la routine : événements de connexion et comptes Instagram."""
from typing import Optional

from fastapi import Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    CmGroupAccount,
    InstagramAccount,
)
from src.models.user import User
from src.services import cm_account_data, cm_debug
from src.services import cm_service as cm
from src.services import instagram_service as ig
from src.services.cm_deps import cm_router, get_routine_user

router = cm_router()


@router.get("/debug/events")
async def debug_events(limit: int = Query(100, ge=1, le=300), kind: Optional[str] = Query(None, max_length=60),
                       _: User = Depends(get_routine_user)):
    """Derniers événements de connexion / déconnexion (Instagram, TikTok), le plus récent d'abord."""
    return await cm_debug.read(limit, kind)


@router.get("/debug/instagram-accounts")
async def debug_instagram_accounts(username: str = Query(..., min_length=2, max_length=60), db: AsyncSession = Depends(get_db),
                                   _: User = Depends(get_routine_user)):
    """Toutes les lignes Instagram de ce pseudo, dans tous les espaces (actives et déconnectées), sans jeton."""
    rows = (await db.execute(select(InstagramAccount).where(func.lower(InstagramAccount.username) == username.lstrip("@").lower())
                             .order_by(InstagramAccount.id))).scalars().all()
    out = []
    for a in rows:
        groups = (await db.execute(select(CmGroupAccount.group_id).where(     # diagnostic Instagram seul
            CmGroupAccount.platform == "instagram", CmGroupAccount.account_id == a.id))).scalars().all()
        out.append({"id": a.id, "username": a.username, "mode": a.mode, "org": a.organization_id, "owner": a.owner_user_id,
                    "connected_by": a.connected_by_user_id, "ig_user_id": a.ig_user_id, "ig_app_user_id": a.ig_app_user_id,
                    "account_type": getattr(a, "account_type", None), "scopes": a.scopes, "needs_reconnect": a.needs_reconnect,
                    "revoked_at": cm.iso(a.revoked_at), "token_expires_at": cm.iso(a.access_token_expires_at),
                    "has_token": bool(a.access_token_enc), "groups": list(groups)})
    return out


class ReattachIn(BaseModel):
    from_id: int
    into_id: int


@router.post("/debug/instagram-reattach")
async def debug_instagram_reattach(body: ReattachIn, db: AsyncSession = Depends(get_db), _: User = Depends(get_routine_user)):
    """Maintenance (jeton de service) : un compte reconnecté par erreur en double chez son propriétaire (nouvelle
    ligne `from_id`) reprend sa ligne d'origine déconnectée (`into_id`) : jetons et permissions copiés, ligne
    d'origine réactivée (groupes, mots-clés, historique), publications à venir annulées par la déconnexion remises
    en programmation ; la nouvelle ligne est déconnectée.
    Refusé sauf : même compte Instagram, ligne d'origine déconnectée, et même propriétaire des deux lignes."""
    src_acc = await db.get(InstagramAccount, body.from_id)
    dst = await db.get(InstagramAccount, body.into_id)
    if src_acc is None or dst is None or src_acc.id == dst.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    if not src_acc.ig_user_id or src_acc.ig_user_id != dst.ig_user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ce n'est pas le même compte Instagram.")
    if src_acc.revoked_at is not None or not src_acc.access_token_enc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le compte à reprendre n'est pas connecté.")
    if dst.revoked_at is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La ligne d'origine est encore connectée.")
    if src_acc.owner_user_id is None or src_acc.owner_user_id != dst.owner_user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Les deux lignes n'ont pas le même propriétaire.")
    for f in ("access_token_enc", "access_token_expires_at", "scopes", "ig_app_user_id", "name", "profile_picture_url",
              "account_type", "connected_by_user_id", "mode"):
        setattr(dst, f, getattr(src_acc, f))
    dst.username = src_acc.username or dst.username
    dst.needs_reconnect = False
    dst.revoked_at = None
    ig.clear_tokens(src_acc)
    src_acc.revoked_at = utcnow()
    restored = await cm_account_data.on_reconnect(db, "instagram", dst)
    await db.commit()
    await cm_debug.record("instagram.reattach", from_id=src_acc.id, into_id=dst.id, username=dst.username,
                          owner=dst.owner_user_id, restored_targets=restored)
    return {"ok": True, "account_id": dst.id, "owner": dst.owner_user_id, "restored_targets": restored}
