"""cm.chapote.fr — cloche du site (cm_notifications) et notifications du navigateur (Web Push).
Vraie base jetable (`real_db`). Aucun appel réseau : l'envoi Web Push est simulé."""
import asyncio
import base64
import json
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmComment, CmPost, CmProfile, CmTarget, CmVideo
from src.models.cm_mobile import CmMobileDevice
from src.models.cm_notifications import CmNotification, CmWebPushSubscription
from src.services import cm_push, web_push

from test_cm import _ig_api, _ig_routine, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _shared_group, _user
from test_tiktok import _account as _tt_account

FCM = "https://fcm.googleapis.com/fcm/send/"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _browser_keys():
    """Clés d'un faux navigateur (P-256 + secret d'authentification), tirées au sort."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = secrets.token_bytes(16)
    return key, {"p256dh": _b64(pub), "auth": _b64(auth)}, auth


@pytest.fixture
def vapid(monkeypatch):
    """Web Push activé avec une paire VAPID générée pour le test ; envois enregistrés, jamais envoyés."""
    pub, priv = web_push.generate_keys()
    monkeypatch.setattr(settings, "WEB_PUSH_VAPID_PUBLIC_KEY", pub)
    monkeypatch.setattr(settings, "WEB_PUSH_VAPID_PRIVATE_KEY", priv)
    monkeypatch.setattr(settings, "WEB_PUSH_CONTACT", "mailto:test@chapote.test")
    monkeypatch.setattr(settings, "REDIS_URL", "")       # limiteur en mémoire
    sent: list[dict] = []
    codes: dict[str, int] = {}

    def fake_post(sub, payload):
        sent.append({"endpoint": sub["endpoint"], "payload": json.loads(payload)})
        code = codes.get(sub["endpoint"], 201)
        if code < 0:
            raise RuntimeError("service injoignable")
        return code
    monkeypatch.setattr(web_push, "_post", fake_post)
    return SimpleNamespace(public=pub, sent=sent, codes=codes)


async def _target(db, post, acc, status, **kw):
    t = CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=utcnow(), options={},
                 status=status, **kw)
    db.add(t)
    await db.flush()
    return t


async def _sub(db, user, name, enabled=True):
    _, keys, _ = _browser_keys()
    s = CmWebPushSubscription(user_id=user.id, endpoint=FCM + name, p256dh=keys["p256dh"], auth=keys["auth"],
                              enabled=enabled, created_at=utcnow())
    db.add(s)
    await db.flush()
    return s


async def _rows(db, user):
    return (await db.execute(select(CmNotification).where(CmNotification.user_id == user.id)
                             .order_by(CmNotification.id))).scalars().all()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_bell_rows_for_everyone_who_sees_the_account(pg_session, cmenv):
    """Une ligne par personne qui voit le compte, même sans téléphone ; le téléphone ne change pas."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    b = await _user(db, "b@t.dev")
    viewer = await _user(db, "v@t.dev")
    outsider = await _user(db, "o@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    ig = await _ig_routine(db, owner=a)
    await _shared_group(db, a, b, acc, ig)
    await _shared_group(db, a, viewer, role="viewer", name="Vide")                     # ne voit pas ces comptes
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token="ExponentPushToken[aaaaaaaaaaaa]"))
    post = CmPost(owner_user_id=a.id, user_id=a.id, title="Clair de lune", video_size=1, status="READY")
    db.add(post)
    await db.flush()
    pub = await _target(db, post, acc, "PUBLISHED", url="https://www.tiktok.com/@x/video/1")
    db.add(CmVideo(platform="tiktok", account_id=acc.id, external_id="v1", target_id=pub.id))
    await _target(db, post, acc, "FAILED", error_message="Publication refusée par TikTok.")
    for i in range(3):
        db.add(CmComment(owner_user_id=a.id, platform="instagram", account_id=ig.id, external_id=f"c{i}",
                         author=f"fan{i}", text=f"Bravo {i}", status="new"))
    await db.commit()

    msgs = await cm_push.collect(db)
    assert sorted(m["title"] for m in msgs) == ["3 nouveaux commentaires", "Vidéo publiée", "Échec sur TikTok"]
    # b n'a pas de téléphone : il a quand même sa cloche ; ni le lecteur limité, ni l'inconnu.
    for u in (a, b):
        rows = {r.kind: r for r in await _rows(db, u)}
        assert set(rows) == {"published", "failed", "comments"}
        assert rows["published"].title == "Vidéo publiée" and rows["published"].body == "Clair de lune · TikTok"
        video = (await db.execute(select(CmVideo).where(CmVideo.target_id == pub.id))).scalar_one()
        assert rows["published"].data["link"] == f"/videos/{video.id}"
        assert rows["published"].data["platform"] == "tiktok" and rows["published"].data["post_id"] == post.id
        assert rows["failed"].body == "Clair de lune : Publication refusée par TikTok."
        assert rows["failed"].data["link"] == "/planning"
        assert rows["comments"].title == "3 nouveaux commentaires" and rows["comments"].data["count"] == 3
        assert rows["comments"].data["link"] == "/commentaires" and rows["comments"].read_at is None
    assert await _rows(db, viewer) == [] and await _rows(db, outsider) == []
    # Jamais deux fois.
    assert await cm_push.collect(db) == []
    assert len(await _rows(db, a)) == 3


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_bell_without_any_phone_keeps_phone_behaviour(pg_session, cmenv):
    """Aucun téléphone : la cloche est remplie tout de suite ; le téléphone qui arrive ensuite reçoit encore l'événement."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    post = CmPost(owner_user_id=a.id, user_id=a.id, title="x", video_size=1, status="READY")
    db.add(post)
    await db.flush()
    await _target(db, post, acc, "INBOX")
    await db.commit()
    assert await cm_push.collect(db) == []
    assert [r.kind for r in await _rows(db, a)] == ["draft"]
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token="ExponentPushToken[aaaaaaaaaaaa]"))
    await db.commit()
    assert [m["title"] for m in await cm_push.collect(db)] == ["À terminer dans TikTok"]
    assert len(await _rows(db, a)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_notification_routes_and_purge(pg_session, cmenv):
    db = pg_session
    a = await _user(db, "a@t.dev")
    b = await _user(db, "b@t.dev")
    old = utcnow() - timedelta(days=31)
    for i in range(55):
        db.add(CmNotification(user_id=a.id, kind="comments", title=f"n{i}", body="x", data={"link": "/commentaires"},
                              created_at=utcnow() - timedelta(minutes=60 - i)))
    db.add(CmNotification(user_id=a.id, kind="published", title="vieille", created_at=old))
    other = CmNotification(user_id=b.id, kind="failed", title="pas à moi", created_at=utcnow())
    db.add(other)
    await db.commit()
    async with Client(db) as c:
        assert (await c.http.get("/api/cm/notifications")).status_code == 401
        h = c.as_(a)
        r = (await h.get("/api/cm/notifications")).json()
        assert len(r["items"]) == 50 and r["unread"] == 56
        assert r["items"][0]["title"] == "n54" and r["items"][0]["created_at"].endswith("Z")
        assert r["items"][0]["read"] is False and r["items"][0]["data"] == {"link": "/commentaires"}
        first, second = r["items"][0]["id"], r["items"][1]["id"]
        # Une liste d'ids : seulement celles-ci (et jamais celles d'un autre).
        r = (await h.post("/api/cm/notifications/read", json={"ids": [first, second, other.id]})).json()
        assert r["unread"] == 54
        await db.refresh(other)
        assert other.read_at is None
        r = (await h.get("/api/cm/notifications")).json()
        assert [x["read"] for x in r["items"][:3]] == [True, True, False]
        # Sans corps : toutes.
        assert (await h.post("/api/cm/notifications/read")).json()["unread"] == 0
        assert (await h.get("/api/cm/notifications")).json()["unread"] == 0
    # Plus de 30 jours : effacées au passage suivant.
    await cm_push.tick(db)
    titles = [n.title for n in await _rows(db, a)]
    assert "vieille" not in titles and len(titles) == 55


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_web_push_disabled_without_keys(pg_session, cmenv, monkeypatch):
    monkeypatch.setattr(settings, "WEB_PUSH_VAPID_PUBLIC_KEY", "")
    monkeypatch.setattr(settings, "WEB_PUSH_VAPID_PRIVATE_KEY", "")
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    _, keys, _ = _browser_keys()
    async with Client(pg_session) as c:
        h = c.as_(a)
        assert (await h.get("/api/cm/web-push/key")).json() == {"key": None}
        r = await h.put("/api/cm/web-push", json={"subscription": {"endpoint": FCM + "x", "keys": keys}})
        assert r.status_code == 409
        assert (await h.get("/api/cm/notifications")).status_code == 200      # la cloche marche quand même
    assert await web_push.send_all([{"sub_id": 1, "endpoint": FCM, "p256dh": "x", "auth": "y", "payload": {}}]) == (set(), set())


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_web_push_subscription_routes(pg_session, cmenv, vapid):
    db = pg_session
    a = await _user(db, "a@t.dev")
    b = await _user(db, "b@t.dev")
    await db.commit()
    _, keys, _ = _browser_keys()
    sub = {"endpoint": FCM + "abc", "keys": keys}
    async with Client(db) as c:
        h = c.as_(a)
        assert (await h.get("/api/cm/web-push/key")).json() == {"key": vapid.public}
        # Adresse hors des services de notification des navigateurs, ou clés mal formées : refusé.
        for bad in ({"endpoint": "https://evil.test/push", "keys": keys},
                    {"endpoint": "http://fcm.googleapis.com/x", "keys": keys},
                    {"endpoint": FCM + "abc", "keys": {"p256dh": "a b c d e f g h i j k l m n", "auth": keys["auth"]}}):
            assert (await h.put("/api/cm/web-push", json={"subscription": bad})).status_code in (400, 422)
        ua = {"user-agent": "Mozilla/5.0 " + "x" * 300}
        r = await h.put("/api/cm/web-push", json={"subscription": sub}, headers=ua)
        assert r.status_code == 200, r.text
        assert r.json() == {"enabled": True, "prefs": {"published": True, "failed": True, "draft": True,
                                                       "comments": True, "storage": True, "messages": True},
                            "id": r.json()["id"], "receive": True}
        # Ancien réglage par navigateur : traduit en réglage de la personne (canal navigateur).
        r = await h.put("/api/cm/web-push", json={"subscription": sub, "prefs": {"published": False, "instagram:9:messages": False}},
                        headers=ua)
        assert r.json()["prefs"]["published"] is False and r.json()["prefs"]["instagram:9:messages"] is False
        rows = (await db.execute(select(CmWebPushSubscription))).scalars().all()
        assert len(rows) == 1 and rows[0].user_id == a.id and len(rows[0].user_agent) == 120
        # Même navigateur, autre compte : l'abonnement change de main (réglages de b : les siens).
        b_id = b.id
        hb = c.as_(b)
        r = await hb.put("/api/cm/web-push", json={"subscription": sub})
        assert r.json()["prefs"]["published"] is True
        rows = (await db.execute(select(CmWebPushSubscription))).scalars().all()
        await db.refresh(rows[0])
        assert len(rows) == 1 and rows[0].user_id == b_id
        # a ne peut pas supprimer l'abonnement de b ; b, oui.
        h = c.as_(a)
        await h.delete("/api/cm/web-push", params={"endpoint": sub["endpoint"]})
        assert len((await db.execute(select(CmWebPushSubscription))).scalars().all()) == 1
        hb = c.as_(b)
        assert (await hb.delete("/api/cm/web-push", params={"endpoint": sub["endpoint"]})).json() == {"enabled": False}
        assert (await db.execute(select(CmWebPushSubscription))).scalars().all() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_web_push_sent_in_tick_with_prefs(pg_session, cmenv, vapid):
    """Envoyé au même passage que le téléphone, à chaque navigateur qui reçoit ici ; un navigateur
    disparu (410) est supprimé ; un service injoignable ne gêne pas le téléphone."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token="ExponentPushToken[aaaaaaaaaaaa]"))
    await _sub(db, a, "all")
    await _sub(db, a, "quiet", enabled=False)                       # « Recevoir ici » coupé
    s_gone = await _sub(db, a, "gone")
    s_down = await _sub(db, a, "down")
    vapid.codes[s_gone.endpoint] = 410
    vapid.codes[s_down.endpoint] = -1
    post = CmPost(owner_user_id=a.id, user_id=a.id, title="Clair de lune", video_size=1, status="READY")
    db.add(post)
    await db.flush()
    await _target(db, post, acc, "PUBLISHED", url="https://www.tiktok.com/@x/video/1")
    ig = await _ig_routine(db, owner=a)
    db.add(CmComment(owner_user_id=a.id, platform="instagram", account_id=ig.id, external_id="c1", author="fan",
                     text="Bravo", status="new"))
    await db.commit()

    expo = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        expo.extend(body)
        return httpx.Response(200, json={"data": [{"status": "ok", "id": "x"} for _ in body]})
    cm_push._transport = httpx.MockTransport(handler)
    try:
        sent = await cm_push.tick(db)
    finally:
        cm_push._transport = None
    assert sent == 2 and sorted(m["title"] for m in expo) == ["Nouveau commentaire", "Vidéo publiée"]
    by_end: dict[str, list[dict]] = {}
    for m in vapid.sent:
        by_end.setdefault(m["endpoint"].rsplit("/", 1)[1], []).append(m["payload"])
    assert sorted(p["title"] for p in by_end["all"]) == ["Nouveau commentaire", "Vidéo publiée"]
    assert "quiet" not in by_end
    pub = next(p for p in by_end["all"] if p["kind"] == "published")
    assert pub["body"] == "Clair de lune · TikTok" and pub["url"] == "/planning" and pub["platform"] == "tiktok"
    com = next(p for p in by_end["all"] if p["kind"] == "comments")
    assert com["url"] == "/commentaires" and com["body"] == "fan : Bravo" and com["tag"] == "comments"
    db.expire_all()
    left = {s.endpoint.rsplit("/", 1)[1]: s for s in (await db.execute(select(CmWebPushSubscription))).scalars()}
    assert set(left) == {"all", "quiet", "down"}                      # « gone » supprimé
    assert left["all"].last_used_at is not None and left["down"].last_used_at is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_web_push_failure_never_breaks_phone(pg_session, cmenv, vapid, monkeypatch):
    db = pg_session
    a = await _user(db, "a@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token="ExponentPushToken[aaaaaaaaaaaa]"))
    await _sub(db, a, "all")
    post = CmPost(owner_user_id=a.id, user_id=a.id, title="x", video_size=1, status="READY")
    db.add(post)
    await db.flush()
    await _target(db, post, acc, "INBOX")
    await db.commit()

    async def boom(messages):
        raise RuntimeError("panne")
    monkeypatch.setattr(web_push, "send_all", boom)
    cm_push._transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"status": "ok"}]}))
    try:
        assert await cm_push.tick(db) == 1
    finally:
        cm_push._transport = None
    assert [r.kind for r in await _rows(db, a)] == ["draft"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_direct_message_bell_and_web(pg_session, cmenv, vapid):
    """Message privé Instagram : cloche (lien vers l'onglet Messages) et navigateur, une seule fois ; navigateur
    « Recevoir ici » coupé respecté."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    acc = await _ig_api(db, a)
    s_on = await _sub(db, a, "on")
    await _sub(db, a, "off", enabled=False)
    await db.commit()

    @asynccontextmanager
    async def same_session():
        yield db
    ev = [{"ig_id": acc.ig_user_id, "mid": "m1", "text": "Bonjour, c'est pour une collab"}]
    assert await cm_push.direct_messages(ev, session_factory=same_session) == 0     # aucun téléphone
    assert await cm_push.direct_messages(ev, session_factory=same_session) == 0     # renvoyé par Meta : rien
    rows = await _rows(db, a)
    assert len(rows) == 1 and rows[0].kind == "messages"
    assert rows[0].title == "Message privé · @ghosthands.music" and rows[0].body == "Bonjour, c'est pour une collab"
    assert rows[0].data["link"] == "/commentaires?vue=messages" and rows[0].data["platform"] == "instagram"
    assert [m["endpoint"] for m in vapid.sent] == [s_on.endpoint]


@pytest.mark.asyncio
async def test_real_encryption_and_vapid_signature(monkeypatch):
    """Vrai chiffrement aes128gcm + signature VAPID (pywebpush), sur une fausse session HTTP : le navigateur
    sait relire le message."""
    import http_ece
    pub, priv = web_push.generate_keys()
    monkeypatch.setattr(settings, "WEB_PUSH_VAPID_PUBLIC_KEY", pub)
    monkeypatch.setattr(settings, "WEB_PUSH_VAPID_PRIVATE_KEY", priv)
    monkeypatch.setattr(settings, "WEB_PUSH_CONTACT", "mailto:test@chapote.test")
    browser, keys, auth = _browser_keys()
    calls = []

    class FakeSession:
        def post(self, url, timeout=None, data=None, headers=None, **kw):
            calls.append({"url": url, "data": data, "headers": headers})
            return SimpleNamespace(status_code=201, text="")
    monkeypatch.setattr(web_push, "_session", FakeSession())
    msg = {"sub_id": 7, "endpoint": FCM + "abc", "payload": {"title": "Vidéo publiée", "url": "/planning"}, **keys}
    assert await web_push.send_all([msg]) == ({7}, set())
    call = calls[0]
    assert call["url"] == FCM + "abc" and call["headers"]["content-encoding"] == "aes128gcm"
    assert call["headers"]["authorization"].startswith("vapid t=") and f"k={pub}" in call["headers"]["authorization"]
    token = call["headers"]["authorization"].split("t=", 1)[1].split(",", 1)[0]
    head, body, _sig = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"] == "mailto:test@chapote.test"
    plain = http_ece.decrypt(call["data"], private_key=browser, auth_secret=auth, version="aes128gcm")
    assert json.loads(plain) == {"title": "Vidéo publiée", "url": "/planning"}
    # 410 : abonnement mort.
    import requests
    gone = requests.Response()
    gone.status_code, gone._content = 410, b"gone"
    monkeypatch.setattr(web_push, "_session", SimpleNamespace(post=lambda url, **kw: gone))
    assert await web_push.send_all([msg]) == (set(), {7})


def test_endpoint_allowlist():
    assert web_push.endpoint_ok("https://fcm.googleapis.com/fcm/send/abc")
    assert web_push.endpoint_ok("https://updates.push.services.mozilla.com/wpush/v2/abc")
    assert web_push.endpoint_ok("https://web.push.apple.com/QGx")
    assert web_push.endpoint_ok("https://wns2-par02p.notify.windows.com/w/?token=x")
    assert not web_push.endpoint_ok("https://fcm.googleapis.com.evil.test/x")
    assert not web_push.endpoint_ok("http://fcm.googleapis.com/x")
    assert not web_push.endpoint_ok("https://127.0.0.1/x")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_instagram_permissions_notified_once(pg_session, cmenv, monkeypatch):
    """Nouvelles permissions demandées par l'app : une notification par compte (cloche + téléphone), une seule fois."""
    from src.services import instagram_service as ig
    db = pg_session
    a = await _user(db, "a@t.dev")
    await _ig_api(db, a)       # connecté avec les permissions de base
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token="ExponentPushToken[bbbbbbbbbbbb]"))
    await db.commit()
    monkeypatch.setattr(settings, "INSTAGRAM_EXTRA_SCOPES", "")
    assert [m["title"] for m in await cm_push.collect(db)] == []
    monkeypatch.setattr(settings, "INSTAGRAM_EXTRA_SCOPES", f"{ig.SCOPE_COMMENTS},{ig.SCOPE_MESSAGES}")
    msgs = await cm_push.collect(db)
    assert [m["title"] for m in msgs] == ["Instagram : nouvelles permissions"] and "Comptes" in msgs[0]["body"]
    rows = await _rows(db, a)
    assert [r.kind for r in rows] == ["reconnect"]
    assert rows[0].data["link"].startswith("/comptes?reconnect=instagram:")    # la page ouvre la fenêtre du compte
    assert await cm_push.collect(db) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_key_one_open_row_per_person_and_close_for_everyone(pg_session, cmenv):
    """Une clé de groupe : une seule ligne ouverte par personne ; fermée pour tous, hors pastille ; une nouvelle
    émission après fermeture rouvre une ligne."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    b = await _user(db, "b@t.dev")
    db.add(CmNotification(user_id=a.id, kind="published", title="sans clé", created_at=utcnow()))
    await db.commit()
    key, other = "keyword_blocked:post:1:missing", "keyword_blocked:post:2:refused"

    a_id = a.id

    async def emit(user_id, group_key):
        await cm_push.notify_person(db, user_id, "keyword_blocked", title="SHEET", body="Lien manquant",
                                    data={"platform": "instagram", "account_id": 9}, group_key=group_key)
    for user_id in (a_id, b.id, a_id):
        await emit(user_id, key)
    await emit(a_id, other)
    rows = (await db.execute(select(CmNotification).where(CmNotification.group_key == key))).scalars().all()
    assert sorted(r.user_id for r in rows) == sorted([a_id, b.id])
    async with Client(db) as c:
        r = (await c.as_(a).get("/api/cm/notifications")).json()
        assert r["unread"] == 3 and {x["state"] for x in r["items"]} == {"open"}
        assert all(x["closed_at"] is None for x in r["items"])

        assert await cm_push.close_group(db, key, "resolved") == 2
        await db.commit()
        r = (await c.as_(a).get("/api/cm/notifications")).json()
        by_title = {(x["title"], x["state"]): x for x in r["items"]}
        assert r["unread"] == 2 and set(by_title) == {("SHEET", "resolved"), ("SHEET", "open"), ("sans clé", "open")}
        closed_at = by_title[("SHEET", "resolved")]["closed_at"]
        assert closed_at.endswith("Z") and by_title[("SHEET", "open")]["closed_at"] is None
        assert (await c.as_(b).get("/api/cm/notifications")).json()["unread"] == 0

        assert await cm_push.close_group(db, key, "resolved") == 0
        assert await cm_push.close_group(db, key, "expired") == 0
        await db.commit()
        r = (await c.as_(a).get("/api/cm/notifications")).json()
        assert next(x for x in r["items"] if x["state"] == "resolved")["closed_at"] == closed_at

        assert await cm_push.close_group(db, other, "expired") == 1
        await db.commit()
        for bad_state in ("done", "open", None):
            with pytest.raises(ValueError):
                await cm_push.close_group(db, other, bad_state)
        for empty in ("", None):
            with pytest.raises(ValueError):
                await cm_push.close_group(db, empty, "resolved")
        # Pastille par balayage (une personne qui a coupé un type) : les lignes fermées n'y comptent pas non plus.
        db.add(CmProfile(user_id=a_id, notif_prefs={"published": {"phone": False}}))
        await db.commit()
        r = (await c.as_(a).get("/api/cm/notifications")).json()
        assert r["unread"] == 1 and sorted(x["state"] for x in r["items"]) == ["expired", "open", "resolved"]

    db.expire_all()
    keyless = (await db.execute(select(CmNotification).where(CmNotification.group_key.is_(None)))).scalar_one()
    assert keyless.closed_at is None and keyless.closed_state is None
    await emit(a_id, key)
    db.expire_all()
    mine = (await db.execute(select(CmNotification).where(CmNotification.group_key == key,
                                                          CmNotification.user_id == a_id))).scalars().all()
    assert sorted(r.closed_state or "open" for r in mine) == ["open", "resolved"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_key_simultaneous_emissions_one_open_row(pg_session, pg_engine, cmenv, monkeypatch):
    """Deux émissions simultanées de la même clé pour la même personne, sur deux connexions : une ligne ouverte,
    un seul push."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    db.add(CmMobileDevice(user_id=a.id, token_hash=secrets.token_hex(32), push_token="ExponentPushToken[cccccccccccc]"))
    await db.commit()
    a_id, key = a.id, "keyword_blocked:post:7:missing"
    pushes: list[dict] = []

    def handler(request):
        batch = json.loads(request.content)
        pushes.extend(batch)
        return httpx.Response(200, json={"data": [{"status": "ok"} for _ in batch]})
    monkeypatch.setattr(cm_push, "_transport", httpx.MockTransport(handler))

    # Pause après la lecture des groupes ouverts : sans verrou, les deux émissions liraient avant toute écriture.
    read = cm_push._Fanout._open_groups

    async def slow_read(self, uids):
        found = await read(self, uids)
        await asyncio.sleep(0.3)
        return found
    monkeypatch.setattr(cm_push._Fanout, "_open_groups", slow_read)

    Session = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    async def emit():
        async with Session() as s:
            return await cm_push.notify_person(s, a_id, "keyword_blocked", title="SHEET", body="Lien manquant",
                                               data={"platform": "instagram", "account_id": 9}, group_key=key)
    sent = await asyncio.gather(emit(), emit())
    rows = (await db.execute(select(CmNotification).where(CmNotification.user_id == a_id,
                                                          CmNotification.group_key == key))).scalars().all()
    assert len(rows) == 1 and rows[0].closed_at is None
    assert sorted(sent) == [0, 1] and len(pushes) == 1
