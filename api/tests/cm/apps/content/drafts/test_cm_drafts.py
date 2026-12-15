"""cm.chapote.fr : page Brouillons. Une publication mise de côté (POST /posts {draft: true} ou
POST /posts/{id}/hold) garde ses cibles DRAFT (rien ne part), sort du planning (/calendar, GET /posts) et se liste
dans GET /drafts ; POST /posts/{id}/schedule la programme, DELETE /posts/{id} la supprime ; sa vidéo se lit
(GET /posts/{id}/video) et se télécharge par lien signé (POST /posts/{id}/download-link)."""
from datetime import timedelta
from urllib.parse import urlparse

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget

from helpers.cm import _ig_routine, _send, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


def _at(days=1):
    return (utcnow() + timedelta(days=days)).isoformat() + "Z"


async def _statuses(db, pid):
    rows = (await db.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalars().all()
    for r in rows:
        await db.refresh(r)
    return [r.status for r in rows]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_draft_created_then_scheduled(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post("/api/cm/posts", json={
            "title": "Brouillon", "caption": "Plus tard", "file_name": "a.mp4", "video_size": len(data), "draft": True,
            "targets": [{"platform": "instagram", "account_id": ig.id, "scheduled_at": _at(), "options": {}}]})
        assert r.status_code == 200, r.text
        pid = r.json()["post_id"]
        await _send(h, pid, data)
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 200, r.text
        assert await _statuses(pg_session, pid) == ["DRAFT"]
        # Hors du planning, dans les brouillons.
        cal = (await h.get("/api/cm/calendar")).json()
        assert not [i for i in cal["items"] if i["kind"] == "target"]
        assert (await h.get("/api/cm/posts")).json() == []
        d = (await h.get("/api/cm/drafts")).json()["items"]
        assert [x["id"] for x in d] == [pid] and d[0]["draft_at"] and d[0]["targets"][0]["status"] == "DRAFT"
        assert (await h.get("/api/cm/drafts/count")).json() == {"n": 1}
        # Programmer : heure passée refusée, nouvelle heure acceptée.
        assert (await h.post(f"/api/cm/posts/{pid}/schedule", json={"scheduled_at": (utcnow() - timedelta(days=1)).isoformat() + "Z"})).status_code == 400
        r = await h.post(f"/api/cm/posts/{pid}/schedule", json={"scheduled_at": _at(2)})
        assert r.status_code == 200, r.text
        assert r.json()["draft_at"] is None and r.json()["targets"][0]["status"] == "SCHEDULED"
        assert (await h.get("/api/cm/drafts/count")).json() == {"n": 0}
        assert [p["id"] for p in (await h.get("/api/cm/posts")).json()] == [pid]
        # Plus un brouillon : 409.
        assert (await h.post(f"/api/cm/posts/{pid}/schedule", json={})).status_code == 409


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_draft_video_readable_and_downloadable(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post("/api/cm/posts", json={
            "title": "Brouillon", "file_name": "a.mp4", "video_size": len(data), "draft": True,
            "targets": [{"platform": "instagram", "account_id": ig.id, "scheduled_at": _at(), "options": {}}]})
        assert r.status_code == 200, r.text
        pid = r.json()["post_id"]
        await _send(h, pid, data)
        assert (await h.post(f"/api/cm/posts/{pid}/submit")).status_code == 200
        assert await _statuses(pg_session, pid) == ["DRAFT"]
        r = await h.get(f"/api/cm/posts/{pid}/video")
        assert r.status_code == 200, r.text
        assert r.content == data and f"cm-{pid}.mp4" in r.headers["content-disposition"]
        r = await h.post(f"/api/cm/posts/{pid}/download-link?kind=video")
        assert r.status_code == 200, r.text
        c.http.cookies.clear()
        r = await c.http.get(urlparse(r.json()["url"]).path)
        assert r.status_code == 200 and r.content == data


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_hold_then_delete(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    other = await _user(pg_session, "b@t.dev")
    await pg_session.commit()
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post("/api/cm/posts", json={
            "title": "Programmée", "file_name": "a.mp4", "video_size": len(data),
            "targets": [{"platform": "instagram", "account_id": ig.id, "scheduled_at": _at(), "options": {}}]})
        pid = r.json()["post_id"]
        await _send(h, pid, data)
        assert (await h.post(f"/api/cm/posts/{pid}/submit")).status_code == 200
        assert await _statuses(pg_session, pid) == ["SCHEDULED"]
        # Quelqu'un d'autre : introuvable.
        assert (await c.as_(other).post(f"/api/cm/posts/{pid}/hold")).status_code == 404
        h = c.as_(u)
        r = await h.post(f"/api/cm/posts/{pid}/hold")
        assert r.status_code == 200, r.text
        assert await _statuses(pg_session, pid) == ["DRAFT"]
        post = await pg_session.get(CmPost, pid)
        await pg_session.refresh(post)
        assert post.draft_at is not None and post.media_path      # la vidéo est gardée
        assert (await h.post(f"/api/cm/posts/{pid}/hold")).status_code == 409     # plus rien de programmé
        assert [x["id"] for x in (await h.get("/api/cm/drafts")).json()["items"]] == [pid]
        # L'heure prévue est encore à venir : programmer sans heure la garde.
        r = await h.post(f"/api/cm/posts/{pid}/schedule", json={})
        assert r.status_code == 200 and r.json()["targets"][0]["status"] == "SCHEDULED"
        assert (await h.post(f"/api/cm/posts/{pid}/hold")).status_code == 200
        # Supprimer le brouillon : plus rien dans la page.
        r = await h.delete(f"/api/cm/posts/{pid}")
        assert r.status_code == 200 and r.json()["deleted"] is True
        assert (await h.get("/api/cm/drafts")).json()["items"] == []
