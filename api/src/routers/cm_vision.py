"""« Notre vision » (user story 62, services/cm_vision.py) : la feuille de route des réseaux que Chapote CM va ajouter.

Lecture publique (sans compte)
- `GET /api/cm/vision` : `{entries, updated_at}`, les seules lignes publiques dans l'ordre, rang recalculé parmi
  elles (1, 2…), textes en français et en anglais (`*_en`, vide : le français) ; jamais l'effort, la user story, la
  note interne ni l'auteur. Lue par la page /vision (qui affiche sinon son contenu de repli, shared/cm-core/vision.ts).

Administration (Administration → Vision, /admin/vision)
- `GET /api/cm/admin/vision` : toutes les lignes, champs internes compris.
- `POST /api/cm/admin/vision` (201) : nouvelle ligne, à la fin ou au rang `position`.
- `PATCH /api/cm/admin/vision/{id}` : champs donnés seulement (dont `public` : afficher ou masquer au public).
- `PUT /api/cm/admin/vision/order {ids}` : nouvel ordre complet (chaque ligne une seule fois) ; rend la liste.
- `DELETE /api/cm/admin/vision/{id}` : supprime et renumérote.

Accès à l'administration : la même règle que les autres routes /api/cm/admin (admin de cm, `memberships.is_admin_db`,
second facteur en production), ou la routine Claude avec `Authorization: Bearer <CM_SERVICE_TOKEN>` quand le compte du
jeton (CM_SERVICE_USER_EMAIL) est superadmin ou admin de cm — comme GET /api/cm/admin/analytics et les tickets
/api/cm/routine/user-stories. Un Bearer présent est toujours lu comme le jeton de service (jamais de repli sur le cookie).
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user
from src.models.user import User
from src.routers import cm as cm_router
from src.services import cm_vision, memberships
from src.services.cm_vision import VisionError

router = APIRouter(prefix="/api/cm", tags=["cm-vision"])


class Admin:
    """Qui écrit : une personne (session) ou la routine (jeton de service)."""
    def __init__(self, user: User, via: str):
        self.user, self.via = user, via


async def require_vision_admin(request: Request, db: AsyncSession = Depends(get_db)) -> Admin:
    """Jeton de service (compte de service superadmin ou admin de cm), ou session d'un admin de cm (2FA comprise)."""
    given = cm_router._bearer(request)
    if given is not None:
        user = await cm_router._service_user(db, given)
        if not (user.is_superadmin or await memberships.is_admin_db(db, user, "cm")):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
        return Admin(user, "service")
    user = await get_current_user(request, db)
    if not await memberships.is_admin_db(db, user, "cm"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
    await memberships.enforce_admin_2fa(request, db, user)
    return Admin(user, "human")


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
