"""Réseau social de l'app Ghost Hands (src/ghosthands/social), sur la vraie base jetable."""
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import update

from src.core.config import settings
from src.ghosthands.social.daily import service as daily
from src.ghosthands.feed.models import GhFeedEvent
from src.ghosthands.social.models import GhSettings
from src.ghosthands.social.posts import service as posts
from src.models.music import SUBMISSION_DECLINED, MusicCompositionSubmission, MusicCompositionVote, MusicProGift
from src.models.user import UserApp

from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.ghosthands import APP, _post, _profile
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_profiles_handles_and_public_page(pg_session, ghapp):
    a, b = await _user(pg_session, "p-a@t.dev"), await _user(pg_session, "p-b@t.dev")
    await _post(pg_session, a, "Mine")
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        assert (await c.http.get(f"{APP}/profile", headers=_bearer(ta))).json() == {"profile": None}
        assert (await c.http.put(f"{APP}/profile", headers=_bearer(ta), json={"handle": "ghosthands"})).status_code == 422
        assert (await c.http.put(f"{APP}/profile", headers=_bearer(ta), json={"handle": "a b"})).status_code == 422
        p = await _profile(c, ta, "@Ana.Drums", display_name="  Ana   D ", bio="hi")
        assert p["handle"] == "ana.drums" and p["display_name"] == "Ana D"
        assert p["onboarding_version"] == 0
        assert (await c.http.put(f"{APP}/profile/onboarding", headers=_bearer(tb), json={"version": 1})).status_code == 409
        r = await c.http.put(f"{APP}/profile/onboarding", headers=_bearer(ta), json={"version": 2})
        assert r.json()["profile"]["onboarding_version"] == 2
        await c.http.put(f"{APP}/profile/onboarding", headers=_bearer(ta), json={"version": 1})
        assert (await c.http.get(f"{APP}/profile", headers=_bearer(ta))).json()["profile"]["onboarding_version"] == 2
        assert (await c.http.put(f"{APP}/profile", headers=_bearer(tb), json={"handle": "ana.drums"})).status_code == 409
        assert (await c.http.get(f"{APP}/handles/ana.drums", headers=_bearer(tb))).json()["available"] is False
        assert (await c.http.get(f"{APP}/handles/ana.drums", headers=_bearer(ta))).json()["available"] is True
        await _profile(c, tb, "bob")
        page = (await c.http.get(f"{APP}/users/ana.drums", headers=_bearer(tb))).json()
        assert page["posts"] == 1 and page["relation"] == "none" and page["latest"][0]["author"]["handle"] == "ana.drums"
        assert [u["handle"] for u in (await c.http.get(f"{APP}/users?q=an", headers=_bearer(tb))).json()["users"]] == ["ana.drums"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_community_pieces_comments_reports_and_blocks(pg_session, ghapp):
    a, b = await _user(pg_session, "c-a@t.dev"), await _user(pg_session, "c-b@t.dev")
    admin = await _user(pg_session, "c-boss@t.dev", is_superadmin=True)
    await _sheet(pg_session, "swan-1", piece="Swan Lake")
    s = await _post(pg_session, a, "Swan cover")
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        await _profile(c, ta, "ana")
        r = await c.http.put(f"{APP}/community/{s.id}/piece", headers=_bearer(tb), json={"piece_slug": "swan-lake"})
        assert r.status_code == 404
        r = await c.http.put(f"{APP}/community/{s.id}/piece", headers=_bearer(ta), json={"piece_slug": "nope"})
        assert r.status_code == 422
        r = await c.http.put(f"{APP}/community/{s.id}/piece", headers=_bearer(ta), json={"piece_slug": "swan-lake"})
        assert r.json()["piece"] == {"slug": "swan-lake", "title": "Swan Lake"} and r.json()["mine"] is True
        assert len((await c.http.get(f"{APP}/community?piece=swan-lake")).json()["items"]) == 1
        assert (await c.http.get(f"{APP}/community?piece=other")).json()["items"] == []
        assert (await c.http.get(f"{APP}/community?author=ana")).json()["items"][0]["author"]["handle"] == "ana"

        assert (await c.http.post(f"{APP}/community/{s.id}/comments", headers=_bearer(tb), json={"body": "wow"})).status_code == 409
        await _profile(c, tb, "bob")
        r = await c.http.post(f"{APP}/community/{s.id}/comments", headers=_bearer(tb), json={"body": "  wow  "})
        assert r.status_code == 201 and r.json()["body"] == "wow" and r.json()["can_delete"] is True
        cid = r.json()["id"]
        d = (await c.http.get(f"{APP}/community/{s.id}/comments", headers=_bearer(ta))).json()
        assert d["items"][0]["can_delete"] is True and d["items"][0]["mine"] is False
        assert (await c.http.get(f"{APP}/community/{s.id}")).json()["comments"] == 1

        assert (await c.http.post(f"{APP}/reports", headers=_bearer(tb), json={"kind": "comment", "target_id": cid})).status_code == 409
        r = await c.http.post(f"{APP}/reports", headers=_bearer(ta), json={"kind": "comment", "target_id": cid, "reason": "spam"})
        assert r.status_code == 204
        h = c.as_(admin)
        rep = (await h.get("/api/admin/music/social/reports")).json()["items"][0]
        assert rep["target"] == {"body": "wow"} and rep["reporter"] == "ana" and rep["author"] == "bob"
        assert (await h.patch(f"/api/admin/music/social/reports/{rep['id']}", json={"action": "hide"})).json()["status"] == "hidden"
        h.cookies.clear()
        assert (await c.http.get(f"{APP}/community/{s.id}/comments")).json()["items"] == []

        r = await c.http.post(f"{APP}/reports", headers=_bearer(tb), json={"kind": "profile", "handle": "ana"})
        assert r.status_code == 204
        assert (await c.http.put(f"{APP}/blocks/ana", headers=_bearer(tb))).status_code == 204
        assert (await c.http.get(f"{APP}/community", headers=_bearer(tb))).json()["items"] == []
        assert (await c.http.get(f"{APP}/community/{s.id}", headers=_bearer(tb))).status_code == 404
        assert (await c.http.get(f"{APP}/users/bob", headers=_bearer(ta))).status_code == 404
        assert len((await c.http.get(f"{APP}/community")).json()["items"]) == 1
        assert (await c.http.delete(f"{APP}/blocks/ana", headers=_bearer(tb))).status_code == 204
        assert len((await c.http.get(f"{APP}/community", headers=_bearer(tb))).json()["items"]) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_friends_and_message_requests(pg_session, ghapp):
    a, b, x = (await _user(pg_session, "m-a@t.dev"), await _user(pg_session, "m-b@t.dev"),
               await _user(pg_session, "m-x@t.dev"))
    s = await _post(pg_session, a)
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb, tx = await _link(c, a), await _link(c, b), await _link(c, x)
        await _profile(c, ta, "ana")
        await _profile(c, tb, "bob")
        await _profile(c, tx, "xav", allow_requests=False)

        assert (await c.http.put(f"{APP}/friends/bob", headers=_bearer(ta))).json()["status"] == "outgoing"
        assert (await c.http.get(f"{APP}/friends", headers=_bearer(tb))).json()["incoming"][0]["handle"] == "ana"
        assert (await c.http.put(f"{APP}/friends/ana", headers=_bearer(tb))).json()["status"] == "friends"
        assert (await c.http.get(f"{APP}/users/bob", headers=_bearer(ta))).json()["relation"] == "friends"
        r = await c.http.post(f"{APP}/messages/bob", headers=_bearer(ta), json={"body": "hey", "submission_id": s.id})
        assert r.json()["state"] == "open"
        inbox = (await c.http.get(f"{APP}/messages", headers=_bearer(tb))).json()
        assert inbox["unread"] == 1 and inbox["threads"][0]["last"]["submission_id"] == s.id
        conv = (await c.http.get(f"{APP}/messages/ana", headers=_bearer(tb))).json()
        assert conv["state"] == "open" and conv["messages"][0]["body"] == "hey"
        assert (await c.http.get(f"{APP}/messages", headers=_bearer(tb))).json()["unread"] == 0

        assert (await c.http.post(f"{APP}/messages/xav", headers=_bearer(tb), json={"body": "yo"})).status_code == 403
        r = await c.http.post(f"{APP}/messages/bob", headers=_bearer(tx), json={"body": "hi", "submission_id": s.id})
        assert r.status_code == 422
        assert (await c.http.post(f"{APP}/messages/bob", headers=_bearer(tx), json={"body": "hi"})).json()["state"] == "outgoing"
        assert (await c.http.post(f"{APP}/messages/bob", headers=_bearer(tx), json={"body": "again"})).status_code == 409
        assert (await c.http.get(f"{APP}/messages", headers=_bearer(tb))).json()["requests"] == 1
        assert (await c.http.put(f"{APP}/messages/xav/decline", headers=_bearer(tb))).json()["state"] == "declined"
        assert (await c.http.get(f"{APP}/messages", headers=_bearer(tb))).json()["requests"] == 0
        assert (await c.http.get(f"{APP}/messages/bob", headers=_bearer(tx))).json()["state"] == "outgoing"
        assert (await c.http.post(f"{APP}/messages/xav", headers=_bearer(tb), json={"body": "ok"})).json()["state"] == "open"

        await c.http.put(f"{APP}/blocks/ana", headers=_bearer(tb))
        assert (await c.http.get(f"{APP}/friends", headers=_bearer(ta))).json()["friends"] == []
        assert (await c.http.post(f"{APP}/messages/bob", headers=_bearer(ta), json={"body": "?"})).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_daily_pick_hall_of_fame_and_no_repeat(pg_session, ghapp):
    a, b, v = (await _user(pg_session, "d-a@t.dev"), await _user(pg_session, "d-b@t.dev"),
               await _user(pg_session, "d-v@t.dev"))
    admin = await _user(pg_session, "d-boss@t.dev", is_superadmin=True)
    await _sheet(pg_session, "swan-2", piece="Swan Lake")
    s1, s2, s3 = await _post(pg_session, a, "One"), await _post(pg_session, b, "Two"), await _post(pg_session, b, "Three")
    old = datetime.utcnow() - timedelta(days=9)
    for s, users in ((s1, (b, v)), (s2, (a,)), (s3, (a, v))):
        for u in users:
            pg_session.add(MusicCompositionVote(submission_id=s.id, user_id=u.id))
    pg_session.add(MusicCompositionVote(submission_id=s2.id, user_id=v.id, created_at=old))
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta = await _link(c, a)
        await c.http.put(f"{APP}/community/{s1.id}/piece", headers=_bearer(ta), json={"piece_slug": "swan-lake"})
        tb = await _link(c, b)
        await c.http.put(f"{APP}/community/{s3.id}/piece", headers=_bearer(tb), json={"piece_slug": "swan-lake"})
        h = c.as_(admin)
        d = (await h.get("/api/admin/music/social/daily")).json()
        assert d["settings"] == {"daily_auto": False, "daily_hour": 18}
        assert [x["id"] for x in d["candidates"]] == [s1.id, s3.id, s2.id]
        assert (await h.post("/api/admin/music/social/daily/pick", json={"submission_id": s1.id})).status_code == 201
        assert (await h.post("/api/admin/music/social/daily/pick", json={"submission_id": s2.id})).status_code == 409
        d = (await h.get("/api/admin/music/social/daily")).json()
        assert [x["id"] for x in d["candidates"]] == [s2.id]
        day = d["picks"][0]["day"]
        r = await h.put(f"/api/admin/music/social/daily/{day}/videos",
                        json={"videos": [{"platform": "youtube", "url": "https://youtu.be/x"}]})
        assert r.json()["videos"] == [{"platform": "youtube", "url": "https://youtu.be/x"}]
        assert (await h.get(f"/api/admin/music/social/daily/{day}/notes.json")).json()["submission_id"] == s1.id
        h.cookies.clear()
        hof = (await c.http.get(f"{APP}/hall-of-fame")).json()["items"]
        assert hof[0]["id"] == s1.id and hof[0]["elected"]["videos"][0]["platform"] == "youtube" and hof[0]["status"] == "selected"
        await pg_session.execute(update(MusicCompositionSubmission).where(MusicCompositionSubmission.id == s1.id)
                                 .values(status=SUBMISSION_DECLINED))
        await pg_session.commit()
        assert (await c.http.get(f"{APP}/hall-of-fame")).json()["items"] == []

    pg_session.add(GhSettings(id=1, daily_auto=True, daily_hour=18)) if await pg_session.get(GhSettings, 1) is None else None
    conf = await pg_session.get(GhSettings, 1)
    conf.daily_auto = True
    await pg_session.commit()
    tomorrow = daily.today() + timedelta(days=1)
    tomorrow_evening = datetime(tomorrow.year, tomorrow.month, tomorrow.day, 19)
    assert (await daily.tick(pg_session, tomorrow_evening.replace(hour=5))) is None
    p = await daily.tick(pg_session, tomorrow_evening)
    assert p is not None and p.submission_id == s2.id and p.auto is True
    assert await daily.tick(pg_session, tomorrow_evening) is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_community_songs_play_in_full_for_everyone(pg_session, ghapp, monkeypatch):
    a, b = await _user(pg_session, "w-a@t.dev"), await _user(pg_session, "w-b@t.dev")
    first, second = await _post(pg_session, a, "First"), await _post(pg_session, a, "Second")
    await pg_session.commit()
    monkeypatch.setattr(settings, "GHOSTHANDS_PLAYER_PRODUCT", "ghosthands_player")
    async with Client(pg_session) as c:
        tb = await _link(c, b)
        for post in (first, second):
            for headers in ({}, _bearer(tb)):
                r = (await c.http.get(f"{APP}/community/{post.id}", headers=headers)).json()
                assert r["playable"] is True and r["notes"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_member_page_shows_public_content_and_reported_messages_only(pg_session, ghapp):
    a, b = await _user(pg_session, "mod-a@t.dev"), await _user(pg_session, "mod-b@t.dev")
    admin = await _user(pg_session, "mod-boss@t.dev", is_superadmin=True)
    pg_session.add(UserApp(user_id=b.id, app="music", status="active", role="member"))
    s = await _post(pg_session, a, "Ana song")
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        await _profile(c, ta, "ana")
        await _profile(c, tb, "bob")
        cid = (await c.http.post(f"{APP}/community/{s.id}/comments", headers=_bearer(tb), json={"body": "nice"})).json()["id"]
        await c.http.post(f"{APP}/messages/ana", headers=_bearer(tb), json={"body": "secret"})
        await c.http.post(f"{APP}/messages/ana", headers=_bearer(tb), json={"body": "rude"})
        conv = (await c.http.get(f"{APP}/messages/bob", headers=_bearer(ta))).json()
        mid = conv["messages"][0]["id"]
        r = await c.http.post(f"{APP}/reports", headers=_bearer(ta),
                              json={"kind": "message", "target_id": mid, "motive": "harassment", "reason": "x"})
        assert r.status_code == 204
        assert (await c.http.post(f"{APP}/reports", headers=_bearer(ta),
                                  json={"kind": "comment", "target_id": cid, "motive": "nope"})).status_code == 422

        h = c.as_(admin)
        rep = (await h.get("/api/admin/music/social/reports")).json()["items"][0]
        assert rep["motive"] == "harassment" and rep["reason"] == "x"
        m = (await h.get(f"/api/admin/music/social/members/{b.id}")).json()
        assert m["profile"]["handle"] == "bob" and m["counts"]["messages"] >= 1 and m["counts"]["reports_open"] == 1
        assert [x["body"] for x in m["comments"]] == ["nice"] and m["comments"][0]["post"]["title"] == "Ana song"
        assert len(m["messages"]) == 1 and m["messages"][0]["to"] == "ana" and m["messages"][0]["reports_open"] == 1
        assert (await h.get(f"/api/admin/music/social/members/{a.id}")).json()["posts"][0]["title"] == "Ana song"
        assert (await h.post(f"/api/admin/music/social/members/{a.id}/hide",
                             json={"kind": "comment", "target_id": cid})).status_code == 404
        assert (await h.post(f"/api/admin/music/social/members/{b.id}/hide",
                             json={"kind": "message", "target_id": mid})).status_code == 204
        m = (await h.get(f"/api/admin/music/social/members/{b.id}")).json()
        assert m["messages"][0]["hidden"] is True and m["counts"]["reports_open"] == 0
        assert (await h.post(f"/api/admin/music/social/members/{b.id}/hide",
                             json={"kind": "comment", "target_id": cid})).status_code == 204
        members = (await h.get("/api/music/admin/members?q=@bob")).json()["items"]
        assert [x["handle"] for x in members] == ["bob"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_review_queue_sanctions_and_appeals(pg_session, ghapp):
    a, b = await _user(pg_session, "rq-a@t.dev"), await _user(pg_session, "rq-b@t.dev")
    admin = await _user(pg_session, "rq-boss@t.dev", is_superadmin=True)
    s1 = await _post(pg_session, a, "First")
    s2 = await _post(pg_session, a, "Second")
    s2.snapshot = {**s2.snapshot, "image": "pic1.jpg"}
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        await _profile(c, ta, "ana")
        await _profile(c, tb, "bob")
        r = await c.http.post(f"{APP}/reports", headers=_bearer(tb), json={"kind": "post", "target_id": s1.id, "motive": "harassment"})
        assert r.status_code == 422
        r = await c.http.post(f"{APP}/reports", headers=_bearer(tb), json={"kind": "image", "target_id": s2.id, "motive": "sexual"})
        assert r.status_code == 204

        h = c.as_(admin)
        q = (await h.get("/api/admin/music/social/reviews")).json()
        assert [i["id"] for i in q["items"]] == [s1.id, s2.id] and q["items"][0]["previous"] is None
        assert q["items"][1]["current"]["image"] == "pic1.jpg"
        assert (await h.post(f"/api/admin/music/social/reviews/{s1.id}", json={"action": "ok"})).status_code == 204
        r = await h.post(f"/api/admin/music/social/reviews/{s2.id}", json={"action": "hide_image", "motive": "sexual"})
        assert r.status_code == 204
        assert (await h.get("/api/admin/music/social/reviews")).json()["items"] == []
        rep = (await h.get("/api/admin/music/social/reports?status=hidden")).json()["items"]
        assert [x["kind"] for x in rep] == ["image"]

        await pg_session.refresh(s1)
        s1.snapshot = {**s1.snapshot, "version": 2, "notes": [[0, 1, 90]]}
        await pg_session.commit()
        q = (await h.get("/api/admin/music/social/reviews")).json()["items"]
        assert [i["id"] for i in q] == [s1.id] and q[0]["changed"] == {"notes": True, "image": False, "background": False}
        assert q[0]["previous"]["version"] == 1
        assert (await h.post(f"/api/admin/music/social/reviews/{s1.id}",
                             json={"action": "hide_post", "motive": "sexual"})).status_code == 204
        h.cookies.clear()

        assert (await c.http.get(f"{APP}/sanctions?mark=false", headers=_bearer(ta))).json()["unseen"] == 2
        mine = (await c.http.get(f"{APP}/sanctions", headers=_bearer(ta))).json()
        assert mine["unseen"] == 2 and [x["kind"] for x in mine["items"]] == ["post", "image"]
        assert mine["items"][1]["preview"]["image"] == "pic1.jpg"
        assert (await c.http.get(f"{APP}/sanctions", headers=_bearer(ta))).json()["unseen"] == 0
        assert (await c.http.get(f"{APP}/community/{s1.id}")).status_code == 404
        sid = mine["items"][0]["id"]
        assert (await c.http.post(f"{APP}/sanctions/{sid}/appeal", headers=_bearer(tb), json={"body": "why?"})).status_code == 404
        r = await c.http.post(f"{APP}/sanctions/{sid}/appeal", headers=_bearer(ta), json={"body": "It is a real song"})
        assert r.json()["appeal_status"] == "pending"
        assert (await c.http.post(f"{APP}/sanctions/{sid}/appeal", headers=_bearer(ta), json={"body": "again"})).status_code == 409

        h = c.as_(admin)
        ap = (await h.get("/api/admin/music/social/appeals")).json()
        assert ap["items"][0]["author"] == "ana" and ap["items"][0]["appeal"] == "It is a real song"
        r = await h.patch(f"/api/admin/music/social/appeals/{sid}", json={"action": "reverse"})
        assert r.json()["appeal_status"] == "reversed"
        assert (await h.patch(f"/api/admin/music/social/appeals/{sid}", json={"action": "uphold"})).status_code == 409
        h.cookies.clear()
        assert (await c.http.get(f"{APP}/community/{s1.id}")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_friends_only_posts_show_to_friends_and_the_author(pg_session, ghapp):
    ana, bob, eve, admin = (await _user(pg_session, "fo-a@t.dev"), await _user(pg_session, "fo-b@t.dev"),
                            await _user(pg_session, "fo-e@t.dev"), await _user(pg_session, "fo-adm@t.dev", is_superadmin=True))
    s = await _post(pg_session, ana, "Secret")
    await posts.set_private(pg_session, s.id, True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb, te = await _link(c, ana), await _link(c, bob), await _link(c, eve)
        for t, h in ((ta, "foa"), (tb, "fob"), (te, "foe")):
            await _profile(c, t, h)
        await c.http.put(f"{APP}/friends/fob", headers=_bearer(ta))
        await c.http.put(f"{APP}/friends/foa", headers=_bearer(tb))

        def ids(r):
            return [p["id"] for p in r.json()["items"]]
        assert s.id not in ids(await c.http.get(f"{APP}/community?sort=new"))
        assert s.id not in ids(await c.http.get(f"{APP}/community?sort=new", headers=_bearer(te)))
        assert (await c.http.get(f"{APP}/community/{s.id}", headers=_bearer(te))).status_code == 404
        mine = (await c.http.get(f"{APP}/community?sort=new&author=foa", headers=_bearer(tb))).json()["items"]
        assert [(p["id"], p["friends_only"]) for p in mine] == [(s.id, True)]
        assert (await c.http.get(f"{APP}/community/{s.id}", headers=_bearer(ta))).status_code == 200
        assert (await c.http.get(f"{APP}/community/{s.id}/stats", headers=_bearer(tb))).status_code == 404
        listed = (await c.http.get(f"{APP}/compositions", headers=_bearer(ta))).json()["compositions"]
        assert listed[0]["submission"]["friends_only"] is True
        one = (await c.http.get(f"{APP}/compositions/{s.composition_id}", headers=_bearer(ta))).json()
        assert one["submission"]["friends_only"] is True
        review = f"/api/admin/music/social/reviews/{s.id}"
        assert (await c.http.get(review, headers=_bearer(te))).status_code == 403
        heard = (await c.as_(admin).get(review)).json()
        assert heard["notes"] == s.snapshot["notes"] and heard["friends_only"] is True
    with pytest.raises(HTTPException) as refused:
        await daily.pick(pg_session, s.id)
    assert refused.value.status_code == 409


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_post_stats_for_the_author_and_creator_badge(pg_session, ghapp):
    ana, bob = await _user(pg_session, "st-a@t.dev"), await _user(pg_session, "st-b@t.dev")
    s = await _post(pg_session, ana, "Counted")
    pg_session.add_all([GhFeedEvent(user_id=bob.id, install_id="i1", item=f"p{s.id}", action=a) for a in ("view", "view", "done")])
    pg_session.add(MusicCompositionVote(submission_id=s.id, user_id=bob.id))
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta = await _link(c, ana)
        await _profile(c, ta, "sta")
        out = (await c.http.get(f"{APP}/community/{s.id}/stats", headers=_bearer(ta))).json()
        assert out == {"views": 2, "likes": 1, "full": False}
        assert (await c.http.get(f"{APP}/users/sta")).json()["creator"] is False
        pg_session.add(MusicProGift(user_id=ana.id, plan="creator"))
        await pg_session.commit()
        out = (await c.http.get(f"{APP}/community/{s.id}/stats", headers=_bearer(ta))).json()
        assert (out["full"], out["completes"], out["players"], len(out["curve"])) == (True, 1, 0, 30)
        assert out["curve"][-1]["views"] == 2
        assert (await c.http.get(f"{APP}/users/sta")).json()["creator"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_only_a_participant_reports_a_private_message(pg_session, ghapp):
    from src.ghosthands.social.models import GhMessage, GhThread
    a, b, other = [await _user(pg_session, f"msg-{n}@t.dev") for n in ("a", "b", "c")]
    thread = GhThread(low_id=min(a.id, b.id), high_id=max(a.id, b.id))
    pg_session.add(thread)
    await pg_session.flush()
    msg = GhMessage(thread_id=thread.id, sender_id=a.id, body="secret")
    pg_session.add(msg)
    await pg_session.commit()
    async with Client(pg_session) as c:
        body = {"kind": "message", "target_id": msg.id, "motive": "spam"}
        for user, expected in ((other, 404), (b, 204)):
            r = await c.http.post("/api/music/app/reports", headers=_bearer(await _link(c, user)), json=body)
            assert r.status_code == expected, r.text
