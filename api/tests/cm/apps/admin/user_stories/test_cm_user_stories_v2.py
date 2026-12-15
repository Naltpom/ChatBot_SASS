"""Chapote CM — user stories en tickets (02/12/2026) : la routine Claude crée, modifie, commente et illustre les
stories avec le jeton de service (compte superadmin seulement), l'administration a les mêmes commentaires,
fichiers et historique ; chaque changement est noté (auteur « human » ou « service ») ; fichiers vérifiés (type,
taille) et servis seulement aux superadmins, SVG jamais exécuté ; une story supprimée garde son historique.
Vraie base jetable ; fichiers dans un dossier temporaire."""
import httpx
import pytest
from sqlalchemy import func, select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.i18n import tr
from src.main import app
from src.models.cm_admin import CmUserStory, CmUserStoryComment, CmUserStoryEvent, CmUserStoryMedia
from src.models.user import User, UserApp
from src.cm.apps.admin.user_stories import service as cm_user_stories

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

SERVICE = "svc-us-token"
ROUTINE = "/api/cm/routine/user-stories"
ADMIN = "/api/cm/admin/user-stories"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32
GIF = b"GIF89a" + b"\x00" * 32
PDF = b"%PDF-1.4\n%%EOF\n"
SVG = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect/></svg>'
MMD = "graph TD\n  A[Idée] --> B[Prévue]\n".encode()


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "claude@t.dev")
    monkeypatch.setattr(settings, "CM_SERVICE_CLIENT", "claude-cloud")
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email, *, superadmin=False) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_superadmin=superadmin,
             is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if superadmin:                 # ancien superadmin = admin de chaque app (tests/app_admins.py)
        from app_admins import make_admin
        await make_admin(db, u)
    return u


def _cookie(user: User) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


def _service(token: str = SERVICE) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                             headers={"X-Chapote-App": "cm", "Authorization": f"Bearer {token}"})


async def _kinds(db, ref: int) -> list[tuple]:
    rows = (await db.execute(select(CmUserStoryEvent).where(CmUserStoryEvent.story_ref == ref)
                             .order_by(CmUserStoryEvent.id))).scalars().all()
    return [(e.kind, e.field, e.old_value, e.new_value, e.actor_kind, e.actor_client) for e in rows]


# --------------------------------------------------------------------------
# Jeton de service
# --------------------------------------------------------------------------

