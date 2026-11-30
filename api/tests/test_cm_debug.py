"""cm.chapote.fr : journal de diagnostic des connexions (lecture seule, jeton de service)."""
import pytest

from test_cm import _ig_api, _service, cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_debug_records_bad_state_and_lists_accounts(pg_session, cmenv, monkeypatch):
    monkeypatch.setattr("src.routers.cm._require_ig", lambda: None)
    u = await _user(pg_session, "a@t.dev")
    await _ig_api(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.get("/api/cm/debug/events")).status_code == 401          # jamais sans le jeton de service
        r = await h.post("/api/cm/instagram/oauth/exchange", json={"code": "x", "state": "pas-un-jwt"})
        assert r.status_code == 400
        s = _service(c.http)
        ev = (await s.get("/api/cm/debug/events?kind=instagram")).json()
        assert ev and ev[0]["kind"] == "instagram.exchange.failed" and "illisible" in ev[0]["why"]
        rows = (await s.get("/api/cm/debug/instagram-accounts?username=@GhostHands.music")).json()
        assert len(rows) == 1 and rows[0]["has_token"] is True and "access_token" not in str(rows[0]).replace("has_token", "")
