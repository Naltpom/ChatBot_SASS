"""Vidéos lues par TikTok en PULL_FROM_URL (Content Sharing Guidelines, « Technical considerations ») :
une vidéo déjà sur nos serveurs part en PULL_FROM_URL, pas en FILE_UPLOAD.

GET /api/tiktok/media/{post_id}/{sig}.{ext} : PUBLIC (TikTok télécharge sans session), hors de la garde du
lancement de cm. Servie seulement si la signature HMAC correspond au post, que le post attend TikTok
(envoi ou traitement en cours) et que son fichier temporaire existe ; sinon 404. Le préfixe public
(TIKTOK_PULL_BASE_URL) doit être sous un domaine vérifié chez TikTok (Manage apps > URL properties).
"""
import hashlib
import hmac
import os

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.models.tiktok import POST_PROCESSING, POST_UPLOADING, TikTokPost

router = APIRouter(prefix="/api/tiktok/media", tags=["tiktok"])

_EXT = {"video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm"}


def media_sig(post: TikTokPost) -> str:
    created = post.created_at.isoformat() if post.created_at else ""
    msg = f"tiktok-media:{post.id}:{created}".encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:40]


def media_url(post: TikTokPost) -> str:
    """URL signée que TikTok télécharge (TIKTOK_PULL_BASE_URL/{id}/{sig}.{ext})."""
    base = settings.TIKTOK_PULL_BASE_URL.strip().rstrip("/")
    return f"{base}/{post.id}/{media_sig(post)}.{_EXT.get(post.mime_type or '', 'mp4')}"


@router.get("/{post_id}/{name}")
async def get_media(post_id: int, name: str, db: AsyncSession = Depends(get_db)):
    sig, _, ext = name.partition(".")
    post = await db.get(TikTokPost, post_id)
    if (post is None or not hmac.compare_digest(sig, media_sig(post))
            or ext != _EXT.get(post.mime_type or "", "mp4")
            or post.status not in (POST_UPLOADING, POST_PROCESSING)
            or not post.tmp_path or not os.path.isfile(post.tmp_path)):
        raise HTTPException(404, "Vidéo introuvable.")
    return FileResponse(post.tmp_path, media_type=post.mime_type or "video/mp4",
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})
