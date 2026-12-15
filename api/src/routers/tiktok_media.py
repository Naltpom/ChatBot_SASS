import hmac
import os

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.tiktok import POST_PROCESSING, POST_UPLOADING, TikTokPost
from src.services.tiktok_service import MEDIA_EXT, media_sig

router = APIRouter(prefix="/api/tiktok/media", tags=["tiktok"])

@router.get("/{post_id}/{name}")
async def get_media(post_id: int, name: str, db: AsyncSession = Depends(get_db)):
    sig, _, ext = name.partition(".")
    post = await db.get(TikTokPost, post_id)
    if (post is None or not hmac.compare_digest(sig, media_sig(post))
            or ext != MEDIA_EXT.get(post.mime_type or "", "mp4")
            or post.status not in (POST_UPLOADING, POST_PROCESSING)
            or not post.tmp_path or not os.path.isfile(post.tmp_path)):
        raise HTTPException(404, "Vidéo introuvable.")
    return FileResponse(post.tmp_path, media_type=post.mime_type or "video/mp4",
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})
