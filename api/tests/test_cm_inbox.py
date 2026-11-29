"""cm.chapote.fr : boîte de réception (commentaires, réponses, réponses privées, mot-clé SHEET,
messages Instagram). APIs simulées ; vraie base jetable."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmComment, CmVideo
from src.services import cm_inbox as inbox
from src.services import instagram_service as ig
from src.services import youtube_service as yt

from test_cm import _ig_api, _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user


def _ts(minutes_ago=5):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_account_comments_actions_and_sheet(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    pg_session.add(CmVideo(platform="instagram", account_id=acc.id, external_id="m1", title="Clair de lune", url="https://ig/r/1"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        s = _service(c.http)
        items = [{"id": "c1", "media_id": "m1", "username": "lea.piano", "user_id": "u1", "text": "SHEET please 🙏", "like_count": 3, "timestamp": _ts(10)},
                 {"id": "c2", "media_id": "m1", "username": "tom", "text": "Magnifique", "like_count": 9, "timestamp": _ts(5)},
                 {"id": "c3", "media_id": "m1", "username": "lea.piano", "user_id": "u1", "text": "sheet!!", "timestamp": _ts(2)},
                 {"id": "r1", "media_id": "m1", "parent_id": "c2", "username": "ghosthands.music", "text": "Merci !", "timestamp": _ts(1)}]
        r = await s.post("/api/cm/routine/comments", json={"username": "@GhostHands.music", "items": items})
        assert r.status_code == 200 and r.json() == {"saved": 4}
        await s.post("/api/cm/routine/comments", json={"username": "ghosthands.music", "items": items[:1]})   # pas de doublon
        h = c.as_(u)
        rows = (await h.get("/api/cm/inbox/comments?sort=likes")).json()
        assert [x["external_id"] for x in rows][:2] == ["c2", "c1"] and rows[0]["video_title"] == "Clair de lune"
        assert len(rows) == 3                       # r1 est la réponse du compte lui-même : pas « à traiter »
        assert len((await h.get("/api/cm/inbox/comments?status=all")).json()) == 4
        acc_caps = (await h.get("/api/cm/inbox/accounts")).json()[0]
        assert acc_caps["source"] == "routine" and acc_caps["reply"] and acc_caps["new"] == 3
        # Réponse tapée dans cm : en file pour la routine, faite par elle.
        cid = next(x["id"] for x in rows if x["external_id"] == "c2")
        r = await h.post(f"/api/cm/comments/{cid}/reply", json={"text": "Merci Tom !"})
        assert r.status_code == 200 and r.json()["pending"] == "reply"
        s = _service(c.http)
        todo = (await s.get("/api/cm/routine/actions")).json()
        assert todo == [{"id": cid, "username": "ghosthands.music", "account": "instagram:@ghosthands.music", "comment_id": "c2", "media_id": "m1", "author": "tom",
                         "type": "reply", "text": "Merci Tom !"}]
        assert (await s.post(f"/api/cm/routine/actions/{cid}/done", json={"ok": True})).status_code == 200
        h = c.as_(u)
        got = (await h.get("/api/cm/inbox/comments?status=replied")).json()
        assert [x["external_id"] for x in got] == ["c2"] and got[0]["reply_text"] == "Merci Tom !"
        # Mot-clé SHEET : une ligne par personne, lien de profil et message privé.
        people = (await h.get("/api/cm/inbox/keyword?word=sheet")).json()
        assert len(people) == 1 and people[0]["author"] == "lea.piano" and people[0]["count"] == 2
        assert people[0]["profile_url"] == "https://www.instagram.com/lea.piano/" and people[0]["dm_url"] == "https://ig.me/m/lea.piano"
        assert people[0]["can_private_reply"] is True
        assert (await h.post(f"/api/cm/comments/{people[0]['id']}/contacted")).status_code == 200
        assert (await h.get("/api/cm/inbox/keyword?word=sheet")).json() == [
            p for p in (await h.get("/api/cm/inbox/keyword?word=sheet")).json() if p["author"] != "lea.piano"]
        # Recherche.
        assert [x["external_id"] for x in (await h.get("/api/cm/inbox/comments?status=all&q=magni")).json()] == ["c2"]
        # Messages privés d'un compte routine : dans Instagram.
        r = await h.get(f"/api/cm/inbox/conversations?account_id={acc.id}")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "permission_pending"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_official_instagram_waits_for_permission_then_works(pg_session, cmenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    pg_session.add(CmVideo(platform="instagram", account_id=acc.id, external_id="m9", title="Nocturne", published_at=utcnow()))
    await pg_session.commit()
    pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id="x1",
                             text="Bravo", author="ana", status="new", published_at=utcnow()))
    await pg_session.commit()
    sent = []

    async def comments(token, media_id, limit=50):
        return [{"id": "x2", "text": "SHEET", "username": "bob", "from": {"id": "77", "username": "bob"},
                 "timestamp": _ts(3), "like_count": 1, "replies": {"data": [{"id": "x3", "text": "merci", "username": "ghosthands.music", "timestamp": _ts(1)}]}}]

    async def reply(token, cid, text):
        sent.append(("reply", cid, text))
        return "rep1"

    async def private(token, uid, cid, text):
        sent.append(("private", cid, text))
        return "dm1"
    monkeypatch.setattr(ig, "media_comments", comments)
    monkeypatch.setattr(ig, "reply_comment", reply)
    monkeypatch.setattr(ig, "private_reply", private)
    async with Client(pg_session) as c:
        h = c.as_(u)
        caps = (await h.get("/api/cm/inbox/accounts")).json()[0]
        assert caps["read"] is False and "Meta" in caps["notice"]
        cid = (await h.get("/api/cm/inbox/comments")).json()[0]["id"]
        # Sans la permission : le commentaire vient de la routine, la réponse lui est confiée.
        r = await h.post(f"/api/cm/comments/{cid}/reply", json={"text": "Merci"})
        assert r.status_code == 200 and r.json()["pending"] == "reply" and sent == []
        assert [a["comment_id"] for a in (await _service(c.http).get("/api/cm/routine/actions")).json()] == ["x1"]
        h = c.as_(u)
        # Permissions accordées (compte reconnecté avec les nouvelles autorisations).
        acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
        await pg_session.commit()
        assert (await h.post("/api/cm/inbox/sync")).json()["comments"] == 2
        r = await h.post(f"/api/cm/comments/{cid}/reply", json={"text": "Merci"})
        assert r.status_code == 200 and r.json()["status"] == "replied" and sent == [("reply", "x1", "Merci")]
        x2 = next(x for x in (await h.get("/api/cm/inbox/comments")).json() if x["external_id"] == "x2")
        r = await h.post(f"/api/cm/comments/{x2['id']}/private-reply", json={"text": "Voici le lien"})
        assert r.status_code == 200 and r.json()["private_replied_at"] and r.json()["status"] == "contacted"
        assert (await h.post(f"/api/cm/comments/{x2['id']}/private-reply", json={"text": "encore"})).status_code == 409


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_comments_need_force_ssl(pg_session, cmenv, monkeypatch):
    """youtube.readonly ne suffit pas pour lire les commentaires (403 en prod) : tout attend youtube.force-ssl."""
    from test_youtube import _account as _yt_account
    u = await _user(pg_session, "a@t.dev")
    acc = await _yt_account(pg_session, owner=u)
    assert inbox.capabilities("youtube", acc)["read"] is False          # désactivé par défaut
    pg_session.add(CmVideo(platform="youtube", account_id=acc.id, external_id="vid1", title="Short", published_at=utcnow()))
    await pg_session.commit()

    from src.core.config import settings
    monkeypatch.setattr(settings, "YOUTUBE_COMMENTS_ENABLED", True)
    caps = inbox.capabilities("youtube", acc)
    assert caps["read"] is False and "Google" in caps["notice"]         # jeton sans force-ssl

    async def threads(token, video_id, limit=50):
        return [{"snippet": {"topLevelComment": {"id": "yc1", "snippet": {"textDisplay": "Super", "authorDisplayName": "@ana",
                                                                          "likeCount": 2, "publishedAt": "2026-11-23T10:00:00Z"}}}}]
    replies = []

    async def reply(token, parent, text):
        replies.append((parent, text))
        return "r1"
    calls = []

    async def counting_threads(token, video_id, limit=50):
        calls.append(video_id)
        return await threads(token, video_id, limit)
    counts = {"vid1": 1}

    async def comment_counts(token, ids):
        return {i: counts.get(i, 0) for i in ids}
    monkeypatch.setattr(yt, "comment_threads", counting_threads)
    monkeypatch.setattr(yt, "comment_counts", comment_counts)
    monkeypatch.setattr(yt, "reply_comment", reply)
    inbox._yt_counts.clear()
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.post("/api/cm/inbox/sync")).json()["comments"] == 0
        acc.scopes = f"{acc.scopes or ''} {yt.SCOPE_FORCE_SSL}"
        await pg_session.commit()
        assert inbox.capabilities("youtube", acc)["read"] is True
        h = c.as_(u)
        assert (await h.post("/api/cm/inbox/sync")).json()["comments"] == 1
        # Relevé planifié : la vidéo n'est relue que si son nombre de commentaires a changé (quota YouTube).
        monkeypatch.setattr(settings, "REDIS_URL", "")
        await inbox.sync_account(pg_session, "youtube", acc)            # 1er relevé planifié : nombre mémorisé
        n_before = len(calls)
        await inbox.sync_account(pg_session, "youtube", acc)            # rien de neuf : pas d'appel
        assert len(calls) == n_before
        counts["vid1"] = 2
        await inbox.sync_account(pg_session, "youtube", acc)            # un commentaire de plus : relu
        assert len(calls) == n_before + 1
        cid = (await h.get("/api/cm/inbox/comments")).json()[0]["id"]
        r = await h.post(f"/api/cm/comments/{cid}/reply", json={"text": "Merci"})
        assert r.status_code == 200 and replies == [("yc1", "Merci")]
        # Masquer = « rejected » (heldForReview n'agit pas sur un commentaire publié) ; remettre à traiter = « published ».
        holds = []

        async def hold(token, cid_, hidden=True):
            holds.append((cid_, hidden))
        monkeypatch.setattr(yt, "hold_comment", hold)
        assert (await h.post(f"/api/cm/comments/{cid}/hide")).json()["status"] == "hidden"
        assert (await h.post(f"/api/cm/comments/{cid}/reopen")).json()["status"] == "new"
        assert holds == [("yc1", True), ("yc1", False)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_messages_respect_24h_window(pg_session, cmenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_MESSAGES])
    await pg_session.commit()
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%S+0000")
    msgs = [{"id": "m1", "message": "salut", "from": {"id": "55", "username": "lea"}, "created_time": old}]
    sent = []

    async def conv(token, cid, limit=30):
        return msgs

    async def send(token, me, to, text):
        sent.append((to, text))
        return "mm"
    monkeypatch.setattr(ig, "conversation_messages", conv)
    monkeypatch.setattr(ig, "send_message", send)
    async with Client(pg_session) as c:
        h = c.as_(u)
        d = (await h.get(f"/api/cm/inbox/conversations/cv1?account_id={acc.id}")).json()
        assert d["can_write"] is False and d["messages"][0]["from"] == "lea"
        r = await h.post(f"/api/cm/inbox/conversations/cv1/send?account_id={acc.id}", json={"text": "hey", "recipient_id": "55"})
        assert r.status_code == 409 and sent == []
        msgs[0]["created_time"] = _ts(30)
        r = await h.post(f"/api/cm/inbox/conversations/cv1/send?account_id={acc.id}", json={"text": "hey", "recipient_id": "55"})
        assert r.status_code == 200 and sent == [("55", "hey")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_thread(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        s = _service(c.http)
        items = [{"id": "c1", "media_id": "m1", "username": "lea", "text": "coucou", "timestamp": _ts(10)},
                 {"id": "r1", "media_id": "m1", "parent_id": "c1", "username": "ghosthands.music", "text": "coucou toi", "timestamp": _ts(5)},
                 {"id": "r2", "media_id": "m1", "parent_id": "c1", "username": "tom", "text": "coucou aussi", "timestamp": _ts(2)},
                 {"id": "c9", "media_id": "m1", "username": "zoe", "text": "autre", "timestamp": _ts(1)}]
        await s.post("/api/cm/routine/comments", json={"username": "ghosthands.music", "items": items})
        s.headers.pop("Authorization")
        h = c.as_(u)
        rows = (await h.get("/api/cm/inbox/comments?status=all")).json()
        r2 = next(x["id"] for x in rows if x["external_id"] == "r2")
        thread = (await h.get(f"/api/cm/inbox/comments/{r2}/thread")).json()
        assert [x["external_id"] for x in thread] == ["c1", "r1", "r2"]
        other = await _user(pg_session, "b@t.dev")
        await pg_session.commit()
        assert (await c.as_(other).get(f"/api/cm/inbox/comments/{r2}/thread")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unread_counter(pg_session, cmenv):
    from src.models.cm_notifications import CmNotification
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    pg_session.add(CmNotification(user_id=u.id, kind="messages", title="Message privé", data={"type": "dm", "account_id": acc.id}))
    await pg_session.commit()
    async with Client(pg_session) as c:
        s = _service(c.http)
        await s.post("/api/cm/routine/comments", json={"username": "ghosthands.music", "items": [
            {"id": "c1", "media_id": "m1", "username": "lea", "text": "a", "timestamp": _ts(3)},
            {"id": "c2", "media_id": "m1", "username": "tom", "text": "b", "timestamp": _ts(2)}]})
        s.headers.pop("Authorization")
        h = c.as_(u)
        assert (await h.get("/api/cm/inbox/unread")).json() == {"comments": 2, "messages": 1, "total": 3}
        assert (await h.get(f"/api/cm/inbox/unread?off=instagram:{acc.id}:comments")).json()["comments"] == 0
        assert (await h.get("/api/cm/inbox/unread?off=messages")).json()["messages"] == 0
        await h.post(f"/api/cm/inbox/messages/seen?account_id={acc.id}")
        assert (await h.get("/api/cm/inbox/unread")).json()["messages"] == 0
