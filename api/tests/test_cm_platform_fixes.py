"""Comportements discutables gardés tels quels pendant la refacto « registre des plateformes », corrigés ensuite.

Un test (au moins) par point ; chacun échouait avant son correctif :
1. stats-500 : GET /stats avec un compte Threads ou une Page Facebook (KeyError -> 500).
2. ig-dm-409 : message privé Instagram avec un jeton expiré (ReconnectRequired -> 500 au lieu de 409).
3. discussion-threads-fb : _own_ids / options de brouillon de l'assistant pour Threads et Facebook.
4. ig-routine-commit : la ligne d'attente d'un compte Instagram « routine » n'était pas commitée.
5. ig-meta-callbacks : rappels Meta d'Instagram (403 sur signature invalide, publications à venir annulées).
6. i18n-private-reply : traductions anglaises des refus de réponse privée.
"""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from src.core.time import utcnow
from src.i18n import tr
from src.models.cm import (T_CANCELLED, T_SCHEDULED, CmAccountStat, CmComment, CmPost, CmTarget, CmVideo, FacebookPage,
                           ThreadsAccount)
from src.services import cm_discussion, facebook_service, threads_service
from src.cm.core import account_data as cm_account_data
from src.cm.apps.espace.assistant import drafts as cm_assistant_drafts
from src.cm import platforms
from src.services import instagram_service as ig

from helpers.cm import IG_APP_ID, SERVICE, _ig_api, _ig_routine, cmenv, meta  # noqa: F401  (fixture)
from helpers.cm import _signed as _ig_signed
from helpers.cm_journey_discussion import disc  # noqa: F401  (fixture)
from helpers.cm_journeys import _prov_user, _start, _video, parcours  # noqa: F401  (fixture)
from helpers.cm_meta import PAGE_A, _page, _threads_acc, metaenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user, mp4_bytes
from helpers.tiktok import _account as _tt_account

KNOWN_METRICS = {"followers", "views", "likes", "comments", "shares", "saves"}


# --------------------------------------------------------------------------
# 1. stats-500
# --------------------------------------------------------------------------

def test_every_platform_declares_stats_metrics():
    """Chaque plateforme déclare ses métriques : la prochaine ne refera pas le 500 de GET /stats."""
    for a in platforms.ALL:
        assert a.stats_metrics is not None, a.name
        assert set(a.stats_metrics) <= KNOWN_METRICS, a.name
        assert not a.stats_metrics or "views" in a.stats_metrics, a.name
        assert "followers" not in a.stats_metrics or a.stats_metrics[0] == "followers", a.name


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_stats_with_threads_and_facebook_accounts(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    tt = await _tt_account(pg_session, owner=u)
    th = await _threads_acc(pg_session, u)
    page = await _page(pg_session, u)
    now = utcnow()
    pg_session.add(CmVideo(platform="tiktok", account_id=tt.id, external_id="t1", published_at=now - timedelta(days=1),
                           views=100, likes=10, comments=1, shares=1))
    pg_session.add(CmVideo(platform="threads", account_id=th.id, external_id="th1",
                           published_at=now - timedelta(days=2), views=50, likes=5, comments=2, shares=3))
    pg_session.add(CmVideo(platform="facebook", account_id=page.id, external_id="fb1",
                           published_at=now - timedelta(days=3), views=70, likes=7, comments=1))
    for p, aid, followers in (("tiktok", tt.id, 1000), ("threads", th.id, 200), ("facebook", page.id, 300)):
        pg_session.add(CmAccountStat(platform=p, account_id=aid, day=now.date(), followers=followers))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.get("/api/cm/stats?days=30")
        assert r.status_code == 200, r.text
        st = r.json()
        assert [p["platform"] for p in st["platforms"]] == ["tiktok", "threads", "facebook"]
        by = {p["platform"]: p for p in st["platforms"]}
        assert by["threads"]["metrics"] == ["followers", "views", "likes", "comments", "shares"]
        assert by["facebook"]["metrics"] == ["followers", "views", "likes", "comments"]
        assert "saves" not in by["threads"]["metrics"] and "saves" not in by["facebook"]["metrics"]
        assert "shares" not in by["facebook"]["metrics"]
        assert set(st["metrics"]) == {"tiktok", "youtube", "instagram", "threads", "facebook", "podcast", "linkedin"}
        assert by["threads"]["views"] == 50 and by["facebook"]["views"] == 70
        assert st["totals"]["views"] == 220 and st["totals"]["followers"] == 1500
        fb_row = next(r for r in st["accounts"] if r["platform"] == "facebook")
        assert fb_row["followers"] == 300

        g = (await h.post("/api/cm/groups", json={"name": "FB", "accounts": [
            {"platform": "facebook", "account_id": page.id}]})).json()
        r = await h.get(f"/api/cm/stats?days=30&group_id={g['id']}")
        assert r.status_code == 200, r.text
        assert [p["platform"] for p in r.json()["platforms"]] == ["facebook"]


# --------------------------------------------------------------------------
# 2. ig-dm-409
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_send_expired_token_is_409(pg_session, cmenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_MESSAGES])
    acc.access_token_expires_at = utcnow() - timedelta(days=1)
    await pg_session.commit()
    calls = []

    async def conv(token, cid, limit=30):
        calls.append("read")
        return []

    async def send(token, me, to, text):
        calls.append("send")
        return "mm"
    monkeypatch.setattr(ig, "conversation_messages", conv)
    monkeypatch.setattr(ig, "send_message", send)
    url = f"/api/cm/inbox/conversations/cv1/send?account_id={acc.id}"
    body = {"text": "hey", "recipient_id": "55"}
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post(url, json=body)
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == "Compte à reconnecter (page Comptes)."
        assert calls == []
        await pg_session.refresh(acc)
        assert acc.needs_reconnect is True
        acc.access_token_enc = None          # jeton illisible / absent : même réponse
        await pg_session.commit()
        r = await h.post(url, json=body, headers={"X-Chapote-Lang": "en"})
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == "Account needs to be reconnected (Accounts page)."
        assert calls == []


