import base64
import json
import uuid
from datetime import timedelta
from urllib.parse import parse_qs
import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmDriveLink, CmPost, CmTarget
from src.cm.apps.content.archive import service as cm_archive
from src.services import gdrive_service as gd
from src.services.crypto import encrypt_secret
from helpers.cm import _ig_routine, _send, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


_J1 = (utcnow() + timedelta(days=2)).replace(hour=17, minute=30, second=0, microsecond=0)


_J2 = _J1 + timedelta(days=1)


def _z(d, hour=None):
    """Heure ISO UTC (« …Z ») de d, à `hour` heures si donné."""
    if hour is not None:
        d = d.replace(hour=hour)
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


J1_ISO, J2_ISO = _z(_J1), _z(_J2)


ROBOT = "robot@cm-test.iam.gserviceaccount.com"


FOLDER_MIME = gd.FOLDER_MIME


class WriteDrive:
    """Faux Drive qui accepte l'écriture. Le robot (compte de service) peut créer des dossiers mais pas
    de fichiers, sauf `robot_quota = True` (Drive partagé)."""

    def __init__(self):
        self.items: dict[str, dict] = {"root": {"name": "Mon Drive", "parent": None, "folder": True}}
        self.n = 0
        self.robot_quota = False
        self.perms: list[dict] = []
        self.pending: dict[str, dict] = {}
        self.grant_ok = True
        self.quota = {"limit": 15 * 1024 ** 3, "usage": 1 * 1024 ** 3}
        self.trashed: list[tuple] = []
        self.fail_uploads = 0
        self.moves: list[str] = []
        self.refreshes = 0
        self.revoked: list[str] = []
        self.replaced: list[str] = []

    def _id(self):
        self.n += 1
        return f"drivefile{self.n:06d}"

    def tree(self, fid="root", prefix=""):
        out = []
        for k, v in self.items.items():
            if v.get("parent") == fid:
                p = f"{prefix}{v['name']}"
                out.append(p + ("/" if v.get("folder") else ""))
                if v.get("folder"):
                    out += self.tree(k, p + "/")
        return out

    def find(self, path):
        fid = "root"
        for name in path.split("/"):
            fid = next(k for k, v in self.items.items() if v.get("parent") == fid and v["name"] == name)
        return fid

    def json_at(self, path):
        return json.loads(self.items[self.find(path)]["content"])

    def _new_file(self, token, meta, content):
        if token == "ya29.robot" and not self.robot_quota:
            return httpx.Response(403, json={"error": {"code": 403, "message": "Service Accounts do not have storage quota.",
                                                       "errors": [{"reason": "storageQuotaExceeded"}]}})
        fid = self._id()
        self.items[fid] = {"name": meta["name"], "parent": meta["parents"][0], "content": content, "by": token}
        return httpx.Response(200, json={"id": fid})

    async def handler(self, req: httpx.Request) -> httpx.Response:
        body = await req.aread()
        if req.url.host == "oauth2.googleapis.com":
            if req.url.path == "/revoke":
                self.revoked.append(parse_qs(body.decode())["token"][0])
                return httpx.Response(200)
            form = parse_qs(body.decode())
            g = form["grant_type"][0]
            if g.endswith("jwt-bearer"):
                return httpx.Response(200, json={"access_token": "ya29.robot", "expires_in": 3600})
            if g == "refresh_token" and not self.grant_ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            if g == "authorization_code" and form["code"][0] == "bad":
                return httpx.Response(400, json={"error": "invalid_grant"})
            if g == "refresh_token":
                self.refreshes += 1
            if g == "authorization_code":
                return httpx.Response(200, json={"access_token": "ya29.user", "refresh_token": "1//refresh",
                                                 "expires_in": 3600, "scope": cm_archive.OAUTH_SCOPE})
            return httpx.Response(200, json={"access_token": "ya29.user", "expires_in": 3600})
        token = (req.headers.get("authorization") or "").removeprefix("Bearer ")
        path, p = req.url.path, req.url.params
        if path == "/drive/v3/about":
            return httpx.Response(200, json={"user": {"emailAddress": "nathan@gmail.test"},
                                             "storageQuota": {k: str(v) for k, v in self.quota.items() if v is not None}})
        if path == "/drive/v3/files" and req.method == "GET":
            q = p["q"]
            parent = q.split("'")[1]
            name = q.split("name = '")[1].split("' and")[0].replace("\\'", "'")
            folder = "mimeType = '" in q
            hits = [{"id": k} for k, v in self.items.items()
                    if v.get("parent") == parent and v["name"] == name and bool(v.get("folder")) == folder]
            return httpx.Response(200, json={"files": hits[:1]})
        if path == "/drive/v3/files" and req.method == "POST":
            meta = json.loads(body)
            fid = self._id()
            self.items[fid] = {"name": meta["name"], "parent": meta["parents"][0], "folder": True}
            return httpx.Response(200, json={"id": fid})
        if path == "/upload/drive/v3/files" and p.get("uploadType") == "multipart":
            boundary = req.headers["content-type"].split("boundary=")[1].encode()
            parts = body.split(b"--" + boundary)
            meta = json.loads(parts[1].split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0])
            content = parts[2].split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
            return self._new_file(token, meta, content)
        if path == "/upload/drive/v3/files" and p.get("uploadType") == "resumable":
            if token == "ya29.robot" and not self.robot_quota:
                return self._new_file(token, json.loads(body), b"")
            sid = self._id()
            self.pending[sid] = {"meta": json.loads(body), "token": token}
            return httpx.Response(200, headers={"location": f"https://www.googleapis.com/upload/session/{sid}"})
        if path.startswith("/upload/session/"):
            if self.fail_uploads:
                self.fail_uploads -= 1
                raise httpx.ConnectError("réseau coupé")
            job = self.pending.pop(path.rsplit("/", 1)[1])
            if "replace" in job:
                self.items[job["replace"]].update(content=body, name=job["meta"]["name"])
                return httpx.Response(200, json={"id": job["replace"]})
            return self._new_file(job["token"], job["meta"], body)
        if path.startswith("/upload/drive/v3/files/") and req.method == "PATCH" and p.get("uploadType") == "resumable":
            fid = path.rsplit("/", 1)[1]
            self.replaced.append(fid)
            sid = self._id()
            self.pending[sid] = {"meta": json.loads(body), "token": token, "replace": fid}
            return httpx.Response(200, headers={"location": f"https://www.googleapis.com/upload/session/{sid}"})
        if path.startswith("/upload/drive/v3/files/") and req.method == "PATCH":
            self.items[path.rsplit("/", 1)[1]]["content"] = body
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[1]})
        if req.method == "PATCH" and path.startswith("/drive/v3/files/") and json.loads(body or b"{}").get("trashed"):
            fid = path.rsplit("/", 1)[1]
            self.trashed.append((fid, token))
            self.items.pop(fid, None)
            return httpx.Response(200, json={"id": fid})
        if req.method == "PATCH" and path.startswith("/drive/v3/files/"):
            fid = path.rsplit("/", 1)[1]
            assert token == "ya29.robot", "seul le robot range les fichiers"
            self.items[fid]["parent"] = p["addParents"]
            self.moves.append(fid)
            return httpx.Response(200, json={"id": fid})
        if path.endswith("/permissions"):
            self.perms.append({"file": path.split("/")[-2], **json.loads(body)})
            return httpx.Response(200, json={"id": "perm1"})
        fid = path.rsplit("/", 1)[1]
        if fid not in self.items:
            return httpx.Response(404, json={"error": {"code": 404, "message": "File not found"}})
        if req.method == "DELETE":
            self.items.pop(fid)
            return httpx.Response(204)
        if p.get("alt") == "media":
            return httpx.Response(200, content=self.items[fid]["content"])
        v = self.items[fid]
        return httpx.Response(200, json={"id": fid, "name": v["name"], "mimeType": FOLDER_MIME if v.get("folder") else "video/mp4",
                                         "trashed": False, "capabilities": {"canEdit": False}, "owners": [{"emailAddress": "nathan@gmail.test"}]})


