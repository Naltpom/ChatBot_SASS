"""App Ghost Hands : abonnement offert par un admin (Joueur ou Créateur, avec ou sans fin) et remises personnelles
(offre après une baisse de niveau, montée Joueur → Créateur, espacement, signature des offres App Store)."""
import base64
import json
from datetime import timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select, update

from src.core.config import settings
from src.core.time import utcnow
from src.ghosthands.billing import offers
from src.models.music import MusicAppOffer, MusicAppPurchase, MusicProGift
from src.services import google_play

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

PLAYER, CREATOR = settings.GHOSTHANDS_PLAYER_PRODUCT, "ghosthands_creator"


def _offer(kind="winback", created=0, ends=2, discount_end=None, accepted=None):
    now = utcnow()
    return MusicAppOffer(kind=kind, tier="creator", created_at=now - timedelta(days=created),
                         ends_at=now - timedelta(days=created) + timedelta(days=ends),
                         accepted_at=accepted, discount_ends_at=discount_end)


def test_offers_are_spaced_and_retention_is_yearly():
    now = utcnow()
    assert offers.may_offer([], "winback", now)
    assert not offers.may_offer([_offer(created=0)], "upgrade", now)
    assert not offers.may_offer([_offer(created=80)], "upgrade", now)
    assert offers.may_offer([_offer(created=100)], "upgrade", now)
    assert not offers.may_offer([_offer(created=100)], "downgrade", now)
    assert offers.may_offer([_offer(kind="upgrade", created=100)], "downgrade", now)
    assert offers.may_offer([_offer(created=400)], "winback", now)
    accepted = _offer(created=100, accepted=now, discount_end=now - timedelta(days=10))
    assert not offers.may_offer([accepted], "upgrade", now)


def test_level_drop_names_the_offer():
    assert offers.drop("creator", "player") == ("downgrade", "creator")
    assert offers.drop("creator", None) == ("winback", "creator")
    assert offers.drop("player", None) == ("winback", "player")
    assert offers.drop("player", "creator") is None and offers.drop(None, "player") is None


def _sub(product, state="SUBSCRIPTION_STATE_ACTIVE", days=30, offer_id=None, linked=None):
    async def get(token):
        return {"state": state, "expires_at": utcnow() + timedelta(days=days), "product_id": product,
                "order_id": "GPA.x", "acknowledged": True, "linked": linked, "offer_id": offer_id, "yearly": False}
    return get


