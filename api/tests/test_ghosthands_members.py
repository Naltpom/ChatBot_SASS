"""Numéro d'inscrit d'un compte de l'app et annonce affichée une fois."""
import pytest

from src.ghosthands.members.models import GhMember

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


async def _member(c, tokens):
    return (await c.http.get("/api/music/app/me", headers=_bearer(tokens))).json()["member"]


async def test_number_follows_first_sign_in_and_stays(pg_session, ghapp):
    ana, bob = [await _user(pg_session, f"{n}@example.org") for n in ("ana", "bob")]
    async with Client(pg_session) as c:
        second, first = await _link(c, bob), await _link(c, ana)
        assert await _member(c, second) == {"number": 1, "total": 1, "seen": False}
        assert await _member(c, first) == {"number": 2, "total": 2, "seen": False}
        assert await _member(c, await _link(c, bob)) == {"number": 1, "total": 2, "seen": False}


async def test_announcement_is_seen_once_per_account(pg_session, ghapp):
    ana, bob = [await _user(pg_session, f"{n}@example.org") for n in ("ana", "bob")]
    async with Client(pg_session) as c:
        phone, other = await _link(c, ana), await _link(c, bob)
        await _member(c, phone), await _member(c, other)
        assert (await c.http.post("/api/music/app/member/seen", headers=_bearer(phone))).status_code == 204
        assert (await _member(c, await _link(c, ana)))["seen"] is True
        assert (await _member(c, other))["seen"] is False
        assert (await c.http.post("/api/music/app/member/seen")).status_code == 401


async def test_erased_account_keeps_its_number(pg_session, ghapp):
    gone, ana, bob = [await _user(pg_session, f"{n}@example.org") for n in ("gone", "ana", "bob")]
    async with Client(pg_session) as c:
        await _member(c, await _link(c, ana))
        await _member(c, await _link(c, gone))
        await pg_session.delete(gone)
        await pg_session.commit()
        assert (await pg_session.get(GhMember, 2, populate_existing=True)).user_id is None
        assert (await _member(c, await _link(c, bob)))["number"] == 3
