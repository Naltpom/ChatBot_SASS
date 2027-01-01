"""Avis des testeurs (src/ghosthands/feedback) : envoi, capture, notes après une heure, admin et notifications."""
from datetime import datetime, timedelta
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow
from src.ghosthands.feedback import agent, router as feedback
from src.ghosthands.telemetry.models import GhEvent

from helpers.expo import TOKEN_A, TOKEN_B, expo  # noqa: F401  (fixture)
from helpers.ghosthands import APP, _profile
from helpers.music import TOKEN, Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

ADMIN = "/api/admin/music/feedback"
CTX = {"platform": "android", "version": "0.2.0+31", "device": "Google Pixel 7 · Android 15"}


@pytest.fixture(autouse=True)
def no_limit(monkeypatch):
    async def always(key):
        return True
    monkeypatch.setattr(feedback.limiter, "check", always)


def _events(user_id, minutes):
    start = utcnow() - timedelta(days=2)
    return [GhEvent(install_id="phone-01", user_id=user_id, name="screen", platform="android", app_version="0.2.0+31",
                    at=start + timedelta(minutes=m)) for m in minutes]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_feedback_reaches_the_admin_and_the_answer_comes_back(pg_session, ghapp, expo):  # noqa: F811
    tester, other = await _user(pg_session, "fb-a@t.dev"), await _user(pg_session, "fb-b@t.dev")
    admin = await _user(pg_session, "fb-boss@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb, boss = await _link(c, tester), await _link(c, other), await _link(c, admin)
        await _profile(c, ta, "ana")
        await c.http.put(f"{APP}/push", headers=_bearer(boss), json={"token": TOKEN_B, "lang": "fr"})
        await c.http.put(f"{APP}/push", headers=_bearer(ta), json={"token": TOKEN_A, "lang": "fr"})
        body = {**CTX, "kind": "bug", "body": " Le son se coupe ", "screen": "game/[id]", "song": "s999"}
        assert (await c.http.post(f"{APP}/feedback", json=body)).status_code == 401
        assert (await c.http.post(f"{APP}/feedback", headers=_bearer(ta), json={**body, "body": "  "})).status_code == 422
        r = await c.http.post(f"{APP}/feedback", headers=_bearer(ta), json=body)
        assert r.status_code == 201, r.text
        fid = r.json()["id"]
        assert expo == [{"to": TOKEN_B, "title": "Bug signalé par @ana", "body": "Le son se coupe", "sound": "default",
                         "data": {"url": "/feedbacks"}}]

        png = BytesIO()
        Image.new("RGB", (1200, 3000), (10, 20, 30)).save(png, "PNG")
        path = f"{APP}/feedback/{fid}/image"
        assert (await c.http.put(path, headers=_bearer(tb), files={"file": ("c.png", png.getvalue())})).status_code == 404
        assert (await c.http.put(path, headers=_bearer(ta), files={"file": ("c.png", b"nope")})).status_code == 415
        assert (await c.http.put(path, headers=_bearer(ta), files={"file": ("c.png", png.getvalue())})).status_code == 204
        assert (await c.http.get(f"{ADMIN}/{fid}/image", headers=_bearer(ta))).status_code == 403
        img = await c.http.get(f"{ADMIN}/{fid}/image", headers=_bearer(boss))
        assert img.headers["content-type"] == "image/jpeg" and Image.open(BytesIO(img.content)).size == (960, 2400)

        item = (await c.http.get(ADMIN, headers=_bearer(boss))).json()["items"][0]
        assert item["handle"] == "ana" and item["image"] and item["device"] == CTX["device"] and item["song"] is None
        assert utcnow() - datetime.fromisoformat(item["last_seen_at"].rstrip("Z")) < timedelta(minutes=1)
        assert (await c.http.get(f"{APP}/admin/todo", headers=_bearer(boss))).json()["feedback"] == 1
        assert (await c.http.patch(f"{ADMIN}/{fid}", headers=_bearer(ta), json={"status": "done"})).status_code == 403

        r = await c.http.patch(f"{ADMIN}/{fid}", headers=_bearer(boss), json={"status": "doing", "reply": "On regarde"})
        assert r.json()["status"] == "doing" and expo[-1]["to"] == TOKEN_A and expo[-1]["body"] == "On regarde"
        await c.http.patch(f"{ADMIN}/{fid}", headers=_bearer(boss), json={"status": "done"})
        assert expo[-1]["title"] == "Corrigé, grâce à vous" and expo[-1]["data"] == {"url": "/feedback"}
        await c.http.patch(f"{ADMIN}/{fid}", headers=_bearer(boss), json={"status": "done"})
        assert len(expo) == 3
        mine = (await c.http.get(f"{APP}/feedback", headers=_bearer(ta))).json()["items"]
        assert [(m["status"], m["reply"]) for m in mine] == [("done", "On regarde")]

        thread = f"{APP}/feedback/{fid}/messages"
        assert (await c.http.post(thread, headers=_bearer(tb), json={"body": "Coucou"})).status_code == 404
        assert (await c.http.post(thread, headers=_bearer(ta), json={"body": " "})).status_code == 422
        r = await c.http.post(thread, headers=_bearer(ta), json={"body": "Toujours là \u0031\ufe0f\u20e3"})
        assert r.status_code == 201 and r.json()["status"] == "new"
        assert (expo[-1]["to"], expo[-1]["title"], expo[-1]["data"]) == (TOKEN_B, "@ana vous a répondu", {"url": "/feedbacks"})
        item = (await c.http.get(ADMIN, headers=_bearer(boss))).json()["items"][0]
        assert [(m["team"], m["body"]) for m in item["messages"]] == [
            (True, "On regarde"), (False, "Toujours là \u0031\ufe0f\u20e3")]
        r = await c.http.patch(f"{ADMIN}/{fid}", headers=_bearer(boss), json={"reply": "Merci"})
        assert r.json()["status"] == "doing" and r.json()["reply"] == "Merci" and len(r.json()["messages"]) == 3
        sent = len(expo)
        r = await c.http.patch(f"{ADMIN}/{fid}", headers=_bearer(boss), json={"reply": "Merci", "status": "done"})
        assert len(r.json()["messages"]) == 3 and [e["title"] for e in expo[sent:]] == ["Corrigé, grâce à vous"]
        assert (await c.http.get(f"{APP}/feedback", headers=_bearer(tb))).json()["items"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ratings_are_asked_once_after_an_hour_of_use(pg_session, ghapp):
    short, long = await _user(pg_session, "fb-short@t.dev"), await _user(pg_session, "fb-long@t.dev")
    player = await _user(pg_session, "fb-player@t.dev")
    admin = await _user(pg_session, "fb-chief@t.dev", is_superadmin=True)
    pg_session.add_all(_events(short.id, [0, 9, 300, 309, 900, 909]) + _events(long.id, range(0, 70, 7))
                       + _events(player.id, [0, 40, 1000, 1040]))
    await pg_session.flush()
    for e in (await pg_session.execute(select(GhEvent).where(GhEvent.user_id == player.id))).scalars():
        e.name, e.value = "play_end", 2400
    await pg_session.commit()
    async with Client(pg_session) as c:
        ts, tl, tp, boss = [await _link(c, u) for u in (short, long, player, admin)]
        due = [(await c.http.get(f"{APP}/feedback/ask", headers=_bearer(t))).json()["due"] for t in (ts, tl, tp)]
        assert due == [False, True, True]
        for _ in range(2):
            assert (await c.http.post(f"{APP}/feedback/ask/seen", headers=_bearer(tl))).status_code == 204
        assert (await c.http.get(f"{APP}/feedback/ask", headers=_bearer(tl))).json()["due"] is False

        rate = f"{APP}/feedback/rating"
        assert (await c.http.post(rate, headers=_bearer(tl), json=CTX)).status_code == 422
        assert (await c.http.post(rate, headers=_bearer(tl), json={**CTX, "overall": 6})).status_code == 422
        assert (await c.http.post(rate, headers=_bearer(tl), json={**CTX, "overall": 5, "sound": 2})).status_code == 204
        assert (await c.http.post(rate, headers=_bearer(ts), json={**CTX, "overall": 4})).status_code == 204
        assert (await c.http.get(f"{APP}/feedback/ask", headers=_bearer(tp))).json()["due"] is True
        assert (await c.http.post(rate, headers=_bearer(tp), json={**CTX, "ease": 3})).status_code == 204
        assert (await c.http.get(f"{APP}/feedback/ask", headers=_bearer(tp))).json()["due"] is False
        assert (await c.http.get(f"{ADMIN}/ratings", headers=_bearer(boss))).json() == {
            "count": 3, "overall": 4.5, "ease": 3.0, "sound": 2.0}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_key_reads_and_replies_and_nothing_more(pg_session, ghapp, expo, monkeypatch):  # noqa: F811
    url, key = "/api/music/service/feedback", {"Authorization": f"Bearer {TOKEN}"}
    monkeypatch.setattr(settings, "MUSIC_INGEST_TOKEN", TOKEN)
    tester, admin = await _user(pg_session, "fb-read@t.dev"), await _user(pg_session, "fb-root@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        t, boss = await _link(c, tester), await _link(c, admin)
        await _profile(c, t, "lea")
        sent = await c.http.post(f"{APP}/feedback", headers=_bearer(t), json={**CTX, "kind": "bug", "body": "Écran noir"})
        fid = sent.json()["id"]
        for headers in ({}, {"Authorization": "Bearer faux"}, _bearer(t), _bearer(boss)):
            assert (await c.http.get(url, headers=headers)).status_code == 401
            assert (await c.http.get(f"{url}/{fid}/image", headers=headers)).status_code == 401

        r = await c.http.get(url, headers=key)
        item = r.json()["items"][0]
        assert (item["id"], item["handle"], item["body"]) == (fid, "lea", "Écran noir")
        assert "name" not in item and "fb-read" not in r.text
        assert (await c.http.get(url, headers=key, params={"status": "done"})).json()["items"] == []
        assert (await c.http.get(f"{url}/{fid}/image", headers=key)).status_code == 404
        png = BytesIO()
        Image.new("RGB", (20, 20)).save(png, "PNG")
        await c.http.put(f"{APP}/feedback/{fid}/image", headers=_bearer(t), files={"file": ("c.png", png.getvalue())})
        img = await c.http.get(f"{url}/{fid}/image", headers=key)
        assert img.status_code == 200 and img.headers["cache-control"] == "no-store"
        assert (await c.http.patch(f"{ADMIN}/{fid}", headers=key, json={"status": "done"})).status_code == 401

        await c.http.put(f"{APP}/push", headers=_bearer(t), json={"token": TOKEN_A, "lang": "en"})
        answer, text = f"{url}/{fid}/reply", {"body": "Fixed, try again"}
        assert (await c.http.post(answer, headers=_bearer(boss), json=text)).status_code == 401
        assert (await c.http.post(answer, headers=key, json={"body": " "})).status_code == 422
        assert (await c.http.post(f"{url}/999999/reply", headers=key, json=text)).status_code == 404
        r = await c.http.post(answer, headers=key, json={**text, "status": "done"})
        assert r.status_code == 200 and r.json()["status"] == "doing" and "name" not in r.json()
        assert [(m["team"], m["body"]) for m in r.json()["messages"]] == [(True, "Fixed, try again")]
        assert [(p["to"], p["body"]) for p in expo] == [(TOKEN_A, "Fixed, try again")]

        async def never(key):
            return False
        monkeypatch.setattr(agent.reply_limiter, "check", never)
        assert (await c.http.post(answer, headers=key, json=text)).status_code == 429

        monkeypatch.setattr(settings, "MUSIC_INGEST_TOKEN", None)
        assert (await c.http.get(url, headers=key)).status_code == 503