async def test_service_token_drives_a_ticket_with_history(env):
    db = env
    claude = await _user(db, "claude@t.dev", superadmin=True)
    await db.commit()
    async with _service() as c:
        r = await c.post(ROUTINE, json={"title": "Historique live", "story": "En tant qu'admin…", "area": " Admin ",
                                        "priority": "high"})
        assert r.status_code == 201, r.text
        sid = r.json()["id"]
        assert r.json()["status"] == "idea" and r.json()["area"] == "admin"
        r = await c.patch(f"{ROUTINE}/{sid}", json={"status": "in_progress"})
        assert r.status_code == 200 and r.json()["status"] == "in_progress"
        r = await c.patch(f"{ROUTINE}/{sid}", json={"title": "Historique en direct", "details": "## Contexte",
                                                    "priority": "low", "status": "in_progress"})
        assert r.json()["title"] == "Historique en direct"
        # Rien ne change : aucun événement.
        await c.patch(f"{ROUTINE}/{sid}", json={"priority": "low"})
        r = await c.post(f"{ROUTINE}/{sid}/comments", json={"body": "Migration **faite**.\r\nTests verts."})
        assert r.status_code == 201
        com = r.json()
        assert com["body"] == "Migration **faite**.\nTests verts."
        assert com["author"] == {"kind": "service", "client": "claude-cloud", "user_id": claude.id, "name": "Claude",
                                 "label": "Claude (jeton de service · claude-cloud)"}
        r = await c.post(f"{ROUTINE}/{sid}/media", files={"file": ("schéma flux.mmd", MMD, "text/plain")},
                         data={"caption": "Flux des états", "comment_id": str(com["id"])})
        assert r.status_code == 201, r.text
        media = r.json()
        assert media["kind"] == "mermaid" and media["comment_id"] == com["id"] and media["caption"] == "Flux des états"
        assert media["filename"] == "schéma flux.mmd" and media["url"] == f"{ROUTINE}/{sid}/media/{media['id']}"
        f = await c.get(media["url"])
        assert f.status_code == 200 and f.content == MMD
        assert f.headers["content-type"].startswith("text/plain") and f.headers["x-content-type-options"] == "nosniff"
        r = await c.get(f"{ROUTINE}/{sid}")
        d = r.json()
        assert d["title"] == "Historique en direct" and [x["id"] for x in d["comments"]] == [com["id"]]
        assert [m["id"] for m in d["media"]] == [media["id"]]
        assert [e["kind"] for e in d["history"]] == ["created", "priority", "status", "edited", "edited", "priority",
                                                    "comment", "media"]
        assert all(e["actor"]["kind"] == "service" and e["story_title"] == "Historique en direct" for e in d["history"])
        assert (await c.delete(f"{ROUTINE}/{sid}/media/{media['id']}")).json() == {"ok": True}
        assert (await c.get(media["url"])).status_code == 404
        # Fil : le plus récent d'abord ; since / after_id / story_id / limit.
        feed = (await c.get(f"{ROUTINE}/history")).json()
        assert [e["kind"] for e in feed][:2] == ["media", "media"]
        assert feed[0]["field"] == "removed" and feed[0]["old_value"] == "schéma flux.mmd"
        assert feed[1]["field"] == "added" and feed[1]["new_value"] == "schéma flux.mmd"
        assert len((await c.get(f"{ROUTINE}/history?limit=2")).json()) == 2
        after = (await c.get(f"{ROUTINE}/history?after_id={feed[2]['id']}")).json()
        assert [e["id"] for e in after] == [feed[0]["id"], feed[1]["id"]]
        since = (await c.get(f"{ROUTINE}/history", params={"since": feed[2]["created_at"]})).json()
        assert [e["id"] for e in since] == [feed[0]["id"], feed[1]["id"]]
        assert (await c.get(f"{ROUTINE}/history?since=pas-une-date")).status_code == 400
        assert (await c.get(f"{ROUTINE}/history?story_id=999")).json() == []
        # Pas de suppression de story par la routine.
        assert (await c.delete(f"{ROUTINE}/{sid}")).status_code == 405
        # Story inconnue.
        assert (await c.patch(f"{ROUTINE}/999", json={"status": "done"})).status_code == 404
        assert (await c.post(f"{ROUTINE}/999/comments", json={"body": "x"})).status_code == 404
        # Validation.
        assert (await c.patch(f"{ROUTINE}/{sid}", json={"status": "review"})).status_code == 422
        assert (await c.post(f"{ROUTINE}/{sid}/comments", json={"body": "  "})).status_code == 400
        assert (await c.post(f"{ROUTINE}/{sid}/comments", json={"body": "x" * 10001})).status_code == 422
    assert await _kinds(db, sid) == [
        ("created", None, None, "Historique live", "service", "claude-cloud"),
        ("priority", "priority", None, "high", "service", "claude-cloud"),
        ("status", "status", "idea", "in_progress", "service", "claude-cloud"),
        ("edited", "title", "Historique live", "Historique en direct", "service", "claude-cloud"),
        ("edited", "details", None, "## Contexte", "service", "claude-cloud"),
        ("priority", "priority", "high", "low", "service", "claude-cloud"),
        ("comment", "comment", None, "Migration **faite**.\nTests verts.", "service", "claude-cloud"),
        ("media", "added", None, "schéma flux.mmd", "service", "claude-cloud"),
        ("media", "removed", "schéma flux.mmd", None, "service", "claude-cloud"),
    ]


