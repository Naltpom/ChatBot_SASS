"""Demande d'accès à la bêta de l'app Ghost Hands (/api/music/beta) — sur la vraie base jetable (`real_db`)."""
import pytest
from sqlalchemy import select

from src.ghosthands.beta import texts
from src.models.music import BETA_INVITED, MusicBetaSignup

from helpers.music import Client, _user

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def internal_track(monkeypatch):
    """Piste interne par défaut, et pas d'e-mail de bienvenue en tâche de fond : il ouvrirait sa propre session."""
    from src.core.config import settings
    from src.ghosthands.beta import service

    async def later(signup_id: int) -> None:
        pass

    monkeypatch.setattr(settings, "GH_PLAY_TRACK", "internal")
    monkeypatch.setattr(service, "welcome_soon", later)


async def test_beta_requires_account(pg_session):
    async with Client(pg_session) as c:
        assert (await c.http.get("/api/music/beta")).status_code == 401
        assert (await c.http.post("/api/music/beta", json={"platform": "ios"})).status_code == 401


async def test_beta_suggests_google_email_and_requires_it_on_android(pg_session):
    google = await _user(pg_session, "Ana@Gmail.com")
    local = await _user(pg_session, "bob@example.org")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(google).get("/api/music/beta")
        assert r.json() == {"signup": None, "suggested_play_email": "ana@gmail.com",
                            "play_url": texts.PLAY_LINKS["internal"], "group_url": None}
        h = c.as_(local)
        assert (await h.get("/api/music/beta")).json()["suggested_play_email"] is None
        r = await h.post("/api/music/beta", json={"platform": "android"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "play_email_required"
        r = await h.post("/api/music/beta", json={"platform": "android", "play_email": "bob@nope"})
        assert r.status_code == 422


async def test_beta_upsert_resets_invitation_and_leave(pg_session):
    u = await _user(pg_session, "carl@example.org", auth_source="google")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.get("/api/music/beta")).json()["suggested_play_email"] == "carl@example.org"
        r = await h.post("/api/music/beta", json={"platform": "android", "play_email": " Carl.Play@Gmail.com ",
                                                  "lang": "fr"})
        assert r.status_code == 200, r.text
        assert r.json()["signup"]["play_email"] == "carl.play@gmail.com"
        assert r.json()["signup"]["status"] == "pending"
        row = (await pg_session.execute(select(MusicBetaSignup))).scalar_one()
        assert (row.user_id, row.platform, row.lang) == (u.id, "android", "fr")

        row.status = BETA_INVITED
        await pg_session.commit()
        same = await h.post("/api/music/beta", json={"platform": "android", "play_email": "carl.play@gmail.com"})
        assert same.json()["signup"]["status"] == BETA_INVITED
        ios = await h.post("/api/music/beta", json={"platform": "ios", "play_email": "ignored@gmail.com", "lang": "xx"})
        assert ios.json()["signup"] | {"created_at": None} == {"platform": "ios", "play_email": None,
                                                              "status": BETA_INVITED, "created_at": None}
        assert len((await pg_session.execute(select(MusicBetaSignup))).scalars().all()) == 1

        assert (await h.delete("/api/music/beta")).json()["signup"] is None
        assert (await pg_session.execute(select(MusicBetaSignup))).scalar_one_or_none() is None


async def test_beta_signup_offers_creator_and_opens_the_group_with_the_closed_test(pg_session, monkeypatch):
    from src.core.config import settings
    from src.models.music import MusicProGift

    u = await _user(pg_session, "dana@example.org")
    pg_session.add(MusicProGift(user_id=u.id, plan="player", ends_at=None))
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(u).post("/api/music/beta", json={"platform": "android", "play_email": "dana@gmail.com"})
        assert r.status_code == 200, r.text
        assert r.json()["play_url"] == texts.PLAY_LINKS["internal"] and r.json()["group_url"] is None
        monkeypatch.setattr(settings, "GH_PLAY_TRACK", "alpha")
        body = (await c.as_(u).get("/api/music/beta")).json()
        assert body["play_url"] == texts.PLAY_LINKS["alpha"]
        assert body["group_url"] == "https://groups.google.com/g/ghosthands-beta"
    gift = await pg_session.get(MusicProGift, u.id, populate_existing=True)
    assert (gift.plan, gift.ends_at) == ("creator", None)
    from src.ghosthands.beta import service

    sent: list[tuple[str, str]] = []

    async def fake_send(to: str, subject: str, text: str) -> bool:
        sent.append((to, text))
        return True

    monkeypatch.setattr(service, "_send", fake_send)
    assert await service.welcome(pg_session) == 1
    row = (await pg_session.execute(select(MusicBetaSignup).execution_options(populate_existing=True))).scalar_one()
    assert row.status == BETA_INVITED and row.notified_at is not None
    assert sent[0][0] == "dana@example.org" and "dana@gmail.com" in sent[0][1] and "groups.google.com/g/ghosthands-beta" in sent[0][1]
    assert await service.welcome(pg_session) == 0
    subject, text = texts.build("notify", "android", "fr", "dana", "dana@gmail.com")
    assert "groups.google.com/g/ghosthands-beta" in text and texts.PLAY_LINKS["alpha"] in text


async def test_changed_address_waits_only_when_testers_are_added_one_by_one(pg_session, monkeypatch):
    from src.core.config import settings

    u = await _user(pg_session, "tess@example.org")
    pg_session.add(MusicBetaSignup(user_id=u.id, platform="android", play_email="old@gmail.com", status=BETA_INVITED))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        for track, status in (("alpha", BETA_INVITED), ("internal", "pending")):
            monkeypatch.setattr(settings, "GH_PLAY_TRACK", track)
            r = await h.post("/api/music/beta", json={"platform": "android", "play_email": f"{track}@gmail.com"})
            assert r.json()["signup"]["status"] == status, r.text


async def test_closed_test_adds_android_tester_to_the_group(pg_session, monkeypatch):
    from src.core.config import settings
    from src.ghosthands.beta import service, testers
    from src.models.music import MusicProGift

    added: list[str] = []

    async def fake_add(client, email: str) -> None:
        added.append(email)

    async def later(signup_id: int) -> None:
        pass

    monkeypatch.setattr(settings, "GOOGLE_PLAY_SERVICE_ACCOUNT_JSON", "{}")
    monkeypatch.setattr(settings, "GH_PLAY_TRACK", "alpha")
    monkeypatch.setattr(testers, "add", fake_add)
    monkeypatch.setattr(testers, "add_soon", later)
    monkeypatch.setattr(service, "welcome_soon", later)
    u = await _user(pg_session, "dana@example.org")
    pg_session.add(MusicProGift(user_id=u.id, plan="player", ends_at=None))
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(u).post("/api/music/beta", json={"platform": "android", "play_email": "dana@gmail.com"})
        assert r.status_code == 200, r.text
    gift = await pg_session.get(MusicProGift, u.id, populate_existing=True)
    assert (gift.plan, gift.ends_at) == ("creator", None)
    assert await testers.sync(pg_session) == 1
    row = (await pg_session.execute(select(MusicBetaSignup).execution_options(populate_existing=True))).scalar_one()
    assert added == ["dana@gmail.com"] and row.status == BETA_INVITED and row.tester_added_at is not None
    assert await testers.sync(pg_session) == 0


async def test_internal_testers_get_the_move_email_once(pg_session, monkeypatch):
    from datetime import timedelta

    from src.core.config import settings
    from src.core.time import utcnow
    from src.ghosthands.beta import service

    sent: list[tuple[str, str]] = []

    async def fake_send(to: str, subject: str, text: str) -> bool:
        sent.append((to, text))
        return True

    monkeypatch.setattr(service, "_send", fake_send)
    old = await _user(pg_session, "olga@example.org")
    olga = MusicBetaSignup(user_id=old.id, platform="android", play_email="olga@gmail.com", status=BETA_INVITED,
                           notified_at=utcnow() - timedelta(days=2))
    pg_session.add(olga)
    await pg_session.commit()
    assert await service.move_all(pg_session) == 0
    monkeypatch.setattr(settings, "GH_PLAY_TRACK", "alpha")
    plan = await service.move_plan(pg_session)
    assert plan["count"] == 1 and plan["sample"]["to"] == "olga@example.org"
    assert texts.PLAY_LINKS["internal"] in plan["sample"]["text"] and texts.PLAY_LINKS["alpha"] in plan["sample"]["text"]
    assert await service.move_all(pg_session) == 1 and await service.move_all(pg_session) == 0
    assert await service.welcome(pg_session) == 0 and len(sent) == 1
    first, move = (await service.history(pg_session, [(olga, old)]))[olga.id]
    assert (first["kind"], move["kind"]) == ("notify", "move") and move["text"] == sent[0][1]
    assert texts.PLAY_LINKS["internal"] in first["text"] and texts.PLAY_LINKS["alpha"] not in first["text"]


async def test_iphone_signup_gets_the_testflight_email_then_one_reminder(pg_session, monkeypatch):
    from datetime import timedelta

    from src.core.time import utcnow
    from src.ghosthands.beta import service

    sent: list[str] = []

    async def fake_send(to: str, subject: str, text: str) -> bool:
        sent.append(text)
        return True

    monkeypatch.setattr(service, "_send", fake_send)
    u = await _user(pg_session, "ivy@example.org")
    pg_session.add(MusicBetaSignup(user_id=u.id, platform="ios"))
    await pg_session.commit()
    assert await service.welcome(pg_session) == 1 and texts.TESTFLIGHT in sent[0]
    assert await service.welcome(pg_session) == 0
    assert await service.tick(pg_session, utcnow() + timedelta(days=8)) == 1
    assert await service.tick(pg_session, utcnow() + timedelta(days=9)) == 0 and len(sent) == 2


async def test_beta_welcome_and_gift_are_given_once_and_never_to_a_typed_address(pg_session, monkeypatch):
    from src.core.config import settings
    from src.ghosthands.beta import service
    from src.models.music import MusicProGift
    from src.routers import music_beta

    sent = []

    async def send(to, subject, text):
        sent.append((to, text.split("\n")[0]))
        return True

    async def now(signup_id):
        await service.welcome(pg_session, signup_id)

    monkeypatch.setattr(settings, "GH_PLAY_TRACK", "alpha")
    monkeypatch.setattr(service, "_send", send)
    monkeypatch.setattr(service, "welcome_soon", now)
    for limiter in (music_beta.join_limiter, music_beta.ip_limiter):
        monkeypatch.setattr(limiter, "check", _always)
    u = await _user(pg_session, "loop@example.org")
    u.name = "https://phish.example/gift"
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        for i in range(3):
            r = await h.post("/api/music/beta", json={"platform": "android", "play_email": f"stranger{i}@example.com"})
            assert r.status_code == 200, r.text
            await h.delete("/api/music/beta")
        assert sent == [("loop@example.org", "Hey,")]

        await pg_session.delete(await pg_session.get(MusicProGift, u.id, populate_existing=True))
        await pg_session.commit()
        assert (await h.post("/api/music/beta", json={"platform": "ios"})).json()["signup"]["status"] == BETA_INVITED
        assert await pg_session.get(MusicProGift, u.id, populate_existing=True) is None


async def _always(key):
    return True


async def test_beta_signups_are_limited(pg_session, monkeypatch):
    from src.core.config import settings
    from src.services.rate_limit import RateLimiter
    from src.routers import music_beta

    monkeypatch.setattr(settings, "REDIS_URL", None)
    monkeypatch.setattr(music_beta, "join_limiter", RateLimiter("test:ghbeta:", 2, 3600))
    u = await _user(pg_session, "many@example.org")
    await pg_session.commit()
    async with Client(pg_session) as c:
        codes = [(await c.as_(u).post("/api/music/beta", json={"platform": "ios"})).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
