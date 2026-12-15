"""cm.chapote.fr — Administration → Diffusion : publication programmée par plateforme (cm/apps/admin/changelog/diffusion.py).

Plateforme décochée : à l'heure prévue rien n'est envoyé, la cible passe « à publier à la main » (MANUAL), la
notification « C'est l'heure pour … » part, et « Publié dans l'app » la termine.
"""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget
from src.models.tiktok import TikTokPost
from src.services import cm_jobs
from src.cm.apps.admin.changelog import diffusion as cm_diffusion
from src.cm.core import push as cm_push

from helpers.cm import _tt_target, cmenv  # noqa: F401  (fixture)
from helpers.cm_admin import _client, db_app  # noqa: F401  (fixture)
from helpers.cm_admin import _user as _admin_user
from helpers.cm_mobile import _device
from helpers.cm_review import _ready
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


async def test_admin_unticks_a_platform(db_app):
    db = db_app
    boss = await _admin_user(db, "boss@t.dev", superadmin=True)
    person = await _admin_user(db, "p@t.dev")
    await db.commit()
    async with _client(person) as c:
        assert (await c.get("/api/cm/admin/diffusion")).status_code == 403
        assert (await c.put("/api/cm/admin/diffusion/tiktok", json={"scheduled": False})).status_code == 403
    async with _client(boss) as c:
        r = await c.get("/api/cm/admin/diffusion")
        assert r.status_code == 200
        rows = {x["platform"]: x for x in r.json()}
        assert rows["tiktok"]["scheduled"] is True and rows["tiktok"]["label"] == "TikTok"
        assert all(x["scheduled"] for x in r.json())
        r = await c.put("/api/cm/admin/diffusion/tiktok", json={"scheduled": False})
        assert r.status_code == 200
        rows = {x["platform"]: x for x in r.json()}
        assert rows["tiktok"]["scheduled"] is False and rows["tiktok"]["updated_at"]
        assert rows["instagram"]["scheduled"] is True
        assert (await c.get("/api/cm/admin")).json()["diffusion"] == {"manual": ["tiktok"]}
        assert (await c.put("/api/cm/admin/diffusion/myspace", json={"scheduled": False})).status_code == 404
        # Recocher : de nouveau programmée.
        r = await c.put("/api/cm/admin/diffusion/tiktok", json={"scheduled": True})
        assert {x["platform"]: x["scheduled"] for x in r.json()}["tiktok"] is True
    assert await cm_diffusion.manual_platforms(db) == set()


async def test_unticked_platform_waits_for_the_person(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    tk = await _account(pg_session, owner=u, open_id="df1")
    await cm_diffusion.set_scheduled(pg_session, "tiktok", False, None)
    await pg_session.commit()
    dev = await _device(pg_session, u, "ExponentPushToken[dddddddddddd]")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _ready(h, [_tt_target(tk.id, scheduled_at=(utcnow() + timedelta(minutes=5)).isoformat() + "Z")])
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        t.scheduled_at = utcnow() - timedelta(minutes=1)
        await pg_session.commit()

        await cm_jobs.dispatch_target(pg_session, t.id)
        await pg_session.refresh(t)
        # Rien n'est parti chez TikTok : la cible attend la personne, la vidéo reste téléchargeable.
        assert t.status == "MANUAL" and t.attempts == 0 and "TikTok" in (t.notice or "")
        assert (await pg_session.execute(select(TikTokPost))).scalars().all() == []
        post = await pg_session.get(CmPost, pid)
        assert post.status == "READY" and post.media_path
        r = await h.get(f"/api/cm/posts/{pid}")
        target = r.json()["targets"][0]
        assert target["status"] == "MANUAL" and target["is_manual"] and target["can_cancel"] and not target["can_edit"]
        assert (await h.get(f"/api/cm/posts/{pid}/video")).status_code == 200
        # Plus jamais reprise par l'envoi programmé.
        assert await cm_jobs.claim(pg_session, t.id) is False

        # Notification « C'est l'heure pour TikTok », une seule fois.
        msgs = [m for m in await cm_push.collect(pg_session) if m["data"]["type"] == "manual"]
        assert len(msgs) == 1 and msgs[0]["to"] == dev.push_token
        assert msgs[0]["title"] == "C'est l'heure pour TikTok"
        assert msgs[0]["body"].startswith("x : à publier sur ")
        assert msgs[0]["data"] == {"type": "manual", "post_id": pid, "target_id": t.id}
        await pg_session.commit()
        assert [m for m in await cm_push.collect(pg_session) if m["data"]["type"] == "manual"] == []

        # Publiée à la main avec son lien.
        r = await h.post(f"/api/cm/targets/{t.id}/published-by-hand",
                         json={"url": "https://www.tiktok.com/@kiwi.signal/video/7312345678901234567"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "PUBLISHED" and r.json()["external_id"] == "7312345678901234567"
        assert not r.json()["notice"]


async def test_ticked_platforms_still_dispatch_and_manual_can_be_removed(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    tk = await _account(pg_session, owner=u, open_id="df2")
    await cm_diffusion.set_scheduled(pg_session, "instagram", False, None)     # une autre plateforme décochée
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _ready(h, [_tt_target(tk.id, scheduled_at=(utcnow() + timedelta(minutes=5)).isoformat() + "Z")])
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        assert await cm_diffusion.is_scheduled(pg_session, "tiktok")
        assert (await h.get("/api/cm/config")).json()["manual_platforms"] == ["instagram"]
        # Cible « à la main » retirée du planning (Retirer) : annulée.
        t.status = "MANUAL"
        await pg_session.commit()
        r = await h.post(f"/api/cm/targets/{t.id}/cancel")
        assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
