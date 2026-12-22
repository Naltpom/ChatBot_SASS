"""Morceau du jour des widgets (src/ghosthands/widget)."""
from datetime import timedelta

import pytest

from src.ghosthands.social.daily.service import today
from src.ghosthands.social.models import GhDailyPick

from helpers.ghosthands import _post
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import ghapp  # noqa: F401  (fixture)

SONG = "/api/music/app/widget/song"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_widget_song_is_public_stable_and_prefers_the_community_pick(pg_session, ghapp):
    async with Client(pg_session) as c:
        assert (await c.http.get(SONG)).json() == {"song": None}
        for n in ("a", "b", "c"):
            s = await _sheet(pg_session, f"gh/w-{n}", piece=f"Song {n}", instrument="piano")
            s.public_domain = s.has_notes = s.has_cover = True
        hidden = await _sheet(pg_session, "gh/w-hidden", piece="Hidden", instrument="piano")
        hidden.public_domain = hidden.has_notes = hidden.has_cover = True
        hidden.published = False
        await pg_session.commit()
        first = (await c.http.get(SONG)).json()["song"]
        assert first["day"] == today().isoformat() and first["title"].startswith("Song ")
        assert first["play"].startswith("/play/")
        assert (await c.http.get(SONG)).json()["song"] == first

        u = await _user(pg_session, "w@example.com")
        post = await _post(pg_session, u, "Elected")
        pick = GhDailyPick(day=today() - timedelta(days=1), submission_id=post.id, videos=[])
        pg_session.add(pick)
        await pg_session.commit()
        song = (await c.http.get(SONG)).json()["song"]
        assert song["title"] == "Elected" and song["subtitle"] == post.credit_name
        assert song["play"] == f"/play/{post.id}?source=community"

        pick.day = today() - timedelta(days=2)
        await pg_session.commit()
        assert (await c.http.get(SONG)).json()["song"] == first
