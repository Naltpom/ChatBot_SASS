"""Activité des comptes de l'app pour l'admin (src/ghosthands/insights), sur la vraie base jetable."""
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from src.core.time import utcnow
from src.ghosthands.game.models import GhGameScore
from src.ghosthands.progress.models import GhPracticeDay, GhSongProgress
from src.ghosthands.telemetry.models import GhEvent
from src.models.music import MusicAppDevice, MusicBetaSignup
from src.services import geoip
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

URL = "/api/admin/music/insights"


def _paris_today():
    # Jour de Paris, comme le calendrier de la fiche : entre minuit UTC et minuit à Paris, les deux diffèrent.
    return utcnow().replace(tzinfo=timezone.utc).astimezone(ZoneInfo("Europe/Paris")).date()


def _ev(name, *, install, user=None, ago=timedelta(0), **kw):
    return GhEvent(install_id=install, user_id=user, name=name, platform="android", app_version="1.4.0+21",
                   at=utcnow() - ago, **kw)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_overview_and_member_sheet(pg_session, ghapp):
    admin = await _user(pg_session, "ins-boss@t.dev", is_superadmin=True)
    tom, lea = await _user(pg_session, "tom@t.dev"), await _user(pg_session, "lea@t.dev")
    sheet = await _sheet(pg_session, "jingle", piece="Jingle Bells")
    pg_session.add_all([MusicBetaSignup(user_id=tom.id, platform="android"),
                        MusicBetaSignup(user_id=lea.id, platform="ios", created_at=utcnow() - timedelta(days=3))])
    await pg_session.commit()
    async with Client(pg_session) as c:
        tm = await _link(c, tom)
        pg_session.add(MusicAppDevice(user_id=tom.id, token_hash="old-phone", created_at=utcnow() - timedelta(days=2),
                                      revoked_at=utcnow() - timedelta(days=1)))
        pg_session.add_all([
            _ev("onboarding_done", install="inst-tom00001", ago=timedelta(days=2)),
            _ev("app_open", install="inst-tom00001", user=tom.id, ago=timedelta(days=2)),
            _ev("play_start", install="inst-tom00001", user=tom.id),
            _ev("game_end", install="inst-tom00001", user=tom.id, song=f"s{sheet.id}", detail="normal", value=4200),
            _ev("screen", install="inst-tom00001", user=tom.id, detail="library"),
            _ev("screen", install="inst-tom00001", user=tom.id, detail="library"),
            GhPracticeDay(user_id=tom.id, day=_paris_today(), seconds=600),
            GhSongProgress(user_id=tom.id, sheet_id=sheet.id, seconds=600, best_tempo=90, last_at=utcnow()),
            GhGameScore(user_id=tom.id, sheet_id=sheet.id, level="normal", score=4200, stars=2),
        ])
        await pg_session.commit()

        assert (await c.http.get(URL, headers=_bearer(tm))).status_code in (401, 403)
        h = c.as_(admin)
        out = (await h.get(f"{URL}?scope=beta&days=7")).json()
        assert out["size"] == 2 and out["active"] == 1 and out["practice_seconds"] == 600 and out["games"] == 1
        assert {f["step"]: f["users"] for f in out["funnel"]} == {
            "joined": 2, "opened": 1, "onboarding": 1, "played": 1, "game": 1, "returned": 1}
        assert out["songs"] == [{"id": sheet.id, "title": "Jingle Bells", "users": 1, "seconds": 600}]
        assert [(i["id"], i["stage"]) for i in out["idle"]] == [(lea.id, "joined")]
        assert out["screens"] == [{"name": "library", "users": 1, "views": 2}]
        assert len(out["by_day"]) == 8 and sum(d["users"] for d in out["by_day"]) == 2
        assert [d["signups"] for d in out["by_day"]] == [0, 0, 0, 0, 1, 0, 0, 1]
        assert [d["first_logins"] for d in out["by_day"]] == [0, 0, 0, 0, 0, 1, 0, 0]
        habits = out["habits"]
        assert habits["days"] == 2 and len(habits["slots"]) == 12 and sum(habits["slots"]) == 0.5
        assert sorted(n for n in habits["weekdays"] if n is not None) == [0, 1]
        assert out["countries"] == []
        everyone = (await h.get(f"{URL}?scope=all&days=7")).json()
        assert sum(d["signups"] for d in everyone["by_day"]) == 2

        me = (await h.get(f"{URL}/members/{tom.id}")).json()
        assert me["beta"]["platform"] == "android" and me["app"]["version"] == "1.4.0+21"
        listed = {m["id"]: m for m in (await h.get("/api/music/admin/members")).json()["items"]}
        assert listed[tom.id]["app_versions"] == {"android": "1.4.0+21"}
        assert me["totals"]["games"] == 1 and me["totals"]["songs"] == 1 and me["totals"]["active_days"] == 2
        assert me["steps"]["onboarding"] and me["steps"]["game"] and not me["steps"]["offers"]
        assert me["songs"][0]["scores"] == [{"level": "normal", "score": 4200, "stars": 2}]
        assert {x["kind"] for x in me["timeline"]} >= {"app_open", "onboarding_done", "practice", "score", "game_end", "screens"}
        end = next(x for x in me["timeline"] if x["kind"] == "game_end")
        assert (end["title"], end["detail"], end["value"]) == ("Jingle Bells", "normal", 4200)
        assert next(x for x in me["timeline"] if x["kind"] == "screens")["screens"] == [{"name": "library", "count": 2}]
        assert len(me["calendar"]) == 30 and me["calendar"][-1]["seconds"] == 600

        one = (await h.get(f"/api/music/admin/members/{tom.id}")).json()
        assert one["id"] == tom.id and one["activity"] and one["beta"]
        assert (await h.get(f"{URL}/members/999999")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_countries_come_from_the_latest_active_phone(pg_session, ghapp, monkeypatch):
    admin, tom = await _user(pg_session, "geo-boss@t.dev", is_superadmin=True), await _user(pg_session, "geo-tom@t.dev")
    pg_session.add(MusicAppDevice(user_id=tom.id, token_hash="phone-abroad", country="ES",
                                  last_used_at=utcnow() - timedelta(days=5)))
    await pg_session.commit()
    place = geoip.Place("FR", None)
    monkeypatch.setattr(geoip, "lookup", lambda ip: place)
    async with Client(pg_session) as c:
        tm = await _link(c, tom)
        await c.http.get("/api/music/app/me", headers=_bearer(tm))
        place = None
        await c.http.post("/api/music/app/refresh", json={"refresh_token": tm["refresh_token"]})
        out = (await c.as_(admin).get(f"{URL}?scope=all")).json()
    assert out["countries"] == [{"code": "FR", "users": 1}]
    assert out["habits"] == {"days": 0, "slot_hours": 2, "slots": [], "weekdays": []}