async def test_service_user_must_be_superadmin(env):
    db = env
    await _user(db, "claude@t.dev", superadmin=False)
    s = CmUserStory()
    cm_user_stories.apply(s, {"title": "T", "story": "R"})
    db.add(s)
    await db.commit()
    async with _service() as c:
        assert (await c.get(ROUTINE)).status_code == 200                      # lecture du carnet : inchangée
        for method, path, kw in (
                ("POST", ROUTINE, {"json": {"title": "x", "story": "y"}}),
                ("PATCH", f"{ROUTINE}/{s.id}", {"json": {"status": "done"}}),
                ("GET", f"{ROUTINE}/{s.id}", {}),
                ("GET", f"{ROUTINE}/history", {}),
                ("POST", f"{ROUTINE}/{s.id}/comments", {"json": {"body": "x"}}),
                ("POST", f"{ROUTINE}/{s.id}/media", {"files": {"file": ("a.png", PNG, "image/png")}}),
                ("GET", f"{ROUTINE}/{s.id}/media/1", {}),
                ("DELETE", f"{ROUTINE}/{s.id}/media/1", {})):
            r = await c.request(method, path, **kw)
            assert r.status_code == 403 and r.json()["detail"] == "Réservé aux administrateurs", path
    async with _service("faux") as c:
        assert (await c.post(ROUTINE, json={"title": "x", "story": "y"})).status_code == 401
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get(f"{ROUTINE}/history")).status_code == 401
    assert await db.scalar(select(func.count()).select_from(CmUserStoryEvent)) == 0
    assert await db.scalar(select(func.count()).select_from(CmUserStoryComment)) == 0


# --------------------------------------------------------------------------
# Administration (session superadmin)
# --------------------------------------------------------------------------

async def test_admin_cookie_paths_write_human_events(env):
    db = env
    boss = await _user(db, "boss@t.dev", superadmin=True)
    member = await _user(db, "member@t.dev")
    await db.commit()
    async with _cookie(boss) as c:
        sid = (await c.post(ADMIN, json={"title": "Export CSV", "story": "En tant que…"})).json()["id"]
        await c.patch(f"{ADMIN}/{sid}", json={"status": "planned", "area": "Planning", "story": "En tant que CM…"})
        com = (await c.post(f"{ADMIN}/{sid}/comments", json={"body": "On le fait."})).json()
        assert com["author"]["kind"] == "human" and com["author"]["label"] == "Boss"
        m = (await c.post(f"{ADMIN}/{sid}/media", files={"file": ("capture.png", PNG, "image/png")})).json()
        assert m["url"] == f"{ADMIN}/{sid}/media/{m['id']}" and m["kind"] == "image" and m["size"] == len(PNG)
        f = await c.get(m["url"])
        assert f.status_code == 200 and f.content == PNG and f.headers["content-type"] == "image/png"
        assert f.headers["content-disposition"].startswith("inline")
        d = (await c.get(f"{ADMIN}/{sid}")).json()
        assert [e["kind"] for e in d["history"]] == ["created", "edited", "edited", "status", "comment", "media"]
        assert {e["actor"]["label"] for e in d["history"]} == {"Boss"}
        feed = (await c.get(f"{ADMIN}/history")).json()
        assert feed[0]["kind"] == "media" and feed[-1]["kind"] == "created"
        assert (await c.get(f"{ADMIN}/history?story_id={sid}&limit=1")).json()[0]["id"] == feed[0]["id"]
    assert [(k, f, a) for k, f, _, _, a, _ in await _kinds(db, sid)] == [
        ("created", None, "human"), ("edited", "story", "human"), ("edited", "area", "human"),
        ("status", "status", "human"), ("comment", "comment", "human"), ("media", "added", "human")]
    assert all(cl is None for *_, cl in await _kinds(db, sid))
    # Un compte qui n'est pas superadmin ne voit ni fichiers ni historique.
    async with _cookie(member) as c:
        for path in (f"{ADMIN}/{sid}", f"{ADMIN}/history", m["url"]):
            assert (await c.get(path)).status_code == 403, path
        assert (await c.post(f"{ADMIN}/{sid}/comments", json={"body": "x"})).status_code == 403
        assert (await c.delete(m["url"])).status_code == 403
    # Une personne non connectée non plus.
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get(m["url"])).status_code == 401


async def test_both_paths_share_the_feed_with_their_actor(env):
    db = env
    boss = await _user(db, "boss@t.dev", superadmin=True)
    await _user(db, "claude@t.dev", superadmin=True)
    await db.commit()
    async with _cookie(boss) as c:
        sid = (await c.post(ADMIN, json={"title": "Kanban", "story": "En tant que…"})).json()["id"]
    async with _service() as c:
        await c.patch(f"{ROUTINE}/{sid}", json={"status": "in_progress"})
    async with _cookie(boss) as c:
        await c.patch(f"{ADMIN}/{sid}", json={"status": "done"})
        feed = (await c.get(f"{ADMIN}/history")).json()
    assert [(e["kind"], e["new_value"], e["actor"]["kind"]) for e in feed] == [
        ("status", "done", "human"), ("status", "in_progress", "service"), ("created", "Kanban", "human")]
    assert feed[1]["actor"]["label"] == "Claude (jeton de service · claude-cloud)"


