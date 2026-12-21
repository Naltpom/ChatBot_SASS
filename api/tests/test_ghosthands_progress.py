"""Progression de l'app Ghost Hands (src/ghosthands/progress), sur la vraie base jetable."""
from datetime import date, timedelta

import pytest

from src.ghosthands.progress import service
from helpers.ghosthands import APP
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

D = date(2026, 12, 19)


def test_streak_runs_until_yesterday_and_keeps_the_best_one():
    days = [D - timedelta(days=i) for i in (1, 2, 3)] + [D - timedelta(days=i) for i in (10, 11, 12, 13, 14)]
    assert service.streaks(days, D) == (3, 5)
    assert service.streaks(days + [D], D) == (4, 5)
    assert service.streaks([D - timedelta(days=2)], D) == (0, 1)
    assert service.streaks([], D) == (0, 0)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_sessions_build_days_songs_and_mastery(pg_session, ghapp, monkeypatch):
    monkeypatch.setattr(service, "SLACK_S", 10 ** 6)
    me = await _user(pg_session, "prog-me@t.dev")
    sheet = await _sheet(pg_session, "prog-1")
    await pg_session.commit()
    today = service.server_day()
    async with Client(pg_session) as c:
        h = _bearer(await _link(c, me))
        body = {"day": today.isoformat(), "seconds": 40, "sheet_id": sheet.id, "tempo": 75}
        assert (await c.http.post(f"{APP}/practice", json=body)).status_code == 401
        assert (await c.http.post(f"{APP}/practice", headers=h, json={**body, "day": (today - timedelta(days=5)).isoformat()})).status_code == 422
        assert (await c.http.post(f"{APP}/practice", headers=h, json=body)).status_code == 204
        out = (await c.http.get(f"{APP}/progress?day={today.isoformat()}", headers=h)).json()
        assert out["streak"] == 0 and out["today_seconds"] == 40 and out["mastered"] == 0

        yesterday = (today - timedelta(days=1)).isoformat()
        await c.http.post(f"{APP}/practice", headers=h, json={"day": yesterday, "seconds": 90})
        await c.http.post(f"{APP}/practice", headers=h, json={**body, "seconds": 30, "tempo": 100, "full_pass": True})
        out = (await c.http.get(f"{APP}/progress?day={today.isoformat()}", headers=h)).json()
        assert (out["streak"], out["best_streak"], out["today_seconds"], out["total_seconds"]) == (2, 2, 70, 160)
        assert out["week"][-1] == {"day": today.isoformat(), "seconds": 70} and len(out["week"]) == 7
        assert out["mastered"] == 1
        assert out["songs"] == [{"sheet_id": sheet.id, "title": sheet.piece_title, "seconds": 70, "best_tempo": 100, "mastered": True}]
        await c.http.post(f"{APP}/practice", headers=h, json={**body, "tempo": 50})
        assert (await c.http.get(f"{APP}/progress", headers=h)).json()["songs"][0]["best_tempo"] == 100


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_history_is_seven_days_free_and_everything_for_subscribers(pg_session, ghapp):
    from src.ghosthands.progress.models import GhPracticeDay
    from src.models.music import MusicProGift

    free, sub = await _user(pg_session, "hist-free@t.dev"), await _user(pg_session, "hist-sub@t.dev")
    today = service.server_day()
    for u in (free, sub):
        pg_session.add(GhPracticeDay(user_id=u.id, day=today - timedelta(days=20), seconds=90))
    pg_session.add(MusicProGift(user_id=sub.id, plan="player"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        out = (await c.http.get(f"{APP}/progress", headers=_bearer(await _link(c, free)))).json()
        assert len(out["history"]) == 7 and out["history_full"] is False
        out = (await c.http.get(f"{APP}/progress", headers=_bearer(await _link(c, sub)))).json()
        assert len(out["history"]) == 21 and out["history"][0]["seconds"] == 90 and out["history_full"] is True
