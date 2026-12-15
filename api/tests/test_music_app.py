"""App Ghost Hands (/api/music/app) : notes compactes avec membres, connexion PKCE et jeton d'appareil, catalogue,
notes complètes ou aperçu, abonnement Google Play (achat simulé, notifications)."""
import asyncio
import base64
import hashlib
import html
import json
import re
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow
from src.routers import music_app
from src.services import google_play
from src.services import music_service as ms

from test_music import Client, _sheet, _user, music  # noqa: F401  (fixture)

RAW = {
    "instrument": "batterie", "bpm": 120, "mesure": "4/4", "duree": 40.0,
    "niveaux": [{"t": 0.0, "nom": "Intro"}, {"t": 30.0, "nom": "Chorus"}],
    "tempos": [{"t": 0.0, "bpm": 120}, {"t": 0.0, "bpm": 120}, {"t": 30.0, "bpm": 140}],
    "notes": [
        {"t": 0.0, "d": 0.1, "p": 42, "v": 90, "main": "D", "element": "charleston", "membre": "D"},
        {"t": 0.5, "d": 0.1, "p": 36, "v": 100, "main": "D", "element": "grosse_caisse", "membre": "pied_D"},
        {"t": 31.0, "d": 0.1, "p": 38, "v": 100, "main": "G", "element": "caisse_claire", "membre": "G"},
        {"t": 1.0, "d": 0.5, "p": 60, "v": 70, "role": "fond"},
    ],
}


def test_compact_notes_keeps_limbs_sections_and_tempos():
    data = ms.compact_notes(RAW)
    assert data["notes"][0] == [0.0, 0.1, 42, 90, 1, 1, "charleston", "RH"]
    assert data["notes"][1][6:] == ["grosse_caisse", "RF"]
    assert data["notes"][2] == [1.0, 0.5, 60, 70, 0, 0]
    assert data["sections"] == [[0.0, "Intro"], [30.0, "Chorus"]]
    assert data["tempos"] == [[0.0, 120], [30.0, 140]]
    assert data["time_signature"] == "4/4"


def test_connect_js_asks_the_code_only_for_a_challenge():
    """`twofa_required` vient aussi d'une session ouverte (admin sans 2FA) : sans challenge, la page se recharge."""
    from src.services.music_app_connect import CONNECT_JS
    assert "if (b && b.challenge)" in CONNECT_JS
    assert "b.twofa_required" not in CONNECT_JS


