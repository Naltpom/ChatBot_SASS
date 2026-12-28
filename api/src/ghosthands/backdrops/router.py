from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.core.database import get_db
from src.ghosthands.backdrops import service as backdrops
from src.ghosthands.catalog import access
from src.models.music import MusicCompositionSubmission as Sub, MusicSheet

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-backdrops"])


@router.get("/backdrops/{kind}/{item_id}.jpg")
async def backdrop(kind: backdrops.Kind, item_id: int, db: AsyncSession = Depends(get_db)):
    """Public comme le catalogue : une image abstraite qui ne dit rien du morceau, seulement pour un morceau qui
    existe, pour ne pas remplir le disque d'images demandées au hasard."""
    if kind == "sheet":
        s = await db.get(MusicSheet, item_id)
        found = (s.piece_title, s.instrument) if s is not None and access.is_listed(s) else None
    else:
        p = await db.get(Sub, item_id)
        found = (p.snapshot.get("title") or "", p.snapshot.get("instrument")) if p is not None else None
    if found is None:
        raise HTTPException(404, "not_found")
    path = await run_in_threadpool(backdrops.path_of, kind, item_id, *found)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})
