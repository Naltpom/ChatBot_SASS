from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.cm.apps.admin.changelog import media as cm_changelog_media
from src.cm.apps.admin.changelog import service as cm_changelog
from src.cm.apps.admin.changelog.errors import ChangelogError
from src.cm.apps.admin.changelog.schemas import EntryIn, MediaStartIn
from src.cm.core.deps import get_cm_admin_or_service
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm_admin import CmChangelogEntry
from src.models.user import User
from src.services import memberships

router = APIRouter(prefix="/api/cm/admin/changelog", tags=["cm-admin"])

DRAFTS_ONLY = "Le jeton de service prépare des brouillons ; publier se fait dans l'administration."


def _error(e: ChangelogError) -> HTTPException:
    return HTTPException(e.status, str(e))


def _drafts_only(service: bool, published: Optional[bool]) -> None:
    if service and published:
        raise HTTPException(status.HTTP_403_FORBIDDEN, DRAFTS_ONLY)


async def _entry(db: AsyncSession, entry_id: int, service: bool) -> CmChangelogEntry:
    e = await db.get(CmChangelogEntry, entry_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nouveauté introuvable.")
    _drafts_only(service, e.published)
    return e


@router.get("")
async def list_entries(q: Optional[str] = None, db: AsyncSession = Depends(get_db),
                       who: tuple[User, bool] = Depends(get_cm_admin_or_service)):
    return await cm_changelog.admin_out(db, await cm_changelog.admin_list(db, q))


async def _save(db: AsyncSession, e: CmChangelogEntry, body: EntryIn) -> dict:
    try:
        await cm_changelog.apply(db, e, body.model_dump(include=body.model_fields_set))
    except ChangelogError as err:
        raise _error(err)
    db.add(e)
    await db.commit()
    await db.refresh(e)
    return (await cm_changelog.admin_out(db, [e]))[0]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_entry(body: EntryIn, db: AsyncSession = Depends(get_db),
                       who: tuple[User, bool] = Depends(get_cm_admin_or_service)):
    user, service = who
    _drafts_only(service, body.published)
    now = utcnow()
    return await _save(db, CmChangelogEntry(created_by=user.id, created_at=now, published_at=now, platform="all",
                                            published=False), body)


@router.patch("/{entry_id}")
async def update_entry(entry_id: int, body: EntryIn, db: AsyncSession = Depends(get_db),
                       who: tuple[User, bool] = Depends(get_cm_admin_or_service)):
    _drafts_only(who[1], body.published)
    return await _save(db, await _entry(db, entry_id, who[1]), body)


@router.delete("/{entry_id}")
async def delete_entry(entry_id: int, db: AsyncSession = Depends(get_db),
                       user: User = Depends(memberships.require_admin("cm"))):
    await db.delete(await _entry(db, entry_id, False))
    await db.commit()
    await cm_changelog_media.drop_unused(db)
    return {"ok": True}


@router.post("/media", status_code=status.HTTP_201_CREATED)
async def start_media(body: MediaStartIn, db: AsyncSession = Depends(get_db),
                      who: tuple[User, bool] = Depends(get_cm_admin_or_service)):
    """Annonce un fichier ; son contenu suit par morceaux de `chunk` octets au plus (PUT /media/{id}?offset=)."""
    await cm_changelog_media.drop_unused(db)
    try:
        m = await cm_changelog_media.start(db, body.filename, body.size, who[0].id)
    except ChangelogError as err:
        raise _error(err)
    await db.commit()
    return {"id": m.id, "chunk": cm_changelog_media.CHUNK_BYTES}


@router.put("/media/{media_id}")
async def append_media(media_id: int, request: Request, offset: int = Query(ge=0), db: AsyncSession = Depends(get_db),
                       who: tuple[User, bool] = Depends(get_cm_admin_or_service)):
    """Morceau suivant (corps brut) ; la réponse au dernier est le fichier, prêt à poser dans un article."""
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > cm_changelog_media.CHUNK_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Morceau trop gros.")
    try:
        m = await cm_changelog_media.append(db, media_id, offset, bytes(data))
    except ChangelogError as err:
        raise _error(err)
    await db.commit()
    return cm_changelog_media.out(m) if m.kind else {"id": m.id, "received": offset + len(data)}
