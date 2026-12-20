"""Points, gels de série et anneaux de l'app Ghost Hands (src/ghosthands/rewards), sur la vraie base jetable."""
from datetime import date, timedelta

import pytest

from src.ghosthands.progress import service as progress
from src.ghosthands.progress.models import GhPracticeDay
from src.ghosthands.rewards import service
from src.models.music import MusicProGift
from src.services import music_service as ms

from helpers.ghosthands import APP, _profile
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

D = date(2026, 12, 20)


def test_a_frozen_day_bridges_the_streak_without_counting():
    days = [D - timedelta(days=i) for i in (1, 3, 4)]
    assert progress.streaks(days, D) == (1, 2)
    assert progress.streaks(days, D, [D - timedelta(days=2)]) == (3, 3)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_points_milestones_and_freezes(pg_session, ghapp, monkeypatch):
    monkeypatch.setattr(progress, "SLACK_S", 10 ** 6)
    me = await _user(pg_session, "rw-me@t.dev")
    sheet = await _sheet(pg_session, "rw-1")
    today = progress.server_day()
    for i in range(1, 7):
        pg_session.add(GhPracticeDay(user_id=me.id, day=today - timedelta(days=i), seconds=60))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _bearer(await _link(c, me))
        body = {"day": today.isoformat(), "seconds": 200, "sheet_id": sheet.id, "tempo": 100, "full_pass": True}
        assert (await c.http.post(f"{APP}/practice", headers=h, json=body)).status_code == 204
        out = (await c.http.get(f"{APP}/progress?day={today.isoformat()}", headers=h)).json()
        assert out["streak"] == 7 and out["freezes"] == 1
        assert out["points"] == 3 + service.FULL_PASS + service.MASTERED + service.MILESTONES[7]
        assert out["moment"]["kind"] == "milestone" and out["moment"]["n"] == 7
        await c.http.post(f"{APP}/practice", headers=h, json=body)
        again = (await c.http.get(f"{APP}/progress?day={today.isoformat()}", headers=h)).json()
        assert again["points"] == out["points"] + 3
        assert (await c.http.post(f"{APP}/rewards/moments/{out['moment']['id']}/seen", headers=h)).status_code == 204
        later = today + timedelta(days=2)
        monkeypatch.setattr(progress, "server_day", lambda: later)
        gone = (await c.http.get(f"{APP}/progress?day={later.isoformat()}", headers=h)).json()
        assert gone["streak"] == 7 and gone["freezes"] == 0 and gone["moment"]["kind"] == "freeze_used"
        assert gone["frozen"] == [(today + timedelta(days=1)).isoformat()]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_spending_points_on_freezes_rings_and_runs(pg_session, ghapp):
    me = await _user(pg_session, "rw-buy@t.dev")
    s = await _sheet(pg_session, "rw-2", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, {"instrument": "batterie", "bpm": 120, "mesure": "4/4", "duree": 2.0, "notes": [
        {"t": 0.0, "d": 0.1, "p": 38, "v": 90, "main": "G", "element": "caisse_claire", "membre": "G"}]})
    await pg_session.commit()
    sid = s.id
    async with Client(pg_session) as c:
        t = await _link(c, me)
        h = _bearer(t)
        assert (await c.http.post(f"{APP}/rewards/freeze", headers=h)).json()["detail"] == "not_enough_points"
        assert (await c.http.put(f"{APP}/rewards/ring", headers=h, json={"ring": "sky"})).json()["detail"] == "handle_required"
        await _profile(c, t, "ringo")
        pg_session.add(service.GhPoints(user_id=me.id, amount=1000, reason="test", ref="1"))
        await pg_session.commit()
        assert (await c.http.post(f"{APP}/rewards/freeze", headers=h)).json() == {"points": 800, "freezes": 1}
        await c.http.post(f"{APP}/rewards/freeze", headers=h)
        assert (await c.http.post(f"{APP}/rewards/freeze", headers=h)).json()["detail"] == "freezes_full"
        assert (await c.http.put(f"{APP}/rewards/ring", headers=h, json={"ring": "gold"})).status_code == 422
        r = (await c.http.put(f"{APP}/rewards/ring", headers=h, json={"ring": "sky"})).json()
        assert r == {"points": 300, "ring": "sky", "rings": ["sky"]}
        assert (await c.http.put(f"{APP}/rewards/ring", headers=h, json={"ring": None})).json()["points"] == 300
        assert (await c.http.put(f"{APP}/rewards/ring", headers=h, json={"ring": "sky"})).json()["points"] == 300
        runs = f"{APP}/sheets/{sid}/game/runs"
        assert (await c.http.post(runs, headers=h, json={"level": "speedrun"})).status_code == 403
        assert (await c.http.post(runs, headers=h, json={"level": "speedrun", "points": True})).status_code == 201
        assert (await c.http.get(f"{APP}/progress", headers=h)).json()["points"] == 300 - service.COSTS["run"]
        assert (await c.http.get(f"{APP}/users/ringo")).json()["ring"] == "sky"
        pg_session.add(MusicProGift(user_id=me.id, plan="player"))
        await pg_session.commit()
        out = (await c.http.get(f"{APP}/progress", headers=h)).json()
        assert out["freezes"] == 2 and out["rings"] == ["sky"] and out["ring"] == "sky"
