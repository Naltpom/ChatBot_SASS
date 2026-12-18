"""Classement du jeu de rythme de l'app Ghost Hands (src/ghosthands/game), sur la vraie base jetable."""
import pytest

from src.models.music import MusicProGift
from src.services import music_service as ms

from helpers.ghosthands import APP, _profile
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

RAW = {"instrument": "batterie", "bpm": 120, "mesure": "4/4", "duree": 4.0, "notes": [
    {"t": 0.0, "d": 0.1, "p": 38, "v": 90, "main": "G", "element": "caisse_claire", "membre": "G"},
    {"t": 0.5, "d": 0.1, "p": 36, "v": 100, "main": "D", "element": "grosse_caisse", "membre": "pied_D"},
]}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_best_scores_ranked_by_handle(pg_session, ghapp):
    a, b, c_ = (await _user(pg_session, "g-a@t.dev"), await _user(pg_session, "g-b@t.dev"),
                await _user(pg_session, "g-c@t.dev"))
    s = await _sheet(pg_session, "game-1", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    hidden = await _sheet(pg_session, "game-2", published=False)
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb, tc = await _link(c, a), await _link(c, b), await _link(c, c_)
        await _profile(c, ta, "ana")
        await _profile(c, tb, "bob")
        url = f"{APP}/sheets/{s.id}/game"

        assert (await c.http.put(url, json={"level": "normal", "score": 10, "stars": 1})).status_code == 401
        assert (await c.http.get(f"{APP}/sheets/{hidden.id}/game")).status_code == 404
        r = await c.http.put(url, headers=_bearer(ta), json={"level": "normal", "score": 1201, "stars": 3})
        assert r.status_code == 422
        assert (await c.http.put(url, headers=_bearer(ta), json={"level": "insane", "score": 1, "stars": 1})).status_code == 422

        await c.http.put(url, headers=_bearer(ta), json={"level": "normal", "score": 500, "stars": 2})
        await c.http.put(url, headers=_bearer(ta), json={"level": "normal", "score": 300, "stars": 1})
        await c.http.put(url, headers=_bearer(tb), json={"level": "normal", "score": 700, "stars": 3})
        r = await c.http.put(url, headers=_bearer(tc), json={"level": "normal", "score": 800, "stars": 3})
        assert r.json()["me"] == {"rank": None, "handle": None, "score": 800, "stars": None, "mine": True}

        board = (await c.http.get(url, headers=_bearer(ta))).json()
        assert [(e["rank"], e["handle"], e["score"], e["mine"]) for e in board["top"]] == [(1, "bob", 700, False), (2, "ana", 500, True)]
        assert board["me"]["rank"] == 2 and board["me"]["stars"] == 2
        anon = (await c.http.get(f"{url}?level=hard")).json()
        assert anon == {"level": "hard", "top": [], "me": None}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_subscriber_modes_and_speedrun_ranked_by_time(pg_session, ghapp):
    free, sub_a, sub_b = (await _user(pg_session, "m-free@t.dev"), await _user(pg_session, "m-a@t.dev"),
                          await _user(pg_session, "m-b@t.dev"))
    pg_session.add_all([MusicProGift(user_id=sub_a.id, plan="player"), MusicProGift(user_id=sub_b.id, plan="creator")])
    s = await _sheet(pg_session, "game-3", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    await pg_session.commit()
    async with Client(pg_session) as c:
        tf, ta, tb = await _link(c, free), await _link(c, sub_a), await _link(c, sub_b)
        await _profile(c, ta, "speedy")
        await _profile(c, tb, "slowpoke")
        url = f"{APP}/sheets/{s.id}/game"
        r = await c.http.put(url, headers=_bearer(tf), json={"level": "deathmatch", "score": 100, "stars": 1})
        assert r.status_code == 403 and r.json()["detail"] == "subscription_required"
        assert (await c.http.put(url, headers=_bearer(tf), json={"level": "hard", "score": 100, "stars": 1})).status_code == 200
        assert (await c.http.put(url, headers=_bearer(ta), json={"level": "speedrun", "score": 10, "stars": 3})).status_code == 422
        await c.http.put(url, headers=_bearer(ta), json={"level": "speedrun", "score": 3000, "stars": 3})
        await c.http.put(url, headers=_bearer(ta), json={"level": "speedrun", "score": 5000, "stars": 1})
        await c.http.put(url, headers=_bearer(tb), json={"level": "speedrun", "score": 4000, "stars": 2})
        board = (await c.http.get(f"{url}?level=speedrun")).json()
        assert [(e["handle"], e["score"]) for e in board["top"]] == [("speedy", 3000), ("slowpoke", 4000)]