# --------------------------------------------------------------------------
# 3. discussion-threads-fb
# --------------------------------------------------------------------------

def test_own_ids_threads_and_facebook():
    assert cm_discussion._own_ids("threads", ThreadsAccount(threads_user_id="111", username="@Moi")) == ({"111"}, {"moi"})
    assert cm_discussion._own_ids("facebook", FacebookPage(page_id="222", name="Ma Page")) == ({"222"}, set())
    assert cm_discussion._own_ids("threads", ThreadsAccount()) == (set(), set())
    assert cm_discussion._own_ids("facebook", FacebookPage()) == (set(), set())


def test_assistant_draft_options_threads_and_facebook():
    o = {"text": "Bonjour", "reply_control": "accounts_you_follow", "topic_tag": "musique", "caption": "c",
         "crossreshare_to_ig": True, "share_to_feed": False, "privacy_status": "public"}
    assert cm_assistant_drafts._clean_options("threads", o, None, True) == {
        "text": "Bonjour", "reply_control": "accounts_you_follow", "topic_tag": "musique", "caption": "c",
        "crossreshare_to_ig": True}
    o = {"title": "T", "format": "reel", "description": "D", "caption": "c", "share_to_feed": True, "tags": ["x"]}
    assert cm_assistant_drafts._clean_options("facebook", o, None, None) == {
        "title": "T", "format": "reel", "description": "D", "caption": "c"}
    # Les autres plateformes ne bougent pas (forme Instagram par défaut).
    assert cm_assistant_drafts._clean_options("instagram", {"caption": "c", "title": "T"}, None, None) == {
        "share_to_feed": True, "caption": "c"}


