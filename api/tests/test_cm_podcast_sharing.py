"""Émission de podcast partagée par un groupe : mêmes règles que les autres comptes (visible dans le tiroir de son
propriétaire pour les membres du groupe, publiable et modifiable avec « Peut publier », en lecture avec « Lecture
seule », introuvable pour un membre d'un autre groupe). Vraie base jetable, vrai ffmpeg."""
import shutil
import subprocess
import uuid
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.main import app
from src.core.time import utcnow
from src.models.cm import CmGroupShare, CmTarget, InstagramAccount
from src.models.cm_podcast import AUDIO_ERROR, CmPodcastEpisode
from src.models.user import User, UserApp
from src.services import cm_jobs
from src.services import cm_podcast as pod
from src.services import cm_service as cm

SERVICE = "svc-podcast-sharing-token"
SHOW = {"title": "Contes d'automne", "description": "Les contes de Grimm, lus en entier.", "author": "Chapote",
        "owner_email": "podcast@chapote.test", "categories": [["Kids & Family", "Stories for Kids"]]}

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio,
              pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")]


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "owner@t.dev")
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    monkeypatch.setattr(cm, "PART_SIZE", 256 * 1024)
    started: list[int] = []
    launched: list[int] = []
    monkeypatch.setattr(pod, "start_processing", lambda eid: started.append(eid))
    monkeypatch.setattr(cm_jobs, "launch", lambda tid: launched.append(tid))
    yield pg_session, started, launched
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email) -> int:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    uid = u.id
    db.add(UserApp(user_id=uid, app="cm"))
    await db.commit()
    return uid


def _client(user: int | None = None, *, token: str | None = None, ua: str | None = None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": "cm"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if ua:
        headers["User-Agent"] = ua
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user))
    return c


def _video(tmp: Path, name: str, *, sound=True, seconds=3) -> bytes:
    out = tmp / name
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=black:s=320x240:d={seconds}"]
    if sound:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac"]
    subprocess.run(cmd + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", "-movflags", "+faststart", str(out)],
                   check=True)
    return out.read_bytes()


async def _show(owner: int, data: dict) -> dict:
    r = await _client(owner).post("/api/cm/podcasts", json=data)
    assert r.status_code == 201, r.text
    return r.json()


async def _post(c: httpx.AsyncClient, data: bytes, targets: list, **fields) -> dict:
    r = await c.post("/api/cm/posts", json={"title": "Le roi grenouille", "caption": "Un conte de Grimm.",
                                            "file_name": "v.mp4", "video_size": len(data), "targets": targets, **fields})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    for i in range(r.json()["part_count"]):
        part = data[i * cm.PART_SIZE:(i + 1) * cm.PART_SIZE]
        assert (await c.put(f"/api/cm/posts/{pid}/parts/{i}", content=part)).status_code == 200
    r = await c.post(f"/api/cm/posts/{pid}/submit")
    assert r.status_code == 200, r.text
    return r.json()


async def _shared(db, owner: int, show_id: int, email: str, role: str, name: str) -> tuple[int, int]:
    """Groupe du propriétaire qui contient l'émission, partagé (accepté) avec `email` ; rend (membre, tiroir)."""
    r = await _client(owner).post("/api/cm/groups", json={"name": name, "accounts": [
        {"platform": "podcast", "account_id": show_id}]})
    assert r.status_code == 200, r.text
    member = await _user(db, email)
    db.add(CmGroupShare(group_id=r.json()["id"], email=email, user_id=member, role=role, status="accepted"))
    await db.commit()
    return member, -owner


def _image() -> bytes:
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (1400, 1400), (200, 120, 40)).save(buf, "JPEG")
    return buf.getvalue()


async def _episode(db, show_id: int, **fields) -> int:
    """Épisode déjà dans l'émission (sans cible : relançable par retry-audio)."""
    ep = CmPodcastEpisode(show_id=show_id, guid=str(uuid.uuid4()),
                          title="Le roi grenouille", description="Un conte de Grimm.", **fields)
    db.add(ep)
    await db.commit()
    return ep.id


async def _podcast_ids(c: httpx.AsyncClient, org_id: int) -> tuple[set, set]:
    accounts = (await c.get(f"/api/cm/accounts?org_id={org_id}")).json()
    shows = (await c.get(f"/api/cm/podcasts?org_id={org_id}")).json()
    return {a["id"] for a in accounts if a["platform"] == "podcast"}, {s["id"] for s in shows}


