"""Données d'un compte déconnecté : gardées en base, invisibles partout (vidéos, fiche, tableau de bord, statistiques,
prévisions, versions d'essai, boîte de réception, étiquettes, envois des mots-clés, déclencheurs de Chain), puis de
retour à la reconnexion dans le même espace ; une demande de suppression Meta efface aussi les envois des mots-clés.
Vraie base jetable."""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import (
    CmAccountStat, CmComment, CmKeywordRule, CmKeywordSend, CmPost, CmPrediction, CmTarget, CmVideo, InstagramAccount,
)
from src.cm.core import account_data as cm_account_data
from src.services.bricks import content_stats

from helpers.cm import _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from helpers.cm_flags import flagsenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user


async def _set_revoked(db, acc_id: int, revoked: bool) -> None:
    acc = await db.get(InstagramAccount, acc_id)
    acc.revoked_at = utcnow() if revoked else None
    await db.commit()


async def _published(db, u, acc, ext: str, *, variant_of=None) -> tuple[CmPost, CmTarget, CmVideo]:
    now = utcnow()
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Clair de lune", video_size=1, status="READY",
                  variant_of=variant_of)
    db.add(post)
    await db.flush()
    t = CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, scheduled_at=now - timedelta(hours=5),
                 options={"trial": "auto"}, status="PUBLISHED", external_id=ext, published_at=now - timedelta(hours=5))
    db.add(t)
    await db.flush()
    v = CmVideo(platform="instagram", account_id=acc.id, external_id=ext, target_id=t.id, title="Clair de lune",
                published_at=now - timedelta(hours=5), views=900, likes=40, stats_updated_at=now)
    db.add(v)
    await db.flush()
    return post, t, v