# --------------------------------------------------------------------------
# Fichiers : types, taille, service privé, SVG
# --------------------------------------------------------------------------

async def test_media_types_size_and_safe_serving(env, monkeypatch):
    db = env
    await _user(db, "claude@t.dev", superadmin=True)
    await db.commit()
    async with _service() as c:
        sid = (await c.post(ROUTINE, json={"title": "Médias", "story": "En tant que…"})).json()["id"]
        other = (await c.post(ROUTINE, json={"title": "Autre", "story": "En tant que…"})).json()["id"]
        up = lambda name, data, **form: c.post(f"{ROUTINE}/{sid}/media",       # noqa: E731
                                               files={"file": (name, data, "application/octet-stream")}, data=form)
        for name, data, ctype, kind in (("a.png", PNG, "image/png", "image"), ("b.JPG", JPG, "image/jpeg", "image"),
                                        ("c.webp", WEBP, "image/webp", "image"), ("d.gif", GIF, "image/gif", "image"),
                                        ("e.pdf", PDF, "application/pdf", "pdf"),
                                        ("f.svg", SVG, "image/svg+xml", "svg"),
                                        ("g.txt", MMD, "text/plain", "mermaid")):
            r = await up(name, data)
            assert r.status_code == 201, (name, r.text)
            assert r.json()["content_type"] == ctype and r.json()["kind"] == kind, name
        # Refus : extension, contenu, vide, trop lourd, légende, commentaire d'une autre story.
        r = await up("x.exe", PNG)
        assert r.status_code == 415 and r.json()["detail"].startswith("Type de fichier refusé")
        assert (await up("x.html", b"<html></html>")).status_code == 415
        assert (await up("faux.png", b"<svg></svg>")).status_code == 415
        assert (await up("faux.pdf", PNG)).status_code == 415
        assert (await up("faux.svg", b"<html>pas de dessin</html>")).status_code == 415
        assert (await up("bin.mmd", b"\x00\x01\x02")).status_code == 415
        assert (await up("vide.png", b"")).status_code == 400
        monkeypatch.setattr(cm_user_stories, "MAX_MEDIA_BYTES", 100)
        r = await up("gros.png", PNG + b"\x00" * 200)
        assert r.status_code == 413 and r.json()["detail"] == "Fichier trop lourd (10 Mo au plus)."
        monkeypatch.setattr(cm_user_stories, "MAX_MEDIA_BYTES", 10 * 1024 * 1024)
        assert (await up("a.png", PNG, caption="x" * 501)).status_code == 400
        other_com = (await c.post(f"{ROUTINE}/{other}/comments", json={"body": "ailleurs"})).json()["id"]
        assert (await up("a.png", PNG, comment_id=str(other_com))).status_code == 404
        # Nom de fichier nettoyé (pas de chemin).
        r = await up("../../etc/passwd.png", PNG)
        assert r.status_code == 201 and r.json()["filename"] == "passwd.png"
        media = (await c.get(f"{ROUTINE}/{sid}")).json()["media"]
        svg = next(m for m in media if m["kind"] == "svg")
        f = await c.get(svg["url"])
        assert f.status_code == 200 and f.content == SVG
        assert f.headers["content-disposition"].startswith("attachment")
        assert "sandbox" in f.headers["content-security-policy"] and f.headers["x-content-type-options"] == "nosniff"
        pdf = next(m for m in media if m["kind"] == "pdf")
        assert (await c.get(pdf["url"])).headers["content-type"] == "application/pdf"
        # Un fichier d'une story n'est pas servi par une autre.
        assert (await c.get(f"{ROUTINE}/{other}/media/{svg['id']}")).status_code == 404
        assert (await c.delete(f"{ROUTINE}/{other}/media/{svg['id']}")).status_code == 404
    # Rangés dans le volume privé, sous user_stories/<story>/.
    keys = (await db.execute(select(CmUserStoryMedia.storage_key).where(CmUserStoryMedia.story_id == sid))).scalars().all()
    assert keys and all(k.startswith(f"user_stories/{sid}/") for k in keys)
    assert all((cm_user_stories.media_root() / str(sid) / k.rsplit("/", 1)[1]).is_file() for k in keys)


