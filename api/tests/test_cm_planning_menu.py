"""Menu d'actions des cartes du planning et affichage par nature (site et app) : ce que l'API leur donne.

- GET /calendar : nature de la publication (`post_kind`, `item_count`) sur les cibles et sur les vidéos relevées
  d'une publication Chapote ;
- GET /config : `stats_metrics` (les mêmes que GET /stats → metrics), et le repli du registre commun
  (shared/cm-core/socle/platforms.ts) identique aux adaptateurs ;
- GET /posts/{id} : `hidden_targets` (cibles sur des comptes que la personne ne voit pas) ;
- DELETE /posts/{id}?only_targets=… : n'annule que les cibles confirmées ; `deleted` dit si plus rien n'est à venir.
"""
import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import POST_READY, T_CANCELLED, T_SCHEDULED, CmPost, CmTarget, CmVideo
from src.services import cm_account_stats
from src.services import platforms

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_rights import _shared
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)

REGISTRY_TS = Path(__file__).resolve().parents[2] / "shared" / "cm-core" / "socle" / "platforms.ts"


def _registry_metrics() -> dict[str, list[str]]:
    """`metrics` de chaque plateforme du registre commun du site et de l'app (lu dans le source TypeScript)."""
    src = REGISTRY_TS.read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r"id: '(\w+)'.*?metrics: \[([^\]]*)\]", src, re.S):
        out[m.group(1)] = re.findall(r"'(\w+)'", m.group(2))
    return out


def test_front_registry_metrics_match_api():
    """Le repli des cartes (registre commun) ne doit jamais diverger de ce que l'API déclare."""
    assert _registry_metrics() == {a.name: list(a.stats_metrics) for a in platforms.ALL}
    assert cm_account_stats.METRICS == _registry_metrics()