@pytest.fixture
def wdrive(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    sa = {"type": "service_account", "client_email": ROBOT, "private_key": pem, "private_key_id": "k1"}
    monkeypatch.setattr(settings, "GDRIVE_SA_KEY_B64", base64.b64encode(json.dumps(sa).encode()).decode())
    monkeypatch.setattr(settings, "GDRIVE_OAUTH_CLIENT_ID", "drive-client")
    monkeypatch.setattr(settings, "GDRIVE_OAUTH_CLIENT_SECRET", "drive-secret")
    fake = WriteDrive()
    monkeypatch.setattr(gd, "_transport", httpx.MockTransport(fake.handler))
    gd.reset_token()
    cm_archive._user_tokens.clear()
    cm_archive._probed.clear()
    yield fake
    gd.reset_token()
    cm_archive._user_tokens.clear()


async def _linked(db, u, fake):
    root = fake._id()
    fake.items[root] = {"name": settings.GDRIVE_ARCHIVE_ROOT_NAME, "parent": "root", "folder": True}
    link = CmDriveLink(owner_user_id=u.id, refresh_token_enc=encrypt_secret("1//refresh"), root_folder_id=root,
                       email="nathan@gmail.test")
    db.add(link)
    await db.commit()
    return link


async def _post(h, ig, data, ref, title="Clair de lune", when=None, **extra):
    r = await h.post("/api/cm/posts", json={
        "title": title, "caption": "Debussy au piano #piano", "file_name": "a.mp4", "video_size": len(data), "ref": ref,
        "targets": [{"platform": "instagram", "account_id": ig.id, "options": {},
                     "scheduled_at": when or J1_ISO}], **extra})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    await _send(h, pid, data)
    assert (await h.post(f"/api/cm/posts/{pid}/submit")).status_code == 200
    return pid


async def _file_post(db, u, ig, title, kind, files, ref, when=None, status="SCHEDULED"):
    """Publication prête, telle que la laisse l'envoi : `files` = [(contenu, type)], un seul fichier principal, ou
    les diapos d'un carrousel ; aucun pour un texte. Seule une vidéo à référence est en attente d'archivage."""
    from src.services import cm_service as cm

    def put(data, mime):
        path = cm.media_dir() / f"{uuid.uuid4().hex}.{cm_archive.media_ext(mime)}"
        path.write_bytes(data)
        return str(path)

    size = sum(len(d) for d, _ in files)
    post = CmPost(owner_user_id=u.id, user_id=u.id, title=title, caption=f"{title} #essai", kind=kind, ref=ref,
                  video_size=size, received_bytes=size, status="READY",
                  archive_state="pending" if ref and kind == "video" else None)
    if kind == "carousel":
        post.items = [{"name": f"e{i}", "size": len(d), "received": len(d), "path": put(d, m), "mime": m,
                       "duration": None} for i, (d, m) in enumerate(files)]
    elif files:
        (data, mime), = files
        post.media_path, post.mime_type = put(data, mime), mime
    db.add(post)
    await db.flush()
    db.add(CmTarget(post_id=post.id, platform="instagram", account_id=ig.id, scheduled_at=when or _J1, options={},
                    status=status))
    await db.commit()
    return post


JPG, PNG, MP3 = b"\xff\xd8\xff\xe0" + b"j" * 5000, b"\x89PNG\r\n\x1a\n" + b"p" * 7000, b"ID3" + b"m" * 9000
