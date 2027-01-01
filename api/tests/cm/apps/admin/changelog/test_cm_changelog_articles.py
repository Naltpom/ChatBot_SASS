"""Nouveautés en articles : blocs, version texte, médias par format et par langue, envoi par morceaux, rappel, et ce que
le jeton de service a le droit de faire. Vraie base jetable ; fichiers dans un dossier temporaire."""
import io
import subprocess
from datetime import timedelta

import httpx
import pytest
import pytest_asyncio
from PIL import Image
from sqlalchemy import func, select, update

from helpers.cm_admin import _client, _user, db_app  # noqa: F401  (fixture)
from src.cm.apps.admin.changelog import article, media, service
from src.core.config import settings
from src.core.time import utcnow
from src.main import app
from src.models.cm_admin import CmChangelogEntry, CmChangelogMedia

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

ADMIN = "/api/cm/admin/changelog"
TOKEN = "svc-news"


@pytest_asyncio.fixture
async def boss(db_app, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "boss@t.dev")
    monkeypatch.setattr(media, "DISK_MARGIN", 0)
    user = await _user(db_app, "boss@t.dev", superadmin=True, created=service.REMIND_SINCE - timedelta(days=9))
    await db_app.commit()
    async with _client(user) as c:
        yield c


def _png(size=(32, 18)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "red").save(buf, "PNG")
    return buf.getvalue()


def _mp4(path, codec="libx264") -> bytes:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=90x160:rate=10:duration=1",
                    "-c:v", codec, "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


async def _send(c, name: str, data: bytes, step: int = 1 << 20) -> httpx.Response:
    r = await c.post(f"{ADMIN}/media", json={"filename": name, "size": len(data)})
    assert r.status_code == 201, r.text
    for at in range(0, len(data), step):
        r = await c.put(f"{ADMIN}/media/{r.json()['id']}?offset={at}", content=data[at:at + step])
        if r.status_code != 200:
            break
    return r


async def test_article_blocks_text_version_and_media_by_format_and_language(boss):
    web = (await _send(boss, "pc.png", _png())).json()
    app_fr = (await _send(boss, "tel.png", _png((18, 32)))).json()
    app_en = (await _send(boss, "phone.png", _png((18, 32)))).json()
    blocks = [
        {"type": "heading", "text": "Publier", "text_en": "Post", "color": "pink"},
        {"type": "text", "text": "En [public](#pink), **sans détour**."},
        {"type": "media", "media": {"web": web["id"], "app": app_fr["id"], "app_en": app_en["id"]}, "alt": "Capture"},
        {"type": "steps", "text": "1. Ouvrez\n\nAcceptez", "text_en": "Open\nAccept"},
        {"type": "callout", "tone": "warning", "title": "Commentaires", "text": "Restent sur TikTok."},
        {"type": "button", "label": "Mes réseaux", "href": "/comptes"},
    ]
    r = await boss.post(ADMIN, json={"title": "TikTok", "accent": "pink", "lead": "Direct", "blocks": blocks,
                                     "cover": {"web": web["id"]}, "published": True})
    assert r.status_code == 201, r.text
    assert {f["id"] for f in r.json()["files"]} == {web["id"], app_fr["id"], app_en["id"]}

    fr = (await boss.get("/api/cm/changelog?platform=app")).json()[0]
    assert fr["body"] == ("**Publier**\n\nEn public, **sans détour**.\n\n- Ouvrez\n- Acceptez\n\n**Commentaires**\n\n"
                          "Restent sur TikTok.\n\n[Mes réseaux](/comptes)")
    en = (await boss.get("/api/cm/changelog?platform=app", headers={"X-Chapote-Lang": "en"})).json()[0]
    assert en["body"].startswith("**Post**\n\nEn public") and "- Open\n- Accept" in en["body"]
    assert en["blocks"][3] == {"type": "steps", "steps": ["Open", "Accept"]}
    assert en["blocks"][2]["app"]["id"] == app_en["id"] and en["blocks"][2]["web"]["id"] == web["id"]
    assert fr["cover"]["app"]["id"] == web["id"]                        # pas de version app : celle du site
    assert (fr["blocks"][2]["app"]["width"], fr["blocks"][2]["app"]["height"]) == (18, 32)

    # Une app sans rendu des blocs renvoie la version texte : l'article reste entier.
    r = await boss.patch(f"{ADMIN}/{r.json()['id']}", json={"body": fr["body"], "body_en": None, "published": True})
    assert len(r.json()["blocks"]) == 6 and r.json()["body_en"]


