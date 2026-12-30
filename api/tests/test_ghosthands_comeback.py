"""Relances des comptes inactifs de l'app Ghost Hands ; la base est réelle et jetable, Expo est simulé."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, update

from helpers.expo import TOKEN_A, TOKEN_B, expo  # noqa: F401  (fixture)
from helpers.ghosthands import APP
from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)
from src.ghosthands.notify import comeback, reminders, service as notify, texts
from src.ghosthands.notify.models import GhComeback
from src.ghosthands.progress.models import GhPracticeDay
from src.ghosthands.release.models import GhRelease
from src.ghosthands.telemetry.models import GhEvent
from src.models.music import MusicAppDevice
from src.services.rate_limit import SingleUseTokens

NOON = datetime(2026, 12, 19, 11, 10)   # midi passé, à l'heure de Paris
DAY = timedelta(days=1)


@pytest.fixture(autouse=True)
def _fresh_limits(monkeypatch):
    monkeypatch.setattr(notify, "_told", SingleUseTokens("rl:ghpushtold-test:", 3600))
    monkeypatch.setattr(notify, "_once", SingleUseTokens("rl:ghpush-test:", 3600))


def _sent_days(idle_at_start: int, days: int) -> list[int]:
    """Jours d'inactivité auxquels partent les relances d'un compte vu une seule fois."""
    seen, sent, out = NOON - idle_at_start * DAY, None, []
    for d in range(days):
        now = NOON + d * DAY
        if comeback.is_due(now, seen, sent):
            sent = now
            out.append(idle_at_start + d)
    return out


def test_steps_then_every_month():
    assert _sent_days(0, 125) == [3, 7, 14, 30, 60, 90, 120]


def test_long_idle_account_gets_one_message_then_the_usual_pace():
    assert _sent_days(45, 50) == [45, 60, 90]
    assert _sent_days(13, 20) == [13, 16, 30]


def test_coming_back_restarts_the_steps():
    sent = NOON
    assert not comeback.is_due(NOON + 3 * DAY, NOON + DAY, sent)
    assert comeback.is_due(NOON + 4 * DAY, NOON + DAY, sent)


def test_how_to_update():
    latest = {"android": 31, "ios": 10}
    assert comeback.how_to_update("android", "0.2.0+31", latest) is None
    assert comeback.how_to_update("android", "0.2.0+30", latest) == "window"
    assert comeback.how_to_update("android", "0.1.0+22", latest) == "android"
    assert comeback.how_to_update("ios", "0.1.0+10", latest) == "ios"
    assert comeback.how_to_update("ios", "0.2.0+13", latest) is None
    assert comeback.how_to_update("ios", None, latest) == "ios"
    assert comeback.how_to_update(None, None, latest) is None


def test_every_text_exists_in_both_languages_and_changes_each_time():
    for how in (None, *texts.HOW):
        pool = texts.COMEBACK_UPDATE if how else texts.COMEBACK
        for lang in ("en", "fr"):
            out = [texts.comeback(i, lang, how) for i in range(len(pool))]
            assert len(set(out)) == len(pool) and not any("{" in t + b for t, b in out)
        assert texts.comeback(len(pool), "en", how) == texts.comeback(0, "en", how)


async def _phone(db, c, email, token, idle, version="0.2.0+31", offset=60, lang="en"):
    u = await _user(db, email)
    await db.commit()
    t = await _link(c, u)
    r = await c.http.put(f"{APP}/push", headers=_bearer(t), json={"token": token, "lang": lang, "utc_offset": offset})
    assert r.status_code == 204
    await db.execute(update(MusicAppDevice).where(MusicAppDevice.user_id == u.id).values(last_used_at=NOON - idle * DAY))
    if version:
        db.add(GhEvent(install_id=f"install-{u.id}", user_id=u.id, name="app_open", platform="android",
                       app_version=version, at=NOON - idle * DAY))
    await db.commit()
    return u, t


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_one_message_at_noon_and_never_twice(pg_session, ghapp, expo):
    async with Client(pg_session) as c:
        pg_session.add(GhRelease(platform="android", build=31, version="0.2.0"))
        a, _ = await _phone(pg_session, c, "cb-a@t.dev", TOKEN_A, 40, lang="fr")
        await _phone(pg_session, c, "cb-b@t.dev", TOKEN_B, 2)
    assert await comeback.tick(pg_session, NOON - timedelta(hours=1)) == 0
    assert await comeback.tick(pg_session, NOON) == 1
    title, body = texts.COMEBACK[0]["fr"]
    assert expo == [{"to": TOKEN_A, "title": title, "body": body, "sound": "default", "data": {"url": "/"}}]
    assert await comeback.tick(pg_session, NOON + timedelta(minutes=15)) == 0
    assert await comeback.tick(pg_session, NOON + DAY) == 1 and expo[-1]["to"] == TOKEN_B
    assert await comeback.tick(pg_session, NOON + 20 * DAY) == 2
    assert {m["title"] for m in expo[-2:]} == {texts.COMEBACK[1]["fr"][0], texts.COMEBACK[1]["en"][0]}
    assert await pg_session.scalar(select(GhComeback.total).where(GhComeback.user_id == a.id)) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_old_builds_are_told_how_to_update(pg_session, ghapp, expo):
    async with Client(pg_session) as c:
        pg_session.add(GhRelease(platform="android", build=31, version="0.2.0"))
        await _phone(pg_session, c, "cu-a@t.dev", TOKEN_A, 5, version=None)
        await _phone(pg_session, c, "cu-b@t.dev", TOKEN_B, 5, version="0.2.0+29")
    assert await comeback.tick(pg_session, NOON) == 2
    assert {m["to"]: m["body"].split(". ", 1)[1] for m in expo} == {
        TOKEN_A: texts.HOW["android"]["en"], TOKEN_B: texts.HOW["window"]["en"]}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_not_on_top_of_another_notification(pg_session, ghapp, expo):
    async with Client(pg_session) as c:
        a, _ = await _phone(pg_session, c, "cq-a@t.dev", TOKEN_A, 5)
        await _phone(pg_session, c, "cq-b@t.dev", TOKEN_B, 5)
    await notify.notify(pg_session, None, a.id, "referral_welcome", {}, "/me")
    assert await comeback.tick(pg_session, NOON) == 1 and expo[-1]["to"] == TOKEN_B


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_song_of_the_day_leaves_the_place_to_a_comeback(pg_session, ghapp, expo):
    """Los Angeles : midi tombe trois heures après l'élection de 18 h à Paris."""
    election = datetime(2026, 12, 19, 17, 0)
    async with Client(pg_session) as c:
        a, _ = await _phone(pg_session, c, "cs-a@t.dev", TOKEN_A, 5, offset=-480)
        b, _ = await _phone(pg_session, c, "cs-b@t.dev", TOKEN_B, 5, offset=60)
    assert await comeback.reserved(pg_session, election) == {a.id}
    assert await notify.broadcast(pg_session, "songday", {"title": "Bolero"}, "/community/1", exclude={a.id}) == 1
    assert expo[-1]["to"] == TOKEN_B
    assert await comeback.tick(pg_session, election + timedelta(hours=3)) == 1 and expo[-1]["to"] == TOKEN_A
    assert await comeback.reserved(pg_session, election + timedelta(hours=4)) == {a.id}
    assert await comeback.tick(pg_session, NOON + DAY) == 1 and expo[-1]["to"] == TOKEN_B


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_streak_reminder_skips_an_account_just_relaunched(pg_session, ghapp, expo):
    evening = NOON + timedelta(hours=7)
    async with Client(pg_session) as c:
        u, _ = await _phone(pg_session, c, "ct-a@t.dev", TOKEN_A, 0)
    for i in (1, 2):
        pg_session.add(GhPracticeDay(user_id=u.id, day=(evening - i * DAY).date(), seconds=120))
    pg_session.add(GhComeback(user_id=u.id, sent_at=NOON))
    await pg_session.commit()
    assert await reminders.tick(pg_session, evening) == 0 and expo == []
    await pg_session.execute(update(GhComeback).values(sent_at=NOON - DAY))
    assert await reminders.tick(pg_session, evening) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_purged_version_is_not_called_old(pg_session, ghapp, expo):
    async with Client(pg_session) as c:
        await _phone(pg_session, c, "cv-a@t.dev", TOKEN_A, 95, version=None)
    assert await comeback.tick(pg_session, NOON) == 1 and expo[-1]["title"] == texts.COMEBACK[0]["en"][0]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_can_be_turned_off(pg_session, ghapp, expo):
    async with Client(pg_session) as c:
        u, t = await _phone(pg_session, c, "co-a@t.dev", TOKEN_A, 5)
        r = await c.http.put(f"{APP}/notifications", headers=_bearer(t), json={"comeback": False})
        assert r.json()["kinds"]["comeback"] is False
    await pg_session.execute(update(MusicAppDevice).where(MusicAppDevice.user_id == u.id).values(last_used_at=NOON - 5 * DAY))
    await pg_session.commit()
    assert await comeback.tick(pg_session, NOON) == 0 and expo == []
    await notify.save_prefs(pg_session, u.id, {"comeback": True})
    assert await comeback.tick(pg_session, NOON) == 1