def _new_post(data: bytes, show_id: int, drawer: int) -> dict:
    return {"title": "Le roi grenouille", "caption": "", "file_name": "v.mp4", "video_size": len(data),
            "org_id": drawer, "targets": [{"platform": "podcast", "account_id": show_id}]}


async def test_show_in_shared_group_visible_and_publishable_by_editor(env, tmp_path):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner, SHOW)
    editor, drawer = await _shared(db, owner, show["id"], "editor@t.dev", "editor", "Contes")
    c = _client(editor)
    assert await _podcast_ids(c, drawer) == ({show["id"]}, {show["id"]})
    r = await c.get(f"/api/cm/podcasts/{show['id']}")
    assert r.status_code == 200 and (r.json()["can_edit"], r.json()["can_manage"]) == (True, False)
    out = await _post(c, _video(tmp_path, "v.mp4"), [{"platform": "podcast", "account_id": show["id"]}], org_id=drawer)
    t = (await db.execute(select(CmTarget).where(CmTarget.post_id == out["id"]))).scalar_one()
    assert (t.platform, t.account_id) == ("podcast", show["id"])
    assert (await c.delete(f"/api/cm/podcast/accounts/{show['id']}?org_id={drawer}")).status_code == 403
    eid = await _episode(db, show["id"])
    r = await c.patch(f"/api/cm/podcasts/episodes/{eid}", json={"title": "Le roi grenouille (version longue)"})
    assert r.status_code == 200 and r.json()["title"] == "Le roi grenouille (version longue)"
    assert (await c.delete(f"/api/cm/podcasts/episodes/{eid}")).status_code == 200


async def test_show_settings_are_for_the_owner_only(env):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner, SHOW)
    editor, _drawer = await _shared(db, owner, show["id"], "editor@t.dev", "editor", "Contes")
    c = _client(editor)
    for change in ({"owner_email": "moi@t.dev"}, {"slug": "mes-contes"}, {"title": "Mes contes"},
                   {"listings": {"spotify": "https://open.spotify.com/show/x"}}):
        r = await c.patch(f"/api/cm/podcasts/{show['id']}", json=change)
        assert r.status_code == 403 and "propriétaire" in r.json()["detail"], change
    assert (await c.put(f"/api/cm/podcasts/{show['id']}/image", content=_image())).status_code == 403
    assert (await c.delete(f"/api/cm/podcasts/{show['id']}")).status_code == 403
    assert (await c.get(f"/api/cm/podcasts/{show['id']}")).json()["can_manage"] is False
    site = _client(owner)
    got = (await site.get(f"/api/cm/podcasts/{show['id']}")).json()
    assert (got["owner_email"], got["slug"], got["title"]) == (SHOW["owner_email"], "contes-d-automne", SHOW["title"])
    assert (got["can_edit"], got["can_manage"]) == (True, True)
    r = await site.patch(f"/api/cm/podcasts/{show['id']}", json={"owner_email": "contes@chapote.test", "slug": "contes"})
    assert r.status_code == 200 and (r.json()["owner_email"], r.json()["slug"]) == ("contes@chapote.test", "contes")
    assert (await site.put(f"/api/cm/podcasts/{show['id']}/image", content=_image())).status_code == 200


async def test_show_is_created_in_own_drawer_only(env):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner, SHOW)
    editor, drawer = await _shared(db, owner, show["id"], "editor@t.dev", "editor", "Contes")
    r = await _client(editor).post("/api/cm/podcasts", json={**SHOW, "title": "Autre", "org_id": drawer})
    assert r.status_code == 403 and r.json()["detail"] == "Créez l'émission dans votre propre espace."
    r = await _client(owner).post("/api/cm/podcasts?scope=all", json={**SHOW, "title": "Autre"})
    assert r.status_code == 403 and r.json()["detail"] == "Créez l'émission dans votre propre espace."
    assert [s["id"] for s in (await _client(owner).get("/api/cm/podcasts")).json()] == [show["id"]]