def _rtdn(token):
    msg = {"packageName": settings.GHOSTHANDS_ANDROID_PACKAGE,
           "subscriptionNotification": {"notificationType": 2, "purchaseToken": token}}
    return {"message": {"data": base64.b64encode(json.dumps(msg).encode()).decode()}}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_gives_player_or_creator_until_a_date(pg_session, ghapp):
    admin = await _user(pg_session, "admin@t.dev", is_superadmin=True)
    u = await _user(pg_session, "gift@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, u)

        async def ent():
            return (await c.http.get("/api/music/app/me", headers=_bearer(t))).json()["entitlement"]

        async def give(gift):
            h = c.as_(admin)
            r = await h.put(f"/api/music/admin/members/{u.id}", json={"gift": gift})
            h.cookies.clear()
            assert r.status_code == 200, r.text
            return r.json()["gift"]

        assert (await ent())["plan"] is None
        out = await give({"plan": "player", "ends_at": (utcnow() + timedelta(days=3)).isoformat() + "Z"})
        assert out["plan"] == "player" and out["ends_at"] and out["since"]
        e = await ent()
        assert e["plan"] == "player" and e["pro"] is False and e["source"] == "gift" and e["expires_at"]
        assert (await give({"plan": "creator", "ends_at": None}))["ends_at"] is None
        e = await ent()
        assert e["plan"] == "creator" and e["pro"] is True and e["expires_at"] is None
        h = c.as_(admin)
        r = await h.put(f"/api/music/admin/members/{u.id}",
                        json={"gift": {"plan": "creator", "ends_at": (utcnow() - timedelta(minutes=1)).isoformat() + "Z"}})
        h.cookies.clear()
        assert r.status_code == 400
        await pg_session.execute(update(MusicProGift).where(MusicProGift.user_id == u.id)
                                 .values(ends_at=utcnow() - timedelta(minutes=1)))
        await pg_session.commit()
        assert (await ent())["plan"] is None
        assert await give({"plan": None}) is None
        assert (await ent())["plan"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_downgrade_brings_one_offer_taken_with_the_store_offer(pg_session, ghapp, monkeypatch):
    u = await _user(pg_session, "down@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, u)

        async def me():
            return (await c.http.get("/api/music/app/me", headers=_bearer(t))).json()

        monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR))
        r = await c.http.post("/api/music/app/billing/google", headers=_bearer(t),
                              json={"purchase_token": "mock-creator", "product_id": CREATOR})
        assert r.json()["entitlement"]["plan"] == "creator"
        assert (await me())["offer"] is None

        monkeypatch.setattr(google_play, "get_subscription", _sub(PLAYER))
        r = await c.http.post("/api/music/app/billing/google/rtdn", params={"token": "rtdn-secret"}, json=_rtdn("mock-creator"))
        assert r.status_code == 204
        out = await me()
        assert out["entitlement"]["plan"] == "player"
        offer = out["offer"]
        assert offer["kind"] == "downgrade" and offer["tier"] == "creator" and offer["dismissed"] is False

        assert (await c.http.post("/api/music/app/offer/dismiss", headers=_bearer(t))).status_code == 204
        assert (await me())["offer"]["dismissed"] is True

        monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR, offer_id="downgrade", linked="mock-creator"))
        r = await c.http.post("/api/music/app/billing/google", headers=_bearer(t),
                              json={"purchase_token": "mock-creator-2", "product_id": CREATOR})
        assert r.json()["entitlement"]["plan"] == "creator"
        assert (await me())["offer"] is None

        monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR, state="SUBSCRIPTION_STATE_EXPIRED", days=-1))
        await c.http.post("/api/music/app/billing/google/rtdn", params={"token": "rtdn-secret"}, json=_rtdn("mock-creator-2"))
        assert (await me())["offer"] is None
    rows = (await pg_session.execute(select(MusicAppOffer).where(MusicAppOffer.user_id == u.id))).scalars().all()
    assert len(rows) == 1 and rows[0].accepted_at is not None
    assert rows[0].discount_ends_at - rows[0].accepted_at == timedelta(days=92)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_offer_when_the_level_is_kept_by_a_gift(pg_session, ghapp, monkeypatch):
    u = await _user(pg_session, "kept@t.dev")
    pg_session.add(MusicProGift(user_id=u.id, plan="creator"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, u)
        monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR))
        await c.http.post("/api/music/app/billing/google", headers=_bearer(t),
                          json={"purchase_token": "mock-kept", "product_id": CREATOR})
        monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR, state="SUBSCRIPTION_STATE_EXPIRED", days=-1))
        await c.http.post("/api/music/app/billing/google/rtdn", params={"token": "rtdn-secret"}, json=_rtdn("mock-kept"))
        assert (await c.http.get("/api/music/app/me", headers=_bearer(t))).json()["offer"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_player_for_30_days_gets_an_upgrade_offer(pg_session, ghapp, monkeypatch):
    u = await _user(pg_session, "up@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, u)
        monkeypatch.setattr(google_play, "get_subscription", _sub(PLAYER))
        await c.http.post("/api/music/app/billing/google", headers=_bearer(t),
                          json={"purchase_token": "mock-player", "product_id": PLAYER})
        assert (await c.http.get("/api/music/app/me", headers=_bearer(t))).json()["offer"] is None
        await pg_session.execute(update(MusicAppPurchase).where(MusicAppPurchase.user_id == u.id)
                                 .values(created_at=utcnow() - timedelta(days=31)))
        await pg_session.commit()
        offer = (await c.http.get("/api/music/app/me", headers=_bearer(t))).json()["offer"]
        assert offer["kind"] == "upgrade" and offer["tier"] == "creator"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_app_store_offer_is_signed_only_for_the_current_offer(pg_session, ghapp, monkeypatch):
    u = await _user(pg_session, "ios@t.dev")
    await pg_session.commit()
    product = f"{settings.GHOSTHANDS_IOS_BUNDLE}.creator.monthly"
    async with Client(pg_session) as c:
        t = await _link(c, u)
        sign = lambda p: c.http.post("/api/music/app/billing/apple/offer", headers=_bearer(t), json={"product_id": p})  # noqa: E731
        assert (await sign(product)).status_code == 503
        pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        monkeypatch.setattr(settings, "GHOSTHANDS_IOS_OFFER_KEY_ID", "KEY123")
        monkeypatch.setattr(settings, "GHOSTHANDS_IOS_OFFER_PRIVATE_KEY", pem)
        assert (await sign(product)).status_code == 403
        pg_session.add(MusicAppOffer(user_id=u.id, kind="winback", tier="creator", created_at=utcnow(),
                                     ends_at=utcnow() + offers.WINDOW))
        await pg_session.commit()
        assert (await sign(f"{settings.GHOSTHANDS_IOS_BUNDLE}.player.monthly")).status_code == 403
        r = await sign(product)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["identifier"] == "winback" and out["keyIdentifier"] == "KEY123" and out["signature"] and out["nonce"]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["SUBSCRIPTION_STATE_ON_HOLD", "SUBSCRIPTION_STATE_REVOKED"])
async def test_no_winback_on_payment_hold_or_refund(pg_session, ghapp, monkeypatch, state):
    u = await _user(pg_session, f"hold-{state[-6:].lower()}@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, u)
        monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR))
        r = await c.http.post("/api/music/app/billing/google", headers=_bearer(t),
                              json={"purchase_token": "mock-hold-1", "product_id": CREATOR})
        assert r.status_code == 200, r.text
        monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR, state=state, days=-1))
        await c.http.post("/api/music/app/billing/google/rtdn", params={"token": "rtdn-secret"}, json=_rtdn("mock-hold-1"))
        assert (await c.http.get("/api/music/app/me", headers=_bearer(t))).json()["offer"] is None
        if state.endswith("ON_HOLD"):
            monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR, state="SUBSCRIPTION_STATE_EXPIRED", days=-1))
            await c.http.post("/api/music/app/billing/google/rtdn", params={"token": "rtdn-secret"}, json=_rtdn("mock-hold-1"))
            assert (await c.http.get("/api/music/app/me", headers=_bearer(t))).json()["offer"]["kind"] == "winback"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_upgrade_waits_30_days_of_player_not_of_account(pg_session, ghapp, monkeypatch):
    u = await _user(pg_session, "late@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, u)
        monkeypatch.setattr(google_play, "get_subscription", _sub(CREATOR, state="SUBSCRIPTION_STATE_EXPIRED", days=-1))
        r = await c.http.post("/api/music/app/billing/google", headers=_bearer(t),
                              json={"purchase_token": "mock-old-creator", "product_id": CREATOR})
        assert r.status_code == 200, r.text
        await pg_session.execute(update(MusicAppPurchase).where(MusicAppPurchase.user_id == u.id)
                                 .values(created_at=utcnow() - timedelta(days=200)))
        await pg_session.commit()
        monkeypatch.setattr(google_play, "get_subscription", _sub(PLAYER))
        r = await c.http.post("/api/music/app/billing/google", headers=_bearer(t),
                              json={"purchase_token": "mock-new-player", "product_id": PLAYER})
        assert r.status_code == 200, r.text
        assert (await c.http.get("/api/music/app/me", headers=_bearer(t))).json()["offer"] is None
