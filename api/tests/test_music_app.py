"""App Ghost Hands (/api/music/app) : notes compactes avec membres, connexion PKCE et jeton d'appareil, catalogue,
notes complètes ou aperçu, abonnement Google Play (achat simulé, notifications)."""
import asyncio
import base64
import html
import json
import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from src.core.config import settings
from src.ghosthands.catalog import today
from src.core.time import utcnow
from src.models.user import UserApp
from src.routers import music_app
from src.services import google_play
from src.services import music_service as ms

from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, _pkce, ghapp  # noqa: F401  (fixture)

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


def test_compact_notes_keeps_guitar_violin_and_piano_placement():
    guitar = ms.compact_notes({"instrument": "guitare", "cordes": [64, 59, 55, 50, 45, 40],
                               "positions": [{"t": 0, "pos": 4}, {"t": 0.5, "pos": 4}, {"t": 1, "pos": 2}],
                               "notes": [{"t": 0, "d": 1, "p": 52, "v": 54, "main": "G", "role": "instrument",
                                          "corde": 5, "case": 7, "doigt": 4, "pince": "p"},
                                         {"t": 0, "d": 1, "p": 40, "v": 50, "role": "fond"}]})
    assert guitar["notes"][0][6] == [5, 7, 4, 0]
    assert len(guitar["notes"][1]) == 6
    assert guitar["hands"] == [[0.0, 4], [1.0, 2]] and guitar["strings"] == [64, 59, 55, 50, 45, 40]
    violin = ms.compact_notes({"instrument": "violon", "notes": [
        {"t": 0, "d": 1, "p": 62, "main": "D", "corde": 0, "demi": 7, "doigt": 4, "position": 1, "archet": -1}]})
    assert violin["notes"][0][6] == [0, 7, 4, 1, -1]
    piano = ms.compact_notes({"instrument": "piano", "positions": {"D": [{"t": 0, "lo": 41, "hi": 45}]},
                              "pedales": [{"type": "resonance", "t0": 1, "t1": 30}, {"type": "sourdine", "t0": 0, "t1": 2}],
                              "notes": [{"t": 0, "d": 1, "p": 73, "main": "D", "doigt": 3},
                                        {"t": 26, "d": 1, "p": 50, "main": "G"}]})
    assert piano["notes"][0][6] == [3] and len(piano["notes"][1]) == 6
    assert piano["hands"] == {"RH": [[0.0, 41, 45]]} and piano["pedals"] == [[1.0, 30.0]]
    assert ms.preview_notes(piano)["pedals"] == [[1.0, 30.0]]


def test_compact_notes_keeps_the_program_of_the_backing():
    fond = {"d": 1, "p": 40, "v": 50, "role": "fond"}
    data = ms.compact_notes({"instrument": "batterie", "notes": [
        {**fond, "t": 0, "prog": 33, "canal": 1}, {**fond, "t": 1, "prog": 0, "canal": 9}, {**fond, "t": 2, "prog": 999},
        {**fond, "t": 3, "prog": True}, {**fond, "t": 3.5, "prog": 0, "volume": 0.0}, {"t": 4, "p": 38, "role": "instrument", "prog": 0, "canal": 9}]})
    assert [n[6:] for n in data["notes"]] == [[33], [128], [], [], []]


