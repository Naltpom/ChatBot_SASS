"""Classement du jeu de rythme de l'app Ghost Hands (src/ghosthands/game), sur la vraie base jetable."""
import pytest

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
        r = await c.http.put(url, headers=_bearer(ta), json={"level": "normal", "score": 801, "stars": 3})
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
