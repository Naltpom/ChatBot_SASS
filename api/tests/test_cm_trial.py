"""cm.chapote.fr : Reels d'essai Instagram (montrés d'abord aux non-abonnés) et versions d'essai d'une
publication (variant_of). Meta simulé ; vraie base jetable."""
import json

import pytest

from src.models.cm import CmPost, CmTarget
from src.services import cm_jobs

from helpers.cm import _ig_api, _ig_routine, _publish, _send, cmenv, meta  # noqa: F401  (fixtures)
from helpers.tiktok import Client, _user, mp4_bytes


def _trial(acc_id, trial="auto", caption="Version A"):
    return {"platform": "instagram", "account_id": acc_id, "options": {"caption": caption, "trial": trial}}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_reel_sent_with_trial_params(pg_session, cmenv, meta):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid, r = await _publish(h, [_trial(acc.id, "auto")], mp4_bytes(30_000))
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        assert r.json()["targets"][0]["options"]["trial"] == "auto"
        await cm_jobs.dispatch_target(pg_session, tid)
        sent = meta.created[0]
        assert json.loads(sent["trial_params"][0]) == {"graduation_strategy": "SS_PERFORMANCE"}
        pid2, r = await _publish(h, [_trial(acc.id, "manual")], mp4_bytes(30_000))
        await cm_jobs.dispatch_target(pg_session, r.json()["targets"][0]["id"])
        assert json.loads(meta.created[1]["trial_params"][0]) == {"graduation_strategy": "MANUAL"}
        # Sans option : Reel normal, pas de trial_params.
        pid3, r = await _publish(h, [{"platform": "instagram", "account_id": acc.id, "options": {}}], mp4_bytes(30_000))
        await cm_jobs.dispatch_target(pg_session, r.json()["targets"][0]["id"])
        assert "trial_params" not in meta.created[2]
        # Valeur inconnue refusée.
        r = await h.post("/api/cm/posts", json={"title": "t", "file_name": "c.mp4", "video_size": 1000,
                                                "targets": [_trial(acc.id, "bientot")]})
        assert r.status_code == 400 and "essai" in r.json()["detail"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_refused_for_routine_accounts(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(u).post("/api/cm/posts", json={"title": "t", "file_name": "c.mp4", "video_size": 1000,
                                                       "targets": [_trial(acc.id)]})
        assert r.status_code == 400 and "officiellement" in r.json()["detail"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_variants_linked_and_limited(pg_session, cmenv, meta, monkeypatch):
    from src.core.config import settings
    monkeypatch.setattr(settings, "CM_IG_TRIAL_MAX", 3)
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    data = mp4_bytes(30_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        normal, r = await _publish(h, [{"platform": "instagram", "account_id": acc.id, "options": {}}], data)
        main, r = await _publish(h, [_trial(acc.id)], data)

        def body(**kw):
            b = {"title": "Clair de lune · essai", "file_name": "b.mp4", "video_size": len(data), "variant_of": main,
                 "targets": [_trial(acc.id, caption="Version B")]}
            b.update(kw)
            return b
        # Refus : principale sans essai, cible pas en essai, plusieurs cibles, principale inconnue.
        assert (await h.post("/api/cm/posts", json=body(variant_of=normal))).status_code == 400
        r = await h.post("/api/cm/posts", json=body(targets=[{"platform": "instagram", "account_id": acc.id, "options": {}}]))
        assert r.status_code == 400 and "Reel d'essai" in r.json()["detail"]
        assert (await h.post("/api/cm/posts", json=body(variant_of=999999))).status_code == 404
        # Deux versions en plus de la principale : acceptées, reliées ; la 3e est refusée.
        ids = []
        for n in (1, 2):
            r = await h.post("/api/cm/posts", json=body())
            assert r.status_code == 200, r.text
            ids.append(r.json()["post_id"])
            await _send(h, ids[-1], data)
            assert (await h.post(f"/api/cm/posts/{ids[-1]}/submit")).status_code == 200
        r = await h.post("/api/cm/posts", json=body())
        assert r.status_code == 400 and "versions d'essai au plus" in r.json()["detail"]
        got = (await h.get(f"/api/cm/posts/{ids[0]}")).json()
        assert got["variant_of"] == main and got["targets"][0]["options"]["trial"] == "auto"
        # Une version d'une version : refusée.
        assert (await h.post("/api/cm/posts", json=body(variant_of=ids[0]))).status_code == 404
    rows = (await pg_session.execute(__import__("sqlalchemy").select(CmPost).where(CmPost.variant_of == main))).scalars().all()
    assert sorted(p.id for p in rows) == sorted(ids)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_versions_share_the_main_calendar_line(pg_session, cmenv, meta):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    data = mp4_bytes(30_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        main, r = await _publish(h, [_trial(acc.id)], data)
        r = await h.post("/api/cm/posts", json={"title": "Version bleue", "file_name": "b.mp4", "video_size": len(data),
                                                "variant_of": main, "targets": [_trial(acc.id, caption="B")]})
        vid = r.json()["post_id"]
        await _send(h, vid, data)
        await h.post(f"/api/cm/posts/{vid}/submit")
        cal = (await h.get("/api/cm/calendar")).json()["items"]
        groups = {i["post_id"]: i["group"] for i in cal if i["kind"] == "target"}
        assert groups[main] == groups[vid] == f"p{main}"
        assert [i["variant_of"] for i in cal if i.get("post_id") == vid] == [main]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_variants_superadmin_sans_plafond(pg_session, cmenv, meta, monkeypatch):
    """Superadmin : pas de plafond CM_IG_TRIAL_MAX (seule la limite d'Instagram s'applique, à la publication)."""
    from src.core.config import settings
    monkeypatch.setattr(settings, "CM_IG_TRIAL_MAX", 2)
    u = await _user(pg_session, "staff@t.dev")
    u.is_superadmin = True
    from app_admins import make_admin
    await make_admin(pg_session, u)
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    data = mp4_bytes(30_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        main, r = await _publish(h, [_trial(acc.id)], data)
        for n in range(3):   # 3 versions + la principale : au-delà du plafond de 2
            r = await h.post("/api/cm/posts", json={"title": f"essai {n}", "file_name": "b.mp4", "video_size": len(data),
                                                    "variant_of": main, "targets": [_trial(acc.id, caption=f"V{n}")]})
            assert r.status_code == 200, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_trial_refused_by_instagram_is_not_a_reconnection(pg_session, cmenv, meta, monkeypatch):
    """Compte sans accès aux Reels d'essai : Meta refuse le conteneur (#10). L'échec le dit, sans demander de
    reconnecter le compte, qui reste connecté."""
    import httpx
    from src.services import instagram_service as ig

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path.endswith("/media") and b"trial_params" in req.content:
            return httpx.Response(400, json={"error": {"message": "(#10) Application does not have permission for "
                                                       "this action", "type": "OAuthException", "code": 10}})
        return meta.handler(req)
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        pid, r = await _publish(c.as_(u), [_trial(acc.id)], mp4_bytes(30_000))
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
    t = await pg_session.get(CmTarget, tid)
    await pg_session.refresh(t)
    await pg_session.refresh(acc)
    assert t.status == "FAILED" and t.fail_reason == "trial_unavailable"
    assert "Reels d'essai" in t.error_message and "reconnect" not in t.error_message
    assert acc.needs_reconnect is False
