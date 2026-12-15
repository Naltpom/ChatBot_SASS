"""PATCH /api/cm/targets/{id} avec `others` : les changements de texte, titre, miniature et heure d'une cible reportés
sur les autres cibles du même post, tout vérifié avant d'écrire ; le texte commun du post suit.

TikTok, Google et Meta sont simulés : aucun appel réel.
"""
import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget
from src.models.youtube import YouTubePost
from src.cm.apps.content.posts import service as cm_posts
from src.services import youtube_service as yt
from src.cm.platforms import ALL
from src.cm.platforms import get as adapter

from helpers.cm import _ig_routine, _ig_target, _publish, _tt_target, _yt_target, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)
from helpers.tiktok import _account as _tt_account
from helpers.youtube import _account as _yt_account
from helpers.youtube import google  # noqa: F401  (fixture)
from helpers.paths import ROOT


def test_common_changes_are_named_by_meaning_and_mapped_to_each_platform():
    common = cm_posts.common_changes(adapter("instagram"), {"caption": "Nouveau", "thumb_offset_ms": 1500,
                                                            "share_to_feed": False})
    assert common == {"text": "Nouveau", "thumb_ms": 1500}
    assert cm_posts.common_patch(adapter("tiktok"), common) == {"title": "Nouveau", "cover_timestamp_ms": 1500}
    assert cm_posts.common_patch(adapter("youtube"), common) == {"description": "Nouveau"}
    assert cm_posts.common_patch(adapter("threads"), common) == {"text": "Nouveau"}

    title = cm_posts.common_changes(adapter("youtube"), {"title": "Titre", "scheduled_at": "t"})
    assert title == {"title": "Titre", "scheduled_at": "t"}
    assert cm_posts.common_patch(adapter("facebook"), title) == {"title": "Titre"}
    assert cm_posts.common_patch(adapter("tiktok"), title) == {}
    assert cm_posts.common_changes(adapter("tiktok"), {"title": "Légende"}) == {"text": "Légende"}


def test_text_option_mirrors_the_shared_text_key():
    ts = (ROOT / "shared" / "cm-core" / "socle" / "platforms.ts").read_text(encoding="utf-8")
    keys = dict(re.findall(r"id: '(\w+)',.*?textKey: '(\w+)'", ts, re.S))
    assert keys == {a.name: a.text_option for a in ALL}


async def _three(db, *, scopes=None):
    u = await _user(db, "a@t.dev")
    tacc = await _tt_account(db, owner=u)
    yacc = await _yt_account(db, owner=u, **({"scopes": scopes} if scopes else {}))
    iacc = await _ig_routine(db, owner=u)
    await db.commit()
    when = (utcnow() + timedelta(hours=2)).isoformat() + "Z"
    return u, [_tt_target(tacc.id, scheduled_at=when), _yt_target(yacc.id, scheduled_at=when),
               _ig_target(iacc.id, scheduled_at=when)]


