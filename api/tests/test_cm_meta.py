"""cm.chapote.fr — Threads et Pages Facebook (app Meta « Chapote Publisher »).

Meta est simulé (httpx.MockTransport sur services/meta_graph) : AUCUN appel réel. Vraie base jetable (`real_db`).

Couvre : vérification du signed_request (valide, mauvaise clé, modifié, expiré, futur, algorithme), rappels de
désautorisation et de suppression des données (Threads : clé de l'app Threads ; Facebook : clé de l'app Meta),
page publique de suivi ; connexion Threads (URL d'autorisation, échange, jeton long chiffré, rafraîchissement) ;
connexion Facebook Login for Business (config_id sans scope, choix des Pages, jeton de Page chiffré) ;
publications Threads (texte, image, vidéo, carrousel) et Facebook (texte + lien, photo, Reel) jusqu'à « publié ».
"""
import base64
import hashlib
import hmac
import json
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from src.core import database
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (CmAccountStat, CmComment, CmKeywordRule, CmKeywordSend, CmPost, CmTarget, CmVideo, FacebookPage,
                           IgDeletionRequest, ThreadsAccount)
from src.routers import cm_meta
from src.services import cm_inbox_actions as actions
from src.services import cm_jobs
from src.services import facebook_service as fb
from src.services import meta_graph
from src.services import threads_service as th
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.rate_limit import RateLimiter

from test_cm import cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user, mp4_bytes

TH_SECRET = "threads-test-secret"
META_SECRET = "meta-test-secret"
TH_USER = "25000000000000001"
FB_USER = "10000000000000001"        # ID « app-scoped » de la personne Facebook
PAGE_A, PAGE_B = "100200300", "100200301"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 2000


def _signed(payload: dict, secret: str) -> str:
    def b64(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).decode().rstrip("=")
    body = b64(json.dumps(payload).encode())
    sig = b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"{sig}.{body}"


def _payload(user_id: str, **kw) -> dict:
    now = int(time.time())
    return {"algorithm": "HMAC-SHA256", "issued_at": now, "expires": now + 3600, "user_id": user_id, **kw}


# --------------------------------------------------------------------------
# Faux Meta (Threads + Facebook)
# --------------------------------------------------------------------------

