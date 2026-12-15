"""cm.chapote.fr : stockage du tiroir (chapote, Drive pour qui en a relié un), quota et espace libre du Drive, réglages,
conservation (corbeille du Drive après publication, fichiers de chaque nature), alertes 90 % / 100 % et notification
« storage »."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmDriveLink, CmPost, CmTarget
from src.services import instagram_service
from src.cm.apps.content.archive import service as cm_archive
from src.cm.core import push as cm_push
from src.cm.core import storage as cm_storage

from helpers.cm import _ig_routine, _send, cmenv  # noqa: F401  (fixture)
from helpers.cm_archive import JPG, MP3, PNG, _file_post, _linked, _post, wdrive  # noqa: F401  (fixture)
from helpers.cm_mobile import _device
from helpers.tiktok import Client, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)

GB = 1024 ** 3


@pytest.fixture
def big_uploads(monkeypatch):
    monkeypatch.setattr(settings, "CM_MAX_UPLOAD_MB", 4096)
    monkeypatch.setattr(instagram_service, "MAX_VIDEO_SIZE", 4 * GB)


def _ig(ig, later):
    return [{"platform": "instagram", "account_id": ig.id, "options": {}, "scheduled_at": later}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drive_is_optional_and_never_blocks(pg_session, cmenv, wdrive, tiktok, big_uploads):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    async with Client(pg_session) as c:
        h = c.as_(u)
        # Sans Drive : la publication se crée, le stockage est celui de Chapote.
        r = await h.post("/api/cm/posts", json={"title": "x", "video_size": 100, "targets": _ig(ig, later)})
        assert r.status_code == 200, r.text
        sp = (await h.get("/api/cm/spaces")).json()[0]["storage"]
        assert (sp["provider"], sp["state"], sp["unlimited"], sp["quota_bytes"], sp["drive_available"], sp["count"]) == \
            ("chapote", "ok", True, None, False, 0)
        await _linked(pg_session, u, wdrive)
        st = (await h.get("/api/cm/drive/storage")).json()
        assert st["connected"] and st["provider"] == "drive" and st["drive_available"] and st["state"] == "ok"
        assert st["drive_state"] == "ok" and st["drive_free_bytes"] == 14 * GB and st["retention"] == "keep"
        # Quota réservé à Chapote, borné par l'espace libre du Drive.
        assert (await h.put("/api/cm/drive/storage", json={"quota_gb": 200, "retention": "keep"})).status_code == 400
        assert (await h.put("/api/cm/drive/storage", json={"quota_gb": 1, "retention": "delete_after_days"})).status_code == 400
        r = await h.put("/api/cm/drive/storage", json={"quota_gb": 1, "retention": "delete_after_days", "delete_after_days": 7})
        assert r.status_code == 200 and r.json()["quota_gb"] == 1 and r.json()["delete_after_days"] == 7
        # Vidéo plus grosse que la place restante du Drive : elle va dans le stockage Chapote quand même.
        r = await h.post("/api/cm/posts", json={"title": "x", "video_size": 2 * GB, "targets": _ig(ig, later)})
        assert r.status_code == 200, r.text
        # Drive presque plein : signalé à part, la publication passe.
        await h.put("/api/cm/drive/storage", json={"quota_gb": None, "retention": "keep"})
        wdrive.quota = {"limit": 15 * GB, "usage": 15 * GB - 500}
        link = (await pg_session.execute(select(CmDriveLink))).scalar_one()
        link.drive_checked_at = None
        await pg_session.commit()
        r = await h.post("/api/cm/posts", json={"title": "x", "video_size": 1000, "targets": _ig(ig, later)})
        assert r.status_code == 200, r.text
        st = (await h.get("/api/cm/drive/storage")).json()
        assert (st["state"], st["drive_state"], st["drive_free_bytes"]) == ("ok", "almost_full", 500)
        assert (await h.get("/api/cm/spaces")).json()[0]["storage"]["drive_state"] == "almost_full"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retention_alerts_and_push(pg_session, cmenv, wdrive, tiktok, big_uploads):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    link = await _linked(pg_session, u, wdrive)
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _post(h, ig, data, "kiwi/s1", title="Conservée")
        await cm_archive.sync_due(pg_session)
        assert (await h.get("/api/cm/drive/storage")).json()["drive_used_bytes"] >= len(data)
        post = await pg_session.get(CmPost, pid)
        video_id = post.archive["video_id"]
        # « keep » : rien n'est supprimé même publiée.
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        t.status, t.published_at = "PUBLISHED", utcnow()
        await pg_session.commit()
        await cm_storage.purge_due(pg_session)
        assert wdrive.trashed == []
        # « supprimer après publication » : vidéo, couverture et légende de cm à la corbeille ; infos.json reste.
        await h.put("/api/cm/drive/storage", json={"retention": "delete_after_publish"})
        await cm_storage.purge_due(pg_session)
        await pg_session.refresh(post)
        assert video_id in [f for f, _ in wdrive.trashed] and post.archive["purged_at"] and post.archive["bytes"] == 0
        assert "video_id" not in post.archive and post.archive.get("infos_id")
        assert (await h.get("/api/cm/drive/storage")).json()["drive_used_bytes"] == 0
        # Une mise à jour ensuite ne renvoie pas la vidéo.
        n = len(wdrive.items)
        t.updated_at = utcnow() + timedelta(seconds=5)
        await pg_session.commit()
        await cm_archive.sync_due(pg_session)
        await pg_session.refresh(post)
        assert post.archive_state == "ok" and len(wdrive.items) == n
        # Alertes : 90 % puis 100 %, une notification « storage » par passage de seuil.
        dev = await _device(pg_session, u, "ExponentPushToken[aaaaaaaaaaaa]")
        await pg_session.commit()
        for usage, state in ((14 * GB, "almost_full"), (15 * GB, "full")):
            wdrive.quota = {"limit": 15 * GB, "usage": usage}
            await pg_session.refresh(link)
            link.drive_checked_at = None
            await pg_session.commit()
            await cm_storage.alerts(pg_session)
            await pg_session.refresh(link)
            assert link.storage_alert == state
            msgs = [m for m in await cm_push.collect(pg_session) if m["data"].get("type") == "storage"]
            assert len(msgs) == 1 and msgs[0]["to"] == dev.push_token and msgs[0]["data"]["state"] == state
            assert [m for m in await cm_push.collect(pg_session) if m["data"].get("type") == "storage"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_several_storages_assign_and_fill(pg_session, cmenv, wdrive, tiktok, big_uploads):
    u = await _user(pg_session, "a@t.dev")
    kiwi = await _ig_routine(pg_session, owner=u, username="kiwi.signal")
    neuron = await _ig_routine(pg_session, owner=u, username="easy.neuron")
    await pg_session.commit()
    first = await _linked(pg_session, u, wdrive)
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        # 2e stockage : un dossier « Kiwi » dans le même Drive, attribué au compte kiwi.
        r = await h.post("/api/cm/drive/storages", json={"from_id": first.id, "name": "Kiwi"})
        assert r.status_code == 200 and len(r.json()["storages"]) == 2
        second = r.json()["storages"][1]
        assert second["name"] == "Kiwi" and f"{settings.GDRIVE_ARCHIVE_ROOT_NAME} — Kiwi/" in wdrive.tree()
        r = await h.patch(f"/api/cm/drive/storages/{second['id']}",
                          json={"assign": {"accounts": [["instagram", kiwi.id]]}, "set_assign": True})
        assert r.json()["storages"][1]["assign"] == {"accounts": [["instagram", kiwi.id]], "groups": []}
        p1 = await _post(h, kiwi, data, "kiwi/m1", title="Pour Kiwi")
        p2 = await _post(h, neuron, data, "easy-neuron/m2", title="Pour Neuron")
        await cm_archive.sync_due(pg_session)
        tree = wdrive.tree()
        assert any(x.startswith(f"{settings.GDRIVE_ARCHIVE_ROOT_NAME} — Kiwi/kiwi/") and x.endswith("Pour Kiwi.mp4") for x in tree)
        assert any(x.startswith(f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/easy-neuron/") and x.endswith("Pour Neuron.mp4") for x in tree)
        st = (await h.get("/api/cm/drive/storages")).json()
        assert all(s["used_bytes"] >= len(data) for s in st["storages"]) and st["drive_used_bytes"] >= 2 * len(data)
        # « Dans l'ordre » : stockage non attribué plein → le suivant non attribué prend le relais.
        r = await h.post("/api/cm/drive/storages", json={"from_id": first.id, "name": "Débordement"})
        third = r.json()["storages"][2]
        await h.patch(f"/api/cm/drive/storages/{first.id}", json={"quota_gb": 1})
        await pg_session.refresh(first)
        link, _ = await cm_storage.pick_link(pg_session, None, u.id, [("instagram", neuron.id)], 2 * GB)
        assert link.id == third["id"]
        # Retirer un dossier ne révoque pas l'accès Google tant qu'un autre stockage l'utilise.
        assert (await h.delete(f"/api/cm/drive/storages/{third['id']}")).status_code == 200
        assert wdrive.revoked == [] and len((await h.get("/api/cm/drive/storages")).json()["storages"]) == 2
        assert (await h.get("/api/cm/spaces")).json()[0]["storage"]["count"] == 2
        for pid in (p1, p2):
            assert (await pg_session.get(CmPost, pid)).archive.get("link_id")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_alerts_emit_almost_full_once_per_threshold(pg_session, cmenv, wdrive, big_uploads):
    from src.models.cm_events import CmEvent
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    link = await _linked(pg_session, u, wdrive)
    link_id = link.id

    async def run(usage):
        wdrive.quota = {"limit": 15 * GB, "usage": usage}
        await pg_session.refresh(link)
        link.drive_checked_at = None
        await pg_session.commit()
        await cm_storage.alerts(pg_session)
        rows = (await pg_session.execute(select(CmEvent).order_by(CmEvent.id))).scalars().all()
        return [(e.key, e.subject_kind, e.subject_id, e.owner_user_id, e.data, e.dedup) for e in rows]

    first = [("storage.drive.almost_full", "drive", link_id, u.id, {"state": "almost_full"}, f"drive:{link_id}:1")]
    assert await run(14 * GB) == first
    assert await run(14 * GB) == first
    assert (await run(15 * GB))[1:] == [("storage.drive.almost_full", "drive", link_id, u.id, {"state": "full"},
                                         f"drive:{link_id}:2")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_alerts_emit_again_after_going_back_under_the_threshold(pg_session, cmenv, wdrive, big_uploads):
    from src.models.cm_events import CmEvent
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    link = await _linked(pg_session, u, wdrive)
    link_id = link.id

    async def run(usage):
        wdrive.quota = {"limit": 15 * GB, "usage": usage}
        await pg_session.refresh(link)
        link.drive_checked_at = None
        await pg_session.commit()
        await cm_storage.alerts(pg_session)
        rows = (await pg_session.execute(select(CmEvent).order_by(CmEvent.id))).scalars().all()
        return [(e.data["state"], e.dedup) for e in rows]

    assert await run(14 * GB) == [("almost_full", f"drive:{link_id}:1")]
    assert await run(1 * GB) == [("almost_full", f"drive:{link_id}:1")]
    assert await run(14 * GB) == [("almost_full", f"drive:{link_id}:1"), ("almost_full", f"drive:{link_id}:2")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_retention_trashes_images_slides_and_sound(pg_session, cmenv, wdrive, tiktok, big_uploads):
    """« Supprimer après publication » : image, chaque diapo et son à la corbeille comme la vidéo ; infos.json
    reste, les octets repassent à 0 et une mise à jour ensuite ne renvoie rien."""
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    link = await _linked(pg_session, u, wdrive)
    posts = [await _file_post(pg_session, u, ig, "Pochette", "image", [(JPG, "image/jpeg")], "kiwi/i1"),
             await _file_post(pg_session, u, ig, "Album", "carousel",
                              [(JPG, "image/jpeg"), (PNG, "image/png"), (mp4_bytes(30_000), "video/mp4")], "kiwi/c1"),
             await _file_post(pg_session, u, ig, "Conte", "audio", [(MP3, "audio/mpeg")], "kiwi/a1"),
             await _file_post(pg_session, u, ig, "Clip", "video", [(mp4_bytes(30_000), "video/mp4")], "kiwi/v1")]
    await cm_archive.sync_due(pg_session)
    files = []
    for post in posts:
        await pg_session.refresh(post)
        assert post.archive_state == "ok"
        files += [post.archive[k] for k in ("video_id", "caption_id") if post.archive.get(k)]
        files += [it["id"] for it in post.archive.get("items") or []]
    assert len(files) == 2 + 4 + 2 + 2 and await cm_storage.link_used(pg_session, link, link.id) > 0
    for t in (await pg_session.execute(select(CmTarget))).scalars():
        t.status, t.published_at = "PUBLISHED", utcnow()
    await pg_session.commit()
    async with Client(pg_session) as c:
        await c.as_(u).put("/api/cm/drive/storage", json={"retention": "delete_after_publish"})
    await cm_storage.purge_due(pg_session)
    assert sorted(f for f, _ in wdrive.trashed) == sorted(files)
    for post in posts:
        await pg_session.refresh(post)
        a = post.archive
        assert a["purged_at"] and a["bytes"] == 0 and a.get("infos_id") and "video_id" not in a
        assert all(it == {} for it in a.get("items") or [])
    assert await cm_storage.link_used(pg_session, link, link.id) == 0
    n = len(wdrive.items)
    for t in (await pg_session.execute(select(CmTarget))).scalars():
        t.updated_at = utcnow() + timedelta(seconds=5)
    await pg_session.commit()
    await cm_archive.sync_due(pg_session)
    for post in posts:
        await pg_session.refresh(post)
        assert post.archive_state == "ok"
    assert len(wdrive.items) == n
