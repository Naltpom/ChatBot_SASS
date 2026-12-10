"""cm.chapote.fr — Instagram : photo, carrousel et story.

Meta est simulé (httpx.MockTransport sur instagram_service) : AUCUN appel réel. Vraie base jetable (`real_db`).

Couvre : GET /config → post_kinds (session et jeton de service) ; séquence du jeton de service programmée à une
heure puis partie par dispatch_due (carrousel avec ref et refus 409 duplicate_ref, image PNG 4:5, story vidéo de
20 s, story vidéo de 70 s refusée et publication annulée) ; photo PNG convertie en JPEG avant l'envoi (image_url, légende,
collaborateurs) jusqu'à « publié » ; carrousel (éléments is_carousel_item, image et vidéo, attente de chaque
élément, conteneur CAROUSEL avec children et légende) et sa limite de 10 éléments (Threads garde 20) ; story photo
et vidéo (STORIES, sans légende), story vidéo trop longue refusée, story jamais annulée par le relevé et sans carte
de vidéo ; refus d'un compte géré par la routine, d'un Reel d'essai en photo ; création par le jeton de service ;
WebP accepté par Instagram et refusé par Threads.
"""
import io
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget, CmVideo
from src.services import cm_jobs
from src.services import cm_service as cm
from src.services import instagram_service as ig

