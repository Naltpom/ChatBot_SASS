import io
from datetime import timedelta
from urllib.parse import parse_qs
import httpx
import pytest
from PIL import Image
from src.core.config import settings
from src.core.time import utcnow
from src.services import instagram_service as ig
from helpers.cm import IG_ID, _ig_api, _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from helpers.cm_meta import _follow_until_done, _threads_acc, metaenv  # noqa: F401  (fixture)


def _image(fmt: str, size=(64, 80), mode="RGBA") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, (200, 30, 90, 255) if mode == "RGBA" else (200, 30, 90)).save(buf, fmt)
    return buf.getvalue()


PNG = _image("PNG")


JPEG = _image("JPEG", mode="RGB")


WEBP = _image("WEBP")


class FakeIG:
    """Faux Instagram : un conteneur par POST /media (c1, c2…), statut lu dans `states` (FINISHED par défaut)."""

    def __init__(self):
        self.containers: dict[str, dict] = {}
        self.states: dict[str, list[str]] = {}
        self.published: list[str] = []
        self.media: list[dict] = []          # GET /{ig}/media (relevé)

    def handler(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.headers.get("authorization") != "Bearer IGlong":
            return httpx.Response(401, json={"error": {"message": "bad token", "type": "OAuthException", "code": 190}})
        v = f"/{settings.INSTAGRAM_API_VERSION}"
        if path == f"{v}/{IG_ID}/content_publishing_limit":
            return httpx.Response(200, json={"data": [{"quota_usage": 1, "config": {"quota_total": 100}}]})
        if path == f"{v}/{IG_ID}/media" and req.method == "POST":
            cid = f"c{len(self.containers) + 1}"
            self.containers[cid] = {k: x[0] for k, x in parse_qs(req.content.decode()).items()}
            return httpx.Response(200, json={"id": cid})
        if path == f"{v}/{IG_ID}/media_publish":
            cid = parse_qs(req.content.decode())["creation_id"][0]
            self.published.append(cid)
            return httpx.Response(200, json={"id": f"m-{cid}"})
        if path.startswith(f"{v}/m-"):
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[1], "permalink": "https://www.instagram.com/p/X/"})
        if path == f"{v}/me":
            return httpx.Response(200, json={"id": "1", "user_id": IG_ID, "username": "ghosthands.music",
                                             "followers_count": 10, "media_count": len(self.media)})
        if path == f"{v}/{IG_ID}/media":
            return httpx.Response(200, json={"data": self.media})
        cid = path.rsplit("/", 1)[1]
        if cid in self.containers:
            seq = self.states.get(cid) or ["FINISHED"]
            return httpx.Response(200, json={"status_code": seq.pop(0) if len(seq) > 1 else seq[0]})
        return httpx.Response(404, json={"error": {"message": path, "code": 100}})


@pytest.fixture
def igenv(monkeypatch):
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_ID", "990001")
    monkeypatch.setattr(settings, "INSTAGRAM_CLIENT_SECRET", "ig-secret")
    fake = FakeIG()
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(fake.handler))
    return fake


async def _upload(h, body: dict, data: bytes):
    r = await h.post("/api/cm/posts", json={**body, "file_name": body.get("file_name", "f.bin"), "video_size": len(data)})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    for i in range(0, len(data), 1024):
        assert (await h.put(f"/api/cm/posts/{pid}/parts/{i // 1024}", content=data[i:i + 1024])).status_code == 200
    return pid, await h.post(f"/api/cm/posts/{pid}/submit")


async def _upload_items(h, body: dict, files: list[bytes]):
    r = await h.post("/api/cm/posts", json={**body, "items": [{"file_name": f"e{i}", "size": len(d)}
                                                              for i, d in enumerate(files)]})
    if r.status_code != 200:
        return None, r
    pid = r.json()["post_id"]
    for idx, data in enumerate(files):
        for i in range(0, len(data), 1024):
            rr = await h.put(f"/api/cm/posts/{pid}/items/{idx}/parts/{i // 1024}", content=data[i:i + 1024])
            assert rr.status_code == 200, rr.text
    return pid, await h.post(f"/api/cm/posts/{pid}/submit")


def _ig(acc_id, **options):
    return {"platform": "instagram", "account_id": acc_id, "options": options}


def _at() -> tuple:
    """Heure de programmation T (demain, à la seconde) et sa forme envoyée à POST /posts."""
    when = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    return when, when.isoformat() + "Z"
