"""cm.chapote.fr : listes à grande échelle (recherche, tri dans les deux sens, pages keyset).

Vraie base jetable.
"""
import base64
from datetime import timedelta

import pytest

from src.core.time import utcnow
from src.models.cm import CmAccountStat, CmVideo

from helpers.cm import _ig_routine, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)


async def _all_pages(h, url, limit=7):
    seen, cursor, pages = [], None, 0
    while True:
        r = await h.get(url + f"&limit={limit}" + (f"&cursor={cursor}" if cursor else ""))
        assert r.status_code == 200, r.text
        seen += r.json()
        cursor = r.headers.get("X-Next-Cursor")
        pages += 1
        if not cursor:
            return seen, pages


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_videos_search_sort_and_keyset(pg_session, cmenv, tiktok):
    me = await _user(pg_session, "listes@t.dev")
    other = await _user(pg_session, "autre@t.dev")
    acc = await _account(pg_session, owner=me, open_id="l1")
    foreign = await _account(pg_session, owner=other, open_id="l2")
    now = utcnow()
    for i in range(30):
        pg_session.add(CmVideo(platform="tiktok", account_id=acc.id, external_id=f"v{i}",
                               title=f"Clair de lune {i}" if i % 3 == 0 else f"Piano {i}",
                               views=None if i % 10 == 0 else (i * 7) % 11,   # NULL et égalités
                               published_at=now - timedelta(hours=i)))
    pg_session.add(CmVideo(platform="tiktok", account_id=foreign.id, external_id="x", title="Clair de lune secret", views=999))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        for order in ("desc", "asc"):
            rows, pages = await _all_pages(h, f"/api/cm/videos?sort=views&order={order}")
            assert len(rows) == 30 and len({r["id"] for r in rows}) == 30 and pages == 5   # ni doublon ni trou
            vals = [r["views"] for r in rows]
            known = [v for v in vals if v is not None]
            assert vals[-len([v for v in vals if v is None]):] == [None] * 3              # NULL en fin
            assert known == sorted(known, reverse=order == "desc")
        rows, _ = await _all_pages(h, "/api/cm/videos?sort=recent&order=asc")
        assert [r["external_id"] for r in rows][:2] == ["v29", "v28"]
        rows, _ = await _all_pages(h, "/api/cm/videos?sort=title")
        assert [r["title"] for r in rows] == sorted(r["title"] for r in rows)
        # Recherche : insensible à la casse, jamais les vidéos d'un autre espace ; % pris à la lettre.
        rows, _ = await _all_pages(h, "/api/cm/videos?q=CLAIR%20de")
        assert len(rows) == 10 and all("Clair" in r["title"] for r in rows)
        assert (await h.get("/api/cm/videos?q=%25")).json() == []
        # Ancien curseur (offset) encore lu ; curseur invalide refusé.
        old = base64.urlsafe_b64encode(b"o:25").decode().rstrip("=")
        assert len((await h.get(f"/api/cm/videos?cursor={old}")).json()) == 5
        assert (await h.get("/api/cm/videos?cursor=zzz")).status_code == 400


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_accounts_and_stats_search_and_sort(pg_session, cmenv, tiktok):
    me = await _user(pg_session, "stats@t.dev")
    a = await _account(pg_session, owner=me, open_id="s1", display_name="alpha.music")
    b = await _account(pg_session, owner=me, open_id="s2", display_name="beta.contes")
    ig = await _ig_routine(pg_session, owner=me, username="gamma.piano")
    today = utcnow().date()
    for acc, plat, f in ((a, "tiktok", 100), (b, "tiktok", 300), (ig, "instagram", 200)):
        for d, delta in ((0, 0), (10, -50)):
            pg_session.add(CmAccountStat(platform=plat, account_id=acc.id, day=today - timedelta(days=d),
                                         followers=f + delta, views=f * 10 + delta))
        pg_session.add(CmVideo(platform=plat, account_id=acc.id, external_id=f"e{acc.id}", views=f,
                               published_at=utcnow() - timedelta(days=1)))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        names = lambda r: [x["name"] for x in r.json()]  # noqa: E731
        assert names(await h.get("/api/cm/accounts?sort=followers&order=desc")) == ["beta.contes", "@gamma.piano", "alpha.music"]
        assert names(await h.get("/api/cm/accounts?sort=name")) == ["alpha.music", "beta.contes", "@gamma.piano"]
        assert names(await h.get("/api/cm/accounts?q=PIANO")) == ["@gamma.piano"]
        acc = (await h.get("/api/cm/accounts?days=7&q=beta")).json()[0]
        assert acc["stats"]["followers"] == 300 and acc["stats"]["delta_followers"] == 50
        st = (await h.get("/api/cm/stats?days=7&sort=views&order=asc")).json()
        assert [r["name"] for r in st["accounts"]] == ["alpha.music", "@gamma.piano", "beta.contes"]
        assert st["totals"]["views"] == 600 and st["totals"]["posts"] == 3 and len(st["posts"]) == 3
        st = (await h.get("/api/cm/stats?days=7&q=alpha")).json()
        assert [r["name"] for r in st["accounts"]] == ["alpha.music"] and st["totals"]["views"] == 600


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_posts_search_status_order_pages(pg_session, cmenv, tiktok):
    from helpers.cm import _tt_target
    from helpers.cm_team import _plan
    me = await _user(pg_session, "plan@t.dev")
    acc = await _account(pg_session, owner=me, open_id="p1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        for i in range(5):
            at = (utcnow() + timedelta(days=i + 1)).isoformat() + "Z"
            await _plan(h, [_tt_target(acc.id, scheduled_at=at)], title=f"{'Nocturne' if i % 2 else 'Prélude'} {i}")
        rows, pages = await _all_pages(h, "/api/cm/posts?status=upcoming", limit=2)
        assert [r["title"] for r in rows] == [f"{'Nocturne' if i % 2 else 'Prélude'} {i}" for i in range(5)] and pages == 3
        rows, _ = await _all_pages(h, "/api/cm/posts?order=desc", limit=2)
        assert rows[0]["title"] == "Prélude 4"
        rows, _ = await _all_pages(h, "/api/cm/posts?q=nocturne")
        assert [r["title"] for r in rows] == ["Nocturne 1", "Nocturne 3"]
        assert (await h.get("/api/cm/posts?status=published")).json() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_posts_status_inbox_and_action(pg_session, cmenv, tiktok):
    """Centre d'activité : filtre côté serveur des brouillons TikTok (inbox) et de ce qui attend l'utilisateur (action)."""
    from sqlalchemy import update as _update
    from src.models.cm import CmTarget
    from helpers.cm import _tt_target
    from helpers.cm_team import _plan
    me = await _user(pg_session, "activite@t.dev")
    acc = await _account(pg_session, owner=me, open_id="a1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        ids = {}
        for i, name in enumerate(("publiee", "echec", "brouillon", "programmee")):
            at = (utcnow() + timedelta(days=i + 1)).isoformat() + "Z"
            post = await _plan(h, [_tt_target(acc.id, scheduled_at=at)], title=name)
            ids[name] = post["id"]
        for name, st in (("publiee", "PUBLISHED"), ("echec", "FAILED"), ("brouillon", "INBOX")):
            await pg_session.execute(_update(CmTarget).where(CmTarget.post_id == ids[name]).values(status=st))
        await pg_session.commit()
        titles = lambda r: sorted(p["title"] for p in r.json())  # noqa: E731
        assert titles(await h.get("/api/cm/posts?status=inbox")) == ["brouillon"]
        assert titles(await h.get("/api/cm/posts?status=action")) == ["brouillon", "echec"]
        assert titles(await h.get("/api/cm/posts?status=failed")) == ["echec"]
        assert titles(await h.get("/api/cm/posts?status=published")) == ["publiee"]
        assert titles(await h.get("/api/cm/posts?status=upcoming")) == ["programmee"]
        assert (await h.get("/api/cm/posts?status=autre")).status_code == 422


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_video_sheet_groups_platforms_and_filters_comments(pg_session, cmenv, tiktok):
    from sqlalchemy import select as _select
    from src.models.cm import CmComment, CmTarget
    from helpers.cm import _ig_routine, _tt_target
    from helpers.cm_team import _plan
    me = await _user(pg_session, "fiche@t.dev")
    acc = await _account(pg_session, owner=me, open_id="f1")
    ig_acc = await _ig_routine(pg_session, owner=me)
    other = await _user(pg_session, "autre2@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        at = (utcnow() + timedelta(days=1)).isoformat() + "Z"
        plan = await _plan(h, [_tt_target(acc.id, scheduled_at=at),
                               {"platform": "instagram", "account_id": ig_acc.id, "scheduled_at": at, "options": {}}],
                           title="Clair de lune")
        tids = {t.platform: t.id for t in (await pg_session.execute(_select(CmTarget))).scalars()}
        tt = CmVideo(platform="tiktok", account_id=acc.id, external_id="7300", title="Clair de lune", views=100, likes=10, target_id=tids["tiktok"])
        ig_v = CmVideo(platform="instagram", account_id=ig_acc.id, external_id="m55", url="https://www.instagram.com/reel/ABC_1/",
                       views=50, likes=None, target_id=tids["instagram"])
        pg_session.add_all([tt, ig_v])
        await pg_session.flush()
        pg_session.add_all([CmComment(owner_user_id=me.id, platform="instagram", account_id=ig_acc.id, media_id="m55", external_id="k9", text="Bravo"),
                            CmComment(owner_user_id=me.id, platform="instagram", account_id=ig_acc.id, media_id="autre", external_id="k10", text="Autre"),
                            CmComment(owner_user_id=me.id, platform="tiktok", account_id=acc.id, media_id="m55", external_id="k11", text="Même id, autre réseau"),
                            CmComment(owner_user_id=me.id, platform="instagram", account_id=ig_acc.id + 1000, media_id="m55", external_id="k12", text="Même id, autre compte")])
        await pg_session.commit()
        d = (await h.get(f"/api/cm/videos/{tt.id}/sheet")).json()
        assert d["title"] == "Clair de lune" and d["post_id"] == plan.get("id", d["post_id"])
        assert {v["platform"] for v in d["videos"]} == {"tiktok", "instagram"}
        assert d["totals"]["views"] == 150 and d["totals"]["likes"] == 10
        emb = {v["platform"]: v["embed"] for v in d["videos"]}
        assert emb == {"tiktok": "https://www.tiktok.com/embed/v2/7300", "instagram": "https://www.instagram.com/reel/ABC_1/embed"}
        assert {v["platform"]: v["comments_stored"] for v in d["videos"]} == {"tiktok": 0, "instagram": 1}
        got = (await h.get(f"/api/cm/inbox/comments?status=all&videos={tt.id},{ig_v.id}")).json()
        assert [x["external_id"] for x in got] == ["k9"]
        assert (await c.as_(other).get(f"/api/cm/videos/{tt.id}/sheet")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_accounts_have_readable_slugs_usable_as_targets(pg_session, cmenv, tiktok):
    from helpers.cm import _ig_routine
    me = await _user(pg_session, "slug@t.dev")
    tk = await _account(pg_session, owner=me, open_id="s9", display_name="Ghost Hands Music", username="ghosthands.music")
    ig_acc = await _ig_routine(pg_session, owner=me, username="GhostHands.Music")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        slugs = {a["slug"] for a in (await h.get("/api/cm/accounts")).json()}
        assert slugs == {"tiktok:@ghosthands.music", "instagram:@ghosthands.music"}
        at = (utcnow() + timedelta(days=1)).isoformat() + "Z"
        r = await h.post("/api/cm/posts", json={"title": "x", "video_size": 1000, "file_name": "a.mp4", "targets": [
            {"platform": "instagram", "account": "@ghosthands.music", "scheduled_at": at, "options": {}},
            {"platform": "tiktok", "account": "tiktok:@GhostHands.Music", "scheduled_at": at,
             "options": {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "fallback_draft": True}}]})
        assert r.status_code == 200, r.text
        from sqlalchemy import select as _select
        from src.models.cm import CmTarget
        rows = (await pg_session.execute(_select(CmTarget).where(CmTarget.post_id == r.json()["post_id"]))).scalars().all()
        assert {(t.platform, t.account_id) for t in rows} == {("instagram", ig_acc.id), ("tiktok", tk.id)}
        assert next(t for t in rows if t.platform == "tiktok").options["fallback_draft"] is True
        bad = await h.post("/api/cm/posts", json={"title": "x", "video_size": 1000, "file_name": "a.mp4", "targets": [
            {"platform": "tiktok", "account": "tiktok:@inconnu", "options": {}}]})
        assert bad.status_code == 404 and "slug" in bad.json()["detail"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tiktok_falls_back_to_draft_when_visibility_refused(pg_session, cmenv, tiktok):
    from sqlalchemy import select as _select
    from src.models.cm import CmTarget
    from src.models.tiktok import TikTokPost
    from src.services import cm_jobs
    from helpers.cm import _tt_target
    from helpers.cm_team import _plan
    me = await _user(pg_session, "repli@t.dev")
    acc = await _account(pg_session, owner=me, open_id="r9")
    await pg_session.commit()
    tiktok.creator["privacy_level_options"] = ["SELF_ONLY"]          # app pas encore auditée
    async with Client(pg_session) as c:
        h = c.as_(me)
        at = (utcnow() + timedelta(days=1)).isoformat() + "Z"
        t = _tt_target(acc.id, scheduled_at=at)
        t["options"]["fallback_draft"] = True
        await _plan(h, [t])
    target = (await pg_session.execute(_select(CmTarget))).scalar_one()
    target.scheduled_at = utcnow() - timedelta(minutes=1)
    await pg_session.commit()
    await cm_jobs.dispatch_target(pg_session, target.id)
    await pg_session.refresh(target)
    tp = await pg_session.get(TikTokPost, target.tiktok_post_id)
    assert target.status == "PUBLISHING" and tp.mode == "draft" and "brouillon" in target.notice


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_all_reels_get_views_in_rounds(pg_session, cmenv, monkeypatch):
    from sqlalchemy import func as _func, select as _select
    from src.services import cm_service as cm
    from src.services import instagram_service as ig
    from helpers.cm import _ig_api
    me = await _user(pg_session, "reels@t.dev")
    acc = await _ig_api(pg_session, me)
    await pg_session.commit()
    reels = [{"id": f"r{i}", "media_type": "VIDEO", "media_product_type": "REELS", "caption": f"Reel {i}",
              "timestamp": "2026-10-01T10:00:00+0000", "like_count": i} for i in range(80)]
    asked = []

    async def profile(token):
        return {"username": "ghosthands.music", "followers_count": 10, "media_count": 80}

    async def all_media(token, uid, max_items=500):
        return reels

    async def insights(token, mid, **_):
        asked.append(mid)
        return {"views": 1000 + int(mid[1:])}
    monkeypatch.setattr(ig, "profile", profile)
    monkeypatch.setattr(ig, "all_media", all_media)
    monkeypatch.setattr(ig, "media_insights", insights)
    await cm.sync_account(pg_session, "instagram", acc)
    assert len(asked) == cm.INSIGHTS_PER_SYNC
    asked.clear()
    await cm.sync_account(pg_session, "instagram", acc)
    assert {f"r{i}" for i in range(80)} - set(asked) <= {f"r{i}" for i in range(cm.INSIGHTS_PER_SYNC)}   # les 20 restants d'abord
    missing = (await pg_session.execute(_select(_func.count()).select_from(CmVideo).where(
        CmVideo.account_id == acc.id, CmVideo.views.is_(None)))).scalar()
    assert missing == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_calendar_groups_same_video_across_platforms(pg_session, cmenv, tiktok):
    from helpers.cm import _ig_routine
    me = await _user(pg_session, "cal@t.dev")
    tk = await _account(pg_session, owner=me, open_id="cg1")
    ig_acc = await _ig_routine(pg_session, owner=me)
    t0 = utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    pg_session.add_all([
        CmVideo(platform="tiktok", account_id=tk.id, external_id="a", title="Clair de lune #shorts", published_at=t0),
        CmVideo(platform="instagram", account_id=ig_acc.id, external_id="b", title="Clair de lune\nlégende", published_at=t0 + timedelta(minutes=5)),
        CmVideo(platform="tiktok", account_id=tk.id, external_id="c", title="Autre", published_at=t0),
    ])
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        s, e = (t0 - timedelta(days=1)).isoformat() + "Z", (t0 + timedelta(days=1)).isoformat() + "Z"
        items = (await h.get(f"/api/cm/calendar?start={s}&end={e}")).json()["items"]
        g = {i["external_id"]: i["group"] for i in items}
        assert g["a"] == g["b"] and g["a"] != g["c"]


@pytest.mark.asyncio
async def test_instagram_insights_fall_back_metric_by_metric(monkeypatch):
    from src.services import instagram_service as ig
    asked = []

    async def fake(method, url, token=None, params=None, data=None):
        asked.append(params["metric"])
        if "," in params["metric"] or params["metric"] in ("views", "ig_reels_avg_watch_time", "total_interactions"):
            raise ig.InstagramError("ig_100", "metric not supported", 400)
        vals = {"shares": 7, "saved": 3, "reach": 880, "plays": 4200}
        return {"data": [{"name": params["metric"], "values": [{"value": vals[params["metric"]]}]}]}
    monkeypatch.setattr(ig, "_request", fake)
    monkeypatch.setattr(ig, "_extra_fails", {})
    monkeypatch.setattr(ig, "_extra_off_until", {})
    got = await ig.media_insights("tok", "m1")
    assert got["views"] == 4200 and got["shares"] == 7 and got["saved"] == 3 and got["reach"] == 880
    assert asked[0] == "views,shares,saved,reach"
    # Chiffres des bilans demandés à part (jamais dans la requête principale), puis chacun seul.
    assert asked[-3:] == ["ig_reels_avg_watch_time,total_interactions", "ig_reels_avg_watch_time", "total_interactions"]
    assert "ig_reels_avg_watch_time" not in got


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_stats_by_group(pg_session, cmenv, tiktok):
    """Tableau « Par groupe » de /stats : chiffres des comptes additionnés par groupe, mêmes q / tri ; un compte de
    deux groupes compte dans les deux ; un groupe sans compte dans le périmètre n'apparaît pas."""
    from src.models.cm import CmGroup, CmGroupAccount
    me = await _user(pg_session, "groupes@t.dev")
    a = await _account(pg_session, owner=me, open_id="g1", display_name="alpha.music")
    b = await _account(pg_session, owner=me, open_id="g2", display_name="beta.contes")
    ig = await _ig_routine(pg_session, owner=me, username="gamma.piano")
    for acc, plat, v in ((a, "tiktok", 100), (b, "tiktok", 300), (ig, "instagram", 50)):
        pg_session.add(CmVideo(platform=plat, account_id=acc.id, external_id=f"g{acc.id}", views=v, likes=10,
                               published_at=utcnow() - timedelta(days=1)))
    music = CmGroup(owner_user_id=me.id, name="Musique")
    contes = CmGroup(owner_user_id=me.id, name="Contes")
    empty = CmGroup(owner_user_id=me.id, name="Vide")
    pg_session.add_all([music, contes, empty])
    await pg_session.flush()
    pg_session.add_all([CmGroupAccount(group_id=music.id, platform="tiktok", account_id=a.id),
                        CmGroupAccount(group_id=music.id, platform="instagram", account_id=ig.id),
                        CmGroupAccount(group_id=contes.id, platform="tiktok", account_id=b.id),
                        CmGroupAccount(group_id=contes.id, platform="tiktok", account_id=a.id)])
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(me)
        st = (await h.get("/api/cm/stats?days=7&sort=views&order=desc")).json()
        rows = {r["name"]: r for r in st["groups"]}
        assert [r["name"] for r in st["groups"]] == ["Contes", "Musique"]          # « Vide » absent
        assert rows["Contes"]["views"] == 400 and rows["Contes"]["accounts"] == 2 and rows["Contes"]["posts"] == 2
        assert rows["Musique"]["views"] == 150 and rows["Musique"]["platforms"] == ["tiktok", "instagram"]
        assert rows["Musique"]["engagement_rate"] == round(20 / 150, 4)
        st = (await h.get("/api/cm/stats?days=7&q=musi")).json()
        assert [r["name"] for r in st["groups"]] == ["Musique"]
        # Périmètre d'un groupe : seuls ses comptes comptent dans les autres groupes.
        st = (await h.get(f"/api/cm/stats?days=7&group_id={contes.id}")).json()
        assert {r["name"]: r["views"] for r in st["groups"]} == {"Contes": 400, "Musique": 100}
