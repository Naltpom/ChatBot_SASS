import base64
import json
from urllib.parse import parse_qs
import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from src.core.config import settings
from src.cm.apps.content.archive import service as cm_archive
from src.services import gdrive_service as gd
from helpers.cm import SERVICE, _ig_routine, _yt_target, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import mp4_bytes
from helpers.youtube import google  # noqa: F401  (fixture)


ROBOT = "cm-drive@chapote-test.iam.gserviceaccount.com"


FOLDER = "1AbCdEfGhIjKlMnOpQrStUv"


SUB = "1SubFolder0123456789"


class FakeDrive:
    def __init__(self, owner="a@t.dev"):
        self.calls: list[httpx.Request] = []
        self.can_edit = False
        self.sharer = owner
        self.shared = {FOLDER}               # dossiers partagés avec le robot
        self.video = mp4_bytes(30_000)
        self.long_video = mp4_bytes(200_000)
        self.folders = {FOLDER: {"name": "CM – Ghost Hands", "parent": None}, SUB: {"name": "Studio", "parent": FOLDER}}
        self.files = {
            "vid1": {"name": "clip-42.mp4", "mimeType": "video/mp4", "parent": FOLDER, "content": self.video,
                     "durationMillis": "30000", "modifiedTime": "2026-11-20T10:00:00Z"},
            "txt1": {"name": "clip-42.txt", "mimeType": "text/plain", "parent": FOLDER,
                     "content": "Clair de lune au piano 🎹 #piano #debussy".encode(), "modifiedTime": "2026-11-20T10:01:00Z"},
            "vid2": {"name": "long.mov", "mimeType": "video/quicktime", "parent": SUB, "content": self.long_video,
                     "durationMillis": "200000", "modifiedTime": "2026-11-21T10:00:00Z"},
            "pdf1": {"name": "notes.pdf", "mimeType": "application/pdf", "parent": FOLDER, "content": b"%PDF",
                     "modifiedTime": "2026-11-21T10:00:00Z"},
        }
        self.moves: list[dict] = []
        self.created: list[dict] = []

    def _meta(self, fid):
        if fid in self.folders:
            f = self.folders[fid]
            return {"id": fid, "name": f["name"], "mimeType": gd.FOLDER_MIME, "trashed": False,
                    "capabilities": {"canEdit": self.can_edit, "canListChildren": True},
                    "owners": [{"emailAddress": self.sharer}], "sharingUser": {"emailAddress": self.sharer},
                    "parents": [f["parent"]] if f["parent"] else []}
        f = self.files[fid]
        out = {"id": fid, "name": f["name"], "mimeType": f["mimeType"], "size": str(len(f["content"])),
               "parents": [f["parent"]], "createdTime": f["modifiedTime"], "modifiedTime": f["modifiedTime"],
               "thumbnailLink": f"https://lh3.googleusercontent.test/thumb/{fid}"}
        if f.get("durationMillis"):
            out["videoMediaMetadata"] = {"width": 1080, "height": 1920, "durationMillis": f["durationMillis"]}
        return out

    def _visible(self, fid) -> bool:
        while fid:
            if fid in self.shared:
                return True
            fid = (self.folders.get(fid) or self.files.get(fid) or {}).get("parent")
        return False

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        if req.url.host == "oauth2.googleapis.com" and req.url.path == "/token":
            form = parse_qs(req.content.decode())
            assert form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
            return httpx.Response(200, json={"access_token": "ya29.robot", "expires_in": 3600, "token_type": "Bearer"})
        if req.url.host == "lh3.googleusercontent.test":
            return httpx.Response(200, content=b"\x89PNG", headers={"content-type": "image/png"})
        assert req.headers.get("authorization") == "Bearer ya29.robot"
        path = req.url.path
        if path == "/drive/v3/files" and req.method == "GET" and "sharedWithMe" in req.url.params["q"]:
            return httpx.Response(200, json={"files": [self._meta(f) for f in self.shared if f in self.folders]})
        if path == "/drive/v3/files" and req.method == "GET":
            parent = req.url.params["q"].split("'")[1]
            if not self._visible(parent):
                return httpx.Response(404, json={"error": {"code": 404, "message": "File not found"}})
            kids = [self._meta(k) for k, f in {**self.folders, **self.files}.items() if f.get("parent") == parent]
            return httpx.Response(200, json={"files": kids})
        if path == "/drive/v3/files" and req.method == "POST":
            body = json.loads(req.content)
            self.created.append(body)
            self.folders["pub1"] = {"name": body["name"], "parent": body["parents"][0]}
            return httpx.Response(200, json={"id": "pub1"})
        fid = path.rsplit("/", 1)[1]
        if req.method == "PATCH":
            if not self.can_edit:
                return httpx.Response(403, json={"error": {"code": 403, "errors": [{"reason": "insufficientFilePermissions"}]}})
            self.moves.append({"file": fid, **dict(req.url.params)})
            self.files[fid]["parent"] = req.url.params["addParents"]
            return httpx.Response(200, json={"id": fid})
        if (fid not in self.folders and fid not in self.files) or not self._visible(fid):
            return httpx.Response(404, json={"error": {"code": 404, "message": "File not found"}})
        if req.url.params.get("alt") == "media":
            return httpx.Response(200, content=self.files[fid]["content"])
        return httpx.Response(200, json=self._meta(fid))

    def downloads(self, fid):
        return [c for c in self.calls if c.url.path.endswith(f"/files/{fid}") and c.url.params.get("alt") == "media"]


@pytest.fixture
def drive(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    sa = {"type": "service_account", "client_email": ROBOT, "private_key": pem, "private_key_id": "k1"}
    monkeypatch.setattr(settings, "GDRIVE_SA_KEY_B64", base64.b64encode(json.dumps(sa).encode()).decode())
    fake = FakeDrive()
    monkeypatch.setattr(gd, "_transport", httpx.MockTransport(fake.handler))

    async def has_drive(*a, **k):
        return True
    # Tiroirs qui ont déjà relié un Drive : un nouveau tiroir ne peut plus relier de dossier.
    monkeypatch.setattr(cm_archive, "drive_available", has_drive)
    gd.reset_token()
    yield fake
    gd.reset_token()


def _link(fid=FOLDER):
    return f"https://drive.google.com/drive/u/0/folders/{fid}?usp=sharing"