# --------------------------------------------------------------------------
# Suppression d'une story
# --------------------------------------------------------------------------

async def test_deleted_story_keeps_its_history(env):
    db = env
    boss = await _user(db, "boss@t.dev", superadmin=True)
    await _user(db, "claude@t.dev", superadmin=True)
    await db.commit()
    async with _service() as c:
        sid = (await c.post(ROUTINE, json={"title": "À jeter", "story": "En tant que…"})).json()["id"]
        await c.post(f"{ROUTINE}/{sid}/comments", json={"body": "Note"})
        await c.post(f"{ROUTINE}/{sid}/media", files={"file": ("a.png", PNG, "image/png")})
    folder = cm_user_stories.media_root() / str(sid)
    assert folder.is_dir()
    async with _cookie(boss) as c:
        assert (await c.delete(f"{ADMIN}/{sid}")).json() == {"ok": True}
        feed = (await c.get(f"{ADMIN}/history?story_id={sid}")).json()
        assert (await c.get(f"{ADMIN}/{sid}")).status_code == 404
    assert [e["kind"] for e in feed] == ["deleted", "media", "comment", "created"]
    assert feed[0]["old_value"] == "À jeter" and feed[0]["actor"]["kind"] == "human"
    assert all(e["story_id"] is None and e["story_ref"] == sid and e["story_title"] == "À jeter" for e in feed)
    assert not folder.exists()
    assert await db.scalar(select(func.count()).select_from(CmUserStoryComment)) == 0
    assert await db.scalar(select(func.count()).select_from(CmUserStoryMedia)) == 0


# --------------------------------------------------------------------------
# Suivi du fil : pages dans l'ordre, création avec état/priorité, place des fichiers, commit raté
# --------------------------------------------------------------------------

async def test_following_the_feed_pages_forward_without_gaps(env):
    """after_id / since rendent les `limit` PREMIERS après le curseur : un client revenu après une pause enchaîne les
    pages sans rien sauter (avant : les `limit` plus récents, les autres perdus)."""
    db = env
    await _user(db, "claude@t.dev", superadmin=True)
    await db.commit()
    async with _service() as c:
        sid = (await c.post(ROUTINE, json={"title": "Suivi", "story": "En tant que…"})).json()["id"]
        cursor = (await c.get(f"{ROUTINE}/history")).json()[0]["id"]
        for i in range(7):
            await c.post(f"{ROUTINE}/{sid}/comments", json={"body": f"n{i}"})
        all_ids = [e["id"] for e in (await c.get(f"{ROUTINE}/history?after_id={cursor}")).json()]
        assert len(all_ids) == 7 and all_ids == sorted(all_ids, reverse=True)
        page = (await c.get(f"{ROUTINE}/history?after_id={cursor}&limit=3")).json()
        assert [e["new_value"] for e in page] == ["n2", "n1", "n0"]          # les 3 premiers, rendus récents d'abord
        got, after = [], cursor
        while True:
            page = (await c.get(f"{ROUTINE}/history?after_id={after}&limit=3")).json()
            got += [e["id"] for e in page]
            if len(page) < 3:
                break
            after = max(e["id"] for e in page)
        assert sorted(got) == sorted(all_ids) and len(got) == len(set(got))
        # Recouvrement : relire quelques numéros déjà reçus ne fait que des doublons (écartés par id).
        over = (await c.get(f"{ROUTINE}/history?after_id={max(all_ids) - 2}")).json()
        assert {e["id"] for e in over} <= set(all_ids)
        # since : même règle (les premiers après la date).
        first = (await c.get(f"{ROUTINE}/history?story_id={sid}")).json()[-1]
        page = (await c.get(f"{ROUTINE}/history", params={"since": first["created_at"], "limit": 2})).json()
        assert [e["new_value"] for e in page] == ["n1", "n0"]
        # Sans curseur et avec before_id : les plus récents.
        assert [e["new_value"] for e in (await c.get(f"{ROUTINE}/history?limit=2")).json()] == ["n6", "n5"]
        page = (await c.get(f"{ROUTINE}/history?before_id={max(all_ids)}&limit=2")).json()
        assert [e["new_value"] for e in page] == ["n5", "n4"]