async def test_article_refuses_bad_links_unknown_files_and_empty_text(boss):
    for href in ("javascript:alert(1)", "//evil.example", "http://x.fr", "/\\evil"):
        r = await boss.post(ADMIN, json={"title": "x", "blocks": [{"type": "button", "label": "y", "href": href}]})
        assert r.status_code == 422, href
    r = await boss.post(ADMIN, json={"title": "x", "body": "y", "cover": {"web": 999}})
    assert r.status_code == 400 and r.json()["detail"] == media.NOT_FOUND
    r = await boss.post(ADMIN, json={"title": "x", "blocks": [{"type": "text", "text": " "}]})
    assert r.status_code == 400 and r.json()["detail"] == "Texte obligatoire."


async def test_video_is_sent_in_chunks_checked_and_served_in_ranges(boss, tmp_path):
    data = _mp4(tmp_path / "v.mp4")
    r = await _send(boss, "clip.mp4", data, step=len(data) // 3 + 1)
    m = r.json()
    assert (m["kind"], m["width"], m["height"]) == ("video", 90, 160)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as anonymous:
        part = await anonymous.get(m["url"], headers={"Range": "bytes=0-9"})
        assert part.status_code == 206 and len(part.content) == 10 and part.headers["content-type"] == "video/mp4"
        assert (await anonymous.get(m["poster"])).headers["content-type"] == "image/jpeg"
        assert (await anonymous.get("/api/cm/changelog/media/..%2Fsecret.png")).status_code == 404
        assert (await anonymous.post(f"{ADMIN}/media", json={"filename": "a.png", "size": 3})).status_code == 401
    assert (await _send(boss, "vieux.mp4", _mp4(tmp_path / "w.mp4", "mpeg4"))).status_code == 415
    assert (await _send(boss, "page.png", b"<html></html>")).status_code == 415
    assert (await boss.put(f"{ADMIN}/media/{m['id']}?offset=0", content=b"x")).status_code == 404
    big = {"filename": "a.mp4", "size": settings.CM_NEWS_FILE_MAX_MB * media.MB + 1}
    assert (await boss.post(f"{ADMIN}/media", json=big)).status_code == 413


async def test_animated_gif_is_kept_as_gif(boss):
    buf = io.BytesIO()
    frames = [Image.new("RGB", (8, 8), c) for c in ("red", "blue")]
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:])
    assert (await _send(boss, "a.gif", buf.getvalue())).json()["kind"] == "gif"


async def test_unused_files_go_after_a_day_and_used_ones_stay(boss, db_app, tmp_path):  # noqa: F811
    kept, lost = (await _send(boss, "a.png", _png())).json(), (await _send(boss, "b.png", _png())).json()
    r = await boss.post(ADMIN, json={"title": "x", "body": "y", "cover": {"app_en": kept["id"]}})
    await db_app.execute(update(CmChangelogMedia).values(created_at=utcnow() - timedelta(days=2)))
    await db_app.commit()
    fresh = (await _send(boss, "c.png", _png())).json()
    assert [(await boss.get(f["url"])).status_code for f in (kept, lost, fresh)] == [200, 404, 200]
    await boss.delete(f"{ADMIN}/{r.json()['id']}")
    assert (await boss.get(kept["url"])).status_code == 404