async def _post(db, owner, targets: list[tuple[str, int, str]], *, kind=None, items=None) -> tuple[CmPost, list[CmTarget]]:
    post = CmPost(owner_user_id=owner.id, title="Nocturne", video_size=1, status=POST_READY, items=items, **({"kind": kind} if kind else {}))
    db.add(post)
    await db.flush()
    rows = [CmTarget(post_id=post.id, platform=p, account_id=aid, status=st, scheduled_at=utcnow() + timedelta(hours=2))
            for p, aid, st in targets]
    db.add_all(rows)
    await db.flush()
    return post, rows


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_calendar_and_config_give_kind_and_metrics(pg_session, cmenv, tiktok):
    u = await _user(pg_session, "a@t.dev")
    a1 = await _account(pg_session, owner=u, open_id="pm1")
    _, (vt,) = await _post(pg_session, u, [("tiktok", a1.id, T_SCHEDULED)])
    image, _ = await _post(pg_session, u, [("tiktok", a1.id, T_SCHEDULED)], kind="carousel",
                           items=[{"path": None}, {"path": None}, {"path": None}])
    # Vidéo relevée d'une publication Chapote (sa cible publiée est remplacée par la vidéo dans le calendrier).
    _, (done,) = await _post(pg_session, u, [("tiktok", a1.id, "PUBLISHED")], kind="image")
    done.external_id, done.published_at = "ext-1", utcnow() - timedelta(hours=1)
    pg_session.add(CmVideo(platform="tiktok", account_id=a1.id, external_id="ext-1", target_id=done.id,
                           published_at=utcnow() - timedelta(hours=1), views=3))
    pg_session.add(CmVideo(platform="tiktok", account_id=a1.id, external_id="ext-2",
                           published_at=utcnow() - timedelta(hours=1), views=4))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.get("/api/cm/config")
        assert r.status_code == 200 and r.json()["stats_metrics"] == cm_account_stats.METRICS
        assert r.json()["stats_metrics"]["facebook"] == ["followers", "views", "likes", "comments"]
        r = await h.get("/api/cm/calendar")
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        targets = {i["id"]: i for i in items if i["kind"] == "target"}
        assert (targets[vt.id]["post_kind"], targets[vt.id]["item_count"]) == ("video", None)
        car = next(i for i in targets.values() if i["post_id"] == image.id)
        assert (car["post_kind"], car["item_count"]) == ("carousel", 3)
        videos = {i["external_id"]: i for i in items if i["kind"] == "video"}
        assert videos["ext-1"]["post_kind"] == "image"
        assert "post_kind" not in videos["ext-2"]          # relevée hors Chapote : nature inconnue


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_delete_only_confirmed_targets(pg_session, cmenv, tiktok):
    """Une cible ajoutée après la confirmation n'est pas annulée ; le fichier reste tant que quelque chose est à venir."""
    u = await _user(pg_session, "a@t.dev")
    a1 = await _account(pg_session, owner=u, open_id="pd1")
    a2 = await _account(pg_session, owner=u, open_id="pd2")
    post, (t1, t2) = await _post(pg_session, u, [("tiktok", a1.id, T_SCHEDULED), ("tiktok", a2.id, T_SCHEDULED)])
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.delete(f"/api/cm/posts/{post.id}?only_targets=abc")).status_code == 400
        r = await h.delete(f"/api/cm/posts/{post.id}?only_targets={t1.id}")
        assert r.status_code == 200 and r.json() == {"ok": True, "deleted": False}
        status = {t.id: t.status for t in (await pg_session.execute(select(CmTarget))).scalars()}
        assert status == {t1.id: T_CANCELLED, t2.id: T_SCHEDULED}
        # Rien de confirmé : rien d'annulé.
        r = await h.delete(f"/api/cm/posts/{post.id}?only_targets=")
        assert r.json()["deleted"] is False
        r = await h.delete(f"/api/cm/posts/{post.id}?only_targets={t2.id}")
        assert r.json() == {"ok": True, "deleted": True}
        # Sans paramètre : comportement d'avant (tout ce qui n'est pas parti), `deleted` en plus.
        post2, _ = await _post(pg_session, u, [("tiktok", a1.id, T_SCHEDULED)])
        await pg_session.commit()
        assert (await h.delete(f"/api/cm/posts/{post2.id}")).json() == {"ok": True, "deleted": True}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_reports_hidden_targets(pg_session, cmenv, tiktok):
    """Tiroir partagé : la personne ne voit qu'une partie des cibles ; elle le sait, et ne supprime pas le reste."""
    owner = await _user(pg_session, "owner@t.dev")
    guest = await _user(pg_session, "guest@t.dev")
    a1 = await _account(pg_session, owner=owner, open_id="ph1")
    a2 = await _account(pg_session, owner=owner, open_id="ph2")
    await pg_session.commit()
    async with Client(pg_session) as c:
        g1 = (await c.as_(owner).post("/api/cm/groups", json={"name": "Vu", "accounts": [{"platform": "tiktok", "account_id": a1.id}]})).json()
        await c.as_(owner).post("/api/cm/groups", json={"name": "Caché", "accounts": [{"platform": "tiktok", "account_id": a2.id}]})
        org = await _shared(c, owner, guest, g1["id"], "editor")
        post, (t1, t2) = await _post(pg_session, owner, [("tiktok", a1.id, T_SCHEDULED), ("tiktok", a2.id, "PUBLISHED")])
        await pg_session.commit()
        assert (await c.as_(owner).get(f"/api/cm/posts/{post.id}")).json()["hidden_targets"] == 0
        r = await c.as_(guest).get(f"/api/cm/posts/{post.id}?org_id={org}")
        assert r.status_code == 200, r.text
        assert [t["id"] for t in r.json()["targets"]] == [t1.id] and r.json()["hidden_targets"] == 1
        r = await c.as_(guest).delete(f"/api/cm/posts/{post.id}?only_targets={t1.id}")
        assert r.status_code == 200 and r.json()["deleted"] is True   # plus rien à venir : la cible cachée est publiée
        await pg_session.refresh(t2)
        assert t2.status == "PUBLISHED"
