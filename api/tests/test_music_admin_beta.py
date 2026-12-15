"""Administration de la bêta de l'app Ghost Hands (/api/admin/music/beta), sur la vraie base jetable."""
import pytest

from src.models.music import BETA_INVITED, MusicBetaSignup

from helpers.music import Client, _user

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


async def test_beta_list_filters_counts_play_emails_and_invite(pg_session):
    admin = await _user(pg_session, "admin@t.dev", is_superadmin=True)
    a = await _user(pg_session, "ana@gmail.com")
    b = await _user(pg_session, "bob@t.dev")
    c = await _user(pg_session, "cyd@t.dev")
    pg_session.add_all([
        MusicBetaSignup(user_id=a.id, platform="android", play_email="ana@gmail.com", lang="fr"),
        MusicBetaSignup(user_id=b.id, platform="ios", lang="en"),
        MusicBetaSignup(user_id=c.id, platform="android", play_email="cyd.play@gmail.com", lang="en", status=BETA_INVITED),
    ])
    await pg_session.commit()
    async with Client(pg_session) as cl:
        assert (await cl.as_(a).get("/api/admin/music/beta")).status_code == 403
        h = cl.as_(admin)
        d = (await h.get("/api/admin/music/beta")).json()
        assert d["total"] == 3 and d["counts"] == {"all": 3, "android": 2, "ios": 1, "pending": 2, "invited": 1}
        assert {x["email"] for x in d["items"]} == {"ana@gmail.com", "bob@t.dev", "cyd@t.dev"}
        d = (await h.get("/api/admin/music/beta?platform=android&status=pending")).json()
        assert [x["play_email"] for x in d["items"]] == ["ana@gmail.com"]
        assert (await h.get("/api/admin/music/beta?q=PLAY")).json()["items"][0]["email"] == "cyd@t.dev"
        assert (await h.get("/api/admin/music/beta/play-emails")).json() == {"emails": ["ana@gmail.com"]}
        sid = d["items"][0]["id"]
        r = await h.patch(f"/api/admin/music/beta/{sid}", json={"status": "invited"})
        assert r.status_code == 200 and r.json()["status"] == "invited"
        assert (await h.get("/api/admin/music/beta/play-emails")).json() == {"emails": []}
        assert (await h.patch(f"/api/admin/music/beta/{sid}", json={"status": "nope"})).status_code == 422
        assert (await h.patch("/api/admin/music/beta/999999", json={"status": "invited"})).status_code == 404
