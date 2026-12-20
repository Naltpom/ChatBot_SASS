"""Bibliothèque de l'app Ghost Hands (src/ghosthands/library) et statut des propositions, sur la vraie base jetable."""
import pytest

from src.ghosthands.feed.models import GhSheetTraits
from src.ghosthands.social.models import GhPostPiece

from helpers.ghosthands import APP, _post, _profile
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_library_mixes_sheets_and_posts_with_filters(pg_session, ghapp):
    me, other = await _user(pg_session, "lib-me@t.dev"), await _user(pg_session, "lib-o@t.dev")
    sheet = await _sheet(pg_session, "lib-1", piece="Swan Lake", instrument="batterie")
    hidden = await _sheet(pg_session, "lib-2", piece="Hidden 100%", instrument="batterie", published=False)
    for s in (sheet, hidden):
        s.has_notes = True
    p1 = await _post(pg_session, other, "Groove swan")
    p2 = await _post(pg_session, other, "Fast one")
    p2.snapshot = {**p2.snapshot, "bpm": 160}
    await pg_session.commit()
    async with Client(pg_session) as c:
        tm, to = await _link(c, me), await _link(c, other)
        await _profile(c, to, "otto")

        def ids(out):
            return [(x["kind"], x["id"]) for x in out["items"]]

        out = (await c.http.get(f"{APP}/library?instrument=batterie")).json()
        assert set(ids(out)) == {("sheet", sheet.id), ("post", p1.id), ("post", p2.id)} and out["total"] == 3
        assert ids((await c.http.get(f"{APP}/library?source=official")).json()) == [("sheet", sheet.id)]
        assert ids((await c.http.get(f"{APP}/library?q=swan&source=community")).json()) == [("post", p1.id)]
        assert ids((await c.http.get(f"{APP}/library?q=%25")).json()) == []
        assert ids((await c.http.get(f"{APP}/library?tempo=fast")).json()) == [("post", p2.id)]
        page = (await c.http.get(f"{APP}/library?limit=2")).json()
        assert len(page["items"]) == 2 and page["next_offset"] == 2 and page["total"] == 3
        assert (await c.http.get(f"{APP}/library?sort=bad")).status_code == 422
        assert (await c.http.get(f"{APP}/library?style=bad")).status_code == 422
        (await pg_session.get(GhSheetTraits, sheet.id)).style = "classical"
        pg_session.add(GhPostPiece(submission_id=p1.id, piece_slug=sheet.piece_slug))
        await pg_session.commit()
        assert set(ids((await c.http.get(f"{APP}/library?style=classical")).json())) == {("sheet", sheet.id), ("post", p1.id)}
        post = next(x for x in out["items"] if x["kind"] == "post")
        assert post["author"]["handle"] == "otto" and "notes" not in post

        assert (await c.http.get(f"{APP}/library?saved=true")).json()["items"] == []
        assert (await c.http.put(f"{APP}/favorites/post/{p2.id}", headers=_bearer(tm))).status_code == 204
        assert ids((await c.http.get(f"{APP}/library?saved=true", headers=_bearer(tm))).json()) == [("post", p2.id)]

        assert (await c.http.put(f"{APP}/blocks/otto", headers=_bearer(tm))).status_code in (200, 204)
        assert ids((await c.http.get(f"{APP}/library", headers=_bearer(tm))).json()) == [("sheet", sheet.id)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_review_accepts_and_admin_cannot_restore_a_removed_post(pg_session, ghapp):
    a = await _user(pg_session, "lib-a@t.dev")
    admin = await _user(pg_session, "lib-boss@t.dev", is_superadmin=True)
    s1, s2 = await _post(pg_session, a, "Kept"), await _post(pg_session, a, "Removed")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(admin)
        assert s1.reviewed_at is None
        assert (await h.post(f"/api/admin/music/social/reviews/{s1.id}", json={"action": "ok"})).status_code == 204
        await pg_session.refresh(s1)
        assert s1.reviewed_at is not None and s1.status == "pending"

        assert (await h.patch(f"/api/admin/music/submissions/{s2.id}", json={"status": "declined"})).status_code == 422
        assert (await h.post(f"/api/admin/music/social/reviews/{s2.id}",
                             json={"action": "hide_post", "motive": "copyright"})).status_code == 204
        assert (await h.patch(f"/api/admin/music/submissions/{s2.id}", json={"status": "pending"})).status_code == 409
