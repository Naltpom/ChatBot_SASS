"""Créateur offert à la première connexion à l'app, et forfait des membres dans l'admin."""
from datetime import timedelta

import pytest

from src.core.config import settings
from src.core.time import utcnow
from src.ghosthands.core.auth import creators, entitlement, plans
from src.models.music import MusicProGift
from src.models.user import UserApp

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


async def _gift(db, user_id):
    return await db.get(MusicProGift, user_id, populate_existing=True)


async def test_first_sign_in_offers_creator_without_beta_and_only_once(pg_session, ghapp, monkeypatch):
    monkeypatch.setattr(settings, "GH_CREATOR_FOR_ALL", True)
    u = await _user(pg_session, "ana@example.org")
    pg_session.add(MusicProGift(user_id=u.id, plan="player", ends_at=utcnow() + timedelta(days=3)))
    await pg_session.commit()
    async with Client(pg_session) as c:
        me = (await c.http.get("/api/music/app/me", headers=_bearer(await _link(c, u)))).json()
        assert me["entitlement"]["plan"] == "creator" and me["entitlement"]["expires_at"] is None
        await pg_session.delete(await _gift(pg_session, u.id))
        await pg_session.commit()
        await _link(c, u)
    assert await _gift(pg_session, u.id) is None


async def test_no_gift_when_switched_off_nor_for_the_store_review_account(pg_session, ghapp, monkeypatch):
    late = await _user(pg_session, "late@example.org")
    review = await _user(pg_session, settings.GH_CREATOR_EXCEPT[0])
    async with Client(pg_session) as c:
        await _link(c, late)
        monkeypatch.setattr(settings, "GH_CREATOR_FOR_ALL", True)
        await _link(c, review)
    assert await _gift(pg_session, late.id) is None and await _gift(pg_session, review.id) is None


async def test_plans_match_entitlement_and_reach_the_members_list(pg_session, ghapp):
    free, player, creator, lapsed, boss = [await _user(pg_session, f"{n}@example.org")
                                           for n in ("free", "player", "creator", "lapsed", "boss")]
    pg_session.add_all([
        MusicProGift(user_id=player.id, plan="player"), MusicProGift(user_id=creator.id, plan="creator"),
        MusicProGift(user_id=lapsed.id, plan="creator", ends_at=utcnow() - timedelta(days=1)),
        *(UserApp(user_id=u.id, app="music") for u in (free, player, creator, lapsed)),
        UserApp(user_id=boss.id, app="music", role="admin")])
    await pg_session.commit()
    users = (free, player, creator, lapsed)
    got = await plans(pg_session, {u.id for u in users})
    assert got == {player.id: "player", creator.id: "creator"}
    assert [got.get(u.id) for u in users] == [(await entitlement(pg_session, u))["plan"] for u in users]
    assert await creators(pg_session, {u.id for u in users}) == {creator.id}
    async with Client(pg_session) as c:
        r = await c.http.get("/api/music/admin/members", headers=_bearer(await _link(c, boss)))
        assert r.status_code == 200, r.text
        by_id = {m["id"]: m["plan"] for m in r.json()["items"]}
    assert [by_id[u.id] for u in users] == [None, "player", "creator", None]
