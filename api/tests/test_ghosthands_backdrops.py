from io import BytesIO

import pytest
from PIL import Image

from src.ghosthands.backdrops import art
from src.services import music_service as ms

from helpers.music import Client, _sheet, music  # noqa: F401  (fixture)
from helpers.music_app import ghapp  # noqa: F401  (fixture)


def test_backdrop_is_vertical_and_the_same_for_a_seed():
    for scene in art.DRAW:
        jpeg = art.render(42, scene)
        assert Image.open(BytesIO(jpeg)).size == (art.W, art.H)
        assert art.render(42, scene) == jpeg
    assert art.scene_of("piano") == "keys" and art.scene_of(None) == "staff"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sheet_notes_name_a_drawn_backdrop_served_only_for_a_published_sheet(pg_session, ghapp):
    shown = await _sheet(pg_session, "gh/bd", piece="Ode", instrument="piano")
    hidden = await _sheet(pg_session, "gh/bd-hidden", piece="Secret", instrument="piano", published=False)
    for s in (shown, hidden):
        s.has_notes = ms.save_notes(s.id, {"notes": [{"t": 0.0, "d": 0.5, "p": 60, "v": 90}]})
    await pg_session.commit()
    async with Client(pg_session) as c:
        url = (await c.http.get(f"/api/music/app/sheets/{shown.id}/notes")).json()["background"]
        r = await c.http.get(url)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
        assert (await c.http.get(url)).content == r.content
        assert (await c.http.get(f"/api/music/app/backdrops/sheet/{hidden.id}.jpg")).status_code == 404
        assert (await c.http.get("/api/music/app/backdrops/post/999999.jpg")).status_code == 404
        assert (await c.http.get("/api/music/app/backdrops/other/1.jpg")).status_code == 422
