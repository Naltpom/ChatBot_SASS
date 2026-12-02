"""cm.chapote.fr : chiffres des bilans des routines lus dans cm (docs/CM_ROUTINES.md §11) : portée, temps moyen
regardé et interactions des Reels, filtre external_id et `ref` de GET /videos, audience (online_followers) et droits
musicaux (copyright_check_information). API Graph Instagram simulée au niveau HTTP (ig._transport). Vraie base jetable."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget, CmVideo
from src.routers import cm as cm_router
from src.services import instagram_service as ig

from test_cm import IG_ID, _ig_api, _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user


def _ts(days_ago=1):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


class FakeGraph:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.extras_ok = True             # ig_reels_avg_watch_time / total_interactions acceptés
        self.copyright_list_ok = True     # la liste accepte le champ copyright_check_information
        self.online: object = {"0": 12, "1": 8, "20": 40}
        self.media = [
            {"id": "m1", "caption": "Clair de lune", "media_type": "VIDEO", "media_product_type": "REELS",
             "permalink": "https://www.instagram.com/reel/AAA/", "timestamp": _ts(1), "like_count": 50,
             "comments_count": 4,
             "copyright_check_information": {"status": {"status": "completed", "matches_found": True},
                                             "copyright_matches": [{"content_title": "Song", "author": "Label",
                                                                    "owner_copyright_policy": {"actions": [
                                                                        {"action": "mute"}]}}]}},
            {"id": "m2", "caption": "Tetris", "media_type": "VIDEO", "media_product_type": "REELS",
             "permalink": "https://www.instagram.com/reel/BBB/", "timestamp": _ts(3), "like_count": 9,
             "comments_count": 0},
            {"id": "img", "media_type": "IMAGE", "timestamp": _ts(2), "like_count": 1},
            {"id": "old", "caption": "Ancien", "media_type": "VIDEO", "media_product_type": "REELS",
             "permalink": "https://www.instagram.com/reel/OLD/", "timestamp": _ts(40), "like_count": 3,
             "comments_count": 0},
        ]

    @staticmethod
    def _err(code, message, status_code=400):
        return httpx.Response(status_code, json={"error": {"message": message, "type": "OAuthException", "code": code}})

    def handler(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        parts = [p for p in request.url.path.split("/") if p][1:]
        self.calls.append(("/".join(parts), params))
        if parts == ["me"]:
            return httpx.Response(200, json={"id": "app1", "user_id": IG_ID, "username": "ghosthands.music",
                                             "followers_count": 321, "media_count": 4})
        if parts == [IG_ID, "media"]:
            fields = params.get("fields", "")
            if "copyright_check_information" in fields and not self.copyright_list_ok:
                return self._err(100, "(#100) Tried accessing nonexisting field (copyright_check_information)")
            keep = set(fields.split(","))
            return httpx.Response(200, json={"data": [{k: v for k, v in m.items() if k in keep} for m in self.media]})
        if parts == [IG_ID, "insights"] and params.get("metric") == "online_followers":
            if self.online == "error":
                return self._err(100, "(#100) Not enough followers")
            return httpx.Response(200, json={"data": [{"name": "online_followers", "period": "lifetime", "values": [
                {"value": {}, "end_time": "2026-11-30T08:00:00+0000"},
                {"value": self.online, "end_time": "2026-12-01T08:00:00+0000"}]}]})
        if len(parts) == 2 and parts[1] == "insights":
            metric = params.get("metric", "")
            vals = {"views": 1500, "shares": 7, "saved": 3, "reach": 900, "ig_reels_avg_watch_time": 8400,
                    "total_interactions": 70}
            names = metric.split(",")
            if any(n in ("ig_reels_avg_watch_time", "total_interactions") for n in names) and not self.extras_ok:
                return self._err(100, "(#100) metric[0] must be one of the following values")
            return httpx.Response(200, json={"data": [{"name": n, "values": [{"value": vals[n]}]} for n in names]})
        if len(parts) == 1 and "copyright_check_information" in params.get("fields", ""):
            m = next((x for x in self.media if x["id"] == parts[0]), None)
            if m is None:
                return self._err(100, "Unsupported get request")
            return httpx.Response(200, json=m)
        return httpx.Response(404, json={"error": {"message": f"route simulée absente {parts}", "code": 803}})


@pytest.fixture
def graph(monkeypatch):
    fake = FakeGraph()
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(ig, "_extra_fails", {})
    monkeypatch.setattr(ig, "_extra_off_until", {})
    monkeypatch.setattr(cm_router, "_IG_AUDIENCE_CACHE", {})
    monkeypatch.setattr(cm_router, "_IG_COPYRIGHT_CACHE", {})
    return fake


async def _acc(db, owner):
    acc = await _ig_api(db, owner)
    acc.history_done = True
    await db.commit()
    return acc


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sync_stores_reach_watch_time_interactions_and_videos_expose_them(pg_session, cmenv, graph):
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    async with Client(pg_session) as c:
        s = _service(c.http)
        feats = (await s.get("/api/cm/config")).json()["features"]
        assert feats["stats_v2"] is True and feats["copyright_check"] is True and feats["dm_routine"] is True
        r = await s.post(f"/api/cm/accounts/instagram/{acc.id}/sync")
        assert r.status_code == 200, r.text
        # La requête principale est inchangée ; les chiffres en plus partent à part.
        metrics = [p["metric"] for path, p in graph.calls if path == "m1/insights"]
        assert metrics == ["views,shares,saved,reach", "ig_reels_avg_watch_time,total_interactions"]
        vids = {v["external_id"]: v for v in (await s.get("/api/cm/videos?platform=instagram")).json()}
        assert vids["m1"]["reach"] == 900 and vids["m1"]["avg_watch_ms"] == 8400 and vids["m1"]["interactions"] == 70
        assert vids["m1"]["views"] == 1500 and vids["m1"]["saves"] == 3 and vids["m1"]["likes"] == 50
        assert vids["m1"]["ref"] is None
        # Filtre external_id : répété ou séparé par des virgules.
        got = (await s.get("/api/cm/videos?external_id=m1,m2&external_id=nope")).json()
        assert sorted(v["external_id"] for v in got) == ["m1", "m2"]
        got = (await s.get("/api/cm/videos", params={"external_id": "m2"})).json()
        assert [v["external_id"] for v in got] == ["m2"]
        too_many = ",".join(str(i) for i in range(201))
        assert (await s.get("/api/cm/videos", params={"external_id": too_many})).status_code == 400
        sheet = (await s.get(f"/api/cm/videos/{vids['m1']['id']}/sheet")).json()
        assert sheet["videos"][0]["avg_watch_ms"] == 8400 and sheet["totals"]["reach"] == 900


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_extra_metrics_refused_keep_base_and_switch_off(pg_session, cmenv, graph, monkeypatch):
    graph.extras_ok = False
    monkeypatch.setattr(ig, "EXTRA_OFF_AFTER", 2)
    got = await ig.media_insights("tok", "m1")
    assert got["views"] == 1500 and got["reach"] == 900 and "ig_reels_avg_watch_time" not in got
    await ig.media_insights("tok", "m2")
    # Refusé seul 2 fois de suite : plus demandé (24 h).
    graph.calls.clear()
    got = await ig.media_insights("tok", "m1")
    assert [p["metric"] for _path, p in graph.calls] == ["views,shares,saved,reach"]
    assert got["views"] == 1500


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_video_ref_only_for_posts_of_the_drawer(pg_session, cmenv, graph):
    u = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    acc = await _acc(pg_session, u)
    mine = CmPost(owner_user_id=u.id, title="t", caption="", ref="ghost-hands/2026-12-01-clair", video_size=1)
    theirs = CmPost(owner_user_id=other.id, title="t", caption="", ref="secret/1", video_size=1)
    pg_session.add_all([mine, theirs])
    await pg_session.flush()
    t1 = CmTarget(post_id=mine.id, platform="instagram", account_id=acc.id, scheduled_at=utcnow(), status="published",
                  external_id="m1")
    t2 = CmTarget(post_id=theirs.id, platform="instagram", account_id=acc.id, scheduled_at=utcnow(),
                  status="published", external_id="m2")
    pg_session.add_all([t1, t2])
    await pg_session.flush()
    pg_session.add_all([CmVideo(platform="instagram", account_id=acc.id, external_id="m1", target_id=t1.id, views=5),
                        CmVideo(platform="instagram", account_id=acc.id, external_id="m2", target_id=t2.id, views=6)])
    await pg_session.commit()
    async with Client(pg_session) as c:
        s = _service(c.http)
        vids = {v["external_id"]: v for v in (await s.get("/api/cm/videos")).json()}
        assert vids["m1"]["ref"] == "ghost-hands/2026-12-01-clair"
        assert vids["m2"]["ref"] is None and vids["m2"]["via_chapote"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_audience_online_followers_cache_and_errors(pg_session, cmenv, graph):
    u = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    acc = await _acc(pg_session, u)
    foreign = await _ig_api(pg_session, other)
    routine = await _ig_routine(pg_session, owner=u, username="contes.d_automne")
    await pg_session.commit()
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = (await s.get(f"/api/cm/accounts/instagram/{acc.id}/audience")).json()
        assert r["available"] is True and r["timezone"] == "America/Los_Angeles"
        assert r["hours"] == {"0": 12, "1": 8, "20": 40} and r["end_time"] == "2026-12-01T08:00:00+0000"
        assert len(r["days"]) == 2
        n = len(graph.calls)
        assert (await s.get(f"/api/cm/accounts/instagram/{acc.id}/audience")).json()["hours"]["20"] == 40
        assert (await s.get(f"/api/cm/accounts/instagram/{acc.id}/audience?refresh=1")).status_code == 200
        assert len(graph.calls) == n          # gardé (refresh : pas plus d'une fois par 15 min)
        # Compte d'un autre tiroir : introuvable, rien n'est demandé à Instagram.
        assert (await s.get(f"/api/cm/accounts/instagram/{foreign.id}/audience")).status_code == 404
        assert len(graph.calls) == n
        assert (await s.get(f"/api/cm/accounts/instagram/{routine.id}/audience")).json() == {
            "available": False, "reason": "routine", "account_id": routine.id}
        # Rien rendu (moins de 100 abonnés) / refusé par Instagram.
        cm_router._IG_AUDIENCE_CACHE.clear()
        graph.online = {}
        assert (await s.get(f"/api/cm/accounts/instagram/{acc.id}/audience")).json()["reason"] == "no_data"
        cm_router._IG_AUDIENCE_CACHE.clear()
        graph.online = "error"
        r = (await s.get(f"/api/cm/accounts/instagram/{acc.id}/audience")).json()
        assert r["available"] is False and r["reason"] == "unavailable"
        # Sans la permission des statistiques.
        acc.scopes = ig.SCOPE_BASIC
        await pg_session.commit()
        assert (await s.get(f"/api/cm/accounts/instagram/{acc.id}/audience")).json()["reason"] == "scope"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_audience_token_refused_marks_reconnect(pg_session, cmenv, graph, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)

    def refused(request):
        return httpx.Response(401, json={"error": {"message": "Session invalid", "type": "OAuthException", "code": 190}})
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(refused))
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = await s.get(f"/api/cm/accounts/instagram/{acc.id}/audience")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "reconnect_required"
        r = await s.get(f"/api/cm/accounts/instagram/{acc.id}/copyright")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "reconnect_required"
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_copyright_recent_media_one_and_field_refused(pg_session, cmenv, graph):
    u = await _user(pg_session, "a@t.dev")
    other = await _user(pg_session, "b@t.dev")
    acc = await _acc(pg_session, u)
    foreign = await _ig_api(pg_session, other)
    await pg_session.commit()
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = (await s.get(f"/api/cm/accounts/instagram/{acc.id}/copyright?days=7")).json()
        assert r["available"] is True and r["field_refused"] is False and r["days"] == 7
        items = {i["media_id"]: i for i in r["items"]}
        assert sorted(items) == ["m1", "m2"]            # vidéos des 7 derniers jours (ni image ni ancien Reel)
        m1, m2 = items["m1"], items["m2"]
        assert m1["field_present"] is True and m1["check_status"] == "completed" and m1["matches_found"] is True
        assert m1["titles"] == ["Song"] and m1["actions"] == ["MUTE"] and m1["muted"] is True and m1["blocked"] is False
        assert m1["matches"] == [{"title": "Song", "author": "Label", "actions": ["MUTE"]}]
        assert m2["field_present"] is False and m2["check_status"] is None and m2["muted"] is False
        # Liste refusée à cause du champ : relue sans, puis vidéo par vidéo.
        cm_router._IG_COPYRIGHT_CACHE.clear()
        graph.copyright_list_ok = False
        r = (await s.get(f"/api/cm/accounts/instagram/{acc.id}/copyright?days=7")).json()
        assert r["field_refused"] is True
        assert {i["media_id"]: i["muted"] for i in r["items"]} == {"m1": True, "m2": False}
        # Une seule vidéo.
        r = (await s.get(f"/api/cm/accounts/instagram/{acc.id}/copyright?media_id=1234")).status_code
        assert r == 404
        graph.media.append({"id": "777", "media_type": "VIDEO", "timestamp": _ts(90),
                            "copyright_check_information": {"status": {"status": "completed", "matches_found": True},
                                                            "copyright_matches": [{"author": "X",
                                                                                   "owner_copyright_policy": {"actions": [
                                                                                       {"action": "BLOCK"}]}}]}})
        r = (await s.get(f"/api/cm/accounts/instagram/{acc.id}/copyright?media_id=777")).json()
        assert r["days"] is None and r["items"][0]["blocked"] is True and r["items"][0]["titles"] == ["X"]
        assert (await s.get(f"/api/cm/accounts/instagram/{acc.id}/copyright?media_id=abc")).status_code == 422
        assert (await s.get(f"/api/cm/accounts/instagram/{foreign.id}/copyright")).status_code == 404