from test_cm import IG_ID, _ig_api, _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from test_cm_meta import _follow_until_done, _threads_acc, metaenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user, mp4_bytes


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


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_announces_instagram_kinds(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        cfg = (await c.as_(u).get("/api/cm/config")).json()
        assert (await _service(c.http).get("/api/cm/config")).json()["post_kinds"] == cfg["post_kinds"]
    kinds = cfg["post_kinds"]
    assert list(kinds) == ["video", "image", "text", "carousel", "story", "audio", "poll", "long_text", "thread",
                          "document"]
    assert kinds["audio"] == ["podcast"]
    for kind in ("image", "carousel"):
        assert {"instagram", "facebook", "threads"} <= set(kinds[kind]), kinds[kind]
    assert kinds["story"] == ["instagram", "facebook"]
    assert "instagram" not in kinds["text"]
    assert cfg["instagram_carousel_max"] == 10 and cfg["instagram_image_max_bytes"] == 8 * 1024 * 1024
    assert cfg["instagram_story_max_sec"] == 60


def _at() -> tuple:
    """Heure de programmation T (demain, à la seconde) et sa forme envoyée à POST /posts."""
    when = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    return when, when.isoformat() + "Z"


async def _reload(db, tid: int) -> CmTarget:
    t = await db.get(CmTarget, tid)
    await db.refresh(t)
    return t


async def _dispatch_at_due_time(db, tid: int) -> None:
    """dispatch_due ne part qu'à T : rien avant, puis la cible ramenée à l'heure part au passage suivant."""
    await cm_jobs.dispatch_due(db)
    t = await _reload(db, tid)
    assert t.status == "SCHEDULED"
    t.scheduled_at = utcnow() - timedelta(seconds=1)
    await db.commit()
    await cm_jobs.dispatch_due(db)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_token_schedules_instagram_carousel_then_publishes_at_time(pg_session, cmenv, igenv):
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    when, at = _at()
    files = [JPEG, JPEG, mp4_bytes(10_000)]
    body = {"title": "Coulisses", "caption": "Les coulisses du concert", "kind": "carousel", "ref": "kiwi/carrousel-1",
            "targets": [{"platform": "instagram", "account": "@ghosthands.music", "scheduled_at": at}]}
    async with Client(pg_session) as c:
        h = _service(c.http)
        r = await h.post("/api/cm/posts", json={**body, "items": [{"file_name": f"e{i}", "size": len(d)}
                                                                 for i, d in enumerate(files)]})
        assert r.status_code == 200, r.text
        created = r.json()
        assert {"post_id", "part_size", "items"} <= set(created) and len(created["items"]) == 3
        pid = created["post_id"]
        for idx, data in enumerate(files):
            for i in range(0, len(data), created["part_size"]):
                rr = await h.put(f"/api/cm/posts/{pid}/items/{idx}/parts/{i // created['part_size']}",
                                 content=data[i:i + created["part_size"]])
                assert rr.status_code == 200, rr.text
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 200, r.text
        assert r.json()["item_count"] == 3
        tid = r.json()["targets"][0]["id"]
        t = await _reload(pg_session, tid)
        assert t.status == "SCHEDULED" and t.scheduled_at == when

        r = await h.post("/api/cm/posts", json={**body, "items": [{"file_name": "e0", "size": 10},
                                                                 {"file_name": "e1", "size": 10}]})
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "duplicate_ref" and r.json()["detail"]["post_id"] == pid
        assert r.json()["detail"]["message"] == "Une publication active porte déjà la référence « kiwi/carrousel-1 »."

    await _dispatch_at_due_time(pg_session, tid)
    t = await _reload(pg_session, tid)
    assert t.status == "PUBLISHING" and t.options["children"] == ["c1", "c2", "c3"] and t.ig_container_id is None
    assert all(igenv.containers[c]["is_carousel_item"] == "true" for c in ("c1", "c2", "c3"))
    assert igenv.containers["c3"]["media_type"] == "VIDEO" and "/i2/" in igenv.containers["c3"]["video_url"]
    t = await _follow_until_done(pg_session, tid)
    assert igenv.containers["c4"] == {"media_type": "CAROUSEL", "children": "c1,c2,c3",
                                      "caption": "Les coulisses du concert"}
    assert t.status == "PUBLISHED" and igenv.published == ["c4"]
    assert t.external_id == "m-c4" and t.url == "https://www.instagram.com/p/X/"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_token_schedules_instagram_png_image_published_as_jpeg(pg_session, cmenv, igenv):
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    when, at = _at()
    portrait = _image("PNG", size=(1080, 1350))
    async with Client(pg_session) as c:
        h = _service(c.http)
        pid, r = await _upload(h, {"title": "Pochette", "caption": "La pochette", "kind": "image", "ref": "kiwi/image-1",
                                   "targets": [{"platform": "instagram", "account": "@ghosthands.music",
                                                "scheduled_at": at}]}, portrait)
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
    t = await _reload(pg_session, tid)
    assert t.status == "SCHEDULED" and t.scheduled_at == when
    await _dispatch_at_due_time(pg_session, tid)
    sent = igenv.containers["c1"]
    assert "media_type" not in sent and sent["caption"] == "La pochette" and sent["image_url"].endswith(".jpg")
    post = await pg_session.get(CmPost, pid)
    await pg_session.refresh(post)
    assert post.mime_type == "image/jpeg"
    with Image.open(post.media_path) as img:
        assert img.format == "JPEG" and img.size == (1080, 1350)
    t = await _follow_until_done(pg_session, tid)
    assert t.status == "PUBLISHED" and t.external_id == "m-c1" and t.url == "https://www.instagram.com/p/X/"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_token_schedules_instagram_video_story_and_refuses_70_s(pg_session, cmenv, igenv):
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    when, at = _at()
    target = {"platform": "instagram", "account": "@ghosthands.music", "scheduled_at": at}
    async with Client(pg_session) as c:
        h = _service(c.http)
        pid, r = await _upload(h, {"title": "Backstage", "caption": "ignorée", "kind": "story", "ref": "kiwi/story-20",
                                   "targets": [target]}, mp4_bytes(20_000))
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        assert (await _reload(pg_session, tid)).scheduled_at == when

        pid_long, r = await _upload(h, {"title": "Trop long", "kind": "story", "ref": "kiwi/story-70",
                                        "targets": [target]}, mp4_bytes(70_000))
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : une story vidéo dure de 3 à 60 s."
    post = await pg_session.get(CmPost, pid_long)
    await pg_session.refresh(post)
    assert post.status == "CANCELLED"
    refused = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid_long))).scalars().all()
    assert [(x.status, x.fail_reason, x.error_message) for x in refused] == [
        ("FAILED", "invalid_video", "Instagram : une story vidéo dure de 3 à 60 s.")]

    await _dispatch_at_due_time(pg_session, tid)
    assert list(igenv.containers) == ["c1"]
    sent = igenv.containers["c1"]
    assert sent["media_type"] == "STORIES" and "/api/cm/media/" in sent["video_url"]
    assert "caption" not in sent and "image_url" not in sent
    t = await _follow_until_done(pg_session, tid)
    assert t.status == "PUBLISHED" and t.external_id == "m-c1" and t.url == "https://www.instagram.com/p/X/"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_photo_png_converted_to_jpeg_then_published(pg_session, cmenv, igenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid, r = await _upload(h, {"title": "Pochette", "caption": "La pochette #piano", "kind": "image",
                                   "targets": [_ig(acc.id, collaborators=["chapote"])]}, PNG)
        assert r.status_code == 200, r.text
        assert r.json()["kind"] == "image"
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        sent = igenv.containers["c1"]
        assert "media_type" not in sent and sent["caption"] == "La pochette #piano"
        assert sent["collaborators"] == '["chapote"]'
        assert sent["image_url"].startswith("https://cm.chapote.test/api/cm/media/") and sent["image_url"].endswith(".jpg")
        # Instagram n'accepte que le JPEG : le PNG reçu a été converti (fichier remplacé, type mis à jour).
        post = await pg_session.get(CmPost, pid)
        await pg_session.refresh(post)
        assert post.mime_type == "image/jpeg" and post.media_path.endswith(".jpg")
        c.http.cookies.clear()
        got = await c.http.get(urlparse(sent["image_url"]).path)
        assert got.status_code == 200 and got.content[:3] == b"\xff\xd8\xff"
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED" and t.external_id == "m-c1" and t.url == "https://www.instagram.com/p/X/"
        v = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "m-c1"))).scalar_one()
        assert v.target_id == tid and v.title == "La pochette #piano"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_carousel_waits_for_every_item(pg_session, cmenv, igenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    th_acc = await _threads_acc(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        # Limites : 10 éléments pour Instagram (Threads : 20), 2 au moins.
        too_many = [JPEG] * 11
        _, r = await _upload_items(h, {"title": "x", "kind": "carousel", "targets": [_ig(acc.id)]}, too_many)
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : un carrousel compte de 2 à 10 images ou vidéos."
        _, r = await _upload_items(h, {"title": "x", "kind": "carousel", "targets": [_ig(acc.id)]}, [JPEG])
        assert r.status_code == 400
        pid, r = await _upload_items(h, {"title": "x", "kind": "carousel",
                                         "targets": [{"platform": "threads", "account_id": th_acc.id}]}, too_many)
        assert r.status_code == 200, r.text

        vid = mp4_bytes(8000)
        pid, r = await _upload_items(h, {"title": "Coulisses", "caption": "Les coulisses", "kind": "carousel",
                                         "targets": [_ig(acc.id)]}, [PNG, vid, JPEG])
        assert r.status_code == 200, r.text
        assert r.json()["item_count"] == 3
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await pg_session.get(CmTarget, tid)
        await pg_session.refresh(t)
        children = t.options["children"]
        assert children == ["c1", "c2", "c3"] and t.ig_container_id is None and t.status == "PUBLISHING"
        img, video = igenv.containers["c1"], igenv.containers["c2"]
        assert img["is_carousel_item"] == "true" and "media_type" not in img and img["image_url"].endswith(".jpg")
        assert "/i0/" in img["image_url"] and "caption" not in img
        assert video["is_carousel_item"] == "true" and video["media_type"] == "VIDEO" and "/i1/" in video["video_url"]
        # Le PNG de l'élément 0 est devenu un JPEG, servi par le lien signé de l'élément.
        c.http.cookies.clear()
        got = await c.http.get(urlparse(img["image_url"]).path)
        assert got.status_code == 200 and got.content[:3] == b"\xff\xd8\xff"
        h = c.as_(u)
        # La vidéo n'est pas prête : pas encore de conteneur CAROUSEL.
        igenv.states["c2"] = ["IN_PROGRESS", "FINISHED"]
        await cm_jobs.follow_pending(pg_session)
        await pg_session.refresh(t)
        assert t.ig_container_id is None and t.status == "PUBLISHING"
        await cm_jobs.follow_pending(pg_session)
        await pg_session.refresh(t)
        assert t.ig_container_id == "c4"
        parent = igenv.containers["c4"]
        assert parent == {"media_type": "CAROUSEL", "children": "c1,c2,c3", "caption": "Les coulisses"}
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED" and t.external_id == "m-c4" and igenv.published == ["c4"]

        # Élément refusé par Instagram : la cible échoue avec un message sur le fichier (pas « la vidéo »).
        pid, r = await _upload_items(h, {"title": "y", "kind": "carousel", "targets": [_ig(acc.id)]}, [JPEG, JPEG])
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        igenv.states["c6"] = ["ERROR"]
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "FAILED" and t.error_message == ig.ERROR_MESSAGES["media_error"]
        # Nouvel essai : les éléments repartent (nouveaux conteneurs), puis le carrousel est publié.
        r = await h.post(f"/api/cm/targets/{tid}/retry")
        assert r.status_code == 200, r.text
        await cm_jobs.dispatch_target(pg_session, tid)
        await pg_session.refresh(t)
        assert t.options["children"] == ["c7", "c8"]
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED" and igenv.containers["c9"]["children"] == "c7,c8"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_story_photo_and_video(pg_session, cmenv, igenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        # Story photo : STORIES + image_url, sans légende.
        pid, r = await _upload(h, {"title": "Ce soir", "caption": "ignorée", "kind": "story",
                                   "targets": [_ig(acc.id)]}, JPEG)
        assert r.status_code == 200, r.text
        assert r.json()["kind"] == "story"
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        sent = igenv.containers["c1"]
        assert sent["media_type"] == "STORIES" and sent["image_url"].endswith(".jpg")
        assert "caption" not in sent and "video_url" not in sent
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED" and t.external_id == "m-c1"
        # Pas de carte de vidéo (24 h, sans chiffres) ; le relevé (story absente de /media) ne l'annule pas.
        assert (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "m-c1"))).first() is None
        await cm.sync_account(pg_session, "instagram", acc)
        await pg_session.refresh(t)
        assert t.status == "PUBLISHED"

        # Story vidéo de 30 s : STORIES + video_url.
        pid, r = await _upload(h, {"title": "Backstage", "kind": "story", "targets": [_ig(acc.id)]}, mp4_bytes(30_000))
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        sent = igenv.containers["c2"]
        assert sent["media_type"] == "STORIES" and "/api/cm/media/" in sent["video_url"] and "image_url" not in sent
        assert (await _follow_until_done(pg_session, tid)).status == "PUBLISHED"

        # Story vidéo de 90 s : refusée à la réception (3 à 60 s), rien n'est envoyé.
        pid, r = await _upload(h, {"title": "Trop long", "kind": "story", "targets": [_ig(acc.id)]}, mp4_bytes(90_000))
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : une story vidéo dure de 3 à 60 s."
        assert len(igenv.containers) == 2
        # Sans fichier : refusée.
        r = await h.post("/api/cm/posts", json={"title": "x", "kind": "story", "targets": [_ig(acc.id)]})
        assert r.status_code == 400 and r.json()["detail"] == "Choisissez une photo ou une vidéo."
        # Collaborateurs : pas sur une story.
        r = await h.post("/api/cm/posts", json={"title": "x", "kind": "story", "video_size": 10,
                                                "targets": [_ig(acc.id, collaborators=["chapote"])]})
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : pas de collaborateurs sur une story."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_new_kinds_refused_for_routine_and_trials(pg_session, cmenv, igenv):
    u = await _user(pg_session, "a@t.dev")
    routine = await _ig_routine(pg_session, u)
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        for kind in ("image", "story"):
            r = await h.post("/api/cm/posts", json={"title": "x", "kind": kind, "video_size": 100,
                                                    "targets": [_ig(routine.id)]})
            assert r.status_code == 400 and "pas la routine" in r.json()["detail"], r.text
        r = await h.post("/api/cm/posts", json={"title": "x", "kind": "image", "video_size": 100,
                                                "targets": [_ig(acc.id, trial="auto")]})
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : seul un Reel peut être un Reel d'essai."
        # Image trop lourde : refusée dès la création (8 Mo).
        r = await h.post("/api/cm/posts", json={"title": "x", "kind": "image", "video_size": 9 * 1024 * 1024,
                                                "targets": [_ig(acc.id)]})
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : image trop lourde (8 Mo maximum)."
        # Le Reel, lui, part toujours par la routine.
        pid, r = await _upload(h, {"title": "Reel", "targets": [_ig(routine.id)]}, mp4_bytes(30_000))
        assert r.status_code == 200, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_token_creates_story_and_webp_rules(pg_session, cmenv, igenv, metaenv):
    u = await _user(pg_session, "a@t.dev")         # personne du jeton de service (CM_SERVICE_USER_EMAIL)
    acc = await _ig_api(pg_session, u)
    th_acc = await _threads_acc(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _service(c.http)
        pid, r = await _upload(h, {"title": "Story", "kind": "story", "ref": "kiwi/story-1",
                                   "targets": [{"platform": "instagram", "account": "@ghosthands.music"}]}, WEBP)
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        sent = igenv.containers["c1"]
        assert sent["media_type"] == "STORIES" and sent["image_url"].endswith(".jpg")    # WebP -> JPEG
        # Threads ne prend pas le WebP : refusé à la réception.
        pid, r = await _upload(h, {"title": "Photo", "kind": "image",
                                   "targets": [{"platform": "threads", "account_id": th_acc.id}]}, WEBP)
        assert r.status_code == 400 and r.json()["detail"] == "Threads : image au format JPEG ou PNG seulement."
        # Une story vers Threads : nature refusée.
        r = await h.post("/api/cm/posts", json={"title": "x", "kind": "story", "video_size": 10,
                                                "targets": [{"platform": "threads", "account_id": th_acc.id}]})
        assert r.status_code == 400 and r.json()["detail"] == "Threads : impossible de publier une story."
