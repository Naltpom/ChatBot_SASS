"""Image (carrée) et fond (vertical) d'un morceau de l'app : recadrés dans l'app, ré-encodés ici en JPEG (rien d'autre
n'est gardé du fichier envoyé). Chaque envoi a un nouveau nom : la publication garde le sien dans sa copie
(`snapshot["image"]`, `snapshot["background"]`), et un fichier n'est effacé que lorsque ni la composition ni sa publication ne le nomment plus."""
import re
import secrets
from io import BytesIO
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps

from src.core.config import settings

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000
SIZE = 768
BACKGROUND = (720, 1280)
NAME = re.compile(r"^[A-Za-z0-9_-]{16}\.jpg$")


def folder() -> Path:
    return Path(settings.MUSIC_DIR) / "gh-images"


def path_of(name: str) -> Optional[Path]:
    return folder() / name if NAME.match(name or "") else None


def url_of(name: Optional[str]) -> Optional[str]:
    return f"/api/music/app/images/{name}" if name else None


def to_jpeg(data: bytes, size: tuple[int, int] = (SIZE, SIZE)) -> bytes:
    """Dimensions lues dans l'en-tête avant tout décodage ; recadrage centré au format voulu (carré pour l'image,
    vertical pour le fond) si l'app n'a pas recadré."""
    with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as im:
        w, h = im.size
        if w * h > MAX_PIXELS:
            raise ValueError("image trop grande")
        if im.format == "JPEG":
            im.draft("RGB", (size[0] * 2, size[1] * 2))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im = ImageOps.fit(im, size, Image.LANCZOS)
        out = BytesIO()
        im.save(out, "JPEG", quality=84)
        return out.getvalue()


def save(jpeg: bytes) -> str:
    folder().mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_urlsafe(12)}.jpg"
    (folder() / name).write_bytes(jpeg)
    return name


def drop(name: Optional[str], *still_used: Optional[str]) -> None:
    if not name or name in still_used:
        return
    p = path_of(name)
    if p is not None:
        p.unlink(missing_ok=True)
