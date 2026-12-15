"""cm.chapote.fr : erreurs Instagram à l'envoi et au suivi (jeton invalidé, erreur passagère avec
nouvel essai, erreur définitive, conteneur ERROR / EXPIRED / trop long), couverture PNG convertie
en JPEG. Meta simulé ; vraie base jetable."""
import io
from datetime import timedelta
from urllib.parse import urlparse

import httpx
import pytest

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmTarget, InstagramAccount
from src.models.cm_notifications import CmNotification
from src.services import cm_jobs
from src.services import instagram_service as ig

from helpers.cm import IG_ID, _ig_api, _ig_target, _send, cmenv, meta  # noqa: F401  (fixtures)
from helpers.tiktok import Client, _user, mp4_bytes


def _png() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (90, 160), (200, 30, 30, 128)).save(buf, "PNG")
    return buf.getvalue()


def _fail_container(monkeypatch, meta, error: dict, http: int = 400):
    """Meta répond `error` à la création du conteneur ; le reste du faux Meta est inchangé."""
    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path.endswith(f"/{IG_ID}/media"):
            meta.calls.append(req)
            return httpx.Response(http, json={"error": error})
        return meta.handler(req)
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))


async def _target(pg_session, c, u, acc, cover: bytes = None) -> int:
    h = c.as_(u)
    data = mp4_bytes(30_000)
    r = await h.post("/api/cm/posts", json={"title": "Clair de lune", "file_name": "c.mp4", "video_size": len(data),
                                            "targets": [_ig_target(acc.id)]})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    await _send(h, pid, data)
    if cover is not None:
        assert (await h.put(f"/api/cm/posts/{pid}/cover", content=cover)).status_code == 200
    r = await h.post(f"/api/cm/posts/{pid}/submit")
    assert r.status_code == 200, r.text
    return r.json()["targets"][0]["id"]


async def _reload(pg_session, model, pk):
    obj = await pg_session.get(model, pk)
    await pg_session.refresh(obj)
    return obj


