"""Images et classeurs envoyés : taille vérifiée avant de les décoder (podcast, conversion en JPEG, exports TikTok)."""
import io
import zipfile

import pytest
from PIL import Image

from src.services import cm_podcast
from src.cm.apps.content.exports import service as cm_exports
from src.cm.apps.content.posts import preview as cm_post_preview
from src.cm.apps.content.posts import store as cm_post_store


def _png(w: int, h: int) -> bytes:
    out = io.BytesIO()
    Image.new("1", (w, h)).save(out, "PNG")
    return out.getvalue()


def test_podcast_image_size_checked_before_decoding(tmp_path, monkeypatch):
    data = _png(cm_podcast.IMAGE_MAX + 1, cm_podcast.IMAGE_MAX + 1)
    loaded = []
    monkeypatch.setattr(Image.Image, "load", lambda self: loaded.append(self.size))
    with pytest.raises(cm_podcast.PodcastError, match="px de côté"):
        cm_podcast.save_image(data, tmp_path / "x")
    assert loaded == []


def test_png_to_jpeg_refuses_huge_pixel_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(cm_post_preview, "MAX_PIXELS", 100)
    src = tmp_path / "a.png"
    src.write_bytes(_png(20, 20))
    with pytest.raises(ValueError):
        cm_post_store._png_to_jpeg(str(src), str(tmp_path / "a.jpg"))
    src.write_bytes(_png(5, 5))
    cm_post_store._png_to_jpeg(str(src), str(tmp_path / "a.jpg"))


def test_xlsx_refused_when_its_parts_inflate_too_much(monkeypatch):
    monkeypatch.setattr(cm_exports, "MAX_ENTRY_BYTES", 1000)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", "a" * 5000)
    with pytest.raises(cm_exports.ExportError, match="trop gros"):
        cm_exports.parse_files([("Overview.xlsx", out.getvalue())])