async def test_initial_status_and_priority_are_in_history(env):
    db = env
    boss = await _user(db, "boss@t.dev", superadmin=True)
    await _user(db, "claude@t.dev", superadmin=True)
    await db.commit()
    async with _service() as c:
        sid = (await c.post(ROUTINE, json={"title": "Prévue", "story": "En tant que…", "status": "planned",
                                           "priority": "high"})).json()["id"]
    async with _cookie(boss) as c:
        plain = (await c.post(ADMIN, json={"title": "Simple", "story": "En tant que…"})).json()["id"]
        low = (await c.post(ADMIN, json={"title": "Basse", "story": "En tant que…", "status": "idea",
                                         "priority": "low"})).json()["id"]
    assert await _kinds(db, sid) == [
        ("created", None, None, "Prévue", "service", "claude-cloud"),
        ("status", "status", None, "planned", "service", "claude-cloud"),
        ("priority", "priority", None, "high", "service", "claude-cloud"),
    ]
    assert [k[0] for k in await _kinds(db, plain)] == ["created"]
    assert await _kinds(db, low) == [("created", None, None, "Basse", "human", None),
                                     ("priority", "priority", None, "low", "human", None)]


async def test_media_quota_disk_guard_and_failed_commit(env, monkeypatch):
    db = env
    await _user(db, "claude@t.dev", superadmin=True)
    await db.commit()
    big = PNG + b"\x00" * (700 * 1024)
    async with _service() as c:
        sid = (await c.post(ROUTINE, json={"title": "Place", "story": "En tant que…"})).json()["id"]
        up = lambda data: c.post(f"{ROUTINE}/{sid}/media", files={"file": ("a.png", data, "image/png")})  # noqa: E731
        monkeypatch.setattr(settings, "CM_STORY_MEDIA_MAX_MB", 1)
        assert (await up(big)).status_code == 201
        r = await up(big)                                  # 1,4 Mo > 1 Mo de réserve
        assert r.status_code == 507 and r.json()["detail"] == cm_user_stories.MEDIA_FULL
        assert len(list((cm_user_stories.media_root() / str(sid)).iterdir())) == 1
        monkeypatch.setattr(settings, "CM_STORY_MEDIA_MAX_MB", 1024)
        assert (await up(big)).status_code == 201
        # Disque presque plein (marge des vidéos) : 503, rien d'écrit.
        from collections import namedtuple
        usage = namedtuple("usage", "total used free")
        real_usage = cm_user_stories.shutil.disk_usage
        monkeypatch.setattr(cm_user_stories.shutil, "disk_usage", lambda p: usage(10, 10, 0))
        r = await up(PNG)
        assert r.status_code == 503
        monkeypatch.setattr(cm_user_stories.shutil, "disk_usage", real_usage)
    assert await cm_user_stories.used_bytes(db) == 2 * len(big)
    assert len(list((cm_user_stories.media_root() / str(sid)).iterdir())) == 2
    # Commit raté : le fichier écrit est effacé (pas d'orphelin).
    s = await cm_user_stories.get_story(db, sid)
    m = await cm_user_stories.add_media(db, s, "orphelin.png", PNG, cm_user_stories.Actor(None, "service", "t"))
    path = cm_user_stories.media_root() / str(sid) / m.storage_key.rsplit("/", 1)[1]
    assert path.is_file()

    async def boom():
        raise RuntimeError("commit perdu")

    real_commit = db.commit
    monkeypatch.setattr(db, "commit", boom)
    with pytest.raises(RuntimeError):
        await cm_user_stories.commit_media(db, m)
    assert not path.exists()
    monkeypatch.setattr(db, "commit", real_commit)
    await db.rollback()


def test_new_strings_are_translated():
    for fr in (cm_user_stories.TOO_BIG, cm_user_stories.BAD_TYPE, cm_user_stories.BAD_CONTENT,
               cm_user_stories.COMMENT_NOT_FOUND, cm_user_stories.MEDIA_NOT_FOUND, cm_user_stories.EMPTY_FILE,
               cm_user_stories.MEDIA_FULL, cm_user_stories.DISK_FULL,
               "Commentaire obligatoire.", "Commentaire trop long.", "Légende trop longue.", "Personne supprimée"):
        assert tr(fr, "en") != fr, fr
    assert tr("Claude (jeton de service · claude-cloud)", "en") == "Claude (service token · claude-cloud)"