async def test_viewer_cannot_publish_or_edit(env, tmp_path):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner, SHOW)
    viewer, drawer = await _shared(db, owner, show["id"], "viewer@t.dev", "viewer", "Contes")
    c = _client(viewer)
    assert await _podcast_ids(c, drawer) == ({show["id"]}, {show["id"]})
    r = await c.get(f"/api/cm/podcasts/{show['id']}")
    assert r.status_code == 200 and (r.json()["can_edit"], r.json()["can_manage"]) == (False, False)
    assert (await c.patch(f"/api/cm/podcasts/{show['id']}", json={"description": "x"})).status_code == 403
    assert (await c.put(f"/api/cm/podcasts/{show['id']}/image", content=_image())).status_code == 403
    eid = await _episode(db, show["id"], audio_state=AUDIO_ERROR)
    assert (await c.patch(f"/api/cm/podcasts/episodes/{eid}", json={"title": "x"})).status_code == 403
    assert (await c.delete(f"/api/cm/podcasts/episodes/{eid}")).status_code == 403
    assert (await c.post(f"/api/cm/podcasts/episodes/{eid}/retry-audio")).status_code == 403
    assert (await db.get(CmPodcastEpisode, eid)).deleted_at is None
    r = await c.post("/api/cm/posts", json=_new_post(_video(tmp_path, "v.mp4"), show["id"], drawer))
    assert r.status_code == 403 and "Lecture seule" in r.json()["detail"]
    assert (await db.execute(select(CmTarget))).scalars().all() == []


async def test_member_outside_group_gets_404(env, tmp_path):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner, SHOW)
    other = await _show(owner, {**SHOW, "title": "Fables de la Fontaine"})
    member, drawer = await _shared(db, owner, other["id"], "member@t.dev", "editor", "Fables")
    await _post(_client(owner), _video(tmp_path, "v.mp4"), [{"platform": "podcast", "account_id": show["id"]}])
    c = _client(member)
    assert await _podcast_ids(c, drawer) == ({other["id"]}, {other["id"]})
    assert (await c.get(f"/api/cm/podcasts/{show['id']}")).status_code == 404
    assert (await c.patch(f"/api/cm/podcasts/{show['id']}", json={"description": "x"})).status_code == 404
    assert (await c.get(f"/api/cm/podcasts/{show['id']}/episodes")).status_code == 404
    assert (await c.delete(f"/api/cm/podcast/accounts/{show['id']}?org_id={drawer}")).status_code == 404
    assert (await c.get(f"/api/cm/posts?org_id={drawer}")).json() == []
    r = await c.post("/api/cm/posts", json=_new_post(_video(tmp_path, "w.mp4"), show["id"], drawer))
    assert r.status_code == 404 and r.json()["detail"] == "Émission introuvable."
    assert len((await db.execute(select(CmTarget))).scalars().all()) == 1


async def test_can_reconnect_show_is_for_the_owner_only(env):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner, SHOW)
    admin, drawer = await _shared(db, owner, show["id"], "admin@t.dev", "admin", "Contes")
    assert (await _client(owner).delete(f"/api/cm/podcast/accounts/{show['id']}")).status_code == 200
    for user, org, expected in ((admin, drawer, False), (owner, None, True)):
        query = f"?disconnected=1&org_id={org}" if org is not None else "?disconnected=1"
        rows = (await _client(user).get(f"/api/cm/accounts{query}")).json()
        row = next(r for r in rows if r["platform"] == "podcast" and r["id"] == show["id"])
        assert row["can_reconnect"] is expected, user
        r = await _client(user).post(f"/api/cm/podcast/accounts/{show['id']}/reconnect"
                                     + (f"?org_id={org}" if org is not None else ""))
        assert (r.status_code == 200) is expected, r.text


async def test_disconnected_accounts_in_combined_scope(env):
    db, _started, _launched = env
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner, SHOW)
    member, _drawer = await _shared(db, owner, show["id"], "editor@t.dev", "editor", "Contes")
    other = await _user(db, "other@t.dev")
    gone = {}
    for uid, name in ((owner, "owner_ig"), (member, "member_ig"), (other, "other_ig")):
        acc = InstagramAccount(owner_user_id=uid, mode="api", ig_user_id=f"ig-{name}", username=name, revoked_at=utcnow())
        db.add(acc)
        await db.flush()
        gone[name] = acc.id
    await db.commit()
    assert (await _client(owner).delete(f"/api/cm/podcast/accounts/{show['id']}")).status_code == 200

    async def disconnected(user: int, query: str) -> set:
        rows = (await _client(user).get(f"/api/cm/accounts?{query}")).json()
        return {(r["platform"], r["id"]) for r in rows if r["status"] == "disconnected"}

    # Le compte Instagram du propriétaire, hors du groupe partagé, ne se voit pas chez le membre ; celui d'une autre
    # personne, nulle part.
    assert await disconnected(owner, "scope=all&disconnected=1") == {("instagram", gone["owner_ig"]), ("podcast", show["id"])}
    assert await disconnected(member, "scope=all&disconnected=1") == {("instagram", gone["member_ig"]), ("podcast", show["id"])}
    assert await disconnected(member, f"scope=user:{owner}&disconnected=1") == {("podcast", show["id"])}
    assert await disconnected(member, "scope=all") == set()
