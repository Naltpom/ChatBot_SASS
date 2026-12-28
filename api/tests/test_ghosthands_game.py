"""Classement du jeu de rythme de l'app Ghost Hands (src/ghosthands/game), sur la vraie base jetable."""
import pytest

from src.ghosthands.game import season
from src.ghosthands.game.models import GhSeasonScore
from src.models.music import MusicProGift
from src.services import music_service as ms

from helpers.ghosthands import APP, _post, _profile
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

async def _play(c, url, token, body, query=""):
    r = await c.http.post(f"{url}/runs{query}", headers=_bearer(token), json={"level": body["level"]})
    run = r.json()["run"] if r.status_code == 201 else "none"
    return await c.http.put(f"{url}{query}", headers=_bearer(token), json={**body, "run": run})


RAW = {"instrument": "batterie", "bpm": 120, "mesure": "4/4", "duree": 4.0, "notes": [
    {"t": 0.0, "d": 0.1, "p": 38, "v": 90, "main": "G", "element": "caisse_claire", "membre": "G"},
    {"t": 0.5, "d": 0.1, "p": 36, "v": 100, "main": "D", "element": "grosse_caisse", "membre": "pied_D"},
]}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_best_scores_ranked_by_handle(pg_session, ghapp):
    a, b, c_ = (await _user(pg_session, "g-a@t.dev"), await _user(pg_session, "g-b@t.dev"),
                await _user(pg_session, "g-c@t.dev"))
    s = await _sheet(pg_session, "game-1", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    hidden = await _sheet(pg_session, "game-2", published=False)
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb, tc = await _link(c, a), await _link(c, b), await _link(c, c_)
        await _profile(c, ta, "ana")
        await _profile(c, tb, "bob")
        url = f"{APP}/sheets/{s.id}/game"

        assert (await c.http.put(url, json={"level": "normal", "score": 10, "stars": 1, "run": "x"})).status_code == 401
        assert (await c.http.get(f"{APP}/sheets/{hidden.id}/game")).status_code == 404
        r = await _play(c, url, ta, {"level": "normal", "score": 1201, "stars": 3})
        assert r.status_code == 422
        assert (await _play(c, url, ta, {"level": "insane", "score": 1, "stars": 1})).status_code == 422

        await _play(c, url, ta, {"level": "normal", "score": 500, "stars": 2})
        await _play(c, url, ta, {"level": "normal", "score": 300, "stars": 1})
        await _play(c, url, tb, {"level": "normal", "score": 700, "stars": 3})
        r = await _play(c, url, tc, {"level": "normal", "score": 800, "stars": 3})
        assert r.json()["me"] == {"rank": None, "handle": None, "score": 800, "stars": None, "mine": True}

        board = (await c.http.get(url, headers=_bearer(ta))).json()
        assert [(e["rank"], e["handle"], e["score"], e["mine"]) for e in board["top"]] == [(1, "bob", 700, False), (2, "ana", 500, True)]
        assert board["me"]["rank"] == 2 and board["me"]["stars"] == 2
        anon = (await c.http.get(f"{url}?level=hard")).json()
        assert anon == {"level": "hard", "total": 0, "top": [], "around": [], "me": None}

        for level, score in (("slide", 400), ("slide3", 450), ("slide4", 500)):
            r = await _play(c, url, ta, {"level": level, "score": score, "stars": 3})
            assert (r.status_code, r.json()["level"], r.json()["me"]["score"]) == (200, level, score)
            assert (await c.http.get(f"{APP}/season?level={level}")).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_subscriber_modes_and_speedrun_ranked_by_time(pg_session, ghapp):
    free, sub_a, sub_b = (await _user(pg_session, "m-free@t.dev"), await _user(pg_session, "m-a@t.dev"),
                          await _user(pg_session, "m-b@t.dev"))
    pg_session.add_all([MusicProGift(user_id=sub_a.id, plan="player"), MusicProGift(user_id=sub_b.id, plan="creator")])
    s = await _sheet(pg_session, "game-3", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    await pg_session.commit()
    async with Client(pg_session) as c:
        tf, ta, tb = await _link(c, free), await _link(c, sub_a), await _link(c, sub_b)
        await _profile(c, ta, "speedy")
        await _profile(c, tb, "slowpoke")
        url = f"{APP}/sheets/{s.id}/game"
        r = await c.http.post(f"{url}/runs", headers=_bearer(tf), json={"level": "deathmatch"})
        assert r.status_code == 403 and r.json()["detail"] == "subscription_required"
        for level in ("slide_death", "slide_speed"):
            r = await c.http.post(f"{url}/runs", headers=_bearer(tf), json={"level": level})
            assert r.status_code == 403 and r.json()["detail"] == "subscription_required"
            assert (await _play(c, url, ta, {"level": level, "score": 900, "stars": 1})).status_code == 200
        r = await _play(c, url, ta, {"level": "slide_speed", "score": 700, "stars": 1})
        assert r.json()["me"]["score"] == 700
        r = await _play(c, url, tf, {"level": "deathmatch", "score": 100, "stars": 1})
        assert r.status_code == 422 and r.json()["detail"] == "invalid_run"
        assert (await _play(c, url, tf, {"level": "hard", "score": 100, "stars": 1})).status_code == 200
        assert (await _play(c, url, ta, {"level": "speedrun", "score": 10, "stars": 3})).status_code == 422
        await _play(c, url, ta, {"level": "speedrun", "score": 3000, "stars": 3})
        await _play(c, url, ta, {"level": "speedrun", "score": 5000, "stars": 1})
        await _play(c, url, tb, {"level": "speedrun", "score": 4000, "stars": 2})
        board = (await c.http.get(f"{url}?level=speedrun")).json()
        assert [(e["handle"], e["score"]) for e in board["top"]] == [("speedy", 3000), ("slowpoke", 4000)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_board_shows_top_ten_then_neighbours(pg_session, ghapp):
    users = [await _user(pg_session, f"n{i}@t.dev") for i in range(16)]
    s = await _sheet(pg_session, "game-4", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    await pg_session.commit()
    async with Client(pg_session) as c:
        url = f"{APP}/sheets/{s.id}/game"
        tokens = []
        for i, u in enumerate(users):
            t = await _link(c, u)
            await _profile(c, t, f"p{i:02d}")
            await _play(c, url, t, {"level": "normal", "score": 1000 - i * 10, "stars": 1})
            tokens.append(t)
        board = (await c.http.get(url, headers=_bearer(tokens[14]))).json()
        assert board["total"] == 16
        assert [e["rank"] for e in board["top"]] == list(range(1, 11))
        assert [(e["rank"], e["mine"]) for e in board["around"]] == [(12, False), (13, False), (14, False), (15, True), (16, False)]
        assert (await c.http.get(url, headers=_bearer(tokens[11]))).json()["around"][0]["rank"] == 11
        assert (await c.http.get(url, headers=_bearer(tokens[3]))).json()["around"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_runs_count_the_free_hard_trial_and_guard_scores(pg_session, ghapp):
    free = await _user(pg_session, "r-free@t.dev")
    s = await _sheet(pg_session, "game-5", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, free)
        url = f"{APP}/sheets/{s.id}/game"
        assert (await c.http.get(url, headers=_bearer(t))).json()["hard_trial_left"] is True
        runs = f"{url}/runs"
        assert (await c.http.post(runs, json={"level": "normal"})).status_code == 401
        run = (await c.http.post(runs, headers=_bearer(t), json={"level": "hard"})).json()["run"]
        r = await c.http.post(runs, headers=_bearer(t), json={"level": "hard"})
        assert r.status_code == 403 and r.json()["detail"] == "hard_trial_used"
        assert (await c.http.get(url, headers=_bearer(t))).json()["hard_trial_left"] is False
        slide = f"{url}?level=slide"
        assert (await c.http.get(slide, headers=_bearer(t))).json()["hard_trial_left"] is True
        assert (await c.http.post(runs, headers=_bearer(t), json={"level": "slide4"})).status_code == 201
        assert (await c.http.post(runs, headers=_bearer(t), json={"level": "slide4"})).json()["detail"] == "hard_trial_used"
        assert (await c.http.get(slide, headers=_bearer(t))).json()["hard_trial_left"] is False
        other = (await c.http.post(runs, headers=_bearer(t), json={"level": "normal"})).json()["run"]
        wrong = await _play(c, url, t, {"level": "hard", "score": 100, "stars": 1, "run": other})
        assert wrong.status_code == 422 and wrong.json()["detail"] == "invalid_run"
        body = {"level": "hard", "score": 100, "stars": 1, "run": run}
        assert (await c.http.put(url, headers=_bearer(t), json=body)).status_code == 200
        assert (await c.http.put(url, headers=_bearer(t), json=body)).status_code == 422


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_score_cannot_exceed_the_notes_reached_since_the_start(pg_session, ghapp):
    u = await _user(pg_session, "r-long@t.dev")
    pg_session.add(MusicProGift(user_id=u.id, plan="player"))
    s = await _sheet(pg_session, "game-6", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, {**RAW, "duree": 61.0, "notes": [RAW["notes"][0], {**RAW["notes"][1], "t": 60.0}]})
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, u)
        url = f"{APP}/sheets/{s.id}/game"
        assert (await _play(c, url, t, {"level": "normal", "score": 1200, "stars": 3})).status_code == 422
        assert (await _play(c, url, t, {"level": "normal", "score": 600, "stars": 3})).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_challenges_between_friends_and_beaten_alert(pg_session, ghapp, monkeypatch):
    import json

    import httpx

    from src.ghosthands.notify import service as notify

    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        batch = json.loads(request.content)
        sent.extend(batch)
        return httpx.Response(200, json={"data": [{"status": "ok"} for _ in batch]})

    monkeypatch.setattr(notify, "_transport", httpx.MockTransport(handler))
    a, b, z = (await _user(pg_session, "ch-a@t.dev"), await _user(pg_session, "ch-b@t.dev"),
               await _user(pg_session, "ch-z@t.dev"))
    s = await _sheet(pg_session, "game-ch", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb, tz = await _link(c, a), await _link(c, b), await _link(c, z)
        await _profile(c, ta, "ana")
        await _profile(c, tb, "bob")
        await _profile(c, tz, "zed")
        await c.http.put(f"{APP}/friends/bob", headers=_bearer(ta))
        await c.http.put(f"{APP}/friends/ana", headers=_bearer(tb))
        await c.http.put(f"{APP}/push", headers=_bearer(ta), json={"token": "ExponentPushToken[a]"})
        await c.http.put(f"{APP}/push", headers=_bearer(tb), json={"token": "ExponentPushToken[b]"})
        url = f"{APP}/sheets/{s.id}/game"
        body = {"handle": "bob", "sheet_id": s.id, "level": "normal"}

        assert (await c.http.post(f"{APP}/challenges", headers=_bearer(ta), json=body)).status_code == 409
        await _play(c, url, ta, {"level": "normal", "score": 600, "stars": 2})
        assert (await c.http.post(f"{APP}/challenges", headers=_bearer(tz), json=body)).status_code == 403
        r = await c.http.post(f"{APP}/challenges", headers=_bearer(ta), json=body)
        assert r.status_code == 201 and r.json()["score"] == 600
        assert sent[-1]["to"] == "ExponentPushToken[b]" and sent[-1]["title"] == "Challenge from @ana"
        assert sent[-1]["data"] == {"url": f"/game/{s.id}?level=normal"}

        mine = (await c.http.get(f"{APP}/challenges", headers=_bearer(tb))).json()["items"]
        assert [(x["from"], x["score"], x["beaten"]) for x in mine] == [("ana", 600, False)]
        await _play(c, url, tb, {"level": "normal", "score": 500, "stars": 1})
        assert len(sent) == 1
        await _play(c, url, tb, {"level": "normal", "score": 700, "stars": 3})
        assert (await c.http.get(f"{APP}/challenges", headers=_bearer(tb))).json()["items"][0]["beaten"] is True
        assert sent[-1]["to"] == "ExponentPushToken[a]" and sent[-1]["body"] == "@bob just beat your score. Take it back."
        await _play(c, url, tb, {"level": "normal", "score": 800, "stars": 3})
        assert len(sent) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_community_posts_have_their_own_leaderboard_and_challenges(pg_session, ghapp):
    a, b = await _user(pg_session, "cp-a@t.dev"), await _user(pg_session, "cp-b@t.dev")
    post = await _post(pg_session, a, title="Mon groove")
    s = await _sheet(pg_session, "game-cp", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        await _profile(c, ta, "ana")
        await _profile(c, tb, "bob")
        url = f"{APP}/community/{post.id}/game"
        assert (await c.http.get(f"{APP}/community/999999/game")).status_code == 404
        assert (await _play(c, url, tb, {"level": "normal", "score": 1300, "stars": 3})).status_code == 422
        assert (await _play(c, url, tb, {"level": "normal", "score": 900, "stars": 3})).status_code == 200
        await _play(c, url, ta, {"level": "normal", "score": 700, "stars": 2})
        sheet_run = (await c.http.post(f"{APP}/sheets/{s.id}/game/runs", headers=_bearer(tb), json={"level": "normal"})).json()["run"]
        r = await c.http.put(url, headers=_bearer(tb), json={"level": "normal", "score": 100, "stars": 1, "run": sheet_run})
        assert r.status_code == 422 and r.json()["detail"] == "invalid_run"

        board = (await c.http.get(url, headers=_bearer(ta))).json()
        assert [(e["handle"], e["score"]) for e in board["top"]] == [("bob", 900), ("ana", 700)]
        assert (await c.http.get(f"{APP}/sheets/{s.id}/game")).json()["total"] == 0

        await c.http.put(f"{APP}/friends/bob", headers=_bearer(ta))
        await c.http.put(f"{APP}/friends/ana", headers=_bearer(tb))
        body = {"handle": "ana", "post_id": post.id, "level": "normal"}
        assert (await c.http.post(f"{APP}/challenges", headers=_bearer(tb), json={**body, "sheet_id": s.id})).status_code == 422
        assert (await c.http.post(f"{APP}/challenges", headers=_bearer(tb), json=body)).status_code == 201
        items = (await c.http.get(f"{APP}/challenges", headers=_bearer(ta))).json()["items"]
        assert [(x["post_id"], x["sheet_id"], x["title"], x["score"]) for x in items] == [(post.id, None, "Mon groove", 900)]
        await _play(c, url, ta, {"level": "normal", "score": 1000, "stars": 3})
        assert (await c.http.get(f"{APP}/challenges", headers=_bearer(ta))).json()["items"][0]["beaten"] is True


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_season_sums_the_month_stars_and_badges_last_month_top(pg_session, ghapp):
    a, b, z = await _user(pg_session, "se-a@t.dev"), await _user(pg_session, "se-b@t.dev"), await _user(pg_session, "se-z@t.dev")
    s = await _sheet(pg_session, "season-1", instrument="batterie")
    s.has_notes = ms.save_notes(s.id, RAW)
    pg_session.add(GhSeasonScore(user_id=b.id, month=season.previous(season.month_of()), song="s1", level="easy", stars=3))
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb, tz = await _link(c, a), await _link(c, b), await _link(c, z)
        await _profile(c, ta, "sea")
        await _profile(c, tb, "seb")
        await _profile(c, tz, "sez")
        url = f"{APP}/sheets/{s.id}/game"
        await _play(c, url, ta, {"level": "normal", "score": 500, "stars": 2})
        await _play(c, url, ta, {"level": "normal", "score": 100, "stars": 1})
        await _play(c, url, ta, {"level": "easy", "score": 100, "stars": 1})
        await _play(c, url, tb, {"level": "normal", "score": 600, "stars": 3})
        await _play(c, url, tz, {"level": "normal", "score": 0, "stars": 3})

        board = (await c.http.get(f"{APP}/season?level=normal", headers=_bearer(ta))).json()
        assert [(e["rank"], e["handle"], e["stars"]) for e in board["top"]] == [(1, "seb", 3), (2, "sea", 2)]
        assert board["me"]["rank"] == 2 and board["month"] == season.month_of().isoformat()[:7]
        easy = (await c.http.get(f"{APP}/season?level=easy")).json()
        assert [(e["handle"], e["stars"]) for e in easy["top"]] == [("sea", 1)] and easy["me"] is None
        assert (await c.http.get(f"{APP}/users/seb")).json()["season_badge"] == {
            "month": season.previous(season.month_of()).isoformat()[:7], "rank": 1, "level": "easy"}
        assert (await c.http.get(f"{APP}/users/sea")).json()["season_badge"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_each_track_of_a_post_has_its_own_leaderboard(pg_session, ghapp):
    a = await _user(pg_session, "trk-a@t.dev")
    post = await _post(pg_session, a, title="Orchestre")
    post.snapshot = {**post.snapshot, "tracks": [{"instrument": "piano", "sound": None, "notes": [[0, 60, 90]]}]}
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta = await _link(c, a)
        await _profile(c, ta, "ana")
        url = f"{APP}/community/{post.id}/game"
        assert (await c.http.get(f"{url}?track=2")).status_code == 404
        assert (await c.http.get(f"{url}?track=9")).status_code == 422
        assert (await _play(c, url, ta, {"level": "normal", "score": 500, "stars": 2})).status_code == 200
        main_run = (await c.http.post(f"{url}/runs", headers=_bearer(ta), json={"level": "normal"})).json()["run"]
        r = await c.http.put(f"{url}?track=1", headers=_bearer(ta), json={"level": "normal", "score": 100, "stars": 1,
                                                                            "run": main_run})
        assert r.status_code == 422 and r.json()["detail"] == "invalid_run"
        assert (await _play(c, url, ta, {"level": "normal", "score": 300, "stars": 1}, "?track=1")).status_code == 200
        assert [e["score"] for e in (await c.http.get(url)).json()["top"]] == [500]
        assert [e["score"] for e in (await c.http.get(f"{url}?track=1")).json()["top"]] == [300]
