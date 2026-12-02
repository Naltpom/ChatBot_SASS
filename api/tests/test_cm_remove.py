"""« Supprimer » du planning : définitif.

- Une cible retirée par une personne (session) ne revient pas : la routine (jeton de service) ne peut pas la rajouter
  par POST /posts/{id}/targets (constat du 01/12/2026 : TikTok supprimé du post 280, recréé par la routine, publié) ;
  une personne le peut toujours. Retirée par la routine elle-même : elle peut être rajoutée, comme avant.
- Une publication entièrement retirée par une personne garde sa référence (409 duplicate_ref : pas recréée).
- Publication en ligne : DELETE /targets/{id}/published et DELETE /videos/{id} suppriment chez la plateforme quand
  son API le permet (Threads), sinon disent de le faire dans l'app (TikTok), et la carte ne revient pas au relevé.
"""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from src.services.crypto import encrypt_secret
from src.core.time import utcnow
from src.models.cm import POST_READY, T_CANCELLED, T_SCHEDULED, CmPost, CmRemovedVideo, CmTarget, CmVideo, ThreadsAccount
from src.routers import cm as cm_router
from src.services import cm_service as cm
from src.services import threads_service as th

from test_cm import SERVICE, _send, _tt_target, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


def _at(days=1):
    return (utcnow() + timedelta(days=days)).isoformat() + "Z"