async def _discussion_ready(c, db, platform):
    """Parcours « discussion » avec un profil Threads ou une Page Facebook (permission de lecture des commentaires),
    publication de test en ligne."""
    await _start(c, "discussion")
    u = await _prov_user(db)
    pid = await _video(c, mp4_bytes(42_000))
    acc = await (_threads_acc(db, u) if platform == "threads" else _page(db, u))
    await db.commit()
    r = await c.http.post("/api/cm/journeys/schedule", json={"targets": [{"platform": platform, "account_id": acc.id}]})
    assert r.status_code == 200, r.text
    t = (await db.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
    t.status, t.external_id, t.url, t.published_at = "PUBLISHED", "p9", "https://example.test/p9", utcnow()
    db.add(CmVideo(platform=platform, account_id=acc.id, external_id="p9", title="Clair de lune", published_at=utcnow()))
    await db.commit()
    return acc


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_discussion_comment_demo_threads(pg_session, disc, metaenv, monkeypatch):
    async def conversation(token, media_id, *a, **kw):
        return [{"id": "r1", "text": "Trop bien !", "username": "ghosthands", "timestamp": utcnow().isoformat() + "Z"},
                {"id": "r2", "text": "Bravo", "username": "lea", "timestamp": utcnow().isoformat() + "Z"}]
    monkeypatch.setattr(threads_service, "conversation", conversation)
    async with Client(pg_session) as c:
        await _discussion_ready(c, pg_session, "threads")
        r = await c.http.get("/api/cm/journeys/discussion/comments")
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["state"] == "ready" and d["platform"] == "threads"
        assert sorted((x["author"], x["mine"]) for x in d["comments"]) == [("ghosthands", True), ("lea", False)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_discussion_comment_demo_facebook(pg_session, disc, metaenv, monkeypatch):
    async def object_comments(token, object_id, *a, **kw):
        return [{"id": "f1", "message": "Merci à tous", "from": {"id": PAGE_A, "name": "Ghost Hands"},
                 "created_time": utcnow().isoformat() + "Z"},
                {"id": "f2", "message": "Bravo", "from": {"id": "77", "name": "Léa"},
                 "created_time": utcnow().isoformat() + "Z"}]
    monkeypatch.setattr(facebook_service, "object_comments", object_comments)
    async with Client(pg_session) as c:
        await _discussion_ready(c, pg_session, "facebook")
        r = await c.http.get("/api/cm/journeys/discussion/comments")
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["state"] == "ready" and d["platform"] == "facebook"
        assert sorted((x["author"], x["mine"]) for x in d["comments"]) == [("Ghost Hands", True), ("Léa", False)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_discussion_comment_demo_facebook_namesake_is_not_mine(pg_session, disc, metaenv, monkeypatch):
    """Un visiteur qui porte le nom de la Page (from.id différent) n'est pas « c'est vous » : seul l'id compte,
    comme FacebookAdapter.is_own_comment."""
    async def object_comments(token, object_id, *a, **kw):
        return [{"id": "f1", "message": "Merci à tous", "from": {"id": PAGE_A, "name": "Ghost Hands"},
                 "created_time": utcnow().isoformat() + "Z"},
                {"id": "f3", "message": "Homonyme", "from": {"id": "999", "name": "Ghost Hands"},
                 "created_time": utcnow().isoformat() + "Z"}]
    monkeypatch.setattr(facebook_service, "object_comments", object_comments)
    async with Client(pg_session) as c:
        await _discussion_ready(c, pg_session, "facebook")
        r = await c.http.get("/api/cm/journeys/discussion/comments")
        assert r.status_code == 200, r.text
        d = r.json()
        assert sorted((x["text"], x["mine"]) for x in d["comments"]) == [("Homonyme", False), ("Merci à tous", True)]


# --------------------------------------------------------------------------
# 4. ig-routine-commit
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_routine_sync_without_stats_keeps_waiting_notice(pg_session, cmenv):
    waiting = "En attente des chiffres de la routine."
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post(f"/api/cm/accounts/instagram/{acc.id}/sync")
        assert r.status_code == 200, r.text
        assert r.json()["stats"]["error"] == waiting
        await pg_session.rollback()          # fin de requête : get_db ferme la session sans commit
        await pg_session.refresh(u)
        accs = (await h.get("/api/cm/accounts")).json()
        assert [a["id"] for a in accs] == [acc.id]
        assert accs[0]["stats"] is not None and accs[0]["stats"]["error"] == waiting
        assert (await pg_session.execute(select(func.count()).select_from(CmAccountStat))).scalar_one() == 1
        # Les chiffres de la routine remplacent la ligne d'attente du jour.
        h.headers["Authorization"] = f"Bearer {SERVICE}"
        r = await h.post("/api/cm/routine/stats", json={"username": acc.username, "followers": 5400, "media_count": 3,
                                                        "videos": [{"external_id": "r1", "views": 1000, "likes": 50}]})
        assert r.status_code == 200, r.text
        assert r.json()["stats"]["error"] is None and r.json()["stats"]["followers"] == 5400
    rows = (await pg_session.execute(select(CmAccountStat))).scalars().all()
    assert len(rows) == 1 and rows[0].error is None and rows[0].followers == 5400


# --------------------------------------------------------------------------
# 5. ig-meta-callbacks
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["deauthorize", "data-deletion"])
async def test_instagram_meta_callbacks_403_and_cancel_scheduled(pg_session, cmenv, meta, route, caplog):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    acc.ig_app_user_id = IG_APP_ID
    post = CmPost(owner_user_id=u.id, title="t", video_size=1)
    pg_session.add(post)
    await pg_session.flush()
    t = CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, status=T_SCHEDULED,
                 scheduled_at=utcnow() + timedelta(days=1))
    pg_session.add(t)
    await pg_session.commit()
    url = f"/api/cm/instagram/{route}"
    async with Client(pg_session) as c:
        caplog.clear()
        r = await c.http.post(url, data={"signed_request": _ig_signed({"user_id": IG_APP_ID}, "faux")})
        assert r.status_code == 403, r.text
        assert any(rec.levelname == "WARNING" and "Instagram" in rec.getMessage() for rec in caplog.records)
        assert all("faux" not in rec.getMessage() for rec in caplog.records)
        r = await c.http.post(url, data={"signed_request": _ig_signed({"user_id": IG_APP_ID}, "faux")},
                              headers={"X-Chapote-Lang": "en"})
        assert r.status_code == 403 and r.json()["detail"] == "Invalid signed_request"
        await pg_session.refresh(acc)
        assert acc.revoked_at is None
        r = await c.http.post(url, data={"signed_request": _ig_signed({"x": 1}, "ig-secret")})
        assert r.status_code == 400 and r.json()["detail"] == "signed_request sans user_id"
        r = await c.http.post(url, data={"signed_request": _ig_signed({"x": 1}, "ig-secret")},
                              headers={"X-Chapote-Lang": "en"})
        assert r.status_code == 400 and r.json()["detail"] == "signed_request without user_id"
        r = await c.http.post(url, data={"signed_request": _ig_signed({"user_id": IG_APP_ID}, "ig-secret")})
        assert r.status_code == 200, r.text
    await pg_session.refresh(acc)
    await pg_session.refresh(t)
    assert acc.revoked_at is not None and acc.access_token_enc is None
    assert (t.status, t.fail_reason) == (T_CANCELLED, cm_account_data.DISCONNECTED)
    # Reconnexion : la publication à venir reprend.
    acc.revoked_at = None
    assert await cm_account_data.on_reconnect(pg_session, "instagram", acc) == 1


# --------------------------------------------------------------------------
# 6. i18n-private-reply
# --------------------------------------------------------------------------

def test_private_reply_refusals_translated():
    assert tr("Réponse privée : Instagram et Pages Facebook seulement.", "en") == \
        "Private reply: Instagram and Facebook Pages only."
    labels = [a.label for a in platforms.INBOX if a.supports_private_reply]
    assert labels and {"Instagram", "Facebook"} <= set(labels)
    for label in labels:        # même construction que cm_inbox.act
        fr = f"{label} n'autorise la réponse privée que 7 jours après le commentaire : écrivez-lui depuis {label}."
        assert tr(fr, "en") == f"{label} only allows a private reply within 7 days of the comment. Message them from {label}."
        assert tr(fr, "fr") == fr


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_private_reply_refusals_in_english(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    th = await _threads_acc(pg_session, u)
    page = await _page(pg_session, u)
    old = utcnow() - timedelta(days=8)
    c_th = CmComment(owner_user_id=u.id, platform="threads", account_id=th.id, external_id="r1", author="lea",
                     text="Bravo", published_at=old)
    c_fb = CmComment(owner_user_id=u.id, platform="facebook", account_id=page.id, external_id="f1", author="Léa",
                     author_id="77", text="Bravo", published_at=old)
    pg_session.add_all([c_th, c_fb])
    await pg_session.commit()
    en = {"X-Chapote-Lang": "en"}
    async with Client(pg_session) as c:
        h = c.as_(u)
        r = await h.post(f"/api/cm/comments/{c_th.id}/private-reply", json={"text": "x"}, headers=en)
        assert r.status_code == 400 and r.json()["detail"] == "Private reply: Instagram and Facebook Pages only."
        r = await h.post(f"/api/cm/comments/{c_fb.id}/private-reply", json={"text": "x"}, headers=en)
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == \
            "Facebook only allows a private reply within 7 days of the comment. Message them from Facebook."
        r = await h.post(f"/api/cm/comments/{c_fb.id}/private-reply", json={"text": "x"})
        assert r.json()["detail"] == \
            "Facebook n'autorise la réponse privée que 7 jours après le commentaire : écrivez-lui depuis Facebook."