def test_error_parsing_transient_and_trace():
    req = httpx.Request("POST", "https://graph.instagram.com/v23.0/1/media")
    def err(body, status=400):
        return ig._error(httpx.Response(status, json=body, request=req), body)
    e = err({"error": {"message": "x", "code": 2, "fbtrace_id": "Abc123"}})
    assert e.transient and e.fbtrace_id == "Abc123" and "fbtrace_id=Abc123" in e.log_ref()
    assert err({"error": {"message": "x", "code": 100, "is_transient": True}}).transient
    assert err({"error": {"message": "x", "code": 4}}).transient and err({"error": {"code": 4}}).code == "rate_limited"
    assert not err({"error": {"message": "x", "code": 100}}).transient
    assert not err({"error": {"message": "x", "code": 190}}, 401).transient
    assert err({}, 503).transient


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_invalid_token_at_dispatch_marks_account_to_reconnect(pg_session, cmenv, meta, monkeypatch):
    """Le marquage « à reconnecter » survit au rollback de l'envoi."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    _fail_container(monkeypatch, meta, {"message": "Session expired", "type": "OAuthException", "code": 190}, 401)
    async with Client(pg_session) as c:
        tid = await _target(pg_session, c, u, acc)
        await cm_jobs.dispatch_target(pg_session, tid)
    t = await _reload(pg_session, CmTarget, tid)
    assert t.status == "FAILED" and t.fail_reason == "invalid_token"
    acc = await _reload(pg_session, InstagramAccount, acc.id)
    assert acc.needs_reconnect is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_transient_error_retried_with_backoff_then_failed(pg_session, cmenv, meta, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    _fail_container(monkeypatch, meta, {"message": "Service temporarily unavailable", "code": 2,
                                        "is_transient": True, "fbtrace_id": "T1"}, 500)
    async with Client(pg_session) as c:
        tid = await _target(pg_session, c, u, acc)
        delays = []
        for _ in range(cm_jobs.MAX_ATTEMPTS - 1):
            before = utcnow()
            await cm_jobs.dispatch_target(pg_session, tid)
            t = await _reload(pg_session, CmTarget, tid)
            assert t.status == "SCHEDULED" and "Nouvel essai automatique" in t.notice
            delays.append(round((t.scheduled_at - before).total_seconds() / 60))
            # Pas encore l'heure : rien n'est renvoyé.
            n = len(meta.calls)
            await cm_jobs.dispatch_due(pg_session)
            assert len(meta.calls) == n
            t.scheduled_at = utcnow() - timedelta(seconds=1)
            await pg_session.commit()
        assert delays == [1, 5]
        await cm_jobs.dispatch_target(pg_session, tid)
    t = await _reload(pg_session, CmTarget, tid)
    assert t.status == "FAILED" and t.fail_reason == "ig_2"
    acc = await _reload(pg_session, InstagramAccount, acc.id)
    assert acc.needs_reconnect is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_transient_error_then_success_clears_notice(pg_session, cmenv, meta, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    _fail_container(monkeypatch, meta, {"message": "Application request limit reached", "code": 4})
    async with Client(pg_session) as c:
        tid = await _target(pg_session, c, u, acc)
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await _reload(pg_session, CmTarget, tid)
        assert t.status == "SCHEDULED"
        monkeypatch.setattr(ig, "_transport", httpx.MockTransport(meta.handler))      # Meta répond de nouveau
        t.scheduled_at = utcnow() - timedelta(seconds=1)
        await pg_session.commit()
        await cm_jobs.dispatch_target(pg_session, tid)
    t = await _reload(pg_session, CmTarget, tid)
    assert t.status == "PUBLISHING" and t.ig_container_id == "cont1" and t.notice is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_definitive_error_fails_at_once(pg_session, cmenv, meta, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    _fail_container(monkeypatch, meta, {"message": "Invalid parameter", "code": 100, "fbtrace_id": "T2"})
    async with Client(pg_session) as c:
        tid = await _target(pg_session, c, u, acc)
        await cm_jobs.dispatch_target(pg_session, tid)
    t = await _reload(pg_session, CmTarget, tid)
    assert t.status == "FAILED" and t.fail_reason == "ig_100" and t.attempts == 1


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("state,reason", [("ERROR", "container_error"), ("EXPIRED", "container_expired"),
                                          ("IN_PROGRESS", "container_timeout")])
async def test_container_error_expired_and_timeout(pg_session, cmenv, meta, state, reason):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    meta.container_states = [state]
    async with Client(pg_session) as c:
        tid = await _target(pg_session, c, u, acc)
        await cm_jobs.dispatch_target(pg_session, tid)
        t = await _reload(pg_session, CmTarget, tid)
        if state == "IN_PROGRESS":
            meta.container_states = ["IN_PROGRESS"]
            t.updated_at = utcnow() - cm_jobs.CONTAINER_TIMEOUT - timedelta(minutes=1)
            await pg_session.commit()
        await cm_jobs.follow_pending(pg_session)
    t = await _reload(pg_session, CmTarget, tid)
    assert t.status == "FAILED" and t.fail_reason == reason


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_png_cover_converted_to_jpeg(pg_session, cmenv, meta):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        tid = await _target(pg_session, c, u, acc, cover=_png())
        await cm_jobs.dispatch_target(pg_session, tid)
        cover = meta.created[0]["cover_url"][0]
        c.http.cookies.clear()
        got = await c.http.get(urlparse(cover).path)
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
    assert got.content[:3] == b"\xff\xd8\xff"
    from PIL import Image
    assert Image.open(io.BytesIO(got.content)).size == (90, 160)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_publishing_quota_checked_before_container(pg_session, cmenv, meta):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    meta.quota_usage = 100
    async with Client(pg_session) as c:
        tid = await _target(pg_session, c, u, acc)
        await cm_jobs.dispatch_target(pg_session, tid)
    t = await _reload(pg_session, CmTarget, tid)
    assert t.status == "FAILED" and t.fail_reason == "publish_limit" and meta.created == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_caption_mentions_limited_to_20(pg_session, cmenv, meta):
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        def body(caption):
            return {"title": "t", "file_name": "c.mp4", "video_size": 30_000,
                    "targets": [{"platform": "instagram", "account_id": acc.id, "options": {"caption": caption}}]}
        ok = " ".join(f"@compte{i}" for i in range(20)) + " contact@chapote.fr"   # une adresse n'est pas une mention
        assert (await h.post("/api/cm/posts", json=body(ok))).status_code == 200
        r = await h.post("/api/cm/posts", json=body(ok + " @compte20"))
        assert r.status_code == 400 and "20 mentions" in r.json()["detail"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_push_when_account_needs_reconnect(pg_session, cmenv):
    from src.cm.core import push as cm_push
    from helpers.cm_mobile import _device
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await _device(pg_session, u, "ExponentPushToken[abc]")
    await pg_session.commit()
    assert [m for m in await cm_push.collect(pg_session) if m["data"]["type"] == "reconnect"] == []
    acc.needs_reconnect = True
    await pg_session.commit()
    msgs = [m for m in await cm_push.collect(pg_session) if m["data"]["type"] == "reconnect"]
    assert len(msgs) == 1 and msgs[0]["title"] == "Instagram à reconnecter"
    assert "ghosthands.music" in msgs[0]["body"] and msgs[0]["data"]["account_id"] == acc.id
    # Une seule fois.
    assert [m for m in await cm_push.collect(pg_session) if m["data"]["type"] == "reconnect"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_account_without_app_role_gets_tester_message(pg_session, cmenv, meta, monkeypatch):
    """Phase de test : Meta refuse de lire un compte sans rôle sur l'app (« Unsupported request »)."""
    import os
    from datetime import timedelta as td
    from src.core.security import _encode
    from src.models.cm import InstagramAccount as IA
    from sqlalchemy import select

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/me"):
            meta.calls.append(req)
            return httpx.Response(400, json={"error": {"message": "Unsupported request - method type: get",
                                                       "type": "IGApiException", "code": 100, "fbtrace_id": "X1"}})
        return meta.handler(req)
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))
    u = await _user(pg_session, "a@t.dev", name="Léa")
    root = await _user(pg_session, "root@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)

        def state():
            return _encode({"sub": str(u.id), "scope": "instagram_oauth", "org": None, "jti": os.urandom(8).hex()},
                           td(minutes=10))
        r = await h.post("/api/cm/instagram/oauth/exchange", json={"code": "AQ123", "state": state()})
        detail = r.json()["detail"]
        assert r.status_code == 400 and detail["code"] == "meta_tester" and detail["platform"] == "instagram"
        assert "testeurs" in detail["message"] and "Invitations de testeur" in detail["message"]
        assert detail["username_known"] is False
        # Un seul avis aux admins par personne et par plateforme sur 24 h.
        r = await h.post("/api/cm/instagram/oauth/exchange", json={"code": "AQ123", "state": state()})
        assert r.json()["detail"]["code"] == "meta_tester"
        monkeypatch.setattr(settings, "INSTAGRAM_APP_REVIEWED", True)
        r = await h.post("/api/cm/instagram/oauth/exchange", json={"code": "AQ123", "state": state()})
        assert r.status_code == 400 and "testeur" not in r.json()["detail"] and "professionnel" in r.json()["detail"]
    assert (await pg_session.execute(select(IA))).scalars().all() == []
    notes = (await pg_session.execute(select(CmNotification).where(CmNotification.kind == "meta_tester"))).scalars().all()
    assert [n.user_id for n in notes] == [root.id]
    assert notes[0].title == "Connexion Instagram refusée : compte testeur ?"
    assert "Léa (a@t.dev)" in notes[0].body and "pseudo inconnu" in notes[0].body and "no_access" in notes[0].body
    assert "App Dashboard → Rôles de l'app" in notes[0].body and notes[0].data["link"] == f"/admin/utilisateurs/{u.id}"
    req = httpx.Request("GET", "https://graph.instagram.com/v23.0/1/media")
    e = ig._error(httpx.Response(400, request=req), {"error": {"message": "Unsupported get request. Object with ID '1' does not exist", "code": 100, "error_subcode": 33}})
    assert e.code == "no_access" and not e.transient
    role = {"error_type": "OAuthException", "code": 400, "error_message": "Insufficient developer role"}
    assert ig._error(httpx.Response(400, request=req), role).code == "no_access"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sync_removes_reels_deleted_on_instagram(pg_session, cmenv, meta):
    """Un Reel supprimé sur Instagram (absent de la liste complète) sort des vidéos relevées."""
    from sqlalchemy import select
    from src.models.cm import CmVideo
    from src.services import cm_service as cm
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    pg_session.add(CmVideo(platform="instagram", account_id=acc.id, external_id="supprime1", title="Ancien Reel"))
    other = await _ig_api(pg_session, u)
    pg_session.add(CmVideo(platform="instagram", account_id=other.id, external_id="autre1", title="Autre compte"))
    await pg_session.commit()
    stat = await cm.sync_account(pg_session, "instagram", acc)
    assert stat.error is None
    ids = {v.external_id for v in (await pg_session.execute(select(CmVideo).where(CmVideo.account_id == acc.id))).scalars()}
    assert "supprime1" not in ids and "media9" in ids
    assert (await pg_session.execute(select(CmVideo).where(CmVideo.external_id == "autre1"))).scalar_one() is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_published_reel_deleted_on_instagram_leaves_calendar(pg_session, cmenv, meta):
    from src.services import cm_service as cm
    u = await _user(pg_session, "a@t.dev")
    acc = await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        tid = await _target(pg_session, c, u, acc)
        t = await _reload(pg_session, CmTarget, tid)
        t.status, t.external_id = "PUBLISHED", "efface9"            # publié par Chapote, puis supprimé sur Instagram
        await pg_session.commit()
        await cm.sync_account(pg_session, "instagram", acc)
        t = await _reload(pg_session, CmTarget, tid)
        assert t.status == "CANCELLED" and t.notice == "Supprimée sur Instagram."
        cal = (await c.as_(u).get("/api/cm/calendar", params={"start": "2026-01-01T00:00:00Z", "end": "2026-03-01T00:00:00Z"}))
        assert tid not in [i.get("id") for i in cal.json().get("items", []) if i.get("kind") == "target"]
