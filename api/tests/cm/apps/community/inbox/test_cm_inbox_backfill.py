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

import logging
import httpx
import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.models.cm import CmComment, CmKeywordSend, CmVideo, InstagramAccount
from src.cm.apps.community.inbox import service as inbox
from src.cm import platforms
from src.cm.apps.community.keywords import service as kw
from src.cm.core import push as cm_push
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import youtube_service as yt

from helpers.cm import _ig_api, _service, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user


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
        self.deep: dict[str, bool] = {}          # dernière lecture : toutes les pages (True) ou la première (False)

    async def __call__(self, token, media_id, limit=50, max_items=None):
        self.calls.append(media_id)
        self.deep[media_id] = max_items is not None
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
    assert not any(fake.deep.values())                  # vidéos récentes : la première page seulement (1 appel)

    # Passage planifié : les 2 plus grands écarts d'abord, le reste reporté.
    fake.calls.clear()
    acc = await pg_session.get(InstagramAccount, acc_id)
    await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert [c for c in fake.calls if c.startswith("old")] == ["old4", "old3"]
    assert fake.deep["old4"] and fake.deep["old3"]      # vidéos en retard : toutes les pages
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
    # Par défaut (vidéos récentes, webhook) : la première page seulement, 1 appel.
    assert len(await ig.media_comments("tok", "m1")) == 50 and len(seen) == 1
    got = await ig.media_comments("tok", "m1", max_items=ig.COMMENTS_MAX)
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
    # Lecture d'une vidéo récente : première page et réponses incluses, sans /replies.
    seen.clear()
    assert await inbox.sync_one_video(pg_session, "instagram", acc, v) == 50 + 1
    assert [p for p, _ in seen] == [["m1", "comments"]]
    # Relecture complète : toutes les pages, toutes les réponses.
    got, read, stop = await inbox._read_videos(pg_session, platforms.get("instagram"), acc, [v], "tok")
    assert (got, read, stop) == (51 + 51, 1, None)
    rows = (await pg_session.execute(select(CmComment).where(CmComment.parent_external_id == "c0"))).scalars().all()
    assert len(rows) == 51


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_pagination_threads_and_replies(pg_session, cmenv, monkeypatch):
    from src.core.config import settings
    from helpers.youtube import _account as _yt_account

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
    assert len(await yt.comment_threads("tok", "vid1")) == 100                       # première page seulement
    assert len(await yt.comment_threads("tok", "vid1", max_items=yt.THREADS_MAX)) == 101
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
    monkeypatch.setattr(settings, "REDIS_URL", "")
    inbox._yt_counts.clear()
    v = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "vid1"))).scalar_one()
    got, read, stop = await inbox._read_videos(pg_session, platforms.get("youtube"), acc, [v], "tok")
    assert (got, read, stop) == (101 + 7, 1, None)
    # Nombre du relevé retenu : le passage suivant des vidéos récentes ne la relit pas s'il n'a pas changé.
    assert await inbox._seen_count(f"{acc.id}:vid1") == 108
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
    assert [c["id"] for c in await fb.object_comments("tok", "p1")] == ["f1"]          # première page seulement
    got = await fb.object_comments("tok", "p1", max_items=fb.COMMENTS_MAX)
    assert [c["id"] for c in got] == ["f1", "f2"]
    assert fb.replies_truncated(got[0]) and not fb.replies_truncated(got[1])
    assert [c["id"] for c in await fb.comment_replies("tok", "f1")] == ["f1-r0", "f1-r1", "f1-r2"]

    async def th_request(method, url, **kw):
        after = (kw.get("params") or {}).get("after")
        if after is None:
            return {"data": [{"id": "t1"}], "paging": {"cursors": {"after": "Z"}, "next": "x"}}
        return {"data": [{"id": "t2"}], "paging": {"cursors": {"after": "Y"}}}
    monkeypatch.setattr(th, "_request", th_request)
    assert [c["id"] for c in await th.conversation("tok", "post1")] == ["t1"]
    assert [c["id"] for c in await th.conversation("tok", "post1", max_items=th.CONVERSATION_MAX)] == ["t1", "t2"]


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

    async def flaky(token, media_id, limit=50, max_items=None):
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
        assert r["videos"] == 2 and r["remaining"] == 3 and r["errors"] == [] and r["blocked"] == 0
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