async def _ready_post(h, tk_id, ref="ghost-hands/ruche") -> tuple[int, int]:
    data = mp4_bytes(42_000)
    r = await h.post("/api/cm/posts", json={"title": "Bourdon", "caption": "Vol du bourdon", "file_name": "a.mp4",
                                            "video_size": len(data), "ref": ref,
                                            "targets": [_tt_target(tk_id, scheduled_at=_at())]})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    await _send(h, pid, data)
    post = (await h.post(f"/api/cm/posts/{pid}/submit")).json()
    return pid, post["targets"][0]["id"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_person_removal_is_not_undone_by_the_routine(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")          # CM_SERVICE_USER_EMAIL : le jeton agit en son nom
    tk = await _account(pg_session, owner=u, open_id="rm1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid, tid = await _ready_post(h, tk.id)
        # La personne supprime TikTok dans le planning.
        assert (await h.post(f"/api/cm/targets/{tid}/cancel")).status_code == 200
        t = await pg_session.get(CmTarget, tid)
        await pg_session.refresh(t)
        assert t.status == T_CANCELLED and t.removed_at is not None
        # La routine rejoue « compléter » : TikTok n'est pas recréé.
        h.headers["Authorization"] = f"Bearer {SERVICE}"
        r = await h.post(f"/api/cm/posts/{pid}/targets", json={"targets": [_tt_target(tk.id)]})
        assert r.status_code == 200, r.text
        assert r.json()["added"] == [] and r.json()["skipped"] == [{"platform": "tiktok", "target_id": tid, "status": "REMOVED"}]
        # Une personne peut la rajouter elle-même.
        del h.headers["Authorization"]
        r = await h.post(f"/api/cm/posts/{pid}/targets", json={"targets": [_tt_target(tk.id, scheduled_at=_at())]})
        assert [x["status"] for x in r.json()["added"]] == [T_SCHEDULED]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_cancel_can_still_be_re_added(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    tk = await _account(pg_session, owner=u, open_id="rm2")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid, tid = await _ready_post(h, tk.id)
        h.headers["Authorization"] = f"Bearer {SERVICE}"
        assert (await h.post(f"/api/cm/targets/{tid}/cancel")).status_code == 200
        t = await pg_session.get(CmTarget, tid)
        await pg_session.refresh(t)
        assert t.removed_at is None
        r = await h.post(f"/api/cm/posts/{pid}/targets", json={"targets": [_tt_target(tk.id, scheduled_at=_at())]})
        assert [x["status"] for x in r.json()["added"]] == [T_SCHEDULED]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_removed_by_person_keeps_its_ref(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    tk = await _account(pg_session, owner=u, open_id="rm3")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid, _ = await _ready_post(h, tk.id, ref="kiwi/2026-12-02")
        assert (await h.delete(f"/api/cm/posts/{pid}")).json()["deleted"] is True
    tenant = await cm_router._tenant(pg_session, u, None)
    with pytest.raises(HTTPException) as e:
        await cm_router._check_ref_free(pg_session, tenant, "kiwi/2026-12-02")
    assert e.value.status_code == 409 and e.value.detail["post_id"] == pid


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_remove_published_everywhere(pg_session, cmenv, tiktok, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    tk = await _account(pg_session, owner=u, open_id="rm4")
    thr = ThreadsAccount(owner_user_id=u.id, threads_user_id="th-1", username="ghosthands", scopes=th.SCOPES,
                         access_token_enc=encrypt_secret("THlong"), access_token_expires_at=utcnow() + timedelta(days=50))
    pg_session.add(thr)
    post = CmPost(owner_user_id=u.id, title="Test", video_size=1, status=POST_READY, kind="text")
    pg_session.add(post)
    await pg_session.flush()
    t_th = CmTarget(post_id=post.id, platform="threads", account_id=thr.id, status="PUBLISHED", external_id="m-1",
                    scheduled_at=utcnow() - timedelta(hours=2), published_at=utcnow() - timedelta(hours=2))
    pg_session.add(t_th)
    await pg_session.flush()
    pg_session.add(CmVideo(platform="threads", account_id=thr.id, external_id="m-1", target_id=t_th.id,
                           published_at=utcnow() - timedelta(hours=2)))
    v_tk = CmVideo(platform="tiktok", account_id=tk.id, external_id="v-9", published_at=utcnow() - timedelta(days=3))
    pg_session.add(v_tk)
    await pg_session.commit()
    deleted: list[str] = []

    async def fake_delete(token, media_id):
        deleted.append(media_id)

    async def fake_token(db, acc):
        return "THlong"
    monkeypatch.setattr(th, "delete_media", fake_delete)
    monkeypatch.setattr(th, "valid_token", fake_token)
    async with Client(pg_session) as c:
        h = c.as_(u)
        # Threads : supprimé chez Threads et du planning.
        r = await h.delete(f"/api/cm/targets/{t_th.id}/published")
        assert r.status_code == 200, r.text
        assert r.json() == {"platform": "threads", "on_platform": True, "reason": None} and deleted == ["m-1"]
        # TikTok (pas d'API de suppression) : retiré du planning, à supprimer dans l'app.
        r = await h.delete(f"/api/cm/videos/{v_tk.id}")
        assert r.json() == {"platform": "tiktok", "on_platform": False, "reason": "no_api"}
        assert (await h.delete(f"/api/cm/videos/{v_tk.id}")).status_code == 404
        # Plus rien dans le calendrier.
        items = (await h.get("/api/cm/calendar")).json()["items"]
        assert items == []
        # Pas encore en ligne : 409.
        assert (await h.delete(f"/api/cm/targets/{t_th.id}/published")).status_code == 409
    await pg_session.refresh(t_th)
    assert t_th.status == T_CANCELLED and t_th.removed_at is not None
    assert (await pg_session.execute(select(CmVideo))).scalars().all() == []
    assert {(r.platform, r.on_platform) for r in (await pg_session.execute(select(CmRemovedVideo))).scalars()} == \
        {("threads", True), ("tiktok", False)}
    # Le relevé suivant ne la recrée pas.
    assert await cm.upsert_video(pg_session, "tiktok", tk.id, "v-9", title="revenue ?") is None
    await pg_session.flush()
    assert (await pg_session.execute(select(CmVideo))).scalars().all() == []


def test_front_deletable_platforms_match_api():
    """DELETABLE_ONLINE (shared/cm-core/planning-actions.ts : texte de la confirmation) = adaptateurs `deletes_published`."""
    import re
    from pathlib import Path
    from src.services import platforms
    src = (Path(__file__).resolve().parents[2] / "shared" / "cm-core" / "planning-actions.ts").read_text(encoding="utf-8")
    m = re.search(r"DELETABLE_ONLINE: readonly string\[\] = \[([^\]]*)\]", src)
    assert m and set(re.findall(r"'(\w+)'", m.group(1))) == {a.name for a in platforms.ALL if a.deletes_published}
