"""cm.chapote.fr : cloche du site (centre de notifications) et notifications du navigateur (Web Push).

- `GET /api/cm/notifications` : les 50 dernières notifications et le nombre de non lues.
- `POST /api/cm/notifications/read {ids?}` : marque lues celles-ci (ou toutes, sans `ids`).
- `GET /api/cm/web-push/key` : clé publique VAPID (null = Web Push désactivé sur le serveur).
- `PUT /api/cm/web-push {subscription, prefs?}` : enregistre ce navigateur (ou le met à jour) ; rend ses réglages.
- `DELETE /api/cm/web-push?endpoint=` : ce navigateur ne reçoit plus rien.
Les notifications sont écrites par services/cm_push.py (même texte que sur le téléphone).
"""
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm_notifications import CmNotification, CmWebPushSubscription
from src.models.user import User
from src.routers.cm import get_cm_user
from src.routers.cm_mobile import _prefs
from src.services import web_push
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/cm", tags=["cm-notifications"], dependencies=[Depends(cm_launch_gate)])

LIMIT = 50
KEY_RE = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")
sub_limiter = RateLimiter("rl:cmwebpush:", 60, 3600)


def _iso(dt) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def _out(n: CmNotification) -> dict:
    return {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "data": n.data or {},
            "read": n.read_at is not None, "created_at": _iso(n.created_at)}


@router.get("/notifications")
async def list_notifications(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    rows = (await db.execute(select(CmNotification).where(CmNotification.user_id == user.id)
                             .order_by(CmNotification.created_at.desc(), CmNotification.id.desc()).limit(LIMIT))).scalars().all()
    unread = (await db.execute(select(func.count()).select_from(CmNotification).where(
        CmNotification.user_id == user.id, CmNotification.read_at.is_(None)))).scalar_one()
    return {"items": [_out(n) for n in rows], "unread": unread}


class ReadIn(BaseModel):
    ids: Optional[list[int]] = Field(None, max_length=200)


@router.post("/notifications/read")
async def read_notifications(body: Optional[ReadIn] = None, db: AsyncSession = Depends(get_db),
                             user: User = Depends(get_cm_user)):
    q = update(CmNotification).where(CmNotification.user_id == user.id, CmNotification.read_at.is_(None))
    if body is not None and body.ids is not None:
        if not body.ids:
            return {"ok": True, "unread": await _unread(db, user)}
        q = q.where(CmNotification.id.in_(body.ids))
    await db.execute(q.values(read_at=utcnow()))
    await db.commit()
    return {"ok": True, "unread": await _unread(db, user)}


async def _unread(db: AsyncSession, user: User) -> int:
    return (await db.execute(select(func.count()).select_from(CmNotification).where(
        CmNotification.user_id == user.id, CmNotification.read_at.is_(None)))).scalar_one()


# --------------------------------------------------------------------------
# Notifications du navigateur (Web Push)
# --------------------------------------------------------------------------

@router.get("/web-push/key")
async def web_push_key(user: User = Depends(get_cm_user)):
    return {"key": web_push.public_key()}


class SubKeys(BaseModel):
    p256dh: str = Field(..., min_length=20, max_length=200)
    auth: str = Field(..., min_length=8, max_length=100)


class SubIn(BaseModel):
    endpoint: str = Field(..., max_length=1000)
    keys: SubKeys


class WebPushIn(BaseModel):
    subscription: SubIn
    prefs: Optional[dict[str, bool]] = None


@router.put("/web-push")
async def put_web_push(body: WebPushIn, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    if not web_push.enabled():
        raise HTTPException(status.HTTP_409_CONFLICT, "Les notifications du navigateur ne sont pas activées sur Chapote.")
    sub = body.subscription
    if not web_push.endpoint_ok(sub.endpoint) or not KEY_RE.match(sub.keys.p256dh) or not KEY_RE.match(sub.keys.auth):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Abonnement du navigateur invalide.")
    if not await sub_limiter.check(str(user.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d'essais : réessayez dans une heure.")
    row = (await db.execute(select(CmWebPushSubscription).where(
        CmWebPushSubscription.endpoint == sub.endpoint))).scalar_one_or_none()
    agent = " ".join((request.headers.get("user-agent") or "").split())[:120] or None
    if row is None:
        row = CmWebPushSubscription(endpoint=sub.endpoint, user_id=user.id, created_at=utcnow())
        db.add(row)
    elif row.user_id != user.id:
        # Même navigateur, autre compte : l'abonnement passe au compte connecté, réglages remis à zéro.
        row.user_id, row.prefs = user.id, None
    row.p256dh, row.auth, row.user_agent, row.last_used_at = sub.keys.p256dh, sub.keys.auth, agent, utcnow()
    if body.prefs is not None:
        row.prefs = _prefs({**_prefs(row.prefs), **body.prefs})
    await db.commit()
    return {"enabled": True, "prefs": _prefs(row.prefs)}


@router.delete("/web-push")
async def delete_web_push(endpoint: str = Query(..., max_length=1000), db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_cm_user)):
    await db.execute(delete(CmWebPushSubscription).where(
        CmWebPushSubscription.endpoint == endpoint, CmWebPushSubscription.user_id == user.id))
    await db.commit()
    return {"enabled": False}