# --------------------------------------------------------------------------
# Erreurs pendant une relecture complète (revue du 03/12/2026)
# --------------------------------------------------------------------------

def _c(cid, n_replies=0, days=50, text="x"):
    return {"id": cid, "text": text, "username": "fan", "from": {"id": "u1", "username": "fan"}, "timestamp": _ts(days=days),
            "replies": {"data": [{"id": f"{cid}-e{i}", "text": "r", "username": "fan", "timestamp": _ts(days=days)}
                                 for i in range(n_replies)]}}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reply_errors_never_lose_what_was_read(pg_session, cmenv, monkeypatch):
    """Réponses d'un commentaire supprimé entre-temps (Instagram 100) : le reste de la vidéo est lu et la vidéo notée
    relue ; panne passagère au milieu d'une vidéo : ce qui a été lu est gardé, la vidéo n'est PAS notée relue
    (retentée), et laissée seulement après MAX_VIDEO_FAILURES passages en échec où le compte se lit."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _reader(pg_session, u)
    pg_session.add(_video(acc, "r", days=1, comments=0))            # vidéo récente : le compte se lit
    pg_session.add(_video(acc, "a", days=60, comments=60))
    pg_session.add(_video(acc, "b", days=61, comments=10))
    await pg_session.commit()
    acc_id = acc.id
    by = {"r": [], "a": [_c("a1", 25), _c("a2", 25), _c("a3")], "b": [_c("b1"), _c("b2", 25)]}
    calls = []

    async def media(token, media_id, limit=50, max_items=None):
        calls.append(media_id)
        return by[media_id]

    async def replies(token, cid, limit=50, max_items=ig.REPLIES_MAX):
        if cid == "a1":
            raise ig.InstagramError("ig_100", "Object does not exist", 400)
        if cid == "a2":
            return [{"id": f"a2-r{i}", "text": "r", "username": "fan", "timestamp": _ts(days=50)} for i in range(26)]
        raise ig.InstagramError("ig_2", "Service temporarily unavailable", 500, transient=True)
    monkeypatch.setattr(ig, "media_comments", media)
    monkeypatch.setattr(ig, "comment_replies", replies)

    await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert await _count(pg_session, acc_id, "a") == 1 + 25 + 1 + 26 + 1        # réponses incluses de a1 gardées
    assert await _count(pg_session, acc_id, "b") == 2                          # lu avant la panne : gardé
    va = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "a"))).scalar_one()
    vb = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "b"))).scalar_one()
    await pg_session.refresh(va)
    await pg_session.refresh(vb)
    assert va.inbox_synced_count == 60
    assert vb.inbox_synced_at is None and vb.inbox_sync_failures == 1          # retentée au passage suivant
    for _ in range(MAX := inbox.MAX_VIDEO_FAILURES - 1):
        acc = await pg_session.get(InstagramAccount, acc_id)
        await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    await pg_session.refresh(vb)
    assert vb.inbox_synced_count == 10 and vb.inbox_sync_failures == 0          # laissée après 3 échecs
    assert calls.count("b") == 1 + MAX
    calls.clear()
    acc = await pg_session.get(InstagramAccount, acc_id)
    await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert "b" not in calls                                                      # jusqu'au prochain changement


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failing_video_never_blocks_the_queue(pg_session, cmenv, monkeypatch):
    """Une vidéo qui échoue toujours (Instagram 1 « reduce the amount of data » sur un Reel viral, le plus grand écart)
    n'empêche pas les autres vidéos en retard d'être lues au même passage, puis est laissée."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _reader(pg_session, u)
    fake = FakeComments()
    pg_session.add(_video(acc, "r", days=1, comments=0))
    pg_session.add(_video(acc, "big", days=40, comments=900))
    for i in range(2):
        pg_session.add(_video(acc, f"s{i}", days=50 + i, comments=2))
        fake.add(f"s{i}", 2, days=50)
    await pg_session.commit()
    acc_id = acc.id
    fake.fail["big"] = ig.InstagramError("ig_1", "Please reduce the amount of data you're asking for", 500, transient=True)
    monkeypatch.setattr(ig, "media_comments", fake)
    await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert [c for c in fake.calls if c != "r"] == ["big", "s0", "s1"]
    assert await _count(pg_session, acc_id) == 4
    for _ in range(inbox.MAX_VIDEO_FAILURES - 1):
        acc = await pg_session.get(InstagramAccount, acc_id)
        await inbox.sync_account(pg_session, "instagram", acc, gaps=True)
    assert (await inbox.gap_videos(pg_session, "instagram", acc_id)) == ([], 0)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unknown_or_account_wide_errors_never_mark_videos_read(pg_session, cmenv, monkeypatch):
    """Erreur inconnue sur toutes les vidéos (le compte ne se lit pas) : rien n'est noté relu, le passage s'arrête après
    MAX_FAILURES_IN_ROW échecs ; limite par cas d'usage (80002) : arrêt aussitôt. La relecture complète n'est pas
    « finie » pour autant (`remaining` inchangé, compte dans `stopped`)."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _reader(pg_session, u)
    fake = FakeComments()
    for i in range(4):
        pg_session.add(_video(acc, f"v{i}", days=20 + i, comments=3))
        fake.fail[f"v{i}"] = ig.InstagramError("ig_3", "Application does not have the capability", 400)
    await pg_session.commit()
    acc_id = acc.id
    monkeypatch.setattr(ig, "media_comments", fake)
    out = await inbox.backfill(pg_session, [("instagram", InstagramAccount, acc_id)])
    assert fake.calls == ["v0", "v1"]
    assert (out["videos"], out["remaining"], out["stopped"], out["errors"]) == (0, 4, [f"instagram:{acc_id}"], [])
    fake.calls.clear()
    fake.fail = {f"v{i}": ig.InstagramError("ig_80002", "rate limit", 400) for i in range(4)}
    out = await inbox.backfill(pg_session, [("instagram", InstagramAccount, acc_id)])
    assert fake.calls == ["v0"] and out["remaining"] == 4 and out["stopped"] == [f"instagram:{acc_id}"]
    n_synced = (await pg_session.execute(select(func.count()).select_from(CmVideo)
                                         .where(CmVideo.inbox_synced_at.is_not(None)))).scalar_one()
    fails = (await pg_session.execute(select(func.max(CmVideo.inbox_sync_failures)))).scalar_one()
    assert n_synced == 0 and fails == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_gap_selection_hidden_rows_and_changed_counts(pg_session, cmenv):
    """Commentaires masqués par cm (YouTube les retire de son nombre) : ne cachent pas un commentaire manquant ;
    vidéo relue entièrement dont le nombre a changé : relue même sans écart visible (commentaire supprimé par son
    auteur)."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _reader(pg_session, u)
    pg_session.add(_video(acc, "h", days=90, comments=12))
    for i in range(12):
        pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=f"h{i}",
                                 media_id="h", text="x", status="hidden" if i < 2 else "new",
                                 agent_action="hidden" if i == 2 else None))
    pg_session.add(_video(acc, "d", days=80, comments=5, inbox_synced_count=5, inbox_synced_at=utcnow()))
    for i in range(5):
        pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=f"d{i}",
                                 media_id="d", text="x", status="new"))
    pg_session.add(_video(acc, "ok", days=70, comments=1))
    pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id="ok0",
                             media_id="ok", text="x", status="new"))
    await pg_session.commit()
    rows, _ = await inbox.gap_videos(pg_session, "instagram", acc.id)
    assert [v.external_id for v in rows] == ["h"]                    # 12 sur la plateforme, 9 visibles dans cm
    d = (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "d"))).scalar_one()
    d.comments = 6                                                   # +2 nouveaux, -1 supprimé : 6 = 6 dans cm
    pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id="d5",
                             media_id="d", text="x", status="new"))
    await pg_session.commit()
    rows, _ = await inbox.gap_videos(pg_session, "instagram", acc.id)
    assert [v.external_id for v in rows] == ["h", "d"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_backfill_blocked_partial_and_retention(pg_session, cmenv, monkeypatch):
    """Compte en erreur d'accès : ses vidéos dans `blocked`, pas dans `remaining` ; durée de l'appel dépassée :
    `partial` (rappeler tout de suite), pas `stopped` ; commentaire publié il y a plus de 12 mois : pas ajouté."""
    import asyncio
    u = await _user(pg_session, "a@t.dev")
    a1 = await _reader(pg_session, u, "first.acc", ig_user_id="1001")
    a2 = await _reader(pg_session, u, "second.acc", ig_user_id="1002")
    pg_session.add(_video(a1, "x1", days=10, comments=1))
    pg_session.add(_video(a1, "x2", days=11, comments=1))
    for i in range(3):
        pg_session.add(_video(a2, f"y{i}", days=400 + i, comments=2))
    await pg_session.commit()
    ids = (a1.id, a2.id)
    fake = FakeComments()
    for i in range(3):
        fake.by_media[f"y{i}"] = [_c(f"y{i}-old", days=400), _c(f"y{i}-new", days=10)]
    fake.fail = {"x1": ig.InstagramError("invalid_token", "", 401), "x2": ig.InstagramError("invalid_token", "", 401)}

    async def slow(token, media_id, limit=50, max_items=None):
        if media_id.startswith("y"):
            await asyncio.sleep(0.25)
        return await fake(token, media_id, limit, max_items)
    monkeypatch.setattr(ig, "media_comments", slow)
    accounts = [("instagram", InstagramAccount, ids[0]), ("instagram", InstagramAccount, ids[1])]
    out = await inbox.backfill(pg_session, accounts, budget=0.4)
    assert out["errors"] == [f"instagram:{ids[0]}"] and out["blocked"] == 2
    assert out["partial"] == [f"instagram:{ids[1]}"] and out["stopped"] == []
    assert out["videos"] == 2 and out["remaining"] == 1
    out = await inbox.backfill(pg_session, accounts[1:])
    assert out["remaining"] == 0 and out["videos"] == 1
    got = {c.external_id for c in (await pg_session.execute(select(CmComment))).scalars().all()}
    assert got == {"y0-new", "y1-new", "y2-new"}                     # ceux d'il y a 400 jours : pas ajoutés


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_youtube_full_backfill_only_videos_with_a_gap(pg_session, cmenv):
    """YouTube (quota partagé) : la relecture complète ne prend que les vidéos où il manque des commentaires."""
    from helpers.youtube import _account as _yt_account
    u = await _user(pg_session, "a@t.dev")
    acc = await _yt_account(pg_session, owner=u)
    for ext, n in (("y1", 3), ("y2", 2), ("y3", None), ("y4", 0)):
        pg_session.add(CmVideo(platform="youtube", account_id=acc.id, external_id=ext, title=ext,
                               published_at=utcnow() - timedelta(days=50), comments=n))
    for i in range(2):
        pg_session.add(CmComment(owner_user_id=u.id, platform="youtube", account_id=acc.id, external_id=f"c{i}",
                                 media_id="y2", text="x", status="new"))
    await pg_session.commit()
    rows = (await pg_session.execute(inbox._full_query("youtube", acc.id))).scalars().all()
    assert [v.external_id for v in rows] == ["y1"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_scheduled_sync_error_logs_platform_code(pg_session, cmenv, monkeypatch, caplog):
    from src.core.config import settings
    monkeypatch.setattr(settings, "REDIS_URL", "")

    async def refused(*_a, **_k):
        raise yt.YouTubeError("commentsDisabled", "off", 403)

    async def free(*_a, **_k):
        return True

    monkeypatch.setattr(inbox, "sync_account", refused)
    monkeypatch.setattr(inbox.sync_lock, "claim", free)
    caplog.set_level(logging.INFO)
    await _reader(pg_session, await _user(pg_session, "a@t.dev"))
    await pg_session.commit()
    await inbox.sync_due(pg_session)
    assert "non relus (commentsDisabled)" in caplog.text
