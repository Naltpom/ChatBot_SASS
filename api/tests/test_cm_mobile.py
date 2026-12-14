"""cm.chapote.fr — application mobile : connexion (navigateur + PKCE, formulaire), sessions,
appareils, notifications (réglages et envoi). Vraie base jetable (`real_db`)."""
import base64
import html
import re
import hashlib
import json
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from src.core.config import settings
from src.core.security import AUTH_COOKIE_NAME
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmComment, CmPost, CmProfile, CmTarget
from src.models.cm_mobile import CmMobileDevice, CmPushEvent
from src.routers.cm_mobile import _check_connect
from src.services import cm_push

from test_cm import _ig_routine, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _shared_group, _user  # noqa: F401
from test_tiktok import _account as _tt_account

PUSH = "ExponentPushToken[abcdefghijklmnop]"


def _pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


async def _login_by_browser(h, verifier, challenge, redirect="chapotecm://auth", with_pair=False):
    r = await h.post("/api/cm/mobile/connect", data={"redirect_uri": redirect, "challenge": challenge, "state": "s1"})
    assert r.status_code == 200, r.text
    # Pas de redirection (la CSP form-action du nginx de cm la bloquerait) : un lien et un rafraîchissement.
    assert "location" not in r.headers
    m = re.search(r'http-equiv="refresh" content="0;url=([^"]+)"', r.text)
    loc = html.unescape(m.group(1))
    assert f'href="{m.group(1)}"' in r.text
    assert loc.startswith(redirect + ("&" if "?" in redirect else "?"))
    q = parse_qs(urlparse(loc).query)
    assert q["state"] == ["s1"]
    pair = re.search(r"letter-spacing:6px\">([A-Z2-9]{6})<", r.text).group(1)
    return (q["code"][0], pair) if with_pair else q["code"][0]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_connect_page_and_pkce_exchange(pg_session, cmenv):
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    verifier, challenge = _pkce()
    async with Client(pg_session) as c:
        anon = c.http
        # Lien invalide : schéma de retour inconnu, challenge mal formé.
        r = await anon.get("/api/cm/mobile/connect", params={"redirect_uri": "https://evil.test/x", "challenge": challenge})
        assert r.status_code == 400
        r = await anon.get("/api/cm/mobile/connect", params={"redirect_uri": "chapotecm://auth", "challenge": "court"})
        assert r.status_code == 400
        # Pas connecté sur le site : page qui renvoie vers cm.chapote.fr.
        r = await anon.get("/api/cm/mobile/connect", params={"redirect_uri": "chapotecm://auth", "challenge": challenge})
        assert r.status_code == 200 and "Connexion" in r.text and "https://cm.chapote.test/" in r.text
        assert "form-action 'self'" in r.headers["content-security-policy"]
        old_gid = settings.GOOGLE_CLIENT_ID
        settings.GOOGLE_CLIENT_ID = "gid-123.apps.googleusercontent.com"
        try:
            r = await anon.get("/api/cm/mobile/connect", params={"redirect_uri": "chapotecm://auth", "challenge": challenge})
            assert 'data-client="gid-123.apps.googleusercontent.com"' in r.text and "connect.js" in r.text
            assert "https://accounts.google.com/gsi/client" in r.headers["content-security-policy"]
        finally:
            settings.GOOGLE_CLIENT_ID = old_gid
        js = await anon.get("/api/cm/mobile/connect.js")
        assert js.status_code == 200 and "javascript" in js.headers["content-type"] and "/api/auth/google" in js.text
        # Autoriser sans être connecté : refusé.
        r = await anon.post("/api/cm/mobile/connect", data={"redirect_uri": "chapotecm://auth", "challenge": challenge})
        assert r.status_code == 401

        h = c.as_(a)
        r = await h.get("/api/cm/mobile/connect", params={"redirect_uri": "chapotecm://auth", "challenge": challenge, "state": "s1"})
        assert r.status_code == 200 and "a@t.dev" in r.text and "Autoriser" in r.text
        code = await _login_by_browser(h, verifier, challenge)
        c.http.cookies.clear()

        # Mauvais verifier : refusé (et le code n'est pas brûlé).
        r = await anon.post("/api/cm/mobile/token", json={"code": code, "verifier": _pkce()[0]})
        assert r.status_code == 400
        r = await anon.post("/api/cm/mobile/token", json={"code": code, "verifier": verifier, "name": "iPhone", "platform": "ios"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["user"]["email"] == "a@t.dev" and out["expires_in"] == 3600 and out["refresh_token"]
        # Usage unique.
        assert (await anon.post("/api/cm/mobile/token", json={"code": code, "verifier": verifier})).status_code == 400

        dev = (await pg_session.execute(select(CmMobileDevice))).scalar_one()
        assert dev.name == "iPhone" and dev.platform == "ios"
        assert dev.token_hash == hashlib.sha256(out["refresh_token"].encode()).hexdigest()

        # La session d'une heure ouvre les routes existantes (cookie envoyé par l'app).
        r = await anon.get("/api/cm/spaces", headers={"Cookie": f"{AUTH_COOKIE_NAME}={out['session']}"})
        assert r.status_code == 200, r.text
        # Expo Go (développement) accepté aussi.
        v2, ch2 = _pkce()
        h = c.as_(a)
        await _login_by_browser(h, v2, ch2, redirect="exp://192.168.1.2:8081/--/auth")
        # Préversion installée à côté : son propre schéma, le code s'échange comme en production.
        v3, ch3 = _pkce()
        h = c.as_(a)
        code = await _login_by_browser(h, v3, ch3, redirect="chapotecmpreview://auth")
        r = await anon.post("/api/cm/mobile/token", json={"code": code, "verifier": v3, "name": "Pixel", "platform": "android"})
        assert r.status_code == 200, r.text


_CHALLENGE = "a" * 43


@pytest.mark.parametrize("uri", ["chapotecm://auth", "chapotecmpreview://auth", "exp://192.168.1.2:8081/--/auth",
                                 "exps://u.expo.dev/abc/--/auth?channel-name=preview"])
def test_redirect_accepts_app_schemes(uri):
    _check_connect(uri, _CHALLENGE, "s")


@pytest.mark.parametrize("uri", ["exp://192.168.1.2:8081/--/auth", "exps://u.expo.dev/abc/--/auth"])
def test_expo_go_refused_in_production(uri, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    with pytest.raises(HTTPException) as e:
        _check_connect(uri, _CHALLENGE, "s")
    assert e.value.status_code == 400
    _check_connect("chapotecm://auth", _CHALLENGE, "s")


@pytest.mark.parametrize("uri", ["https://evil.test/x", "chapotecmpreviewx://auth", "xchapotecm://auth",
                                 "chapotecmpreview:auth", "chapotecmpreview://", "chapotecmpreview://a b",
                                 "chapotecmpreview://auth\n", "chapotecm://auth\n"])
def test_redirect_refuses_other_schemes(uri):
    with pytest.raises(HTTPException) as e:
        _check_connect(uri, _CHALLENGE, "s")
    assert e.value.status_code == 400


def test_challenge_refuses_trailing_newline():
    with pytest.raises(HTTPException):
        _check_connect("chapotecm://auth", _CHALLENGE + "\n", "s")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refresh_logout_and_devices(pg_session, cmenv):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(a)
        r = await h.post("/api/cm/mobile/devices", json={"name": "Pixel", "platform": "android"})
        assert r.status_code == 200
        token = r.json()["refresh_token"]
        r2 = await h.post("/api/cm/mobile/devices", json={"name": "Tablette", "platform": "weird"})
        assert r2.json()["refresh_token"] != token
        c.http.cookies.clear()

        r = await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": token})
        assert r.status_code == 200 and r.json()["session"] and r.json()["user"]["id"] == a.id
        assert (await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": "inconnu"})).status_code == 401
        assert (await c.http.post("/api/cm/mobile/devices", json={})).status_code == 401

        h = c.as_(a)
        devices = (await h.get("/api/cm/mobile/devices")).json()
        assert [d["name"] for d in devices] == ["Tablette", "Pixel"] or {d["name"] for d in devices} == {"Pixel", "Tablette"}
        tab = next(d for d in devices if d["name"] == "Tablette")
        assert tab["platform"] is None
        # Un autre utilisateur ne peut pas révoquer mes appareils.
        hb = c.as_(b)
        assert (await hb.delete(f"/api/cm/mobile/devices/{tab['id']}")).status_code == 404
        h = c.as_(a)
        assert (await h.delete(f"/api/cm/mobile/devices/{tab['id']}")).status_code == 200
        assert [d["name"] for d in (await h.get("/api/cm/mobile/devices")).json()] == ["Pixel"]
        assert (await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": r2.json()["refresh_token"]})).status_code == 401

        # Déconnexion depuis l'app : le jeton ne sert plus.
        assert (await c.http.post("/api/cm/mobile/logout", json={"refresh_token": token})).json() == {"ok": True}
        assert (await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": token})).status_code == 401
        assert (await c.http.post("/api/cm/mobile/logout", json={"refresh_token": token})).json() == {"ok": True}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_push_settings(pg_session, cmenv):
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(a)
        t1 = (await h.post("/api/cm/mobile/devices", json={})).json()["refresh_token"]
        t2 = (await h.post("/api/cm/mobile/devices", json={})).json()["refresh_token"]
        r = await h.post("/api/cm/mobile/push/read", json={"refresh_token": t1})
        assert r.json() == {"enabled": False, "prefs": {"published": True, "failed": True, "draft": True, "comments": True, "storage": True, "messages": True},
                            "device_id": r.json()["device_id"], "receive": True}
        assert (await h.put("/api/cm/mobile/push", json={"refresh_token": t1, "push_token": "nimporte"})).status_code == 400
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": t1, "push_token": PUSH, "prefs": {"comments": False}})
        assert r.status_code == 200 and r.json()["enabled"] and r.json()["prefs"]["comments"] is False
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": t1, "prefs": {"published": False}})
        assert r.json()["prefs"] == {"published": False, "failed": True, "draft": True, "comments": False, "storage": True, "messages": True}
        # Réglage de la personne : le même sur son autre téléphone.
        assert (await h.post("/api/cm/mobile/push/read", json={"refresh_token": t2})).json()["prefs"] == r.json()["prefs"]
        assert (await h.get("/api/cm/mobile/push", params={"refresh_token": t2})).json()["prefs"] == r.json()["prefs"]
        assert (await h.post("/api/cm/mobile/push/read", json={"refresh_token": "inconnu"})).status_code == 401
        # Réglage par compte : seuls les comptes coupés sont gardés ; une clé inconnue est ignorée.
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": t1, "prefs": {"instagram:9:messages": False, "x:1:y": False}})
        assert r.json()["prefs"]["instagram:9:messages"] is False and "x:1:y" not in r.json()["prefs"]
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": t1, "prefs": {"instagram:9:messages": True}})
        assert "instagram:9:messages" not in r.json()["prefs"]
        # Même téléphone reconnecté : le jeton passe au nouvel appareil.
        await h.put("/api/cm/mobile/push", json={"refresh_token": t2, "push_token": PUSH})
        assert (await h.post("/api/cm/mobile/push/read", json={"refresh_token": t1})).json()["enabled"] is False
        # Couper les notifications.
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": t2, "push_token": ""})
        assert r.json()["enabled"] is False
        # « Recevoir ici » coupé depuis le site, puis ancienne app (jamais `receive`) qui réactive : reçoit de nouveau.
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": t2, "receive": False})
        assert r.json()["receive"] is False
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": t2, "push_token": PUSH})
        assert r.json()["receive"] is True and r.json()["enabled"] is True
        # App récente : `receive` explicite respecté.
        r = await h.put("/api/cm/mobile/push", json={"refresh_token": t2, "push_token": PUSH, "receive": False})
        assert r.json()["receive"] is False


async def _device(db, user, token):
    d = CmMobileDevice(user_id=user.id, token_hash=secrets.token_hex(32), push_token=token)
    db.add(d)
    await db.flush()
    return d


async def _target(db, post, acc, status, **kw):
    t = CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=utcnow(), options={},
                 status=status, **kw)
    db.add(t)
    await db.flush()
    return t


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_push_collect_and_send(pg_session, cmenv):
    db = pg_session
    a = await _user(db, "a@t.dev")
    b = await _user(db, "b@t.dev")
    viewer = await _user(db, "v@t.dev")
    outsider = await _user(db, "o@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    ig = await _ig_routine(db, owner=a)
    await _shared_group(db, a, b, acc, ig)
    # Le lecteur n'a qu'un groupe vide : il ne voit pas ces comptes.
    await _shared_group(db, a, viewer, role="viewer", name="Vide")
    da = await _device(db, a, "ExponentPushToken[aaaaaaaaaaaa]")
    db_ = await _device(db, b, "ExponentPushToken[bbbbbbbbbbbb]")
    db.add(CmProfile(user_id=b.id, notif_prefs={"published": {"phone": False}}))
    await _device(db, viewer, "ExponentPushToken[vvvvvvvvvvvv]")
    await _device(db, outsider, "ExponentPushToken[oooooooooooo]")
    post = CmPost(owner_user_id=a.id, user_id=a.id, title="Clair de lune", video_size=1, status="READY")
    db.add(post)
    await db.flush()
    pub = await _target(db, post, acc, "PUBLISHED", url="https://www.tiktok.com/@x/video/1")
    fail = await _target(db, post, acc, "FAILED", error_message="Ce niveau de confidentialité n'est plus proposé.")
    old = await _target(db, post, acc, "PUBLISHED")
    old.updated_at = utcnow() - timedelta(hours=2)
    await _target(db, post, acc, "SCHEDULED")
    for i in range(3):
        db.add(CmComment(owner_user_id=a.id, platform="instagram", account_id=ig.id, external_id=f"c{i}",
                         author=f"fan{i}", text=f"Bravo {i}", status="new"))
    await db.commit()

    msgs = await cm_push.collect(db)
    by_to: dict[str, list[dict]] = {}
    for m in msgs:
        by_to.setdefault(m["to"], []).append(m)
    assert set(by_to) == {da.push_token, db_.push_token}       # ni le lecteur limité, ni l'inconnu
    titles_a = sorted(m["title"] for m in by_to[da.push_token])
    assert titles_a == ["3 nouveaux commentaires", "Vidéo publiée", "Échec sur TikTok"]
    assert sorted(m["title"] for m in by_to[db_.push_token]) == ["3 nouveaux commentaires", "Échec sur TikTok"]
    published = next(m for m in by_to[da.push_token] if m["title"] == "Vidéo publiée")
    assert published["data"] == {"type": "published", "post_id": post.id, "target_id": pub.id, "url": pub.url}
    failed = next(m for m in by_to[da.push_token] if m["data"]["type"] == "failed")
    assert "Clair de lune" in failed["body"] and "confidentialité" in failed["body"]
    kinds = {(e.kind, e.ref_id) for e in (await db.execute(select(CmPushEvent))).scalars()}
    assert ("published", pub.id) in kinds and ("failed", fail.id) in kinds and ("published", old.id) not in kinds

    # Jamais deux fois.
    assert await cm_push.collect(db) == []

    # Envoi : un téléphone désinstallé perd son jeton.
    sent_bodies = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        sent_bodies.append(body)
        return httpx.Response(200, json={"data": [
            {"status": "error", "details": {"error": "DeviceNotRegistered"}} if m["to"] == db_.push_token
            else {"status": "ok", "id": "x"} for m in body]})

    cm_push._transport = httpx.MockTransport(handler)
    try:
        sent = await cm_push.send(db, msgs)
    finally:
        cm_push._transport = None
    assert sent == 3 and all("_device" not in m for m in sent_bodies[0])
    await db.refresh(db_)
    await db.refresh(da)
    assert db_.push_token is None and da.push_token is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_push_in_recipient_language(pg_session, cmenv):
    """Chaque destinataire reçoit les notifications dans la langue choisie (cm_profiles.language) : 'en' → anglais,
    sinon (fr, system, rien) → français."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    b = await _user(db, "b@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    ig = await _ig_routine(db, owner=a)
    await _shared_group(db, a, b, acc, ig)
    db.add(CmProfile(user_id=a.id, language="en"))
    db.add(CmProfile(user_id=b.id, language="system"))
    da = await _device(db, a, "ExponentPushToken[aaaaaaaaaaaa]")
    dbb = await _device(db, b, "ExponentPushToken[bbbbbbbbbbbb]")
    post = CmPost(owner_user_id=a.id, user_id=a.id, title="Clair de lune", video_size=1, status="READY")
    db.add(post)
    await db.flush()
    await _target(db, post, acc, "PUBLISHED", url="https://www.tiktok.com/@x/video/1")
    await _target(db, post, acc, "FAILED", error_message="Publication refusée par TikTok.")
    for i in range(2):
        db.add(CmComment(owner_user_id=a.id, platform="instagram", account_id=ig.id, external_id=f"c{i}",
                         author=None, text=f"Bravo {i}", status="new"))
    await db.commit()

    msgs = await cm_push.collect(db)
    en = {m["data"]["type"]: m for m in msgs if m["to"] == da.push_token}
    fr = {m["data"]["type"]: m for m in msgs if m["to"] == dbb.push_token}
    assert en["published"]["title"] == "Video posted" and en["published"]["body"] == "Clair de lune · TikTok"
    assert en["failed"]["title"] == "Failed on TikTok"
    assert en["failed"]["body"] == "Clair de lune: Post rejected by TikTok."
    assert en["comment"]["title"] == "2 new comments" and en["comment"]["body"] == "Someone: Bravo 0 (and 1 more)"
    assert fr["published"]["title"] == "Vidéo publiée"
    assert fr["failed"]["title"] == "Échec sur TikTok"
    assert fr["failed"]["body"] == "Clair de lune : Publication refusée par TikTok."
    assert fr["comment"]["title"] == "2 nouveaux commentaires"
    assert fr["comment"]["body"] == "Quelqu’un : Bravo 0 (et 1 autre)"

    # Appareil inutilisé depuis 6 jours : l'avertissement suit aussi la langue.
    da.last_used_at = dbb.last_used_at = utcnow() - timedelta(days=6, hours=1)
    await db.commit()
    idle = {m["to"]: m for m in await cm_push.collect(db)}
    assert idle[da.push_token]["title"] == "Open Chapote CM"
    assert idle[dbb.push_token]["title"] == "Ouvrez Chapote CM"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_push_nothing_without_devices(pg_session, cmenv):
    db = pg_session
    a = await _user(db, "a@t.dev")
    acc = await _tt_account(db, owner=a, open_id="oid-1")
    post = CmPost(owner_user_id=a.id, user_id=a.id, title="x", video_size=1, status="READY")
    db.add(post)
    await db.flush()
    await _target(db, post, acc, "INBOX")
    await db.commit()
    assert await cm_push.collect(db) == []
    # Un téléphone arrive ensuite : l'événement récent part (brouillon TikTok).
    await _device(db, a, PUSH)
    await db.commit()
    msgs = await cm_push.collect(db)
    assert [m["title"] for m in msgs] == ["À terminer dans TikTok"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_pending_pickup_when_return_link_fails(pg_session, cmenv, monkeypatch):
    """Retour automatique dans l'app raté (Expo Go…) : l'app reprend le code avec son verifier et le code de liaison
    affiché sur la page ; celui qui a préparé le lien a le verifier, mais pas ce code."""
    from src.services import login_alerts
    alerts = []

    async def alert(db, user, label, when, ref=None, ref_id=None):
        alerts.append((user.email, label))

    monkeypatch.setattr(login_alerts, "notify_new_login", alert)
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    verifier, challenge = _pkce()
    url = "/api/cm/mobile/token/pending"
    async with Client(pg_session) as c:
        anon = c.http
        assert (await anon.post(url, json={"verifier": verifier})).status_code == 404
        h = c.as_(a)
        _, pair = await _login_by_browser(h, verifier, challenge, redirect="exp://u.expo.dev/abc/--/auth?channel-name=preview",
                                          with_pair=True)
        c.http.cookies.clear()
        # Un autre verifier ne reprend rien.
        assert (await anon.post(url, json={"verifier": _pkce()[0], "pair": pair})).status_code == 404
        r = await anon.post(url, json={"verifier": verifier})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "pair_required"
        wrong = "".join("A" if ch != "A" else "B" for ch in pair)
        r = await anon.post(url, json={"verifier": verifier, "pair": wrong})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "pair_wrong"
        r = await anon.post(url, json={"verifier": verifier, "pair": f"{pair[:3].lower()}-{pair[3:]}", "name": "Pixel",
                                       "platform": "android"})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["email"] == "a@t.dev" and r.json()["refresh_token"]
        assert alerts == [("a@t.dev", "Application · Android")]
        # Une seule fois.
        assert (await anon.post(url, json={"verifier": verifier, "pair": pair})).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_pending_pair_guessing_ends_the_link(pg_session, cmenv):
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    verifier, challenge = _pkce()
    url = "/api/cm/mobile/token/pending"
    async with Client(pg_session) as c:
        _, pair = await _login_by_browser(c.as_(a), verifier, challenge, with_pair=True)
        c.http.cookies.clear()
        wrong = "".join("A" if ch != "A" else "B" for ch in pair)
        for _ in range(6):
            assert (await c.http.post(url, json={"verifier": verifier, "pair": wrong})).status_code == 403
        assert (await c.http.post(url, json={"verifier": verifier, "pair": pair})).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_idle_device_warned_then_logged_out(pg_session, cmenv):
    """7 jours sans ouvrir l'app : prévenu la veille (une fois), puis déconnecté (refresh 401, plus de notifications)."""
    db = pg_session
    a = await _user(db, "a@t.dev")
    await db.commit()
    async with Client(db) as c:
        token = (await c.as_(a).post("/api/cm/mobile/devices", json={})).json()["refresh_token"]
        c.http.cookies.clear()
        dev = (await db.execute(select(CmMobileDevice))).scalar_one()
        dev.push_token = PUSH
        dev.last_used_at = utcnow() - timedelta(days=6, hours=1)
        await db.commit()

        msgs = await cm_push.collect(db)
        assert [m["data"]["type"] for m in msgs] == ["idle_warning"]
        assert await cm_push.collect(db) == []                       # une seule fois

        # Ouverte entre-temps : l'avertissement pourra repartir plus tard.
        assert (await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": token})).status_code == 200
        assert (await db.execute(select(CmPushEvent).where(CmPushEvent.kind == "idle"))).scalars().first() is None

        await db.refresh(dev)
        dev.last_used_at = utcnow() - timedelta(days=7, hours=1)
        await db.commit()
        msgs = await cm_push.collect(db)
        assert [m["data"]["type"] for m in msgs] == ["idle_logout"] and msgs[0]["to"] == PUSH
        await db.refresh(dev)
        assert dev.revoked_at is not None and dev.push_token is None
        r = await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": token})
        assert r.status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_idle_device_refused_on_refresh_without_push(pg_session, cmenv):
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        token = (await c.as_(a).post("/api/cm/mobile/devices", json={})).json()["refresh_token"]
        c.http.cookies.clear()
        dev = (await pg_session.execute(select(CmMobileDevice))).scalar_one()
        dev.last_used_at = utcnow() - timedelta(days=8)
        await pg_session.commit()
        r = await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": token})
        assert r.status_code == 401 and "7 jours" in r.json()["detail"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_web_link_logs_browser_into_app_account(pg_session, cmenv):
    """Connexion d'un compte TikTok/YouTube depuis l'app : le navigateur, connecté à un autre compte,
    passe sur le compte de l'app avant d'aller chez la plateforme (lien à usage unique)."""
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    google = "https://accounts.google.com/o/oauth2/v2/auth?client_id=x&state=abc"
    async with Client(pg_session) as c:
        anon = c.http
        assert (await anon.post("/api/cm/mobile/web-link", json={"next": google})).status_code == 401
        h = c.as_(a)
        for bad in ("https://evil.test/x", "http://accounts.google.com/x", "chapotecm://auth",
                    "https://accounts.google.com.evil.test/x", "https://u@accounts.google.com/x"):
            assert (await h.post("/api/cm/mobile/web-link", json={"next": bad})).status_code == 400, bad
        r = await h.post("/api/cm/mobile/web-link", json={"next": google})
        assert r.status_code == 200, r.text
        path = r.json()["path"]
        assert path.startswith("/api/cm/mobile/web-session?t=")
        c.http.cookies.clear()
        # Un lien « go=1 » tout fait, sans la page dans ce navigateur : la page, pas de session.
        r = await anon.get(path + "&go=1", follow_redirects=False)
        assert r.status_code == 200 and AUTH_COOKIE_NAME not in r.cookies
        c.http.cookies.clear()
        r = await anon.get(path, follow_redirects=False)
        assert r.status_code == 200 and "a@t.dev" in r.text and "go=1" in r.text and AUTH_COOKIE_NAME not in r.cookies
        r = await anon.get(path + "&go=1", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == google
        cookie = r.cookies.get(AUTH_COOKIE_NAME)
        assert cookie
        c.http.cookies.clear()
        me = await anon.get("/api/auth/me", headers={"Cookie": f"{AUTH_COOKIE_NAME}={cookie}"})
        assert me.status_code == 200 and me.json()["email"] == "a@t.dev"
        # Une seule fois ; jeton trafiqué refusé.
        r = await anon.get(path + "&go=1", follow_redirects=False)
        assert r.status_code == 400 and AUTH_COOKIE_NAME not in r.cookies
        assert (await anon.get("/api/cm/mobile/web-session?t=abc", follow_redirects=False)).status_code == 400


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_web_link_accepts_twitch_authorize_host_only(pg_session, cmenv):
    a = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(a)
        r = await h.post("/api/cm/mobile/web-link",
                         json={"next": "https://id.twitch.tv/oauth2/authorize?client_id=x&state=abc"})
        assert r.status_code == 200, r.text
        for bad in ("https://www.twitch.tv/login", "https://id.twitch.tv.evil.test/oauth2/authorize",
                    "http://id.twitch.tv/oauth2/authorize", "https://id.twitch.tv:8443/oauth2/authorize"):
            assert (await h.post("/api/cm/mobile/web-link", json={"next": bad})).status_code == 400, bad


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_identity_terms_and_min_age(pg_session, cmenv):
    from datetime import date
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert (await c.http.get("/api/cm/mobile/identity")).status_code == 401
        h = c.as_(a)
        r = await h.get("/api/cm/mobile/identity")
        assert r.status_code == 200 and r.json()["done"] is False and r.json()["min_age"] == settings.CM_MIN_AGE
        body = {"first_name": " Nathan ", "last_name": "Provost", "birth_date": "1995-04-12", "accept_terms": False}
        assert (await h.put("/api/cm/mobile/identity", json=body)).status_code == 400
        for bad in ("2999-01-01", "1800-01-01", "1995-02-30"):
            assert (await h.put("/api/cm/mobile/identity", json={**body, "accept_terms": True, "birth_date": bad})).status_code == 400
        r = await h.put("/api/cm/mobile/identity", json={**body, "accept_terms": True})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["done"] and out["blocked_until"] is None and out["first_name"] == "Nathan"
        assert (await h.get("/api/auth/me")).json()["name"] == "Nathan Provost"
        # Date de naissance figée.
        r = await h.put("/api/cm/mobile/identity", json={**body, "accept_terms": True, "birth_date": "1990-01-01"})
        assert r.status_code == 409
        # Trop jeune : inscription faite, bloquée jusqu'à l'anniversaire.
        today = date.today()
        young = date(today.year - settings.CM_MIN_AGE + 1, 1, 1).isoformat()
        r = await c.as_(b).put("/api/cm/mobile/identity", json={**body, "accept_terms": True, "birth_date": young})
        assert r.status_code == 200 and r.json()["done"] and r.json()["blocked_until"] > today.isoformat()
        # Le reste de l'API cm est fermé (site, app, ancienne version) ; l'identité et la connexion restent.
        r = await c.as_(b).get("/api/cm/accounts")
        assert r.status_code == 403 and r.json()["detail"] == "age_blocked"
        assert (await c.as_(b).get("/api/cm/mobile/identity")).status_code == 200
        assert (await c.as_(b).get("/api/auth/me")).status_code == 200
        assert (await c.as_(a).get("/api/cm/accounts")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_identity_new_terms_version_keeps_step_done(pg_session, cmenv, monkeypatch):
    """Nouvelle version des conditions : l'étape « Vos informations » reste faite (pas de retour à /bienvenue ni
    à l'inscription de l'app) ; l'âge minimum s'applique toujours."""
    from datetime import date
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    await pg_session.commit()
    body = {"first_name": "Nathan", "last_name": "Provost", "birth_date": "1995-04-12", "accept_terms": True}
    today = date.today()
    young = date(today.year - settings.CM_MIN_AGE + 1, 1, 1).isoformat()
    async with Client(pg_session) as c:
        assert (await c.as_(a).put("/api/cm/mobile/identity", json=body)).status_code == 200
        assert (await c.as_(b).put("/api/cm/mobile/identity", json={**body, "birth_date": young})).status_code == 200
        monkeypatch.setattr(settings, "CM_TERMS_VERSION", "2099-01")
        out = (await c.as_(a).get("/api/cm/mobile/identity")).json()
        assert out["done"] is True and out["terms_ok"] is False and out["terms_current"] == "2099-01"
        assert (await c.as_(a).get("/api/cm/accounts")).status_code == 200
        # Trop jeune : toujours bloqué, quelle que soit la version des conditions.
        out = (await c.as_(b).get("/api/cm/mobile/identity")).json()
        assert out["done"] is True and out["blocked_until"] > today.isoformat()
        assert (await c.as_(b).get("/api/cm/accounts")).json()["detail"] == "age_blocked"
        # Refaire l'étape enregistre la nouvelle version.
        out = (await c.as_(a).put("/api/cm/mobile/identity", json=body)).json()
        assert out["terms_version"] == "2099-01" and out["terms_ok"] is True
        # Sans informations enregistrées : l'étape reste à faire.
        cc = await _user(pg_session, "c@t.dev")
        await pg_session.commit()
        assert (await c.as_(cc).get("/api/cm/mobile/identity")).json()["done"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_identity_prefilled_from_account_name(pg_session, cmenv):
    """/bienvenue : prénom et nom proposés d'après le nom du compte (Google : « Prénom Nom ») tant que l'étape n'est
    pas faite ; rien quand le nom n'est que le début de l'adresse."""
    g = await _user(pg_session, "g@t.dev", name="Nathan  Provost Martin", auth_source="google")
    plain = await _user(pg_session, "lea@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = (await c.as_(g).get("/api/cm/mobile/identity")).json()
        assert (r["done"], r["first_name"], r["last_name"]) == (False, "Nathan", "Provost Martin")
        r = (await c.as_(plain).get("/api/cm/mobile/identity")).json()
        assert (r["first_name"], r["last_name"]) == (None, None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_step_up_gives_the_phone_an_mfa_session_for_admin(pg_session, cmenv, monkeypatch):
    """Administration depuis l'app : la session du téléphone n'a pas la marque `mfa` (403 `twofa_session_required`) ;
    POST /api/cm/mobile/step-up avec le défi de /api/auth/2fa/step-up et le code la lui donne pour une heure,
    et le renouvellement suivant (/refresh) la retire."""
    import pyotp
    from src.services import twofa_service as tf
    from src.services.crypto import encrypt_secret

    secret = tf.new_totp_secret()
    boss = await _user(pg_session, "boss@t.dev", is_superadmin=True, totp_enabled=True, totp_secret=encrypt_secret(secret))
    other = await _user(pg_session, "o@t.dev", is_superadmin=True, totp_enabled=True, totp_secret=encrypt_secret(tf.new_totp_secret()))
    await pg_session.commit()
    async with Client(pg_session) as c:
        token = (await c.as_(boss).post("/api/cm/mobile/devices", json={"name": "Pixel"})).json()["refresh_token"]
        c.http.cookies.clear()
        session = (await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": token})).json()["session"]
        monkeypatch.setattr(settings, "ENV", "production")
        monkeypatch.setattr(settings, "TWOFA_ENFORCE_ADMIN", True)
        phone = {AUTH_COOKIE_NAME: session}

        r = await c.http.get("/api/cm/admin", cookies=phone)
        assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required"
        ch = (await c.http.post("/api/auth/2fa/step-up", cookies=phone)).json()["challenge"]

        # Mauvais code : refusé ; le défi d'un autre compte : refusé ; une session du site : refusée.
        r = await c.http.post("/api/cm/mobile/step-up", cookies=phone, json={"challenge": ch, "method": "totp", "code": "000000"})
        assert r.status_code == 401
        c.http.cookies.clear()
        other_ch = (await c.as_(other).post("/api/auth/2fa/step-up")).json()["challenge"]
        c.http.cookies.clear()
        r = await c.http.post("/api/cm/mobile/step-up", cookies=phone,
                              json={"challenge": other_ch, "method": "totp", "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 401
        r = await c.as_(boss).post("/api/cm/mobile/step-up", json={"challenge": ch, "method": "totp", "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 400
        c.http.cookies.clear()

        r = await c.http.post("/api/cm/mobile/step-up", cookies=phone,
                              json={"challenge": ch, "method": "totp", "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 200, r.text
        verified = r.json()["session"]
        assert r.json()["expires_in"] == 3600
        assert (await c.http.get("/api/cm/admin", cookies={AUTH_COOKIE_NAME: verified})).status_code == 200
        # Défi à usage unique.
        r = await c.http.post("/api/cm/mobile/step-up", cookies=phone,
                              json={"challenge": ch, "method": "totp", "code": pyotp.TOTP(secret).now()})
        assert r.status_code == 401

        # Renouvelée : plus de marque `mfa`.
        fresh = (await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": token})).json()["session"]
        r = await c.http.get("/api/cm/admin", cookies={AUTH_COOKIE_NAME: fresh})
        assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required"
        # Téléphone déconnecté : la session vérifiée tombe aussi.
        await c.http.post("/api/cm/mobile/logout", json={"refresh_token": token})
        assert (await c.http.get("/api/cm/admin", cookies={AUTH_COOKIE_NAME: verified})).status_code == 401


async def _turnstile_get(path, **params):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as h:
        return await h.get(path, params=params)


@pytest.mark.asyncio
async def test_turnstile_page_with_key(monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", "0x4AAAsite")
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", "0x4AAAsecret")
    r = await _turnstile_get("/api/cm/mobile/turnstile", lang="en")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert 'data-sitekey="0x4AAAsite"' in r.text and 'data-lang="en"' in r.text and "Anti-robot check" in r.text
    assert "0x4AAAsecret" not in r.text
    csp = r.headers["content-security-policy"]
    assert "script-src 'self' https://challenges.cloudflare.com" in csp
    assert "frame-src https://challenges.cloudflare.com" in csp and "connect-src 'self'" in csp
    assert "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    # Aucun script dans la page : seulement le fichier servi par l'API, autorisé par script-src 'self'.
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", r.text, re.S)
    assert scripts == [(' src="turnstile.js"', "")]
    assert not re.search(r"\son[a-z]+=", r.text)
    js = await _turnstile_get("/api/cm/mobile/turnstile.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
    for kind in ("token", "error", "expired", "interactive", "no-key"):
        assert f"type: '{kind}'" in js.text
    assert not re.search(r"\bvar\s", js.text)
    assert "ReactNativeWebView.postMessage" in js.text and "challenges.cloudflare.com/turnstile/v0/api.js" in js.text


@pytest.mark.asyncio
async def test_turnstile_page_without_usable_key(monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", "0x4AAAsite")
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", None)
    r = await _turnstile_get("/api/cm/mobile/turnstile", lang="fr")
    assert r.status_code == 200 and 'data-sitekey=""' in r.text and "Vérification anti-robot" in r.text
    js = await _turnstile_get("/api/cm/mobile/turnstile.js")
    assert "if (!key) { send({ type: 'no-key' }); return; }" in js.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_mobile_limiters_ignore_forged_forwarded_for(pg_session, cmenv, monkeypatch):
    from src.routers import cm_mobile
    monkeypatch.setattr(settings, "CM_PROXY_KEY", "proxy-key-for-tests")
    seen: list[str] = []

    async def check(key):
        seen.append(key)
        return True

    monkeypatch.setattr(cm_mobile.refresh_limiter, "check", check)
    async with Client(pg_session) as c:
        for ip in ("1.1.1.1", "2.2.2.2"):
            await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": "x"}, headers={"X-Forwarded-For": ip})
        await c.http.post("/api/cm/mobile/refresh", json={"refresh_token": "x"},
                          headers={"X-Cm-Proxy-Key": "proxy-key-for-tests", "X-Cm-Client-IP": "3.3.3.3"})
    assert seen[0] == seen[1] and seen[0] not in ("1.1.1.1", "2.2.2.2")
    assert seen[2] == "3.3.3.3"
