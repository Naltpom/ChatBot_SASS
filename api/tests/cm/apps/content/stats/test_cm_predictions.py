"""cm.chapote.fr : KPI prédictifs (cm_predictions) — écriture par le jeton seulement, règles d'honnêteté (pas de
donnée postérieure à la sortie dans un backtest, « pre » seulement avant la sortie), réel lu dans les relevés datés,
calendrier ?predictions=1, liste, historique, relevés. Vraie base jetable ; aucune API externe."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import CmAccountStat, CmPost, CmPrediction, CmTarget, CmVideo, CmVideoSnapshot
from src.cm.apps.content.stats import predictions as pred

from helpers.cm import _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from helpers.cm_assistant import assistant  # noqa: F401  (fixture)
from helpers.tiktok import tiktok  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user

T0 = datetime(2026, 12, 1, 12, 0)


def _pts(*rows):
    return [pred.Point(T0 + timedelta(hours=h), {"views": v}) for h, v in rows]


def test_value_at_interpolates_and_respects_tolerance():
    # Deux relevés qui encadrent 24 h : interpolé.
    assert pred.value_at(T0, 24, _pts((20, 100), (28, 200)), "views") == (150.0, 24)
    # Un seul relevé dans la tolérance (6 h à 24 h) : pris tel quel, avec son âge.
    assert pred.value_at(T0, 24, _pts((1, 5), (27, 300)), "views") == (300.0, 27.0)
    # Trop loin : rien (jamais d'invention).
    assert pred.value_at(T0, 24, _pts((1, 5), (40, 300)), "views") is None
    assert pred.value_at(T0, 168, _pts((150, 900), (180, 1000)), "views") == (960.0, 168)
    assert pred.value_at(T0, 72, [], "views") is None
    # Relevé d'avant la sortie : ignoré.
    assert pred.value_at(T0, 24, [pred.Point(T0 - timedelta(hours=1), {"views": 9})], "views") is None


def test_snapshot_step_and_kpi_validation():
    assert pred.snapshot_step(timedelta(hours=3)) == timedelta(hours=1)
    assert pred.snapshot_step(timedelta(days=3)) == timedelta(hours=6)
    assert pred.snapshot_step(timedelta(days=12)) == timedelta(days=1)
    ok = pred.clean_kpis([{"horizon_h": 24, "metric": "views", "low": 1, "mid": 2, "high": 3,
                           "observed": {"value": 2, "age_h": 30, "source": "historique"}}])
    assert ok[0]["observed"] == 2.0 and ok[0]["observed_source"] == "historique"
    for bad in ([], [{"horizon_h": 12, "metric": "views", "low": 1, "mid": 2, "high": 3}],
                [{"horizon_h": 24, "metric": "bof", "low": 1, "mid": 2, "high": 3}],
                [{"horizon_h": 24, "metric": "views", "low": 3, "mid": 2, "high": 1}],
                [{"horizon_h": 24, "metric": "views", "low": -1, "mid": 2, "high": 3}],
                [{"horizon_h": 24, "metric": "views", "low": 1, "mid": 2, "high": 3}] * 2,
                [{"horizon_h": 24, "metric": "views", "low": True, "mid": 2, "high": 3}]):
        with pytest.raises(pred.PredictionError):
            pred.clean_kpis(bad)


def test_timing_rules():
    now = T0
    pred.check_timing("pre", now, None, now + timedelta(hours=2), now)
    with pytest.raises(pred.PredictionError) as e:
        pred.check_timing("pre", now, now - timedelta(hours=1), None, now)
    assert e.value.code == "too_late"
    with pytest.raises(pred.PredictionError) as e:
        pred.check_timing("early", now, None, now + timedelta(hours=1), now)
    assert e.value.code == "not_published"
    pred.check_timing("backtest", now - timedelta(days=3), now - timedelta(days=2), None, now)
    with pytest.raises(pred.PredictionError) as e:          # une donnée d'après la sortie : refusé
        pred.check_timing("backtest", now - timedelta(days=1), now - timedelta(days=2), None, now)
    assert e.value.code == "leak"


KPIS = [{"horizon_h": 24, "metric": "views", "low": 100, "mid": 200, "high": 400},
        {"horizon_h": 24, "metric": "followers", "low": 0, "mid": 2, "high": 5},
        {"horizon_h": 168, "metric": "likes", "low": 5, "mid": 10, "high": 20}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_predictions_write_read_calendar(pg_session, cmenv):
    db = pg_session
    u = await _user(db, "a@t.dev")
    other = await _user(db, "b@t.dev")
    acc = await _ig_routine(db, owner=u)
    now = utcnow()
    pub_at = now - timedelta(days=2)
    # Publication à venir (ref kiwi/futur) et publication sortie avec sa vidéo relevée et ses relevés datés.
    p1 = CmPost(owner_user_id=u.id, title="Futur", video_size=1, status="READY", ref="kiwi/futur")
    p2 = CmPost(owner_user_id=u.id, title="Sortie", video_size=1, status="READY", ref="kiwi/sortie")
    db.add_all([p1, p2])
    await db.flush()
    t1 = CmTarget(post_id=p1.id, platform="instagram", account_id=acc.id, scheduled_at=now + timedelta(hours=5),
                  options={}, status="SCHEDULED")
    t2 = CmTarget(post_id=p2.id, platform="instagram", account_id=acc.id, scheduled_at=pub_at, options={},
                  status="PUBLISHED", external_id="m2", published_at=pub_at)
    db.add_all([t1, t2])
    await db.flush()
    v2 = CmVideo(platform="instagram", account_id=acc.id, external_id="m2", target_id=t2.id, published_at=pub_at,
                 views=900, likes=40)
    old = CmVideo(platform="instagram", account_id=acc.id, external_id="old1", published_at=now - timedelta(days=40),
                  views=5000, likes=100)
    db.add_all([v2, old])
    await db.flush()
    db.add_all([CmVideoSnapshot(video_id=v2.id, at=pub_at + timedelta(hours=22), views=500),
                CmVideoSnapshot(video_id=v2.id, at=pub_at + timedelta(hours=26), views=700)])
    db.add_all([CmAccountStat(platform="instagram", account_id=acc.id, day=(pub_at - timedelta(days=1)).date(), followers=50),
                CmAccountStat(platform="instagram", account_id=acc.id, day=(pub_at + timedelta(hours=24)).date(), followers=53)])
    await db.commit()
    ids = {"t1": t1.id, "t2": t2.id, "v2": v2.id, "old": old.id, "acc": acc.id, "u": u.id, "other": other.id}

    async with Client(db) as c:
        from types import SimpleNamespace as NS
        # Une session (site, appli) ne peut jamais écrire.
        h = c.as_(NS(id=ids["u"]))
        r = await h.post("/api/cm/predictions", json={"items": [{"target_id": ids["t1"], "stage": "pre", "kpis": KPIS}]})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "read_only"
        h.headers.pop("Authorization", None)
        s = _service(c.http)
        items = [
            {"ref": "kiwi/futur", "platform": "instagram", "stage": "pre", "model": "stats-v1", "note": "base", "kpis": KPIS},
            {"target_id": ids["t2"], "stage": "pre", "kpis": KPIS},                                  # déjà sortie
            {"target_id": ids["t2"], "stage": "backtest", "as_of": (pub_at + timedelta(hours=1)).isoformat(), "kpis": KPIS},
            {"target_id": ids["t2"], "stage": "backtest", "as_of": (pub_at - timedelta(minutes=1)).isoformat(),
             "basis": {"comparables": 12}, "kpis": KPIS},
            {"target_id": ids["t2"], "stage": "early", "kpis": [{"horizon_h": 24, "metric": "views", "low": 400, "mid": 600, "high": 800}]},
            {"account": "instagram:@ghosthands.music", "external_id": "old1", "stage": "backtest",
             "as_of": (now - timedelta(days=41)).isoformat(),
             "kpis": [{"horizon_h": 24, "metric": "views", "low": 1000, "mid": 2000, "high": 3000,
                       "observed": {"value": 2500, "age_h": 30, "source": "historique"}}]},
            {"ref": "kiwi/absente", "stage": "pre", "kpis": KPIS},
            {"target_id": ids["t1"], "ref": "kiwi/futur", "stage": "pre", "kpis": KPIS},
        ]
        r = await s.post("/api/cm/predictions", json={"items": items})
        assert r.status_code == 200, r.text
        got = r.json()
        assert [(x["ok"], x.get("error")) for x in got] == [
            (True, None), (False, "too_late"), (False, "leak"), (True, None), (True, None), (True, None),
            (False, "not_found"), (False, "invalid")]
        assert got[0]["targets"] == [ids["t1"]] and got[0]["rows"] == 3 and got[5]["videos"] == [ids["old"]]
        n = (await db.execute(select(func.count()).select_from(CmPrediction))).scalar_one()
        assert n == 3 + 3 + 1 + 1
        row = (await db.execute(select(CmPrediction).where(CmPrediction.target_id == ids["t1"]).limit(1))).scalar_one()
        assert row.source == "routine:routine" and row.model == "stats-v1"
        # Une nouvelle prévision s'ajoute (jamais de réécriture) et devient celle affichée.
        await s.post("/api/cm/predictions", json={"items": [{"target_id": ids["t1"], "stage": "pre",
                     "kpis": [{"horizon_h": 24, "metric": "views", "low": 10, "mid": 20, "high": 30}]}]})
        assert (await db.execute(select(func.count()).select_from(CmPrediction))).scalar_one() == n + 1

        # Calendrier : forecast sur chaque élément qui en a une ; réel lu dans les relevés (interpolé à 24 h).
        s.headers.pop("Authorization", None)
        h = c.as_(NS(id=ids["u"]))
        start, end = (now - timedelta(days=45)).isoformat(), (now + timedelta(days=2)).isoformat()
        cal = (await h.get(f"/api/cm/calendar?start={start}&end={end}&predictions=1")).json()
        by = {(i["kind"], i["id"]): i for i in cal["items"]}
        f1 = by[("target", ids["t1"])]["forecast"]
        assert f1["stage"] == "pre" and f1["source"] == "routine:routine"
        k1 = {(k["horizon_h"], k["metric"]): k for k in f1["kpis"]}
        assert k1[(24, "views")]["mid"] == 20 and k1[(24, "views")]["actual"] is None and k1[(168, "likes")]["mid"] == 10
        f2 = by[("video", ids["v2"])]["forecast"]
        assert f2["stage"] == "backtest"
        k2 = {(k["horizon_h"], k["metric"]): k for k in f2["kpis"]}
        assert k2[(24, "views")]["actual"] == {"value": 600.0, "age_h": 24, "source": "cm"}
        assert k2[(24, "views")]["hit"] is False and k2[(24, "views")]["revised"]["mid"] == 600
        assert k2[(24, "followers")]["actual"]["value"] == 3.0 and k2[(24, "followers")]["actual"]["source"] == "cm_compte"
        assert k2[(168, "likes")]["actual"] is None                       # pas de relevé à 7 jours
        fo = by[("video", ids["old"])]["forecast"]
        assert fo["kpis"][0]["actual"] == {"value": 2500.0, "age_h": 30.0, "source": "historique"}
        assert "forecast" not in (await h.get(f"/api/cm/calendar?start={start}&end={end}")).json()["items"][0]

        # Liste et historique (session ou jeton) ; autre tiroir : rien.
        lst = (await h.get("/api/cm/predictions?ref_prefix=kiwi/")).json()
        assert {x["target_id"] for x in lst} == {ids["t1"], ids["t2"]} and all(x["forecast"] for x in lst)
        assert {x["ref"] for x in lst} == {"kiwi/futur", "kiwi/sortie"}
        hist = (await h.get(f"/api/cm/predictions/history?target_id={ids['t2']}")).json()
        assert [r["stage"] for r in hist].count("backtest") == 3 and hist[0]["basis"] == {"comparables": 12}
        assert (await h.get(f"/api/cm/predictions/history?video_id={ids['old']}")).json()[0]["observed"]["value"] == 2500
        o = c.as_(NS(id=ids["other"]))
        assert (await o.get("/api/cm/predictions")).json() == []
        assert (await o.get(f"/api/cm/predictions/history?target_id={ids['t2']}")).status_code == 404
        h = c.as_(NS(id=ids["u"]))
        snaps = (await h.get(f"/api/cm/videos/snapshots?video_id={ids['v2']}")).json()
        assert [x["views"] for x in snaps[0]["snapshots"]] == [500, 700]
        assert (await h.get("/api/cm/config")).json()["features"]["predictions"] is True
        fol = (await h.get(f"/api/cm/predictions/followers?platform=instagram&account_id={ids['acc']}")).json()
        assert [x["followers"] for x in fol] == [50, 53] and fol[0]["day"] < fol[1]["day"]
        o = c.as_(NS(id=ids["other"]))
        assert (await o.get(f"/api/cm/predictions/followers?platform=instagram&account_id={ids['acc']}")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_record_snapshot_throttle(pg_session, cmenv):
    db = pg_session
    u = await _user(db, "a@t.dev")
    acc = await _ig_routine(db, owner=u)
    now = utcnow()
    v = CmVideo(platform="instagram", account_id=acc.id, external_id="x", published_at=now - timedelta(hours=3), views=10)
    db.add(v)
    await db.flush()
    assert await pred.record_snapshot(db, v, now) is not None
    await db.flush()
    assert await pred.record_snapshot(db, v, now + timedelta(minutes=20)) is None          # moins d'une heure
    assert await pred.record_snapshot(db, v, now + timedelta(minutes=58)) is not None      # 5 min de marge
    old = CmVideo(platform="instagram", account_id=acc.id, external_id="y", published_at=now - timedelta(days=40), views=1)
    db.add(old)
    await db.flush()
    assert await pred.record_snapshot(db, old, now) is None                                # trop vieille
    # Un relevé des plateformes garde aussi le relevé daté.
    from src.services import cm_service as cm
    await cm.upsert_video(db, "instagram", acc.id, "z", published_at=now - timedelta(hours=1), views=42)
    await db.commit()
    rows = (await db.execute(select(CmVideoSnapshot.views).join(CmVideo, CmVideo.id == CmVideoSnapshot.video_id)
                             .where(CmVideo.external_id == "z"))).scalars().all()
    assert rows == [42]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_assistant_mcp_reads_and_adds_predictions(pg_session, assistant, tiktok):
    """Assistant MCP : action predictions (lecture) et add_prediction (ajout, jamais de réécriture), mêmes contrôles
    que le reste (accord, permission « stats » du compte, périmètre)."""
    import json
    from src.cm.apps.espace.assistant import service as ca
    from helpers.cm_assistant import _consent, _token
    from helpers.tiktok import _account
    db = pg_session
    a = await _user(db, "alice@t.dev")
    b = await _user(db, "bob@t.dev")
    a1 = await _account(db, owner=a, open_id="oid-alice", display_name="alice")
    b1 = await _account(db, owner=b, open_id="oid-bob", display_name="bob")
    when = utcnow() + timedelta(days=1)
    posts = []
    for u, acc in ((a, a1), (b, b1)):
        p = CmPost(owner_user_id=u.id, user_id=u.id, title=f"Vidéo {u.email}", video_size=1, status="READY")
        db.add(p)
        await db.flush()
        t = CmTarget(post_id=p.id, platform="tiktok", account_id=acc.id, status="SCHEDULED", scheduled_at=when)
        db.add(t)
        await db.flush()
        posts.append(t.id)
    await db.commit()
    mine, theirs = posts
    async with Client(db) as c:
        ha = c.as_(a)
        await _consent(ha, captions=True)
        await ha.put(f"/api/cm/assistant/accounts/tiktok/{a1.id}/permissions",
                     json={"stats": True, "planning": True, "captions": True})
        token = await _token(ha)
    found, err = await ca.run_tool(token, "search_actions", {"query": "prévision vues"})
    assert not err and json.loads(found)["actions"][0]["action"] in ("predictions", "add_prediction")
    from src.cm.apps.espace.assistant.service import _paris
    day = _paris(when).date().isoformat()
    out, err = await ca.run_tool(token, "execute_action", {"action": "predictions", "arguments": {"day": day}})
    assert not err, out
    pubs = json.loads(out)["publications"]
    assert [p["publication"] for p in pubs] == [mine] and pubs[0]["prevision"] is None
    kpis = [{"horizon_h": 24, "metric": "views", "low": 100, "mid": 250, "high": 600}]
    out, err = await ca.run_tool(token, "execute_action", {"action": "add_prediction",
                                                           "arguments": {"publication": mine, "kpis": kpis, "note": "test"}})
    assert not err and json.loads(out)["mesures"] == 1, out
    # Publication d'un autre : introuvable ; mesure invalide : refusée.
    out, err = await ca.run_tool(token, "execute_action", {"action": "add_prediction",
                                                           "arguments": {"publication": theirs, "kpis": kpis}})
    assert err
    out, err = await ca.run_tool(token, "execute_action", {"action": "add_prediction", "arguments": {
        "publication": mine, "kpis": [{"horizon_h": 24, "metric": "views", "low": 9, "mid": 2, "high": 3}]}})
    assert err
    out, err = await ca.run_tool(token, "execute_action", {"action": "predictions", "arguments": {"day": day}})
    prev = json.loads(out)["publications"][0]["prevision"]
    assert prev["source"].startswith("mcp:") and prev["kpis"][0]["mediane"] == 250
    rows = (await db.execute(select(CmPrediction).where(CmPrediction.target_id == mine))).scalars().all()
    assert len(rows) == 1 and rows[0].note == "test"