def _c(u, acc, ext, text="Bravo"):
    return CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=ext, text=text,
                     author="lea", author_id="id-lea", status="new", published_at=utcnow() - timedelta(minutes=5),
                     media_id="m1")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_disconnected_account_figures_hidden_then_back_after_reconnect(pg_session, cmenv):
    db = pg_session
    u = await _user(db, "a@t.dev")
    acc = await _ig_routine(db, owner=u)
    main, t_main, video = await _published(db, u, acc, "m1")
    await _published(db, u, acc, "v2", variant_of=main.id)
    db.add(CmAccountStat(platform="instagram", account_id=acc.id, day=utcnow().date(), followers=50))
    db.add(CmPrediction(target_id=t_main.id, platform="instagram", account_id=acc.id, stage="early", horizon_h=24,
                        metric="views", low=100, mid=200, high=400, as_of=utcnow(), source="routine:test"))
    await db.commit()
    ids = {"u": u.id, "acc": acc.id, "main": main.id, "video": video.id}

    async def seen(h) -> dict:
        variants = (await h.get(f"/api/cm/posts/{ids['main']}/variants/stats")).json()["versions"]
        stats = (await h.get("/api/cm/stats?days=7")).json()
        return {
            "videos": [v["id"] for v in (await h.get("/api/cm/videos")).json()],
            "sheet": (await h.get(f"/api/cm/videos/{ids['video']}/sheet")).status_code,
            "overview_top": [v["id"] for v in (await h.get("/api/cm/overview")).json()["top_videos"]],
            "stats_accounts": [a["id"] for a in stats["accounts"]],
            "predictions": [p["target_id"] for p in (await h.get("/api/cm/predictions")).json()],
            "variant_stats": [v["stats"] is not None for v in variants],
        }

    async with Client(db) as c:
        h = c.as_(NS(id=ids["u"]))
        visible = await seen(h)
        assert visible["videos"] and ids["video"] in visible["videos"] and visible["sheet"] == 200
        assert ids["video"] in visible["overview_top"] and visible["stats_accounts"] == [ids["acc"]]
        assert visible["predictions"] and visible["variant_stats"] == [True, True]

        await _set_revoked(db, ids["acc"], True)
        hidden = await seen(h)
        assert hidden == {"videos": [], "sheet": 404, "overview_top": [], "stats_accounts": [], "predictions": [],
                          "variant_stats": [False, False]}
        assert len((await db.execute(select(CmVideo))).scalars().all()) == 2          # gardées en base

        await _set_revoked(db, ids["acc"], False)
        assert await seen(h) == visible


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_of_a_disconnected_account_refused_by_agent_done_and_flags(pg_session, flagsenv):
    db = pg_session
    u = await _user(db, "a@t.dev")
    acc = await _ig_routine(db, owner=u)
    a, b = _c(u, acc, "c1"), _c(u, acc, "c2")
    db.add_all([a, b])
    await db.commit()
    ids = {"u": u.id, "acc": acc.id, "a": a.id, "b": b.id}
    await _set_revoked(db, ids["acc"], True)
    async with Client(db) as c:
        h = c.as_(NS(id=ids["u"]))
        assert (await h.post(f"/api/cm/inbox/comments/{ids['a']}/agent-done", json={})).status_code == 404
        r = await h.post("/api/cm/inbox/comments/agent-done", json={"items": [{"id": ids["a"]}, {"id": ids["b"]}]})
        assert [(x["id"], x["error"]) for x in r.json()] == [(ids["a"], "not_found"), (ids["b"], "not_found")]
        r = await h.post(f"/api/cm/inbox/comments/{ids['a']}/flags", json={"flags": [{"key": "question"}]})
        assert r.status_code == 404
        s = _service(c.http)
        r = await s.post("/api/cm/inbox/comments/flags/batch",
                         json={"items": [{"id": ids["b"], "flags": [{"key": "question"}]}]})
        assert r.status_code == 200 and [(x["id"], x["error"]) for x in r.json()] == [(ids["b"], "not_found")]
        s.headers.pop("Authorization", None)
        await _set_revoked(db, ids["acc"], False)
        assert (await c.as_(NS(id=ids["u"])).post(f"/api/cm/inbox/comments/{ids['a']}/agent-done",
                                                  json={})).status_code == 200
    assert (await db.execute(select(CmComment.agent_processed_at).where(CmComment.id == ids["b"]))).scalar_one() is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_sends_hide_the_comment_text_of_a_disconnected_account(pg_session, cmenv):
    db = pg_session
    u = await _user(db, "a@t.dev")
    kept = await _ig_routine(db, owner=u, username="garde")
    gone = await _ig_routine(db, owner=u, username="parti")
    rule = CmKeywordRule(owner_user_id=u.id, words=["beta"], messages=["Salut"],
                         accounts=[f"instagram:{kept.id}", f"instagram:{gone.id}"])
    ck, cg = _c(u, kept, "k1", "beta svp"), _c(u, gone, "g1", "beta aussi")
    db.add_all([rule, ck, cg])
    await db.flush()
    db.add_all([CmKeywordSend(rule_id=rule.id, comment_id=ck.id, platform="instagram", account_id=kept.id,
                              author_key="lea", author="lea"),
                CmKeywordSend(rule_id=rule.id, comment_id=cg.id, platform="instagram", account_id=gone.id,
                              author_key="tom", author="tom")])
    await db.commit()
    ids = {"u": u.id, "rule": rule.id, "gone": gone.id}
    async with Client(db) as c:
        h = c.as_(NS(id=ids["u"]))
        texts = {x["author"]: x["comment"] for x in (await h.get(f"/api/cm/inbox/keyword-rules/{ids['rule']}/sends")).json()}
        assert texts == {"lea": "beta svp", "tom": "beta aussi"}
        await _set_revoked(db, ids["gone"], True)
        texts = {x["author"]: x["comment"] for x in (await h.get(f"/api/cm/inbox/keyword-rules/{ids['rule']}/sends")).json()}
        assert texts == {"lea": "beta svp", "tom": None}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_video_age_event_for_a_disconnected_account(pg_session):
    db, now = pg_session, utcnow()
    u = await _user(db, "a@t.dev")
    acc = await _ig_routine(db, owner=u)
    db.add(CmVideo(platform="instagram", account_id=acc.id, external_id="m1", published_at=now - timedelta(hours=48, minutes=1),
                   likes=10, stats_updated_at=now))
    await db.commit()
    assert len(await content_stats.age_events(db, now - timedelta(minutes=5), now)) == 1
    acc.revoked_at = now
    await db.commit()
    assert await content_stats.age_events(db, now - timedelta(minutes=5), now) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_meta_deletion_also_erases_keyword_sends(pg_session, cmenv):
    db = pg_session
    u = await _user(db, "a@t.dev")
    acc = await _ig_routine(db, owner=u, username="parti")
    other = await _ig_routine(db, owner=u, username="garde")
    rule = CmKeywordRule(owner_user_id=u.id, words=["beta"], messages=["Salut"])
    db.add(rule)
    await db.flush()
    for a in (acc, other):
        db.add(CmKeywordSend(rule_id=rule.id, platform="instagram", account_id=a.id, author_key="lea", author="lea"))
    await db.commit()
    await cm_account_data.erase_collected(db, "instagram", [acc.id])
    await db.commit()
    assert [s.account_id for s in (await db.execute(select(CmKeywordSend))).scalars()] == [other.id]
