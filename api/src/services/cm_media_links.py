"""Liens signés de l'API vers les fichiers d'une cible (/api/cm/media/…), que les plateformes téléchargent. Sans
dépendance vers le registre des plateformes : les adaptateurs l'importent directement."""
import hashlib
import hmac
from datetime import timedelta, timezone
from typing import Optional

from src.core.config import settings
from src.core.time import utcnow

MEDIA_LINK_TTL = timedelta(hours=2)
MEDIA_EXT = {"video/quicktime": "mov", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def sign(target_id: int, exp: int, item: Optional[int] = None) -> str:
    msg = (f"cm-media:{target_id}:{exp}" if item is None else f"cm-media:{target_id}:{item}:{exp}").encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:40]


def api_media_url(target_id: int, mime: Optional[str], item: Optional[int] = None) -> str:
    """Lien signé de l'API (domaine de CM_URL), valable MEDIA_LINK_TTL : fichier principal, ou élément `item` d'un
    carrousel."""
    exp = int((utcnow() + MEDIA_LINK_TTL).replace(tzinfo=timezone.utc).timestamp())
    ext = MEDIA_EXT.get(mime or "", "mp4")
    base = f"{settings.CM_URL.rstrip('/')}/api/cm/media/{target_id}"
    if item is not None:
        return f"{base}/i{item}/{exp}/{sign(target_id, exp, item)}.{ext}"
    return f"{base}/{exp}/{sign(target_id, exp)}.{ext}"