def test_google_summary_and_entitlement():
    later = (utcnow() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    info = google_play.summarize({"subscriptionState": "SUBSCRIPTION_STATE_CANCELED", "latestOrderId": "GPA.1",
                                  "acknowledgementState": "ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED",
                                  "lineItems": [{"productId": "pro_yearly", "expiryTime": later}]})
    assert info["product_id"] == "pro_yearly" and info["acknowledged"]
    assert google_play.entitled(info["state"], info["expires_at"])
    assert not google_play.entitled("SUBSCRIPTION_STATE_ON_HOLD", info["expires_at"])
    assert not google_play.entitled("SUBSCRIPTION_STATE_ACTIVE", utcnow() - timedelta(seconds=1))


@pytest.fixture
def ghapp(music, monkeypatch):
    async def _always(key):
        return True
    for lim in (music_app.connect_limiter, music_app.token_limiter, music_app.billing_limiter):
        monkeypatch.setattr(lim, "check", _always)
    monkeypatch.setattr(settings, "MOCK_BILLING", True)
    monkeypatch.setattr(settings, "GOOGLE_PLAY_RTDN_TOKEN", "rtdn-secret")
    return music


def _pkce():
    verifier = secrets.token_urlsafe(48)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


async def _link(c, user):
    verifier, challenge = _pkce()
    h = c.as_(user)
    r = await h.post("/api/music/app/connect", data={"redirect_uri": "ghosthands://auth", "challenge": challenge,
                                                     "state": "s1"})
    assert r.status_code == 200, r.text
    loc = html.unescape(re.search(r'content="0;url=([^"]+)"', r.text).group(1))
    assert loc.startswith("ghosthands://auth?")
    code = parse_qs(urlparse(loc).query)["code"][0]
    h.cookies.clear()
    r = await h.post("/api/music/app/token", json={"code": code, "verifier": verifier, "platform": "android"})
    assert r.status_code == 200, r.text
    r2 = await h.post("/api/music/app/token", json={"code": code, "verifier": verifier})
    assert r2.status_code == 400
    return r.json()


def _bearer(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}




@pytest.mark.real_db
@pytest.mark.asyncio
async def test_connect_token_refresh_logout(pg_session, ghapp):
    u = await _user(pg_session, "gh@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.get("/api/music/app/connect", params={"redirect_uri": "https://evil.test/x",
                                                               "challenge": _pkce()[1]})
        assert r.status_code == 400
        tokens = await _link(c, u)
        r = await c.http.get("/api/music/app/me", headers=_bearer(tokens))
        assert r.status_code == 200 and r.json()["user"]["email"] == "gh@t.dev"
        assert r.json()["entitlement"]["pro"] is False
        r = await c.http.get("/api/auth/me", headers=_bearer(tokens))
        assert r.status_code == 401
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert r.status_code == 200 and r.json()["access_token"]
        r = await c.http.post("/api/music/app/logout", json={"refresh_token": tokens["refresh_token"]})
        assert r.status_code == 204
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert r.status_code == 401
        r = await c.http.get("/api/music/app/me", headers=_bearer(tokens))
        assert r.status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_catalog_and_notes_preview_or_full(pg_session, ghapp):
    free = await _sheet(pg_session, "gh/free", piece="Light Cavalry", instrument="batterie")
    prot = await _sheet(pg_session, "gh/prot", piece="Master of Puppets", instrument="batterie", published=False)
    prot.public_domain = False
    await _sheet(pg_session, "gh/none", piece="Sans notes", instrument="batterie")
    long_raw = {**RAW, "notes": RAW["notes"] + [{"t": 39.0, "d": 0.1, "p": 38, "v": 90, "element": "caisse_claire",
                                                  "membre": "G"}]}
    for s in (free, prot):
        s.has_notes = ms.save_notes(s.id, long_raw)
    u = await _user(pg_session, "pro@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.get("/api/music/app/catalog", params={"instrument": "batterie"})
        titles = {s["title"]: s for s in r.json()["sheets"]}
        assert set(titles) == {"Light Cavalry", "Master of Puppets"}
        assert titles["Light Cavalry"]["free"] is True and titles["Master of Puppets"]["free"] is False
        r = await c.http.get(f"/api/music/app/sheets/{free.id}/notes")
        assert r.json()["full"] is True and len(r.json()["notes"]) == 5
        r = await c.http.get(f"/api/music/app/sheets/{prot.id}/notes")
        body = r.json()
        assert body["full"] is False and all(n[0] < ms.PREVIEW_SECONDS for n in body["notes"])
        assert body["sections"] == [[0.0, "Intro"], [30.0, "Chorus"]]
        tokens = await _link(c, u)
        r = await c.http.post("/api/music/app/billing/google", headers=_bearer(tokens),
                              json={"purchase_token": "mock-token-0001", "product_id": "pro_monthly"})
        assert r.status_code == 200, r.text
        assert r.json()["entitlement"]["pro"] is True and r.json()["entitlement"]["source"] == "google"
        r = await c.http.get(f"/api/music/app/sheets/{prot.id}/notes", headers=_bearer(tokens))
        assert r.json()["full"] is True and len(r.json()["notes"]) == 5


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purchase_belongs_to_one_account_and_rtdn_updates_it(pg_session, ghapp, monkeypatch):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta = await _link(c, a)
        tb = await _link(c, b)
        body = {"purchase_token": "mock-shared-token", "product_id": "pro_monthly"}
        assert (await c.http.post("/api/music/app/billing/google", headers=_bearer(ta), json=body)).status_code == 200
        r = await c.http.post("/api/music/app/billing/google", headers=_bearer(tb), json=body)
        assert r.status_code == 409
        r = await c.http.post("/api/music/app/billing/google", json=body)
        assert r.status_code == 401

        async def expired(token):
            return {"state": "SUBSCRIPTION_STATE_EXPIRED", "expires_at": utcnow() - timedelta(minutes=1),
                    "product_id": "pro_monthly", "order_id": "GPA.mock", "acknowledged": True, "linked": None}
        monkeypatch.setattr(google_play, "get_subscription", expired)
        msg = {"packageName": settings.GHOSTHANDS_ANDROID_PACKAGE,
               "subscriptionNotification": {"notificationType": 13, "purchaseToken": "mock-shared-token"}}
        env = {"message": {"data": base64.b64encode(json.dumps(msg).encode()).decode()}}
        r = await c.http.post("/api/music/app/billing/google/rtdn", params={"token": "wrong"}, json=env)
        assert r.status_code == 403
        r = await c.http.post("/api/music/app/billing/google/rtdn", params={"token": "rtdn-secret"}, json=env)
        assert r.status_code == 204
        r = await c.http.get("/api/music/app/me", headers=_bearer(ta))
        assert r.json()["entitlement"]["pro"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_web_subscription_gives_pro_and_plan_change_expires_old_purchase(pg_session, ghapp, monkeypatch):
    from src.models.music import MusicAppPurchase, MusicSubscription
    w = await _user(pg_session, "web@t.dev")
    a = await _user(pg_session, "up@t.dev")
    pg_session.add(MusicSubscription(user_id=w.id, status="active", plan="month", weekly_cents=799,
                                     current_period_end=utcnow() + timedelta(days=10), consent_at=utcnow()))
    await pg_session.commit()
    async with Client(pg_session) as c:
        tw = await _link(c, w)
        ent = (await c.http.get("/api/music/app/me", headers=_bearer(tw))).json()["entitlement"]
        assert ent["pro"] is True and ent["source"] == "web"
        ta = await _link(c, a)
        body = {"purchase_token": "mock-monthly-token", "product_id": "pro_monthly"}
        assert (await c.http.post("/api/music/app/billing/google", headers=_bearer(ta), json=body)).status_code == 200

        async def upgraded(token):
            return {"state": "SUBSCRIPTION_STATE_ACTIVE", "expires_at": utcnow() + timedelta(days=365),
                    "product_id": "pro_yearly", "order_id": "GPA.2", "acknowledged": True, "linked": "mock-monthly-token"}
        monkeypatch.setattr(google_play, "get_subscription", upgraded)
        body = {"purchase_token": "mock-yearly-token", "product_id": "pro_yearly"}
        assert (await c.http.post("/api/music/app/billing/google", headers=_bearer(ta), json=body)).status_code == 200
    rows = {r.product_id: r.state for r in (await pg_session.execute(
        select(MusicAppPurchase).where(MusicAppPurchase.user_id == a.id))).scalars()}
    assert rows == {"pro_monthly": "SUBSCRIPTION_STATE_EXPIRED", "pro_yearly": "SUBSCRIPTION_STATE_ACTIVE"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rtdn_conflict_is_acknowledged(pg_session, ghapp, monkeypatch):
    a = await _user(pg_session, "x@t.dev")
    b = await _user(pg_session, "y@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta = await _link(c, a)
        tb = await _link(c, b)
        for tokens, tok in ((ta, "mock-a-token"), (tb, "mock-b-token")):
            r = await c.http.post("/api/music/app/billing/google", headers=_bearer(tokens),
                                  json={"purchase_token": tok, "product_id": "pro_monthly"})
            assert r.status_code == 200

        async def linked(token):
            return {"state": "SUBSCRIPTION_STATE_ACTIVE", "expires_at": utcnow() + timedelta(days=30),
                    "product_id": "pro_monthly", "order_id": "GPA.3", "acknowledged": True, "linked": "mock-a-token"}
        monkeypatch.setattr(google_play, "get_subscription", linked)
        msg = {"packageName": settings.GHOSTHANDS_ANDROID_PACKAGE,
               "subscriptionNotification": {"notificationType": 2, "purchaseToken": "mock-b-token"}}
        env = {"message": {"data": base64.b64encode(json.dumps(msg).encode()).decode()}}
        r = await c.http.post("/api/music/app/billing/google/rtdn", params={"token": "rtdn-secret"}, json=env)
        assert r.status_code == 204


async def _sent(sent):
    await asyncio.sleep(0)
    return sent[-1]["to"]


def _code(sent):
    return re.search(r"\b(\d{6})\b", sent[-1]["body"]).group(1)


@pytest.fixture
def account(ghapp, monkeypatch):
    async def _always(key):
        return True
    monkeypatch.setattr(music_app.account_limiter, "check", _always)
    monkeypatch.setattr(music_app, "spawn_background", lambda coro, **kw: asyncio.ensure_future(coro))
    return ghapp


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_change_password_signs_out_other_devices(pg_session, account):
    from src.core.security import hash_password, verify_password
    u = await _user(pg_session, "pw@t.dev")
    u.hashed_password = hash_password("old-password")
    g = await _user(pg_session, "g@t.dev", auth_source="google")
    await pg_session.commit()
    async with Client(pg_session) as c:
        mine, other = await _link(c, u), await _link(c, u)
        r = await c.http.get("/api/music/app/me", headers=_bearer(mine))
        assert r.json()["user"]["password_login"] is True
        r = await c.http.post("/api/music/app/account/password", headers=_bearer(mine),
                              json={"current_password": "nope", "new_password": "new-password"})
        assert r.status_code == 403
        r = await c.http.post("/api/music/app/account/password", headers=_bearer(mine),
                              json={"current_password": "old-password", "new_password": "short"})
        assert r.status_code == 422
        r = await c.http.post("/api/music/app/account/password", headers=_bearer(mine),
                              json={"current_password": "old-password", "new_password": "new-password"})
        assert r.status_code == 200, r.text
        await pg_session.refresh(u)
        assert verify_password("new-password", u.hashed_password)
        assert (await c.http.get("/api/music/app/me", headers=_bearer(mine))).status_code == 200
        assert (await c.http.get("/api/music/app/me", headers=_bearer(other))).status_code == 401
        assert await _sent(account) == ["pw@t.dev"]
        gt = await _link(c, g)
        assert (await c.http.get("/api/music/app/me", headers=_bearer(gt))).json()["user"]["password_login"] is False
        r = await c.http.post("/api/music/app/account/password", headers=_bearer(gt),
                              json={"current_password": "x", "new_password": "new-password"})
        assert r.status_code == 403


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_change_email_with_a_code_sent_to_the_new_address(pg_session, account):
    from src.core.security import hash_password
    from src.models.music import MusicOrder
    u = await _user(pg_session, "old@t.dev")
    u.hashed_password = hash_password("the-password")
    await _user(pg_session, "taken@t.dev")
    pg_session.add(MusicOrder(public_id="o-guest", email="OLD@t.dev", subtotal_cents=100, amount_cents=100,
                              consent_at=utcnow()))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _bearer(await _link(c, u))
        r = await c.http.post("/api/music/app/account/email", headers=h, json={"email": "taken@t.dev", "password": "the-password"})
        assert r.status_code == 409
        r = await c.http.post("/api/music/app/account/email", headers=h, json={"email": "new@t.dev", "password": "bad"})
        assert r.status_code == 403
        r = await c.http.post("/api/music/app/account/email", headers=h, json={"email": "New@t.dev", "password": "the-password"})
        assert r.status_code == 200, r.text
        assert await _sent(account) == ["new@t.dev"]
        ticket, code = r.json()["ticket"], _code(account)
        assert code not in ticket
        wrong = "000000" if code != "000000" else "111111"
        r = await c.http.post("/api/music/app/account/email/confirm", headers=h, json={"ticket": ticket, "code": wrong})
        assert r.status_code == 400
        r = await c.http.post("/api/music/app/account/email/confirm", headers=h, json={"ticket": ticket, "code": code})
        assert r.status_code == 200 and r.json()["user"]["email"] == "new@t.dev"
        assert await _sent(account) == ["old@t.dev"]
        r = await c.http.post("/api/music/app/account/email/confirm", headers=h, json={"ticket": ticket, "code": code})
        assert r.status_code == 400
        await pg_session.refresh(u)
        assert u.email == "new@t.dev" and u.email_verified
        order = (await pg_session.execute(select(MusicOrder).where(MusicOrder.public_id == "o-guest"))).scalar_one()
        assert order.user_id == u.id
