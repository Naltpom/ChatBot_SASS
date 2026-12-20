"""Notifications push de l'app Ghost Hands (src/ghosthands/notify), sur la vraie base jetable ; Expo est simulé."""
import json

import httpx
import pytest

from src.ghosthands.notify import service as notify

from helpers.ghosthands import APP, _post, _profile
from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

TOKEN_A, TOKEN_B = "ExponentPushToken[aaa]", "ExponentPushToken[bbb]"


@pytest.fixture
def expo(monkeypatch):
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        batch = json.loads(request.content)
        sent.extend(batch)
        return httpx.Response(200, json={"data": [{"status": "ok", "id": "x"} for _ in batch]})

    monkeypatch.setattr(notify, "_transport", httpx.MockTransport(handler))
    return sent


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_push_events_prefs_and_blocks(pg_session, ghapp, expo):
    a, b = await _user(pg_session, "n-a@t.dev"), await _user(pg_session, "n-b@t.dev")
    admin = await _user(pg_session, "n-boss@t.dev", is_superadmin=True)
    s = await _post(pg_session, b, "Bolero")
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        await _profile(c, ta, "ana")
        await _profile(c, tb, "bob")
        assert (await c.http.put(f"{APP}/push", headers=_bearer(tb), json={"token": "nope"})).status_code == 422
        assert (await c.http.put(f"{APP}/push", json={"token": TOKEN_B})).status_code == 401
        assert (await c.http.put(f"{APP}/push", headers=_bearer(tb), json={"token": TOKEN_B, "lang": "fr"})).status_code == 204
        assert (await c.http.put(f"{APP}/push", headers=_bearer(ta), json={"token": TOKEN_A})).status_code == 204

        await c.http.put(f"{APP}/community/{s.id}/vote", headers=_bearer(ta))
        await c.http.delete(f"{APP}/community/{s.id}/vote", headers=_bearer(ta))
        await c.http.put(f"{APP}/community/{s.id}/vote", headers=_bearer(ta))
        assert expo == [{"to": TOKEN_B, "title": "Bolero", "body": "@ana a aimé votre morceau.", "sound": "default",
                         "data": {"url": f"/community/{s.id}"}}]

        await c.http.post(f"{APP}/community/{s.id}/comments", headers=_bearer(ta), json={"body": "  so   good "})
        assert expo[-1]["title"] == "@ana a commenté Bolero" and expo[-1]["body"] == "so good"
        await c.http.post(f"{APP}/community/{s.id}/comments", headers=_bearer(tb), json={"body": "thanks"})
        assert len(expo) == 2

        r = await c.http.put(f"{APP}/notifications", headers=_bearer(tb), json={"comments": False})
        assert r.json()["kinds"] == {"likes": True, "comments": False, "friends": True, "messages": True,
                                     "requests": True, "daily": True, "offers": True, "streak": True, "songday": True,
                                     "scores": True}
        await c.http.post(f"{APP}/community/{s.id}/comments", headers=_bearer(ta), json={"body": "again"})
        assert len(expo) == 2

        await c.http.post(f"{APP}/messages/bob", headers=_bearer(ta), json={"body": "hello there"})
        assert expo[-1]["title"] == "Demande de message" and "hello" not in expo[-1]["body"]
        await c.http.put(f"{APP}/friends/bob", headers=_bearer(ta))
        assert expo[-1]["body"] == "@ana veut être votre ami." and expo[-1]["data"] == {"url": "/u/ana"}
        await c.http.put(f"{APP}/friends/ana", headers=_bearer(tb))
        assert expo[-1] == {"to": TOKEN_A, "title": "New friend", "body": "@bob accepted your friend request.",
                            "sound": "default", "data": {"url": "/u/bob"}}
        await c.http.post(f"{APP}/messages/ana", headers=_bearer(tb), json={"body": "", "submission_id": s.id})
        assert expo[-1]["body"] == "Sent you a song." and expo[-1]["data"] == {"url": "/inbox/bob"}

        h = c.as_(admin)
        assert (await h.post("/api/admin/music/social/daily/pick", json={"submission_id": s.id})).status_code == 201
        assert expo[-2]["to"] == TOKEN_B and expo[-2]["title"] == "Morceau du jour"
        assert expo[-1]["to"] == TOKEN_A and expo[-1]["title"] == "New song of the day"
        h.cookies.clear()

        n = len(expo)
        await c.http.put(f"{APP}/blocks/ana", headers=_bearer(tb))
        await c.http.put(f"{APP}/community/{s.id}/vote", headers=_bearer(ta))
        assert len(expo) == n

        assert (await c.http.delete(f"{APP}/push", headers=_bearer(tb))).status_code == 204
        await c.http.delete(f"{APP}/blocks/ana", headers=_bearer(tb))
        await c.http.post(f"{APP}/community/{s.id}/comments", headers=_bearer(ta), json={"body": "back"})
        await c.http.put(f"{APP}/notifications", headers=_bearer(tb), json={"comments": True})
        await c.http.post(f"{APP}/community/{s.id}/comments", headers=_bearer(ta), json={"body": "back"})
        assert len(expo) == n


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_plan_change_and_block_reach_the_app_at_once(pg_session, ghapp, expo):
    admin = await _user(pg_session, "p-boss@t.dev", is_superadmin=True)
    u = await _user(pg_session, "p-member@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, u)
        await c.http.put(f"{APP}/push", headers=_bearer(t), json={"token": TOKEN_A})
        h = c.as_(admin)
        assert (await h.put(f"/api/music/admin/members/{u.id}", json={"gift": {"plan": "creator"}})).status_code == 200
        assert expo == [{"to": TOKEN_A, "data": {"refresh": "plan"}, "priority": "normal", "_contentAvailable": True}]
        assert (await h.put(f"/api/music/admin/members/{u.id}", json={"status": "blocked"})).status_code == 200
        h.cookies.clear()
        assert (await c.http.get(f"{APP}/me", headers=_bearer(t))).status_code == 401
        r = await c.http.post(f"{APP}/refresh", json={"refresh_token": t["refresh_token"]})
        assert r.status_code == 401


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_streak_reminder_at_seven_pm_local_once_a_day(pg_session, ghapp, expo):
    from datetime import datetime, timedelta

    from src.ghosthands.notify import reminders
    from src.ghosthands.progress.models import GhPracticeDay

    a, b = await _user(pg_session, "st-a@t.dev"), await _user(pg_session, "st-b@t.dev")
    await pg_session.commit()
    now = datetime(2026, 12, 19, 18, 10)
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        await c.http.put(f"{APP}/push", headers=_bearer(ta), json={"token": TOKEN_A, "utc_offset": 60})
        await c.http.put(f"{APP}/push", headers=_bearer(tb), json={"token": TOKEN_B, "utc_offset": -300})
    day = now.date()
    for uid in (a.id, b.id):
        for i in (1, 2):
            pg_session.add(GhPracticeDay(user_id=uid, day=day - timedelta(days=i), seconds=120))
    await pg_session.commit()
    assert await reminders.tick(pg_session, now) == 1
    assert expo[-1]["to"] == TOKEN_A and expo[-1]["title"] == "Your 2-day streak ends tonight" and expo[-1]["data"]["url"] == "/"
    await reminders.tick(pg_session, now)
    assert len(expo) == 1
    pg_session.add(GhPracticeDay(user_id=b.id, day=day, seconds=70))
    await pg_session.commit()
    assert await reminders.tick(pg_session, now + timedelta(hours=5)) == 0