async def test_reminder_gives_the_latest_entry_and_leaves_out_the_old_ones(boss, db_app):  # noqa: F811
    assert (await boss.get("/api/cm/changelog/unseen?platform=web")).json() == {"unseen": 0, "remind": 0, "latest": None}
    for title in ("Première", "Seconde"):
        await boss.post(ADMIN, json={"title": title, "title_en": f"{title} EN", "body": "…", "published": True})
    old = await boss.post(ADMIN, json={"title": "Ancienne", "body": "…", "published": True})
    await db_app.execute(update(CmChangelogEntry).where(CmChangelogEntry.id == old.json()["id"])
                         .values(published_at=service.REMIND_SINCE - timedelta(hours=1)))
    await db_app.commit()
    r = (await boss.get("/api/cm/changelog/unseen?platform=web", headers={"X-Chapote-Lang": "en"})).json()
    assert (r["unseen"], r["remind"]) == (3, 2) and r["latest"]["title"] == "Seconde EN" and r["latest"]["cover"] is None
    await boss.post("/api/cm/changelog/seen")
    assert (await boss.get("/api/cm/changelog/unseen?platform=web")).json()["latest"] is None


async def test_service_token_writes_drafts_only(boss):
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers) as c:
        assert (await c.post(ADMIN, json={"title": "x", "body": "y", "published": True})).status_code == 403
        draft = (await c.post(ADMIN, json={"title": "x", "body": "y"})).json()
        url = f"{ADMIN}/{draft['id']}"
        assert (await c.patch(url, json={"title": "z"})).json()["title"] == "z"
        assert (await _send(c, "a.png", _png())).status_code == 200
        assert (await c.patch(url, json={"published": True})).status_code == 403
        assert (await c.delete(url)).status_code == 401
        await boss.patch(url, json={"published": True})
        assert (await c.patch(url, json={"title": "volé"})).status_code == 403
        assert (await c.patch(url, json={"published": False})).status_code == 403


async def test_media_choice_prefers_the_format_over_the_language():
    slots = {"web": 1, "app": 2, "app_en": 3}
    assert [article.pick(slots, p, en) for p in ("web", "app") for en in (False, True)] == [1, 1, 2, 3]
    assert article.pick({"app_en": 3}, "web", False) == 3 and article.pick({}, "web", True) is None


async def test_a_chunk_sent_twice_is_accepted_and_a_refused_file_leaves_no_trace(boss, db_app):  # noqa: F811
    data = _png((64, 64))
    m = (await boss.post(f"{ADMIN}/media", json={"filename": "a.png", "size": len(data)})).json()
    url = f"{ADMIN}/media/{m['id']}?offset="
    for _ in range(2):
        assert (await boss.put(f"{url}0", content=data[:50])).status_code == 200
    for _ in range(2):
        r = await boss.put(f"{url}50", content=data[50:])
        assert (r.status_code, r.json()["width"]) == (200, 64)
    assert (await boss.get(r.json()["url"])).content == data
    assert (await boss.put(f"{url}0", content=b"x")).status_code == 404
    assert (await _send(boss, "page.png", b"<html></html>")).status_code == 415
    assert await db_app.scalar(select(func.count()).select_from(CmChangelogMedia)) == 1


async def test_a_photo_loses_its_metadata_and_keeps_its_orientation(boss):
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "Marque"
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "red").save(buf, "JPEG", exif=exif)
    m = (await _send(boss, "photo.jpg", buf.getvalue())).json()
    assert (m["width"], m["height"]) == (20, 40)
    with Image.open(io.BytesIO((await boss.get(m["url"])).content)) as im:
        assert im.size == (20, 40) and not im.getexif()


async def test_a_phone_jpeg_with_a_second_picture_is_a_still_image(boss):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "MPO", save_all=True, append_images=[Image.new("RGB", (8, 8), "blue")])
    m = (await _send(boss, "photo.jpg", buf.getvalue())).json()
    assert m["kind"] == "image" and m["url"].endswith(".jpg")


async def test_a_block_without_text_in_the_language_read_is_left_out():
    blocks = [{"type": "callout", "tone": "info", "text": "", "text_en": "Hi"}, {"type": "text", "text": "Bonjour"}]
    assert [b["type"] for b in article.public_blocks(blocks, False, {})] == ["text"]
    assert [b["type"] for b in article.public_blocks(blocks, True, {})] == ["callout", "text"]
