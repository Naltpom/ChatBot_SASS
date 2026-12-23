from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user
from src.i18n import lang_of
from src.models.user import User
from src.cm.apps.admin.changelog import media as cm_changelog_media
from src.cm.apps.admin.changelog import service as cm_changelog
from src.cm.apps.admin.changelog.errors import ChangelogError
from src.cm.apps.admin.legal import service as cm_legal
from src.cm.apps.admin.legal.service import LegalError

router = APIRouter(prefix="/api/cm", tags=["cm-legal"])


def _lang(request: Request) -> Optional[str]:
    return "en" if lang_of(request.headers) == "en" else None


def _via(request: Request) -> str:
    return "app" if (request.headers.get("x-chapote-app") or "").startswith("cm-mobile") else "web"


# --------------------------------------------------------------------------
# Textes légaux
# --------------------------------------------------------------------------

class AcceptIn(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=10)


async def _pending_out(db: AsyncSession, user: User, lang: Optional[str]) -> dict:
    return {"pending": [cm_legal.pending_out(v, lang) for v in await cm_legal.pending(db, user)]}


@router.get("/legal/pending")
async def legal_pending(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await _pending_out(db, user, _lang(request))


@router.post("/legal/accept")
async def legal_accept(body: AcceptIn, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_current_user)):
    try:
        await cm_legal.accept(db, user, body.ids, _via(request))
    except LegalError as e:
        raise HTTPException(e.status, str(e))
    await db.commit()
    return await _pending_out(db, user, _lang(request))


@router.get("/legal/{kind}")
async def legal_doc(kind: Literal["terms", "privacy", "sales"], request: Request, version: Optional[int] = None,
                    db: AsyncSession = Depends(get_db)):
    lang = _lang(request)
    v = await (cm_legal.get_version(db, kind, version) if version else cm_legal.current(db, kind))
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de version publiée.")
    nxt = await cm_legal.upcoming(db, kind)
    out = cm_legal.public_out(v, lang)
    out["upcoming"] = None if nxt is None or nxt.id == v.id else {
        "version": nxt.version, "effective_at": cm_legal.iso(cm_legal.in_force_at(nxt)), "url": cm_legal.page_url(kind, nxt.version)}
    return out


# --------------------------------------------------------------------------
# « Quoi de neuf »
# --------------------------------------------------------------------------

@router.get("/changelog")
async def changelog(request: Request, platform: Optional[str] = None, db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_current_user)):
    since = await cm_changelog.seen_at(db, user)
    entries = await cm_changelog.visible(db, cm_changelog.client_platform(platform))
    return await cm_changelog.public_out(db, entries, _lang(request), since)


@router.get("/changelog/unseen")
async def changelog_unseen(request: Request, platform: Optional[str] = None, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_user)):
    return await cm_changelog.unseen_out(db, user, cm_changelog.client_platform(platform), _lang(request))


@router.get("/changelog/media/{name}")
async def changelog_media(name: str):
    """Sans session : lu par les balises img et video et par le lecteur de l'app ; le nom est impossible à deviner."""
    try:
        path, media_type = cm_changelog_media.public_file(name)
    except ChangelogError as e:
        raise HTTPException(e.status, str(e))
    return FileResponse(path, media_type=media_type, headers={
        "Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@router.post("/changelog/seen")
async def changelog_seen(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await cm_changelog.mark_seen(db, user)
    await db.commit()
    return {"ok": True}