def test_compact_notes_numbers_the_hands_of_several_pianists():
    piano = ms.compact_notes({"instrument": "piano",
                              "positions": {"D": [{"t": 0, "lo": 41, "hi": 45}], "G2": [{"t": 0, "lo": 14, "hi": 18}],
                                            "X": [{"t": 0, "lo": 1, "hi": 5}]},
                              "notes": [{"t": 0, "d": 1, "p": 50, "main": "G"}, {"t": 0.1, "d": 1, "p": 73, "main": "D"},
                                        {"t": 0.2, "d": 1, "p": 30, "main": "G2"}, {"t": 0.3, "d": 1, "p": 90, "main": "D2"},
                                        {"t": 0.4, "d": 1, "p": 60, "main": "D3"}, {"t": 0.5, "d": 1, "p": 61, "main": "?"}]})
    assert [n[4] for n in piano["notes"]] == [0, 1, 2, 3, 5, 0]
    assert piano["hands"] == {"RH": [[0.0, 41, 45]], "LH2": [[0.0, 14, 18]]}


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
        assert r.status_code == 200 and r.json()["access_token"] and "refresh_token" not in r.json()
        r = await c.http.post("/api/music/app/logout", json={"refresh_token": tokens["refresh_token"]})
        assert r.status_code == 204
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert r.status_code == 401
        r = await c.http.get("/api/music/app/me", headers=_bearer(tokens))
        assert r.status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refresh_token_rotates_and_the_replaced_one_lasts_until_the_new_one_is_used(pg_session, ghapp):
    u = await _user(pg_session, "rot@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        old = (await _link(c, u))["refresh_token"]
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": old, "rotate": True})
        lost = r.json()["refresh_token"]
        assert r.status_code == 200 and lost != old
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": old, "rotate": True})
        assert r.status_code == 200, "la réponse précédente a pu se perdre : le jeton remplacé vaut encore"
        new = r.json()["refresh_token"]
        assert (await c.http.post("/api/music/app/refresh", json={"refresh_token": lost})).status_code == 401
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": new, "rotate": True})
        newest = r.json()["refresh_token"]
        assert (await c.http.post("/api/music/app/refresh", json={"refresh_token": old})).status_code == 401
        assert (await c.http.post("/api/music/app/logout", json={"refresh_token": new})).status_code == 204
        assert (await c.http.post("/api/music/app/refresh", json={"refresh_token": newest})).status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_blocked_member_cannot_sign_in_to_the_app(pg_session, ghapp):
    u = await _user(pg_session, "blocked@t.dev")
    pg_session.add(UserApp(user_id=u.id, app="music", status="blocked"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        verifier, challenge = _pkce()
        h = c.as_(u)
        r = await h.post("/api/music/app/connect", data={"redirect_uri": "ghosthands://auth", "challenge": challenge,
                                                         "state": "s1"})
        code = parse_qs(urlparse(html.unescape(re.search(r'content="0;url=([^"]+)"', r.text).group(1))).query)["code"][0]
        h.cookies.clear()
        r = await h.post("/api/music/app/token", json={"code": code, "verifier": verifier})
        assert r.status_code == 403 and r.json()["detail"] == "account_blocked"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_catalog_and_notes_preview_or_full(pg_session, ghapp, monkeypatch):
    async def none(db, now=None):
        return None
    monkeypatch.setattr(today, "free_sheet_id", none)
    free = await _sheet(pg_session, "gh/free", piece="Light Cavalry", instrument="batterie")
    prot = await _sheet(pg_session, "gh/prot", piece="Rights Cleared", instrument="batterie")
    prot.public_domain = False
    hidden = await _sheet(pg_session, "gh/hidden", piece="Master of Puppets", instrument="batterie", published=False)
    hidden.public_domain = False
    await _sheet(pg_session, "gh/none", piece="Sans notes", instrument="batterie")
    long_raw = {**RAW, "notes": RAW["notes"] + [{"t": 39.0, "d": 0.1, "p": 38, "v": 90, "element": "caisse_claire",
                                                  "membre": "G"}]}
    for s in (free, prot, hidden):
        s.has_notes = ms.save_notes(s.id, long_raw)
    u = await _user(pg_session, "pro@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.get("/api/music/app/catalog", params={"instrument": "batterie"})
        titles = {s["title"]: s for s in r.json()["sheets"]}
        assert set(titles) == {"Light Cavalry", "Rights Cleared"}
        assert titles["Light Cavalry"]["free"] is True and titles["Rights Cleared"]["free"] is False
        assert (await c.http.get(f"/api/music/app/sheets/{hidden.id}/notes")).status_code == 404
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
        r = await c.http.get(f"/api/music/app/sheets/{hidden.id}/notes", headers=_bearer(tokens))
        assert r.status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_only_the_published_box_lists_a_song_and_a_ride_opens_it(pg_session, ghapp, monkeypatch):
    monkeypatch.setattr(settings, "MUSIC_INGEST_TOKEN", "ingest-test")
    s = await _sheet(pg_session, "gh/ride", piece="Neon Song", instrument="batterie", published=False)
    s.public_domain = False
    s.has_notes = ms.save_notes(s.id, RAW)
    await pg_session.commit()
    auth = {"Authorization": "Bearer ingest-test"}
    async with Client(pg_session) as c:
        async def listed():
            sheets = (await c.http.get("/api/music/app/catalog")).json()["sheets"]
            items = (await c.http.get("/api/music/app/library", params={"source": "official"})).json()["items"]
            assert {x["id"] for x in sheets} == {x["id"] for x in items}
            return {x["id"]: x["free"] for x in sheets}

        async def ride(decor, ref="gh/ride", **kw):
            return await c.http.post("/api/music/ingest/ride", json={"source_ref": ref, "decor": decor}, **kw)

        assert await listed() == {}
        assert (await ride("neon")).status_code == 401
        assert (await ride("neon", ref="gh/unknown", headers=auth)).status_code == 404
        assert (await ride("../neon", headers=auth)).status_code == 422
        r = await ride("neon", headers=auth)
        assert r.json()["decor"] == "neon" and r.json()["published"] is False
        assert await listed() == {}
        assert (await c.http.get(f"/api/music/app/sheets/{s.id}/notes")).status_code == 404
        s.published = True
        await pg_session.commit()
        assert await listed() == {s.id: True}
        body = (await c.http.get(f"/api/music/app/sheets/{s.id}/notes")).json()
        assert body["full"] is True and body["decor"] == "neon" and body["free_today"] is False
        assert await today.free_sheet_id(pg_session) is None
        assert (await c.http.get(f"/api/music/app/sheets/{s.id}/game", params={"level": "slide"})).status_code == 200
        assert (await ride(None, headers=auth)).json()["decor"] is None
        assert await listed() == {s.id: False}
        s.published = False
        await pg_session.commit()
        assert await listed() == {}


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
async def test_sheet_cover_uploaded_by_admin_shows_in_app_catalog(pg_session, ghapp):
    from io import BytesIO

    from PIL import Image
    s = await _sheet(pg_session, "gh/cover", piece="Can-Can", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    admin = await _user(pg_session, "admin-cover@t.dev", is_superadmin=True)
    await pg_session.commit()
    img = BytesIO()
    Image.new("RGB", (40, 40), (200, 30, 30)).save(img, "PNG")
    async with Client(pg_session) as c:
        sheet = (await c.http.get("/api/music/app/catalog")).json()["sheets"][0]
        assert sheet["cover"] is None
        assert (await c.http.get(f"/api/music/app/sheets/{s.id}/cover.jpg")).status_code == 404
        h = c.as_(admin)
        r = await h.post(f"/api/admin/music/sheets/{s.id}/cover", files={"file": ("x.txt", b"nope", "text/plain")})
        assert r.status_code == 422
        r = await h.post(f"/api/admin/music/sheets/{s.id}/cover", files={"file": ("c.png", img.getvalue(), "image/png")})
        assert r.status_code == 200, r.text
        url = (await c.http.get("/api/music/app/catalog")).json()["sheets"][0]["cover"]
        assert url == r.json()["cover"] and url.startswith(f"/api/music/app/sheets/{s.id}/cover.jpg?v=")
        r = await c.http.get(url)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_unproven_address_gets_a_code_instead_of_a_session(pg_session, ghapp, monkeypatch):
    from src.core.security import hash_password
    from src.services import rate_limit

    monkeypatch.setattr(settings, "REDIS_URL", None)
    mails = []
    monkeypatch.setattr(music_app, "_notify", lambda to, subject, text: mails.append((to, subject)))
    monkeypatch.setattr(rate_limit.auth_limiter, "check", _allow)
    new = await _user(pg_session, "unproven@t.dev")
    old = await _user(pg_session, "older@t.dev")
    new.hashed_password = old.hashed_password = hash_password("Secret!42-long")
    old.created_at = settings.GHOSTHANDS_PROVEN_EMAIL_FROM - timedelta(days=1)
    await pg_session.commit()
    async with Client(pg_session) as c:
        async def login(email):
            return await c.http.post("/api/music/app/login", json={"email": email, "password": "Secret!42-long"})

        assert (await login("older@t.dev")).status_code == 200
        r = await login("unproven@t.dev")
        assert r.status_code == 403 and r.json()["detail"] == "email_unverified" and "refresh_token" not in r.json()
        to, subject = mails[-1]
        assert to == "unproven@t.dev"
        r = await c.http.post("/api/music/app/signup/verify", json={"token": r.json()["token"], "code": subject[:6]})
        assert r.status_code == 200, r.text
        assert (await login("unproven@t.dev")).status_code == 200


async def _allow(key):
    return True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_signing_out_everywhere_signs_out_the_ghost_hands_phone(pg_session, ghapp):
    """Fonction commune au changement de mot de passe, à « déconnecter partout » et à l'adoption par Google ou Apple."""
    from src.services import auth_sessions
    u = await _user(pg_session, "stolen@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        stolen = await _link(c, u)
        assert await auth_sessions.revoke_others(pg_session, u.id, None) == 1
        assert (await c.http.get("/api/music/app/me", headers=_bearer(stolen))).status_code == 401
        r = await c.http.post("/api/music/app/refresh", json={"refresh_token": stolen["refresh_token"]})
        assert r.status_code == 401
