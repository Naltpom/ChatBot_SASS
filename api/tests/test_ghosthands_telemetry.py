"""Plantages et événements de l'app Ghost Hands (src/ghosthands/telemetry), sur la vraie base jetable."""
from datetime import timedelta

import pytest

from src.core.time import utcnow
from src.ghosthands.telemetry import service
from src.ghosthands.telemetry.models import GhCrash, GhEvent
from helpers.ghosthands import APP
from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

BASE = {"install_id": "inst-12345678", "platform": "android", "version": "1.2.0"}


def test_fingerprint_ignores_addresses_and_line_numbers():
    a = service.fingerprint("TypeError: x is undefined", "at f (index.js:120:33)\nat 0x7ffa12")
    b = service.fingerprint("TypeError: x is undefined", "at f (index.js:988:2)\nat 0x1234ab")
    assert a == b and a != service.fingerprint("RangeError", "at f (index.js:1:1)")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_events_and_crashes_reach_the_admin_summary(pg_session, ghapp):
    me = await _user(pg_session, "tel-me@t.dev")
    admin = await _user(pg_session, "tel-boss@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        tm = await _link(c, me)
        crash = {"message": "TypeError: boom", "stack": "at a (x.js:10:2)", "fatal": True}
        r = await c.http.post(f"{APP}/telemetry", json={**BASE, "events": [{"name": "app_open"}, {"name": "play_start"}],
                                                         "crashes": [crash]})
        assert r.status_code == 204
        other = {**BASE, "install_id": "inst-abcdefgh"}
        r = await c.http.post(f"{APP}/telemetry", headers=_bearer(tm), json={
            **other, "events": [{"name": "app_open", "at": (utcnow() + timedelta(days=3)).isoformat() + "Z"}],
            "crashes": [{**crash, "stack": "at a (x.js:99:7)", "fatal": False}]})
        assert r.status_code == 204
        assert (await c.http.post(f"{APP}/telemetry", json={**BASE, "events": [{"name": "nope"}]})).status_code == 422
        bad = {"name": "screen", "detail": "<script>"}
        assert (await c.http.post(f"{APP}/telemetry", json={**BASE, "events": [bad]})).status_code == 422
        ok = {"name": "game_end", "song": "s12", "detail": "normal", "value": 4200}
        assert (await c.http.post(f"{APP}/telemetry", json={**BASE, "events": [ok]})).status_code == 204

        assert (await c.http.get("/api/admin/music/telemetry", headers=_bearer(tm))).status_code in (401, 403)
        out = (await c.as_(admin).get("/api/admin/music/telemetry?days=7")).json()
        assert out["funnel"][0] == {"name": "app_open", "installs": 2}
        assert out["events"]["play_start"] == 1 and out["events"]["game_end"] == 1
        assert [(x["count"], x["fatal"]) for x in out["crashes"]] == [(2, True)]
        assert sum(d["installs"] for d in out["active"]) == 2

    ev = (await pg_session.execute(GhEvent.__table__.select().where(GhEvent.user_id == me.id))).all()
    assert len(ev) == 1 and ev[0].at <= utcnow()
    old = GhCrash(fingerprint="x", app_version="0", platform="ios", message="old", last_at=utcnow() - timedelta(days=91))
    pg_session.add(old)
    await pg_session.commit()
    await service.purge(pg_session)
    assert await pg_session.get(GhCrash, old.id) is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sitemap_lists_public_pages_and_published_pieces(pg_session, ghapp):
    from helpers.music import _sheet

    await _sheet(pg_session, "swan-lake")
    await _sheet(pg_session, "hidden-one", piece="Hidden One", published=False)
    from helpers.ghosthands import _post
    from src.ghosthands.social.models import GhProfile

    sharer, lurker = await _user(pg_session, "sharer@x.fr"), await _user(pg_session, "lurker@x.fr")
    pg_session.add_all([GhProfile(user_id=sharer.id, handle="sharer"), GhProfile(user_id=lurker.id, handle="lurker")])
    await _post(pg_session, sharer)
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.http.get("/api/music/sitemap.xml")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert "<loc>https://music.chapote.fr/s/swan-lake</loc>" in r.text and "hidden-one" not in r.text
    assert "<loc>https://music.chapote.fr/shop</loc>" in r.text
    assert "/u/sharer</loc>" in r.text and "lurker" not in r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_latest_release_is_public_and_set_by_music_admins(pg_session, ghapp):
    admin = await _user(pg_session, "rel-admin@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert (await c.http.put("/api/admin/music/release/android", json={"build": 28})).status_code in (401, 403)
        r = await c.as_(admin).put("/api/admin/music/release/android", json={"build": 28, "version": "0.2.0"})
        assert r.status_code == 200
        assert (await c.as_(admin).put("/api/admin/music/release/web", json={"build": 1})).status_code == 422
        out = (await c.http.get(f"{APP}/release")).json()
    assert out["android"] == {"build": 28, "version": "0.2.0"}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_changing_install_id_does_not_escape_the_limit(pg_session, monkeypatch):
    from src.core.config import settings
    from src.ghosthands.feed import router as feed
    from src.ghosthands.telemetry import router as telemetry
    from src.services.rate_limit import RateLimiter

    monkeypatch.setattr(settings, "REDIS_URL", None)
    monkeypatch.setattr(telemetry, "ip_limiter", RateLimiter("test:ghtelemetryip:", 2, 3600))
    monkeypatch.setattr(feed, "events_ip_limiter", RateLimiter("test:ghfeedevip:", 2, 3600))
    async with Client(pg_session) as c:
        for path, extra in (("telemetry", {"platform": "android", "version": "1"}), ("feed/events", {"events": []})):
            got = [(await c.http.post(f"/api/music/app/{path}", json={"install_id": f"install-{i:08d}", **extra})).status_code
                   for i in range(3)]
            assert got == [204, 204, 429], path
