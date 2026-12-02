"""cm.chapote.fr : boîte de réception, rattrapage des commentaires manquants (02/12/2026 : 374 commentaires de
ghost-hands jamais arrivés dans cm, dont un « SHEET »).

- vidéos « en retard » (nombre de commentaires du relevé > commentaires de cm) relues quel que soit leur âge, au-delà
  des 15 vidéos des 30 derniers jours, bornées par passage ;
- pagination complète des commentaires et des réponses (Instagram, YouTube, Facebook, Threads) ;
- POST /inbox/sync : l'échec d'un compte ne fait plus de 500 et n'empêche pas les autres ;
- relecture complète (POST /inbox/sync?full=1) ;
- commentaires anciens retrouvés : ni réponse automatique par mot-clé ni notification ; lignes existantes intactes.
APIs simulées ; vraie base jetable."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import CmComment, CmKeywordSend, CmVideo, InstagramAccount
from src.services import cm_inbox as inbox
from src.services import cm_keywords as kw
from src.services import cm_push
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret

from test_cm import _ig_api, _service, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user


def _ts(days=0, minutes=0):
    return (datetime.now(timezone.utc) - timedelta(days=days, minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S+0000")


async def _reader(db, u, username="ghosthands.music", ig_user_id=None) -> InstagramAccount:
    """Compte Instagram officiel qui lit les commentaires et écrit en privé."""
    acc = await _ig_api(db, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    acc.username = username
    if ig_user_id:
        acc.ig_user_id = ig_user_id
    await db.flush()
    return acc


def _video(acc, ext, days, comments, **kw):
    return CmVideo(platform="instagram", account_id=acc.id, external_id=ext, title=f"Reel {ext}",
                   published_at=utcnow() - timedelta(days=days), comments=comments, **kw)


class FakeComments:
    """media_comments simulé : `by_media[media] = [commentaires]` ; note les médias relus."""

    def __init__(self):
        self.by_media: dict[str, list[dict]] = {}
        self.calls: list[str] = []
        self.fail: dict[str, Exception] = {}

    async def __call__(self, token, media_id, limit=50, max_items=ig.COMMENTS_MAX):
        self.calls.append(media_id)
        if media_id in self.fail:
            raise self.fail[media_id]
        return list(self.by_media.get(media_id, []))

    def add(self, media, n, days=0, prefix=None, text="Bravo"):
        prefix = prefix or media
        self.by_media.setdefault(media, []).extend(
            {"id": f"{prefix}-{i}", "text": text, "username": f"fan{i}", "from": {"id": f"u{i}", "username": f"fan{i}"},
             "timestamp": _ts(days=days), "like_count": 0} for i in range(n))


async def _count(db, acc_id, media=None):
    q = select(func.count()).select_from(CmComment).where(CmComment.account_id == acc_id)
    if media:
        q = q.where(CmComment.media_id == media)
    return (await db.execute(q)).scalar_one()


# --------------------------------------------------------------------------
# Vidéos en retard, au-delà des 15 vidéos des 30 derniers jours
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_gap_videos_beyond_recent_window_are_reread_and_converge(pg_session, cmenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _reader(pg_session, u)
    fake = FakeComments()
    # 20 Reels récents (au-delà des 15 relus à chaque passage), sans commentaire manquant.
    for i in range(20):
        pg_session.add(_video(acc, f"r{i}", days=i * 0.2, comments=0))
    # 5 Reels anciens (45 à 90 jours) dont cm n'a pas tous les commentaires ; écarts 1, 2, 3, 4, 5.
    for i in range(5):
        pg_session.add(_video(acc, f"old{i}", days=45 + i * 10, comments=i + 1))
        fake.add(f"old{i}", i + 1, days=45)
    # Un 6ᵉ ancien sans retard (cm a déjà son commentaire) : jamais relu.
    pg_session.add(_video(acc, "old-ok", days=80, comments=1))
    pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id="k1",
                             media_id="old-ok", text="déjà là", status="replied", published_at=utcnow() - timedelta(days=80)))
    await pg_session.commit()
    acc_id = acc.id
    monkeypatch.setattr(ig, "media_comments", fake)
    monkeypatch.setattr(inbox, "GAP_VIDEOS_PER_PASS", 2)

    # Sans `gaps` (webhook Instagram) : rien que les 15 récents, comme avant.
    await inbox.sync_account(pg_session, "instagram", acc)
    assert len(fake.calls) == 15 and not any(c.startswith("old") for c in fake.calls)

    # Passage planifié : les 2 plus grands écarts d'abord, le reste reporté.
    fake.calls.clear()
    acc = await pg_session.get(InstagramAccount, acc_id)
    await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert [c for c in fake.calls if c.startswith("old")] == ["old4", "old3"]
    rows, deferred = await inbox.gap_videos(pg_session, "instagram", acc_id, limit=2)
    assert [v.external_id for v in rows] == ["old2", "old1"] and deferred == 1
    # Converge en quelques passages (tâche planifiée).
    for _ in range(3):
        acc = await pg_session.get(InstagramAccount, acc_id)
        await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert await _count(pg_session, acc_id) == 1 + 15
    olds = [c for c in fake.calls if c.startswith("old")]
    assert sorted(olds) == ["old0", "old1", "old2", "old3", "old4"]       # chacun relu une seule fois
    v = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "old4"))).scalar_one()
    assert v.inbox_synced_count == 5 and v.inbox_synced_at is not None
    # Nouveaux commentaires arrivés « à traiter » pour la routine (status new, agent todo).
    got = (await pg_session.execute(select(CmComment).where(CmComment.media_id == "old4"))).scalars().all()
    assert {(c.status, c.agent_action) for c in got} == {("new", None)}

    # Écart qui persiste après une relecture complète (commentaire masqué compté par Instagram) : pas relu en boucle…
    v.comments = 6
    await pg_session.commit()
    fake.calls.clear()
    for _ in range(2):
        acc = await pg_session.get(InstagramAccount, acc_id)
        await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert [c for c in fake.calls if c.startswith("old")] == ["old4"]
    # … jusqu'au prochain changement de son nombre de commentaires.
    v = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "old4"))).scalar_one()
    v.comments = 7
    fake.add("old4", 1, prefix="old4-late")
    await pg_session.commit()
    fake.calls.clear()
    acc = await pg_session.get(InstagramAccount, acc_id)
    await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert [c for c in fake.calls if c.startswith("old")] == ["old4"]
    assert await _count(pg_session, acc_id, "old4") == 6


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_scheduled_sync_reads_gaps_and_rate_limit_stops_the_account(pg_session, cmenv, monkeypatch):
    from src.core.config import settings
    monkeypatch.setattr(settings, "REDIS_URL", "")
    u = await _user(pg_session, "a@t.dev")
    acc = await _reader(pg_session, u)
    fake = FakeComments()
    for i in range(4):
        pg_session.add(_video(acc, f"old{i}", days=60 + i, comments=2))
        fake.add(f"old{i}", 2, days=60)
    await pg_session.commit()
    acc_id = acc.id
    monkeypatch.setattr(ig, "media_comments", fake)
    # 2ᵉ vidéo : limite de requêtes Instagram -> le passage du compte s'arrête là (la 1ʳᵉ reste enregistrée).
    fake.fail["old1"] = ig.InstagramError("rate_limited", "", 400)
    await inbox.sync_due(pg_session)
    assert fake.calls == ["old0", "old1"]
    assert await _count(pg_session, acc_id) == 2
    # Vidéo supprimée chez Instagram : notée relue, les autres continuent.
    fake.fail = {"old2": ig.InstagramError("no_access", "", 400)}
    fake.calls.clear()
    acc = await pg_session.get(InstagramAccount, acc_id)
    await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert fake.calls == ["old1", "old2", "old3"]
    assert await _count(pg_session, acc_id) == 6
    assert (await inbox.gap_videos(pg_session, "instagram", acc_id)) == ([], 0)


# --------------------------------------------------------------------------
# Pagination des commentaires et des réponses
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_pagination_comments_and_replies(pg_session, cmenv, monkeypatch):
    seen = []

    def handler(request: httpx.Request):
        path, after = request.url.path, request.url.params.get("after")
        seen.append((path.rsplit("/", 2)[-2:], after))
        if path.endswith("/m1/comments"):
            if after is None:
                data = [{"id": f"c{i}", "text": "top", "username": f"a{i}", "timestamp": _ts(minutes=i)} for i in range(50)]
                # Le premier commentaire a plus de réponses que la page incluse.
                data[0]["replies"] = {"data": [{"id": "c0-r0", "text": "r", "username": "x", "timestamp": _ts()}],
                                      "paging": {"cursors": {"after": "R1"}, "next": "https://graph/next"}}
                return httpx.Response(200, json={"data": data, "paging": {"cursors": {"after": "P2"}, "next": "https://graph/p2"}})
            if after == "P2":
                return httpx.Response(200, json={"data": [{"id": "c50", "text": "SHEET", "username": "lea", "timestamp": _ts()}],
                                                 "paging": {"cursors": {"after": "P3"}}})          # pas de « next » : fin
        if path.endswith("/c0/replies"):
            if after is None:
                return httpx.Response(200, json={"data": [{"id": f"c0-r{i}", "text": "r", "username": "x", "timestamp": _ts()}
                                                          for i in range(50)],
                                                 "paging": {"cursors": {"after": "Q2"}, "next": "https://graph/q2"}})
            return httpx.Response(200, json={"data": [{"id": "c0-r50", "text": "r", "username": "x", "timestamp": _ts()}]})
        return httpx.Response(404, json={"error": {"message": "x", "code": 100}})

    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))
    got = await ig.media_comments("tok", "m1")
    assert len(got) == 51 and got[-1]["id"] == "c50"
    assert ig.replies_truncated(got[0]) and not ig.replies_truncated(got[1])
    assert len(await ig.media_comments("tok", "m1", max_items=20)) == 20          # plafond par vidéo
    reps = await ig.comment_replies("tok", "c0")
    assert len(reps) == 51

    u = await _user(pg_session, "a@t.dev")
    acc = await _reader(pg_session, u)
    pg_session.add(_video(acc, "m1", days=60, comments=102))
    await pg_session.commit()
    v = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "m1"))).scalar_one()
    assert await inbox.sync_one_video(pg_session, "instagram", acc, v) == 51 + 51
    rows = (await pg_session.execute(select(CmComment).where(CmComment.parent_external_id == "c0"))).scalars().all()
    assert len(rows) == 51


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_pagination_threads_and_replies(pg_session, cmenv, monkeypatch):
    from src.core.config import settings
    from test_youtube import _account as _yt_account

    def item(cid, parent=None):
        sn = {"textDisplay": "Super", "authorDisplayName": "@ana", "publishedAt": "2026-11-01T10:00:00Z"}
        if parent:
            sn["parentId"] = parent
        return {"id": cid, "snippet": sn}

    def handler(request: httpx.Request):
        p, tok = request.url.path, request.url.params.get("pageToken")
        if p.endswith("/commentThreads"):
            if tok is None:
                threads = [{"snippet": {"topLevelComment": item(f"t{i}"), "totalReplyCount": 0}} for i in range(100)]
                threads[0] = {"snippet": {"topLevelComment": item("t0"), "totalReplyCount": 7},
                              "replies": {"comments": [item(f"t0-r{i}", "t0") for i in range(5)]}}
                return httpx.Response(200, json={"items": threads, "nextPageToken": "N2"})
            return httpx.Response(200, json={"items": [{"snippet": {"topLevelComment": item("t100"), "totalReplyCount": 0}}]})
        if p.endswith("/comments") and request.url.params.get("parentId") == "t0":
            if tok is None:
                return httpx.Response(200, json={"items": [item(f"t0-r{i}", "t0") for i in range(4)], "nextPageToken": "R2"})
            return httpx.Response(200, json={"items": [item(f"t0-r{i}", "t0") for i in range(4, 7)]})
        return httpx.Response(404, json={"error": {"message": "x", "errors": [{"reason": "videoNotFound"}]}})

    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(handler))
    assert len(await yt.comment_threads("tok", "vid1")) == 101
    assert len(await yt.comment_replies("tok", "t0")) == 7

    monkeypatch.setattr(settings, "YOUTUBE_COMMENTS_ENABLED", True)
    u = await _user(pg_session, "a@t.dev")
    acc = await _yt_account(pg_session, owner=u)
    acc.scopes = f"{acc.scopes or ''} {yt.SCOPE_FORCE_SSL}"
    pg_session.add(CmVideo(platform="youtube", account_id=acc.id, external_id="vid1", title="Short",
                           published_at=utcnow() - timedelta(days=90), comments=108))
    await pg_session.commit()

    async def token(db, a):
        return "tok"
    monkeypatch.setattr(yt, "valid_access_token", token)
    v = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "vid1"))).scalar_one()
    assert await inbox.sync_one_video(pg_session, "youtube", acc, v) == 101 + 7
    rows = (await pg_session.execute(select(CmComment).where(CmComment.parent_external_id == "t0"))).scalars().all()
    assert sorted(r.external_id for r in rows) == sorted(f"t0-r{i}" for i in range(7))


@pytest.mark.asyncio
async def test_facebook_and_threads_pagination(monkeypatch):
    calls = []

    async def fb_request(method, url, **kw):
        after = (kw.get("params") or {}).get("after")
        calls.append((url.rsplit("/", 2)[-2:], after))
        if url.endswith("/p1/comments"):
            if after is None:
                return {"data": [{"id": "f1", "comments": {"data": [{"id": "f1-r0"}], "paging": {"next": "x", "cursors": {"after": "C"}}}}],
                        "paging": {"cursors": {"after": "A2"}, "next": "x"}}
            return {"data": [{"id": "f2"}]}
        if url.endswith("/f1/comments"):
            return {"data": [{"id": "f1-r0"}, {"id": "f1-r1"}] if after is None else [{"id": "f1-r2"}],
                    "paging": {"cursors": {"after": "B"}, "next": "x"} if after is None else {}}
        raise AssertionError(url)

    monkeypatch.setattr(fb, "_request", fb_request)
    got = await fb.object_comments("tok", "p1")
    assert [c["id"] for c in got] == ["f1", "f2"]
    assert fb.replies_truncated(got[0]) and not fb.replies_truncated(got[1])
    assert [c["id"] for c in await fb.comment_replies("tok", "f1")] == ["f1-r0", "f1-r1", "f1-r2"]

    async def th_request(method, url, **kw):
        after = (kw.get("params") or {}).get("after")
        if after is None:
            return {"data": [{"id": "t1"}], "paging": {"cursors": {"after": "Z"}, "next": "x"}}
        return {"data": [{"id": "t2"}], "paging": {"cursors": {"after": "Y"}}}
    monkeypatch.setattr(th, "_request", th_request)
    assert [c["id"] for c in await th.conversation("tok", "post1")] == ["t1", "t2"]


# --------------------------------------------------------------------------
# POST /inbox/sync : un compte en échec n'arrête pas les autres (500 en production)
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sync_now_survives_a_failing_account(pg_session, cmenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    a1 = await _reader(pg_session, u, "first.acc", ig_user_id="1001")
    a2 = await _reader(pg_session, u, "second.acc", ig_user_id="1002")
    pg_session.add(_video(a1, "m-a", days=1, comments=1))
    pg_session.add(_video(a2, "m-b", days=1, comments=1))
    await pg_session.commit()
    fake = FakeComments()
    fake.add("m-a", 1)
    fake.add("m-b", 1)
    first = []

    async def flaky(token, media_id, limit=50, max_items=ig.COMMENTS_MAX):
        if not first:                       # le premier compte relu tombe en panne (jeton refusé)
            first.append(media_id)
            raise ig.InstagramError("invalid_token", "", 401)
        return await fake(token, media_id)
    monkeypatch.setattr(ig, "media_comments", flaky)
    ids = {a1.id: "m-a", a2.id: "m-b"}
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/inbox/sync")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["comments"] == 1 and len(body["errors"]) == 1
        failed = int(body["errors"][0].split(":")[1])
        ok_media = next(m for aid, m in ids.items() if aid != failed)
        assert fake.calls == [ok_media]
        assert await _count(pg_session, next(a for a in ids if a != failed)) == 1


# --------------------------------------------------------------------------
# Relecture complète, mot-clé et notifications, lignes existantes
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_full_backfill_old_comments_no_keyword_no_notification_existing_untouched(pg_session, cmenv, monkeypatch):
    from types import SimpleNamespace as NS
    u = await _user(pg_session, "a@t.dev")
    acc = await _reader(pg_session, u)
    fake = FakeComments()
    for i in range(5):
        pg_session.add(_video(acc, f"v{i}", days=20 + i, comments=None if i == 4 else 2))
    pg_session.add(_video(acc, "v-zero", days=30, comments=0))         # aucun commentaire : pas relue
    fake.add("v0", 1, days=21, prefix="old-sheet", text="SHEET")       # « SHEET » d'il y a 3 semaines
    fake.add("v1", 1, days=0, prefix="fresh-sheet", text="SHEET please")   # « SHEET » de ce matin, sous un vieux Reel
    fake.add("v2", 2, days=22)
    # Ligne déjà traitée (répondue par la routine, « Traité MCP ») : relue, jamais remise à traiter.
    pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id="v2-0",
                             media_id="v2", text="ancien texte", status="replied", reply_text="Merci !",
                             agent_action="replied", agent_processed_by="routine", agent_processed_at=utcnow(),
                             published_at=utcnow() - timedelta(days=22)))
    await pg_session.commit()
    uid, acc_id = u.id, acc.id
    monkeypatch.setattr(ig, "media_comments", fake)
    monkeypatch.setattr(inbox, "FULL_VIDEOS_PER_CALL", 2)
    sent = []

    async def private(token, ig_user_id, cid, text):
        sent.append(cid)
        return "dm1"
    async def conv_with(token, ig_user_id, user_id):
        return []
    monkeypatch.setattr(ig, "private_reply", private)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    async with Client(pg_session) as c:
        h = c.as_(NS(id=uid))
        assert (await h.post("/api/cm/inbox/keyword-rules", json={
            "words": ["sheet"], "messages": ["Voici la partition"], "auto": True,
            "accounts": [f"instagram:{acc_id}"]})).status_code == 201
        s = _service(c.http)
        r = (await s.post("/api/cm/inbox/sync?full=1")).json()
        assert r["videos"] == 2 and r["remaining"] == 3 and r["errors"] == []
        r = (await s.post("/api/cm/inbox/sync?full=1")).json()
        assert r["videos"] == 2 and r["remaining"] == 1
        r = (await s.post("/api/cm/inbox/sync?full=1")).json()
        assert r["videos"] == 1 and r["remaining"] == 0
        assert (await s.post("/api/cm/inbox/sync?full=1")).json()["videos"] == 0
    assert sorted(fake.calls) == ["v0", "v1", "v2", "v3", "v4"]           # chaque vidéo une fois, pas v-zero
    rows = {c.external_id: c for c in (await pg_session.execute(select(CmComment))).scalars().all()}
    assert rows["old-sheet-0"].status == "new" and rows["old-sheet-0"].agent_action is None
    kept = rows["v2-0"]
    await pg_session.refresh(kept)
    assert (kept.status, kept.reply_text, kept.agent_action, kept.agent_processed_by) == ("replied", "Merci !", "replied", "routine")
    # Notifications : seulement le commentaire récent (pas les anciens retrouvés).
    from src.models.cm_notifications import CmNotification
    await cm_push.collect(pg_session)
    bells = (await pg_session.execute(select(CmNotification).where(CmNotification.kind == "comments"))).scalars().all()
    assert [(b.data["count"], b.data["comment_id"]) for b in bells] == [(1, rows["fresh-sheet-0"].id)]
    # Mot-clé : le « SHEET » de ce matin part, celui d'il y a 3 semaines non (réponse privée refusée après 7 jours).
    await kw.auto_due(pg_session)
    assert sent == ["fresh-sheet-0"]
    sends = (await pg_session.execute(select(CmKeywordSend))).scalars().all()
    assert [s.comment_id for s in sends] == [rows["fresh-sheet-0"].id]
