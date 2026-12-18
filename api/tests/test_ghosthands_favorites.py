"""Favoris de l'app Ghost Hands (src/ghosthands/favorites), sur la vraie base jetable."""
import pytest

from helpers.ghosthands import APP, _post, _profile
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_favorites_add_list_remove_and_hide_gone_targets(pg_session, ghapp):
    me, other = await _user(pg_session, "fav-me@t.dev"), await _user(pg_session, "fav-o@t.dev")
    s1, s2 = await _sheet(pg_session, "fav-1"), await _sheet(pg_session, "fav-2")
    private = await _sheet(pg_session, "fav-3", published=False)
    for s in (s1, s2, private):
        s.has_notes = True
    p = await _post(pg_session, other)
    await pg_session.commit()
    async with Client(pg_session) as c:
        tm, to = await _link(c, me), await _link(c, other)
        await _profile(c, to, "otto")
        h = _bearer(tm)

        assert (await c.http.get(f"{APP}/favorites")).status_code == 401
        assert (await c.http.put(f"{APP}/favorites/sheet/{private.id}", headers=h)).status_code == 404
        assert (await c.http.put(f"{APP}/favorites/song/{s1.id}", headers=h)).status_code == 422
        for url in (f"sheet/{s1.id}", f"post/{p.id}", f"sheet/{s2.id}", f"sheet/{s2.id}"):
            assert (await c.http.put(f"{APP}/favorites/{url}", headers=h)).status_code == 204

        out = (await c.http.get(f"{APP}/favorites", headers=h)).json()
        assert out["sheets"] == [s2.id, s1.id]
        assert [(x["id"], x["author"]["handle"]) for x in out["posts"]] == [(p.id, "otto")]

        assert (await c.http.delete(f"{APP}/favorites/sheet/{s2.id}", headers=h)).status_code == 204
        s1.published = False
        await pg_session.commit()
        assert (await c.http.put(f"{APP}/blocks/otto", headers=h)).status_code in (200, 204)
        assert (await c.http.get(f"{APP}/favorites", headers=h)).json() == {"sheets": [], "posts": []}
        assert (await c.http.get(f"{APP}/favorites", headers=_bearer(to))).json() == {"sheets": [], "posts": []}
