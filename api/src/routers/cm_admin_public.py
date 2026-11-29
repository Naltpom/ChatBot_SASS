"""Ce que l'administration de la plateforme publie pour tout le monde : textes légaux versionnés et acceptations,
« Quoi de neuf ». Écrit par les superadmins (routers/cm_admin.py).

Textes légaux (services/cm_legal.py)
- `GET /api/cm/legal/{terms|privacy|sales}[?version=N]` (sans compte) : la version en vigueur (ou la version N
  publiée), dans la langue du client, et la prochaine si elle est déjà publiée (`upcoming`). 404 sans version
  publiée : la page garde son texte d'origine.
- `GET /api/cm/legal/pending` : les versions que la personne doit accepter (bandeau « Nos conditions évoluent »).
- `POST /api/cm/legal/accept {ids}` : son accord ; rend ce qui reste à accepter.

« Quoi de neuf » (services/cm_changelog.py) — `platform` : web (site) ou app
- `GET /api/cm/changelog?platform=` : les nouveautés visibles, les plus récentes d'abord (`new` : pas encore vue).
- `GET /api/cm/changelog/unseen?platform=` : `{unseen}`, pour la pastille du menu.
- `POST /api/cm/changelog/seen` : page ouverte, plus rien de nouveau.
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user
from src.i18n import lang_of
from src.models.user import User
from src.services import cm_changelog, cm_legal
from src.services.cm_legal import LegalError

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
    lang = _lang(request)
    return [cm_changelog.public_out(e, lang, since)
            for e in await cm_changelog.visible(db, cm_changelog.client_platform(platform))]


@router.get("/changelog/unseen")
async def changelog_unseen(platform: Optional[str] = None, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_user)):
    return {"unseen": await cm_changelog.unseen(db, user, cm_changelog.client_platform(platform))}


@router.post("/changelog/seen")
async def changelog_seen(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await cm_changelog.mark_seen(db, user)
    await db.commit()
    return {"ok": True}
