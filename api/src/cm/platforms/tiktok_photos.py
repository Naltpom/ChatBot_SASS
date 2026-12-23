"""Images d'une publication photo TikTok, telles que TikTok les télécharge : JPEG, ramenées dans 1080p."""
import asyncio
import io
from typing import Optional

from PIL import Image

from src.services import cm_media_store as store
from src.services import tiktok_service as tt

# = cm/apps/content/posts/preview.MAX_PIXELS (garde contre les images géantes), sans importer l'aperçu ici.
MAX_PIXELS = 50_000_000


def fit_jpeg(data: bytes, box: tuple[int, int] = tt.PHOTO_BOX) -> Optional[bytes]:
    """JPEG de l'image ramenée dans `box` (petit côté, grand côté), ou None si elle est déjà un JPEG qui y tient."""
    with Image.open(io.BytesIO(data)) as im:
        if im.size[0] * im.size[1] > MAX_PIXELS:
            raise ValueError("image trop grande")
        w, h = im.size
        small, large = sorted(box)
        scale = min(1.0, small / min(w, h), large / max(w, h))
        if im.format == "JPEG" and scale == 1.0:
            return None
        im.load()
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))     # transparence -> fond blanc
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        if scale < 1.0:
            im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, "JPEG", quality=90)
        return out.getvalue()


async def pulled_jpeg(path: str) -> Optional[bytes]:
    async with store.local_file(path) as src:
        with open(src, "rb") as f:
            data = f.read()
    return await asyncio.to_thread(fit_jpeg, data)