class FakeMeta:
    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.containers: dict[str, dict] = {}
        self.status_seq: dict[str, list] = {}
        self.fb_posts: list[dict] = []
        self.reel_uploads: list[dict] = []
        self.n = 0
        self.share_status = "SUCCESS"       # crossreshare_to_ig_status renvoyé par threads_publish

    def _new(self, data: dict) -> str:
        self.n += 1
        cid = f"c{self.n}"
        self.containers[cid] = data
        return cid

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        host, path = req.url.host, req.url.path
        form = parse_qs(req.content.decode()) if req.content and req.method == "POST" else {}
        q = parse_qs(req.url.query.decode())
        if host == "graph.threads.com":
            return self._threads(req, path, form, q)
        if host in ("graph.facebook.com", "graph-video.facebook.com", "rupload.facebook.com"):
            return self._facebook(req, host, path, form, q)
        return httpx.Response(404, json={"error": {"message": host, "code": 100}})

    def _threads(self, req, path, form, q):
        if path == "/oauth/access_token":
            if form.get("code") == ["bad"]:
                return httpx.Response(400, json={"error_type": "OAuthException", "code": 400,
                                                 "error_message": "Invalid authorization code"})
            assert form["client_id"] == ["2366519300825411"] and form["redirect_uri"] == [settings.THREADS_REDIRECT_URI]
            return httpx.Response(200, json={"access_token": "THshort", "token_type": "bearer", "user_id": int(TH_USER)})
        if path == "/access_token":
            assert q["grant_type"] == ["th_exchange_token"]
            return httpx.Response(200, json={"access_token": "THlong", "token_type": "bearer", "expires_in": 5183944})
        if path == "/refresh_access_token":
            assert q["grant_type"] == ["th_refresh_token"]
            return httpx.Response(200, json={"access_token": "THlong2", "token_type": "bearer", "expires_in": 5183944})
        if req.headers.get("authorization") not in ("Bearer THlong", "Bearer THlong2"):
            return httpx.Response(401, json={"error": {"message": "Invalid OAuth access token", "type": "OAuthException", "code": 190}})
        v = f"/{settings.THREADS_API_VERSION}"
        if path == f"{v}/me":
            return httpx.Response(200, json={"id": TH_USER, "username": "ghosthands", "name": "Ghost Hands",
                                             "threads_profile_picture_url": "https://cdn.threads/p.jpg"})
        if path == f"{v}/{TH_USER}/threads_publishing_limit":
            return httpx.Response(200, json={"data": [{"quota_usage": 3, "config": {"quota_total": 250, "quota_duration": 86400}}]})
        if path == f"{v}/{TH_USER}/threads" and req.method == "POST":
            return httpx.Response(200, json={"id": self._new({k: v[0] for k, v in form.items()})})
        if path == f"{v}/{TH_USER}/threads_publish":
            cid = form["creation_id"][0]
            self.containers[cid]["published"] = True
            extra = {"crossreshare_to_ig_status": self.share_status} if self.containers[cid].get("crossreshare_to_ig") else {}
            return httpx.Response(200, json={"id": f"m-{cid}", **extra})
        if path.startswith(f"{v}/m-"):
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[1], "permalink": "https://www.threads.com/@ghosthands/post/X"})
        cid = path.rsplit("/", 1)[1]
        if cid in self.containers and q.get("fields") == ["status,error_message"]:
            seq = self.status_seq.get(cid) or ["FINISHED"]
            return httpx.Response(200, json={"id": cid, "status": seq.pop(0) if len(seq) > 1 else seq[0]})
        return httpx.Response(404, json={"error": {"message": path, "code": 100}})

    def _facebook(self, req, host, path, form, q):
        v = f"/{settings.FACEBOOK_API_VERSION}"
        if path == f"{v}/oauth/access_token":
            if q.get("grant_type") == ["fb_exchange_token"]:
                assert q["fb_exchange_token"] == ["FBshort"]
                return httpx.Response(200, json={"access_token": "FBlong", "token_type": "bearer", "expires_in": 5183944})
            assert q["client_id"] == ["1074761238923506"] and q["redirect_uri"] == [settings.FACEBOOK_REDIRECT_URI]
            return httpx.Response(200, json={"access_token": "FBshort", "token_type": "bearer", "expires_in": 3600})
        auth = req.headers.get("authorization") or ""
        if host == "rupload.facebook.com":
            assert auth == "OAuth PAGEtokA"
            self.reel_uploads.append({"path": path, "file_url": req.headers.get("file_url")})
            return httpx.Response(200, json={"success": True})
        if path in (f"{v}/me", f"{v}/me/permissions", f"{v}/me/accounts"):
            if auth != "Bearer FBlong":
                return httpx.Response(401, json={"error": {"message": "bad token", "type": "OAuthException", "code": 190}})
            if path.endswith("/me"):
                return httpx.Response(200, json={"id": FB_USER, "name": "Nathan"})
            if path.endswith("/permissions"):
                return httpx.Response(200, json={"data": [{"permission": p, "status": "granted"} for p in fb.SCOPES.split(",")]})
            return httpx.Response(200, json={"data": [
                {"id": PAGE_A, "name": "Ghost Hands", "username": "ghosthandsmusic", "category": "Musician/Band",
                 "access_token": "PAGEtokA", "tasks": ["ANALYZE", "ADVERTISE", "MODERATE", "CREATE_CONTENT", "MANAGE"],
                 "picture": {"data": {"url": "https://cdn.fb/a.jpg"}}},
                {"id": PAGE_B, "name": "Autre Page", "category": "Brand", "access_token": "PAGEtokB",
                 "tasks": ["ANALYZE"], "picture": {"data": {"url": "https://cdn.fb/b.jpg"}}},
            ], "paging": {"cursors": {"before": "x", "after": "y"}}})
        if auth != "Bearer PAGEtokA":
            return httpx.Response(401, json={"error": {"message": "bad page token", "type": "OAuthException", "code": 190}})
        if path == f"{v}/{PAGE_A}/subscribed_apps":
            return httpx.Response(200, json={"success": True})
        if path == f"{v}/{PAGE_A}/feed":
            self.fb_posts.append({"kind": "feed", **{k: x[0] for k, x in form.items()}})
            return httpx.Response(200, json={"id": f"{PAGE_A}_555"})
        if path == f"{v}/{PAGE_A}/photos":
            self.fb_posts.append({"kind": "photo", **{k: x[0] for k, x in form.items()}})
            return httpx.Response(200, json={"id": "777", "post_id": f"{PAGE_A}_777"})
        if path == f"{v}/{PAGE_A}/video_reels":
            self.fb_posts.append({"kind": "reel", **{k: x[0] for k, x in form.items()}})
            if form["upload_phase"] == ["start"]:
                return httpx.Response(200, json={"video_id": "vid1",
                                                 "upload_url": "https://rupload.facebook.com/video-upload/vid1"})
            return httpx.Response(200, json={"success": True})
        if path in (f"{v}/{PAGE_A}_555", f"{v}/{PAGE_A}_777"):
            return httpx.Response(200, json={"permalink_url": f"https://www.facebook.com/{path.rsplit('/', 1)[1]}"})
        if path == f"{v}/vid1":
            return httpx.Response(200, json={"id": "vid1", "permalink_url": "/reel/vid1",
                                             "status": {"video_status": "ready",
                                                        "publishing_phase": {"status": "complete", "publish_status": "published"}}})
        return httpx.Response(404, json={"error": {"message": path, "code": 100}})


