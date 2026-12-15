from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.user import User
from src.routers.cm_auth import get_cm_admin_or_service
from src.cm.apps.admin.vision import service as cm_vision
from src.cm.apps.admin.vision.service import VisionError

router = APIRouter(prefix="/api/cm", tags=["cm-vision"])


class Admin:
    """Qui écrit : une personne (session) ou la routine (jeton de service)."""
    def __init__(self, user: User, via: str):
        self.user, self.via = user, via


async def require_vision_admin(who: tuple[User, bool] = Depends(get_cm_admin_or_service)) -> Admin:
    user, service = who
    return Admin(user, "service" if service else "human")


def _error(e: VisionError) -> HTTPException:
    return HTTPException(e.status, str(e))


# --------------------------------------------------------------------------
# Lecture publique
# --------------------------------------------------------------------------

@router.get("/vision")
async def public_vision(response: Response, db: AsyncSession = Depends(get_db)):
    # Courte mise en cache : la page publique est lue par tout le monde, une modification apparaît en une minute.
    response.headers["Cache-Control"] = "public, max-age=60"
    return await cm_vision.public_list(db)


# --------------------------------------------------------------------------
# Administration
# --------------------------------------------------------------------------

Status = Literal["idea", "planned", "in_progress", "done", "dropped"]


class EntryIn(BaseModel):
    network: Optional[str] = Field(None, max_length=cm_vision.MAX_NETWORK)
    network_en: Optional[str] = Field(None, max_length=cm_vision.MAX_NETWORK)
    detail: Optional[str] = Field(None, max_length=cm_vision.MAX_DETAIL)
    detail_en: Optional[str] = Field(None, max_length=cm_vision.MAX_DETAIL)
    status: Optional[Status] = None
    audience: Optional[str] = Field(None, max_length=cm_vision.MAX_AUDIENCE)
    audience_en: Optional[str] = Field(None, max_length=cm_vision.MAX_AUDIENCE)
    competitors: Optional[str] = Field(None, max_length=cm_vision.MAX_COMPETITORS)
    competitors_en: Optional[str] = Field(None, max_length=cm_vision.MAX_COMPETITORS)
    api_access: Optional[str] = Field(None, max_length=cm_vision.MAX_API)
    api_access_en: Optional[str] = Field(None, max_length=cm_vision.MAX_API)
    effort: Optional[str] = Field(None, max_length=cm_vision.MAX_EFFORT)
    story_ref: Optional[int] = Field(None, ge=1, le=999_999)
    note: Optional[str] = Field(None, max_length=cm_vision.MAX_NOTE)
    public: Optional[bool] = None
    position: Optional[int] = Field(None, ge=1, le=cm_vision.MAX_ENTRIES)   # création seulement


class OrderIn(BaseModel):
    ids: list[int] = Field(..., max_length=cm_vision.MAX_ENTRIES)


def _fields(body: EntryIn) -> dict:
    data = body.model_dump(exclude_unset=True)
    if data.get("status", "") is None:          # « status: null » ne veut rien dire : ignoré
        data.pop("status")
    if data.get("public", "") is None:
        data.pop("public")
    return data


@router.get("/admin/vision")
async def admin_vision(db: AsyncSession = Depends(get_db), who: Admin = Depends(require_vision_admin)):
    return await cm_vision.admin_list(db)


@router.post("/admin/vision", status_code=status.HTTP_201_CREATED)
async def create_vision(body: EntryIn, db: AsyncSession = Depends(get_db), who: Admin = Depends(require_vision_admin)):
    try:
        e = await cm_vision.create_entry(db, _fields(body), who.user, who.via)
    except VisionError as err:
        raise _error(err)
    await db.commit()
    await db.refresh(e)
    return cm_vision.admin_out(e, who.user.name or who.user.email)


@router.put("/admin/vision/order")
async def reorder_vision(body: OrderIn, db: AsyncSession = Depends(get_db), who: Admin = Depends(require_vision_admin)):
    try:
        await cm_vision.reorder(db, body.ids, who.user, who.via)
    except VisionError as err:
        raise _error(err)
    await db.commit()
    return await cm_vision.admin_list(db)


async def _entry(db: AsyncSession, entry_id: int):
    try:
        return await cm_vision.get_entry(db, entry_id)
    except VisionError as err:
        raise _error(err)


@router.patch("/admin/vision/{entry_id}")
async def update_vision(entry_id: int, body: EntryIn, db: AsyncSession = Depends(get_db),
                        who: Admin = Depends(require_vision_admin)):
    e = await _entry(db, entry_id)
    fields = _fields(body)
    fields.pop("position", None)                # le rang se change par PUT /admin/vision/order
    try:
        await cm_vision.update_entry(db, e, fields, who.user, who.via)
    except VisionError as err:
        raise _error(err)
    await db.commit()
    await db.refresh(e)
    return cm_vision.admin_out(e, who.user.name or who.user.email)


@router.delete("/admin/vision/{entry_id}")
async def delete_vision(entry_id: int, db: AsyncSession = Depends(get_db), who: Admin = Depends(require_vision_admin)):
    await cm_vision.delete_entry(db, await _entry(db, entry_id))
    await db.commit()
    return {"ok": True}