def _by_platform(r) -> dict:
    return {t["platform"]: t for t in r.json()["targets"]}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_caption_and_time_applied_to_the_other_platforms(pg_session, cmenv, tiktok, google):
    u, targets = await _three(pg_session)
    async with Client(pg_session) as c:
        h = c.as_(u)
        post_id, r = await _publish(h, targets, mp4_bytes(20_000))
        assert r.status_code == 200, r.text
        t = _by_platform(r)
        later = (utcnow() + timedelta(days=1)).replace(microsecond=0)
        assert all(x["can_modify"] for x in t.values())

        r = await h.patch(f"/api/cm/targets/{t['instagram']['id']}",
                          json={"scheduled_at": later.isoformat() + "Z", "options": {"caption": "Nocturne #piano"},
                                "others": [t["tiktok"]["id"], t["youtube"]["id"]]})
        assert r.status_code == 200, r.text
        assert r.json()["options"]["caption"] == "Nocturne #piano"
        assert r.json()["others"] == [
            {"id": t["tiktok"]["id"], "platform": "tiktok", "applied": True, "note": None},
            {"id": t["youtube"]["id"], "platform": "youtube", "applied": True, "note": None},
        ]
        tt = await pg_session.get(CmTarget, t["tiktok"]["id"])
        yt_t = await pg_session.get(CmTarget, t["youtube"]["id"])
        post = await pg_session.get(CmPost, post_id)
        for row in (tt, yt_t, post):
            await pg_session.refresh(row)
        assert tt.options["title"] == "Nocturne #piano" and yt_t.options["description"] == "Nocturne #piano"
        assert yt_t.options["title"] == "Clair de lune"          # le titre YouTube n'a pas changé
        assert tt.scheduled_at == later and yt_t.scheduled_at == later
        assert post.caption == "Nocturne #piano" and post.title == "Clair de lune"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_without_others_only_the_target_changes(pg_session, cmenv, tiktok, google):
    u, targets = await _three(pg_session)
    async with Client(pg_session) as c:
        h = c.as_(u)
        post_id, r = await _publish(h, targets, mp4_bytes(20_000))
        t = _by_platform(r)
        r = await h.patch(f"/api/cm/targets/{t['instagram']['id']}", json={"options": {"caption": "Seul"}})
        assert r.status_code == 200 and "others" not in r.json()
        tt = await pg_session.get(CmTarget, t["tiktok"]["id"])
        post = await pg_session.get(CmPost, post_id)
        await pg_session.refresh(tt)
        await pg_session.refresh(post)
        assert tt.options["title"] != "Seul" and post.caption == "Debussy au piano #piano"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_one_refusal_names_the_platform_and_writes_nothing(pg_session, cmenv, tiktok, google):
    u, targets = await _three(pg_session)
    async with Client(pg_session) as c:
        h = c.as_(u)
        post_id, r = await _publish(h, targets, mp4_bytes(20_000))
        t = _by_platform(r)
        r = await h.patch(f"/api/cm/targets/{t['instagram']['id']}",
                          json={"options": {"caption": "Piano <3"}, "others": [t["tiktok"]["id"], t["youtube"]["id"]]})
        assert r.status_code == 400 and r.json()["detail"].startswith("YouTube : ")
        await pg_session.rollback()
        rows = {x.platform: x for x in (await pg_session.execute(select(CmTarget))).scalars()}
        assert rows["instagram"].options["caption"] == "Clair de lune #piano"
        assert rows["tiktok"].options["title"] != "Piano <3"
        assert (await pg_session.get(CmPost, post_id)).caption == "Debussy au piano #piano"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_published_targets_left_or_kept_at_their_time(pg_session, cmenv, tiktok, google):
    u, targets = await _three(pg_session, scopes=f"{yt.SCOPE_UPLOAD} {yt.SCOPE_FORCE_SSL}")
    async with Client(pg_session) as c:
        h = c.as_(u)
        post_id, r = await _publish(h, targets, mp4_bytes(20_000))
        t = _by_platform(r)
        tt = await pg_session.get(CmTarget, t["tiktok"]["id"])
        yt_t = await pg_session.get(CmTarget, t["youtube"]["id"])
        yp = YouTubePost(owner_user_id=u.id, youtube_account_id=yt_t.account_id, title="Clair de lune",
                         privacy_status="public", video_size=20_000, status="PUBLISHED", video_id="vid1")
        pg_session.add(yp)
        await pg_session.flush()
        tt.status = "PUBLISHED"
        yt_t.status, yt_t.youtube_post_id = "PUBLISHED", yp.id
        before = yt_t.scheduled_at
        await pg_session.commit()
        later = (utcnow() + timedelta(days=1)).isoformat() + "Z"

        r = await h.patch(f"/api/cm/targets/{t['instagram']['id']}",
                          json={"scheduled_at": later, "options": {"caption": "Après coup"},
                                "others": [t["tiktok"]["id"], t["youtube"]["id"]]})
        assert r.status_code == 200, r.text
        assert r.json()["others"] == [
            {"id": tt.id, "platform": "tiktok", "applied": False,
             "note": "Cette publication est déjà partie : elle ne peut plus être modifiée."},
            {"id": yt_t.id, "platform": "youtube", "applied": True, "note": "Déjà publiée : l'heure ne change pas."},
        ]
        post = (await h.get(f"/api/cm/posts/{post_id}")).json()
        assert {x["platform"]: x["can_modify"] for x in post["targets"]} == \
            {"tiktok": False, "youtube": True, "instagram": True}
        await pg_session.refresh(yt_t)
        await pg_session.refresh(yp)
        assert yt_t.options["description"] == "Après coup" and yt_t.scheduled_at == before
        assert yp.push_due_at is not None                        # YouTube reçoit la description au passage suivant


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_of_another_post_is_refused(pg_session, cmenv, tiktok, google):
    u, targets = await _three(pg_session)
    async with Client(pg_session) as c:
        h = c.as_(u)
        _, r1 = await _publish(h, targets[:1], mp4_bytes(20_000))
        _, r2 = await _publish(h, targets[2:], mp4_bytes(20_000))
        other = r1.json()["targets"][0]["id"]
        mine = r2.json()["targets"][0]["id"]
        r = await h.patch(f"/api/cm/targets/{mine}", json={"options": {"caption": "X"}, "others": [other]})
        assert r.status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_typed_text_is_applied_without_the_source_hashtags(pg_session, cmenv, tiktok, google):
    u, targets = await _three(pg_session)
    async with Client(pg_session) as c:
        h = c.as_(u)
        post_id, r = await _publish(h, targets, mp4_bytes(20_000))
        t = _by_platform(r)
        r = await h.patch(f"/api/cm/targets/{t['instagram']['id']}",
                          json={"options": {"caption": "Nocturne", "hashtags": ["reels"]},
                                "others": [t["tiktok"]["id"]]})
        assert r.status_code == 200, r.text
        assert r.json()["options"]["caption"] == "Nocturne\n\n#reels"
        tt = await pg_session.get(CmTarget, t["tiktok"]["id"])
        post = await pg_session.get(CmPost, post_id)
        await pg_session.refresh(tt)
        await pg_session.refresh(post)
        assert tt.options["title"] == "Nocturne" and post.caption == "Nocturne"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_refused_by_its_platform_or_unchanged_is_left(pg_session, cmenv, tiktok, google):
    u, targets = await _three(pg_session)
    async with Client(pg_session) as c:
        h = c.as_(u)
        post_id, r = await _publish(h, targets, mp4_bytes(20_000))
        t = _by_platform(r)
        yt_t = await pg_session.get(CmTarget, t["youtube"]["id"])
        yt_t.status = "PUBLISHED"                         # lien saisi à la main : pas envoyée par cm
        tt = await pg_session.get(CmTarget, t["tiktok"]["id"])
        tt.options = {**tt.options, "title": "Même texte"}
        await pg_session.commit()

        r = await h.patch(f"/api/cm/targets/{t['instagram']['id']}",
                          json={"options": {"caption": "Même texte"}, "others": [tt.id, yt_t.id]})
        assert r.status_code == 200, r.text
        assert [(x["platform"], x["applied"], x["note"]) for x in r.json()["others"]] == [
            ("tiktok", False, "Rien à reporter sur cette plateforme."),
            ("youtube", False, "Cette publication est déjà partie : elle ne peut plus être modifiée."),
        ]
        assert r.json()["options"]["caption"] == "Même texte"
        post = await pg_session.get(CmPost, post_id)
        await pg_session.refresh(post)
        assert post.caption == "Debussy au piano #piano"         # aucune autre plateforme n'a changé