@pytest.fixture
def metaenv(monkeypatch):
    monkeypatch.setattr(settings, "THREADS_APP_ID", "2366519300825411")
    monkeypatch.setattr(settings, "THREADS_APP_SECRET", TH_SECRET)
    monkeypatch.setattr(settings, "META_APP_ID", "1074761238923506")
    monkeypatch.setattr(settings, "META_APP_SECRET", META_SECRET)
    monkeypatch.setattr(settings, "FB_LOGIN_CONFIG_ID", "1648334733462996")
    fake = FakeMeta()
    monkeypatch.setattr(meta_graph, "_transport", httpx.MockTransport(fake.handler))
    return fake


async def _threads_acc(db, owner) -> ThreadsAccount:
    acc = ThreadsAccount(owner_user_id=owner.id, threads_user_id=TH_USER, username="ghosthands", name="Ghost Hands",
                         profile_picture_url="https://cdn.threads/p.jpg", scopes=th.SCOPES,
                         access_token_enc=encrypt_secret("THlong"), access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.flush()
    return acc


async def _page(db, owner, page_id=PAGE_A, fb_user=FB_USER) -> FacebookPage:
    acc = FacebookPage(owner_user_id=owner.id, page_id=page_id, fb_user_id=fb_user, name="Ghost Hands",
                       username="ghosthandsmusic", picture_url="https://cdn.fb/a.jpg", scopes=fb.SCOPES,
                       tasks="CREATE_CONTENT,MODERATE,MANAGE", access_token_enc=encrypt_secret("PAGEtokA"))
    db.add(acc)
    await db.flush()
    return acc


# --------------------------------------------------------------------------
# signed_request
# --------------------------------------------------------------------------

def test_signed_request_valid_invalid_expired(monkeypatch):
    monkeypatch.setattr(settings, "THREADS_APP_SECRET", TH_SECRET)
    monkeypatch.setattr(settings, "META_APP_SECRET", META_SECRET)
    ok = _signed(_payload("42"), TH_SECRET)
    assert th.parse_signed_request(ok)["user_id"] == "42"
    # Clé d'une autre app : refusé (Threads et Facebook ont chacun leur clé).
    assert fb.parse_signed_request(ok) is None
    assert fb.parse_signed_request(_signed(_payload("42"), META_SECRET))["user_id"] == "42"
    assert th.parse_signed_request(_signed(_payload("42"), "autre")) is None
    # Payload modifié après signature.
    sig, body = ok.split(".", 1)
    forged = base64.urlsafe_b64encode(json.dumps(_payload("43")).encode()).decode().rstrip("=")
    assert th.parse_signed_request(f"{sig}.{forged}") is None
    assert th.parse_signed_request(f"{sig}.{body}x") is None
    # Expiré, émis dans le futur, mauvais algorithme, mal formé.
    now = int(time.time())
    assert th.parse_signed_request(_signed(_payload("42", issued_at=now - 7200, expires=now - 3600), TH_SECRET)) is None
    assert th.parse_signed_request(_signed(_payload("42", issued_at=now + 3600, expires=now + 7200), TH_SECRET)) is None
    assert th.parse_signed_request(_signed(_payload("42", algorithm="HMAC-SHA1"), TH_SECRET)) is None
    assert th.parse_signed_request("pas-un-signed-request") is None
    assert th.parse_signed_request("") is None
    # Sans clé configurée : tout est refusé.
    monkeypatch.setattr(settings, "THREADS_APP_SECRET", None)
    assert th.parse_signed_request(ok) is None


# --------------------------------------------------------------------------
# Rappels Meta : désautorisation, suppression des données
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_deauthorize_and_data_deletion(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        # Signature fausse (clé de l'app Meta au lieu de l'app Threads) ou expirée : 403, rien ne change.
        for bad in (_signed(_payload(TH_USER), META_SECRET),
                    _signed(_payload(TH_USER, issued_at=1, expires=2), TH_SECRET)):
            r = await c.http.post("/api/cm/threads/data-deletion", data={"signed_request": bad})
            assert r.status_code == 403
        await pg_session.refresh(acc)
        assert acc.revoked_at is None and acc.access_token_enc is not None
        r = await c.http.post("/api/cm/threads/data-deletion", data={"signed_request": _signed(_payload(TH_USER), TH_SECRET)})
        assert r.status_code == 200, r.text
        out = r.json()
        assert set(out) == {"url", "confirmation_code"} and len(out["confirmation_code"]) == 16
        assert out["url"] == f"https://cm.chapote.test/api/cm/threads/data-deletion/{out['confirmation_code']}"
        await pg_session.refresh(acc)
        assert acc.revoked_at is not None and acc.access_token_enc is None
        assert acc.name is None and acc.profile_picture_url is None
        req = (await pg_session.execute(select(IgDeletionRequest))).scalar_one()
        assert req.platform == "threads" and req.accounts == 1
        page = await c.http.get(urlparse(out["url"]).path)
        assert page.status_code == 200 and out["confirmation_code"] in page.text and "en cours" in page.text
        assert "THlong" not in page.text
        await cm_jobs.cleanup(pg_session)
        assert "terminée" in (await c.http.get(urlparse(out["url"]).path)).text
        # Le code d'une plateforme ne s'affiche pas sous une autre.
        assert (await c.http.get(f"/api/cm/facebook/data-deletion/{out['confirmation_code']}")).status_code == 404
        assert (await c.http.get("/api/cm/threads/data-deletion/0123456789abcdef")).status_code == 404
        # Désautorisation : signature invalide refusée, valide acceptée (compte déjà déconnecté : sans effet).
        assert (await c.http.post("/api/cm/threads/deauthorize", data={"signed_request": "x.y"})).status_code == 403
        r = await c.http.post("/api/cm/threads/deauthorize", data={"signed_request": _signed(_payload(TH_USER), TH_SECRET)})
        assert r.status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_facebook_deauthorize_and_data_deletion(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    other = await _page(pg_session, u, page_id=PAGE_B, fb_user="10000000000000002")
    for p in (page, other):
        pg_session.add(CmVideo(platform="facebook", account_id=p.id, external_id=f"fb{p.id}", views=10))
        pg_session.add(CmAccountStat(platform="facebook", account_id=p.id, day=utcnow().date(), followers=1))
        pg_session.add(CmComment(owner_user_id=u.id, platform="facebook", account_id=p.id, external_id=f"c{p.id}",
                                 media_id=f"fb{p.id}", text="Bravo", created_at=utcnow()))
    await pg_session.commit()

    async def kept(model) -> set:
        return {r.account_id for r in (await pg_session.execute(select(model))).scalars()}
    async with Client(pg_session) as c:
        r = await c.http.post("/api/cm/facebook/deauthorize", data={"signed_request": _signed(_payload(FB_USER), TH_SECRET)})
        assert r.status_code == 403
        r = await c.http.post("/api/cm/facebook/deauthorize", data={"signed_request": _signed(_payload(FB_USER), META_SECRET)})
        assert r.status_code == 200
        await pg_session.refresh(page)
        await pg_session.refresh(other)
        assert page.revoked_at is not None and page.access_token_enc is None and page.fb_user_id == FB_USER
        assert other.revoked_at is None                     # seule la personne concernée
        await cm_jobs.cleanup(pg_session)
        for model in (CmVideo, CmAccountStat, CmComment):
            assert await kept(model) == {page.id, other.id}, model.__name__
        r = await c.http.post("/api/cm/facebook/data-deletion", data={"signed_request": _signed(_payload(FB_USER), META_SECRET)})
        assert r.status_code == 200, r.text
        code = r.json()["confirmation_code"]
        assert r.json()["url"] == f"https://cm.chapote.test/api/cm/facebook/data-deletion/{code}"
        await pg_session.refresh(page)
        assert page.picture_url is None and page.fb_user_id is None
        for model in (CmVideo, CmAccountStat, CmComment):
            assert await kept(model) == {other.id}, model.__name__
        status_page = await c.http.get(f"/api/cm/facebook/data-deletion/{code}")
        assert status_page.status_code == 200 and "Facebook" in status_page.text and "PAGEtok" not in status_page.text
        r = await c.http.post("/api/cm/facebook/data-deletion", data={"signed_request": "abc"})
        assert r.status_code == 403


# --------------------------------------------------------------------------
# Connexions
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_oauth_connect_and_refresh(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        url = (await h.post("/api/cm/threads/oauth/start", json={})).json()["authorize_url"]
        p = urlparse(url)
        q = parse_qs(p.query)
        assert f"{p.scheme}://{p.netloc}{p.path}" == "https://threads.com/oauth/authorize"
        assert q["client_id"] == ["2366519300825411"] and q["redirect_uri"] == ["https://cm.chapote.fr/threads/callback"]
        assert q["response_type"] == ["code"]
        assert set(q["scope"][0].split(",")) == {"threads_basic", "threads_content_publish", "threads_read_replies",
                                                 "threads_manage_replies", "threads_manage_insights",
                                                 "threads_manage_mentions", "threads_delete", "threads_share_to_instagram"}
        state = q["state"][0]
        r = await h.post("/api/cm/threads/oauth/exchange", json={"code": "bad", "state": state})
        assert r.status_code == 400 and "Threads" in r.json()["detail"]
        url = (await h.post("/api/cm/threads/oauth/start", json={})).json()["authorize_url"]
        state = parse_qs(urlparse(url).query)["state"][0]
        r = await h.post("/api/cm/threads/oauth/exchange", json={"code": "AQ1#_", "state": state})
        assert r.status_code == 200, r.text
        out = r.json()["account"]
        assert out["platform"] == "threads" and out["name"] == "@ghosthands" and out["status"] == "connected"
        assert "THlong" not in json.dumps(r.json())
        assert (await h.post("/api/cm/threads/oauth/exchange", json={"code": "AQ1", "state": state})).status_code == 400
        acc = await pg_session.get(ThreadsAccount, out["id"])
        assert acc.threads_user_id == TH_USER and acc.connected_by_user_id == u.id and acc.owner_user_id == u.id
        assert decrypt_secret(acc.access_token_enc) == "THlong"
        accounts = (await h.get("/api/cm/accounts")).json()
        assert [a["platform"] for a in accounts] == ["threads"]
    # Rafraîchissement automatique avant l'expiration (60 jours).
    acc.access_token_expires_at = utcnow() + timedelta(days=3)
    await pg_session.commit()
    await cm_jobs.refresh_instagram_tokens(pg_session)
    await pg_session.refresh(acc)
    assert decrypt_secret(acc.access_token_enc) == "THlong2" and acc.access_token_expires_at > utcnow() + timedelta(days=50)


def test_threads_not_tester_error_code():
    req = httpx.Request("GET", "https://graph.threads.com/v1.0/me")
    body = {"error": {"message": "The user has not accepted the invite to test the app.", "code": 1349245}}
    e = meta_graph.parse_error(httpx.Response(400, request=req), body, th.ThreadsError)
    assert e.code == "not_tester" and "invitation de testeur" in e.describe()
    sub = {"error": {"message": "Invalid request", "code": 100, "error_subcode": 1349245}}
    assert meta_graph.parse_error(httpx.Response(400, request=req), sub, th.ThreadsError).code == "not_tester"
    oauth = {"error_type": "OAuthException", "code": 1349245, "error_message": "not accepted"}
    assert meta_graph.parse_error(httpx.Response(400, request=req), oauth, th.ThreadsError).code == "not_tester"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_tester_refusal_notifies_admins_and_takes_username(pg_session, cmenv, metaenv, monkeypatch):
    """Phase de test : Meta refuse un profil qui n'a pas accepté son invitation ; les admins de cm sont prévenus une
    fois, la personne peut donner son pseudo (validé, limité)."""
    from src.models.cm_notifications import CmNotification

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/me"):
            return httpx.Response(400, json={"error": {"message": "The user has not accepted the invite to test the app.",
                                                       "type": "OAuthException", "code": 1349245}})
        return metaenv.handler(req)
    monkeypatch.setattr(meta_graph, "_transport", httpx.MockTransport(handler))
    u = await _user(pg_session, "a@t.dev", name="Léa")
    root = await _user(pg_session, "root@t.dev", is_superadmin=True)
    await pg_session.commit()

    async def notes():
        rows = await pg_session.execute(select(CmNotification).where(CmNotification.kind == "meta_tester")
                                        .order_by(CmNotification.id))
        return rows.scalars().all()
    async with Client(pg_session) as c:
        h = c.as_(u)
        for _ in range(2):
            url = (await h.post("/api/cm/threads/oauth/start", json={})).json()["authorize_url"]
            state = parse_qs(urlparse(url).query)["state"][0]
            r = await h.post("/api/cm/threads/oauth/exchange", json={"code": "AQ1", "state": state})
            detail = r.json()["detail"]
            assert r.status_code == 400 and detail["code"] == "meta_tester" and detail["platform"] == "threads"
            assert detail["username_known"] is False and "Autorisations du site web" in detail["message"]
        first = await notes()
        assert [n.user_id for n in first] == [root.id]
        assert first[0].title == "Connexion Threads refusée : compte testeur ?"
        assert "Léa (a@t.dev)" in first[0].body and "not_tester" in first[0].body and "pseudo inconnu" in first[0].body
        # Erreur rendue au retour de l'autorisation : déjà signalée dans les 24 h, rien de plus.
        r = await h.post("/api/cm/threads/oauth/failure", json={"error": "access_denied_by_meta"})
        assert r.status_code == 200 and r.json() == {"ok": True, "sent": False}
        # Pseudo : forme vérifiée, un avis par pseudo et par 24 h.
        r = await h.post("/api/cm/threads/oauth/failure", json={"username": "pas un pseudo"})
        assert r.status_code == 400 and "Pseudo invalide" in r.json()["detail"]
        r = await h.post("/api/cm/threads/oauth/failure", json={"username": " @ghost.hands_2 "})
        assert r.json() == {"ok": True, "sent": True}
        assert (await h.post("/api/cm/threads/oauth/failure", json={"username": "Ghost.Hands_2"})).json()["sent"] is False
        last = (await notes())[-1]
        assert "@ghost.hands_2" in last.body and last.data["username"] == "ghost.hands_2"
        assert len(await notes()) == 2
        # Au-delà de 5 envois par heure : refusé.
        assert (await h.post("/api/cm/threads/oauth/failure", json={"username": "autre"})).status_code == 200
        assert (await h.post("/api/cm/threads/oauth/failure", json={"username": "encore"})).status_code == 200
        assert (await h.post("/api/cm/threads/oauth/failure", json={"username": "toujours"})).status_code == 429
        assert (await h.post("/api/cm/facebook/oauth/failure", json={})).status_code == 422
    async with Client(pg_session) as c:
        assert (await c.http.post("/api/cm/instagram/oauth/failure", json={})).status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_facebook_login_for_business_and_page_choice(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        url = (await h.post("/api/cm/facebook/oauth/start", json={})).json()["authorize_url"]
        p = urlparse(url)
        q = parse_qs(p.query)
        assert f"{p.scheme}://{p.netloc}{p.path}" == f"https://www.facebook.com/{settings.FACEBOOK_API_VERSION}/dialog/oauth"
        assert q["client_id"] == ["1074761238923506"] and q["config_id"] == ["1648334733462996"]
        assert q["redirect_uri"] == ["https://cm.chapote.fr/facebook/callback"] and "scope" not in q
        r = await h.post("/api/cm/facebook/oauth/exchange", json={"code": "FB1", "state": q["state"][0]})
        assert r.status_code == 200, r.text
        out = r.json()
        assert "PAGEtok" not in json.dumps(out) and "FBlong" not in json.dumps(out)
        pages = {p["id"]: p for p in out["pages"]}
        assert pages[PAGE_A]["can_publish"] and not pages[PAGE_B]["can_publish"] and out["missing_scopes"] == []
        assert (await pg_session.execute(select(FacebookPage))).scalars().all() == []     # rien avant le choix
        r = await h.post("/api/cm/facebook/pages/connect", json={"selection": out["selection"], "page_ids": [PAGE_A]})
        assert r.status_code == 200, r.text
        acc_out = r.json()["accounts"][0]
        assert acc_out["platform"] == "facebook" and acc_out["name"] == "Ghost Hands" and acc_out["can_publish"]
        # Sélection à usage unique.
        r = await h.post("/api/cm/facebook/pages/connect", json={"selection": out["selection"], "page_ids": [PAGE_B]})
        assert r.status_code == 400
        rows = (await pg_session.execute(select(FacebookPage))).scalars().all()
        assert [x.page_id for x in rows] == [PAGE_A]
        assert decrypt_secret(rows[0].access_token_enc) == "PAGEtokA" and rows[0].fb_user_id == FB_USER
        assert rows[0].access_token_expires_at is None
        # Déconnexion : jeton effacé, Page gardée « déconnectée ».
        r = await h.delete(f"/api/cm/facebook/pages/{rows[0].id}")
        assert r.status_code == 200
        await pg_session.refresh(rows[0])
        assert rows[0].revoked_at is not None and rows[0].access_token_enc is None


# --------------------------------------------------------------------------
# Publications
# --------------------------------------------------------------------------

async def _follow_until_done(db, tid: int, rounds: int = 5) -> CmTarget:
    t = await db.get(CmTarget, tid)
    for _ in range(rounds):
        await db.refresh(t)
        if t.status not in ("PUBLISHING", "DISPATCHING"):
            break
        await cm_jobs.follow_pending(db)
    await db.refresh(t)
    return t


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_share_to_instagram_story(pg_session, cmenv, metaenv):
    """crossreshare_to_ig : envoyé si demandé et permis ; statut gardé ; échec ou permission absente = remarque."""
    assert "threads_share_to_instagram" in th.SCOPES.split(",")
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)

        async def publish(options: dict) -> CmTarget:
            r = await h.post("/api/cm/posts", json={"title": "Annonce", "caption": "Nouveau reel !", "kind": "text",
                                                    "targets": [{"platform": "threads", "account_id": acc.id,
                                                                 "options": options}]})
            assert r.status_code == 200, r.text
            tid = r.json()["post"]["targets"][0]["id"]
            await cm_jobs.dispatch_target(pg_session, tid)
            return await _follow_until_done(pg_session, tid)

        # Demandé et permis : envoyé, statut SUCCESS gardé, pas de remarque.
        t = await publish({"crossreshare_to_ig": True})
        assert t.status == "PUBLISHED", t.error_message
        assert metaenv.containers[f"c{metaenv.n}"]["crossreshare_to_ig"] == "true"
        assert t.options["crossreshare_to_ig_status"] == "SUCCESS" and not t.notice

        # Non demandé : rien d'envoyé.
        t = await publish({})
        assert t.status == "PUBLISHED" and "crossreshare_to_ig" not in metaenv.containers[f"c{metaenv.n}"]

        # Partage refusé par Threads : publication gardée, remarque.
        metaenv.share_status = "FAILED"
        t = await publish({"crossreshare_to_ig": True})
        assert t.status == "PUBLISHED" and t.options["crossreshare_to_ig_status"] == "FAILED"
        assert t.notice == th.ERROR_MESSAGES["share_ig_failed"]

        # Permission absente (profil connecté avant) : publication seule, remarque « reconnectez ».
        acc.scopes = ",".join(s for s in th.SCOPES.split(",") if s != th.SCOPE_SHARE_IG)
        await pg_session.commit()
        t = await publish({"crossreshare_to_ig": True})
        assert t.status == "PUBLISHED" and "crossreshare_to_ig" not in metaenv.containers[f"c{metaenv.n}"]
        assert t.notice == th.ERROR_MESSAGES["share_ig_scope"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_text_image_video_carousel(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        target = {"platform": "threads", "account_id": acc.id,
                  "options": {"reply_control": "followers_only", "link": "https://chapote.fr"}}
        # Texte : rien à envoyer, prêt tout de suite.
        r = await h.post("/api/cm/posts", json={"title": "Annonce", "caption": "Nouveau morceau demain !", "kind": "text",
                                                "targets": [target]})
        assert r.status_code == 200, r.text
        assert r.json()["ready"] and r.json()["post"]["kind"] == "text"
        tid = r.json()["post"]["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED" and t.url == "https://www.threads.com/@ghosthands/post/X", t.error_message
        sent = metaenv.containers["c1"]
        assert sent == {"media_type": "TEXT", "text": "Nouveau morceau demain !", "reply_control": "followers_only",
                        "link_attachment": "https://chapote.fr", "published": True}
        # Texte trop long : refusé avant tout envoi.
        r = await h.post("/api/cm/posts", json={"title": "x", "caption": "a" * 501, "kind": "text", "targets": [target]})
        assert r.status_code == 400 and "500" in r.json()["detail"]
        # Une plateforme qui n'accepte pas le texte seul.
        r = await h.post("/api/cm/posts", json={"title": "x", "caption": "x", "kind": "text",
                                                "targets": [{"platform": "instagram", "account_id": 1}]})
        assert r.status_code == 400

        # Image : même envoi que la vidéo, lien signé vers l'image.
        r = await h.post("/api/cm/posts", json={"title": "Pochette", "caption": "La pochette", "kind": "image",
                                                "file_name": "p.png", "video_size": len(PNG), "targets": [target]})
        assert r.status_code == 200, r.text
        pid = r.json()["post_id"]
        for i in range(0, len(PNG), 1024):
            assert (await h.put(f"/api/cm/posts/{pid}/parts/{i // 1024}", content=PNG[i:i + 1024])).status_code == 200
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        img = metaenv.containers["c2"]
        assert img["media_type"] == "IMAGE" and img["image_url"].endswith(".png")
        # Meta télécharge l'image par le lien signé, sans session.
        c.http.cookies.clear()
        got = await c.http.get(urlparse(img["image_url"]).path)
        assert got.status_code == 200 and got.content == PNG
        h = c.as_(u)
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED"

        # Carrousel : une image + une vidéo, envoyées élément par élément.
        vid = mp4_bytes(3000)
        r = await h.post("/api/cm/posts", json={"title": "Coulisses", "caption": "Les coulisses", "kind": "carousel",
                                                "items": [{"file_name": "a.png", "size": len(PNG)},
                                                          {"file_name": "b.mp4", "size": len(vid)}],
                                                "targets": [target]})
        assert r.status_code == 200, r.text
        plan = r.json()
        assert [i["index"] for i in plan["items"]] == [0, 1]
        for idx, data in ((0, PNG), (1, vid)):
            for i in range(0, len(data), 1024):
                rr = await h.put(f"/api/cm/posts/{plan['post_id']}/items/{idx}/parts/{i // 1024}", content=data[i:i + 1024])
                assert rr.status_code == 200, rr.text
        r = await h.post(f"/api/cm/posts/{plan['post_id']}/submit")
        assert r.status_code == 200, r.text
        assert r.json()["kind"] == "carousel" and r.json()["item_count"] == 2
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await pg_session.get(CmTarget, tid)
        await pg_session.refresh(t)
        children = t.options["children"]
        assert len(children) == 2 and t.ig_container_id is None
        assert metaenv.containers[children[0]]["is_carousel_item"] == "true"
        assert metaenv.containers[children[0]]["media_type"] == "IMAGE"
        assert metaenv.containers[children[1]]["media_type"] == "VIDEO"
        assert "/i1/" in metaenv.containers[children[1]]["video_url"]
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED", t.error_message
        parent = metaenv.containers[t.ig_container_id]
        assert parent["media_type"] == "CAROUSEL" and parent["children"] == ",".join(children)
        assert parent["text"] == "Les coulisses"
        # Fichiers supprimés une fois tout publié.
        post = await pg_session.get(CmPost, plan["post_id"])
        await cm_jobs.cleanup(pg_session)
        await pg_session.refresh(post)
        assert all(not it.get("path") for it in post.items)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_facebook_text_photo_and_reel(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        target = {"platform": "facebook", "account_id": page.id, "options": {"link": "https://chapote.fr"}}
        r = await h.post("/api/cm/posts", json={"title": "Annonce", "caption": "Concert samedi", "kind": "text",
                                                "targets": [target]})
        assert r.status_code == 200, r.text
        tid = r.json()["post"]["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await pg_session.get(CmTarget, tid)
        await pg_session.refresh(t)
        assert t.status == "PUBLISHED" and t.external_id == f"{PAGE_A}_555"
        assert metaenv.fb_posts[0] == {"kind": "feed", "message": "Concert samedi", "link": "https://chapote.fr",
                                       "published": "true"}

        r = await h.post("/api/cm/posts", json={"title": "Pochette", "caption": "La pochette", "kind": "image",
                                                "file_name": "p.png", "video_size": len(PNG),
                                                "targets": [{"platform": "facebook", "account_id": page.id}]})
        pid = r.json()["post_id"]
        for i in range(0, len(PNG), 1024):
            await h.put(f"/api/cm/posts/{pid}/parts/{i // 1024}", content=PNG[i:i + 1024])
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await pg_session.get(CmTarget, tid)
        await pg_session.refresh(t)
        assert t.status == "PUBLISHED" and t.external_id == f"{PAGE_A}_777"
        assert metaenv.fb_posts[1]["kind"] == "photo" and metaenv.fb_posts[1]["caption"] == "La pochette"

        # Reel : start -> rupload (en-tête file_url = lien signé) -> finish, puis suivi jusqu'à « publié ».
        data = mp4_bytes(30_000)
        r = await h.post("/api/cm/posts", json={"title": "Clip", "caption": "Le clip", "file_name": "clip.mp4",
                                                "video_size": len(data),
                                                "targets": [{"platform": "facebook", "account_id": page.id}]})
        pid = r.json()["post_id"]
        for i in range(0, len(data), 1024):
            await h.put(f"/api/cm/posts/{pid}/parts/{i // 1024}", content=data[i:i + 1024])
        r = await h.post(f"/api/cm/posts/{pid}/submit")
        assert r.status_code == 200, r.text
        tid = r.json()["targets"][0]["id"]
        await cm_jobs.dispatch_target(pg_session, tid)
        assert metaenv.reel_uploads and metaenv.reel_uploads[0]["file_url"].startswith("https://cm.chapote.test/api/cm/media/")
        finish = [p for p in metaenv.fb_posts if p["kind"] == "reel" and p["upload_phase"] == "finish"][0]
        assert finish["video_state"] == "PUBLISHED" and finish["description"] == "Le clip"
        t = await _follow_until_done(pg_session, tid)
        assert t.status == "PUBLISHED" and t.url == "https://www.facebook.com/reel/vid1"


# --------------------------------------------------------------------------
# Webhook Messenger : réponses par mot-clé
# --------------------------------------------------------------------------

def _messenger(*events) -> bytes:
    return json.dumps({"object": "page", "entry": [{"id": PAGE_A, "time": 1, "messaging": list(events)}]}).encode()


def _msg(sender: str, recipient: str, mid: str, text: str = "je veux la BETA", **extra) -> dict:
    return {"sender": {"id": sender}, "recipient": {"id": recipient}, "timestamp": int(time.time() * 1000),
            "message": {"mid": mid, "text": text, **extra}}


def test_page_messages_skip_echo_and_empty():
    body = json.loads(_messenger(_msg("u1", PAGE_A, "m.1"), _msg(PAGE_A, "u2", "m.2", is_echo=True),
                                 _msg("u3", PAGE_A, "m.3", text=""), _msg(PAGE_A, PAGE_A, "m.4"),
                                 {"sender": {"id": "u1"}, "recipient": {"id": PAGE_A}, "read": {"watermark": 1}}))
    got = cm_meta.page_messages(body)
    assert [(e["page_id"], e["sender_id"], e["mid"], e["text"]) for e in got] == [(PAGE_A, "u1", "m.1", "je veux la BETA")]
    assert got[0]["at"] is not None
    assert cm_meta.page_messages({"object": "instagram", "entry": body["entry"]}) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_facebook_webhook_messenger_keyword_reply(pg_session, cmenv, metaenv, monkeypatch):
    """Message Messenger avec le mot, règle « Auto » sur les messages privés : réponse par `dm_reply` ; écho ignoré ;
    même message rejoué : pas de second envoi."""
    @asynccontextmanager
    async def same_session():
        yield pg_session
    monkeypatch.setattr(database, "AsyncSessionLocal", same_session)
    monkeypatch.setattr(settings, "REDIS_URL", "")
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600))
    sent = []

    async def send(tok, page_id, recipient, text_):
        sent.append((tok, page_id, recipient, text_))
        return "m.out"
    monkeypatch.setattr(fb, "send_message", send)
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    pg_session.add(CmKeywordRule(owner_user_id=u.id, accounts=[f"facebook:{page.id}"], created_by_user_id=u.id,
                                 words=["BETA"], messages=["Le lien"], auto=True, triggers=["dm"]))
    await pg_session.commit()

    async def post(body: bytes):
        sig = "sha256=" + hmac.new(META_SECRET.encode(), body, hashlib.sha256).hexdigest()
        r = await c.http.post("/api/cm/facebook/webhook", content=body,
                              headers={"x-hub-signature-256": sig, "content-type": "application/json"})
        assert r.status_code == 200 and r.json() == {"ok": True}

    first = _messenger(_msg("u1", PAGE_A, "m.1"), _msg(PAGE_A, "u2", "m.2", is_echo=True))
    async with Client(pg_session) as c:
        await post(first)
        await post(first)
    assert sent == [("PAGEtokA", PAGE_A, "u1", "Le lien")]
    rows = (await pg_session.execute(select(CmKeywordSend))).scalars().all()
    assert [(x.platform, x.account_id, x.author_key, x.trigger, x.error) for x in rows] == [
        ("facebook", page.id, "u1", "dm", None)]
