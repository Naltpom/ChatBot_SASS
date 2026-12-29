"""Feed de l'app Ghost Hands (src/ghosthands/feed) : classement sans base, puis onglets, likes et commentaires du
catalogue, gestes et fond des morceaux sur la vraie base jetable."""
import json
import random
from datetime import datetime, timedelta
from io import BytesIO

import pytest
from PIL import Image

from src.ghosthands.backdrops import service as backdrops
from src.ghosthands.feed import rank, service as feed
from sqlalchemy import select

from src.ghosthands.social.moderation import service as moderation
from src.models.music import MusicCompositionSubmission as Sub, MusicProGift
from src.services import music_compositions as mc
from src.services import music_service as ms

from helpers.ghosthands import APP, _post, _profile
from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

NOW = datetime(2026, 12, 19, 12)


def _card(key, instrument="piano", author=None, piece=None, style=None, **kw):
    c = rank.Card(key=key, instrument=instrument, level=2, bpm=100, density=3.0, composer=None, piece=piece,
                  style=style, author_id=author, created_at=None, **kw)
    c.traits = rank.traits_of(c)
    return c


def test_taste_learns_from_gestures_and_fades():
    cards = {"s1": _card("s1", "piano"), "s2": _card("s2", "batterie")}
    traits = {k: c.traits for k, c in cards.items()}
    events = [rank.Event("s1", "battle", 0, NOW), rank.Event("s2", "view", 500, NOW)]
    prefs = rank.taste(events, traits, NOW)
    assert prefs["i:piano"] == rank.WEIGHTS["battle"] and prefs["i:batterie"] == rank.WEIGHTS["skip"]
    old = rank.taste([rank.Event("s1", "like", 0, NOW - timedelta(days=rank.HALF_LIFE_DAYS))], traits, NOW)
    assert old["i:piano"] == pytest.approx(rank.WEIGHTS["like"] / 2)
    stale_search = rank.taste([rank.Event("s1", "search", 0, NOW - timedelta(days=rank.SEARCH_DAYS + 1))], traits, NOW)
    assert "i:piano" not in stale_search
    assert rank.taste([], traits, NOW, seed=["i:violon"]) == {"i:violon": rank.SEED_WEIGHT}


def test_onboarding_instruments_are_a_clean_list():
    assert feed.parse_instruments("piano,violon,piano,,BAD,x") == ["piano", "violon"]
    assert feed.parse_instruments(None) == []
    assert len(feed.parse_instruments(",".join(f"i{chr(97 + n)}" for n in range(20)))) == feed.MAX_SEED_INSTRUMENTS


def test_score_prefers_taste_and_sinks_seen_cards():
    cards = [_card("s1", "piano"), _card("s2", "batterie"), _card("s3", "piano")]
    prefs = {"i:piano": 20.0, "i:batterie": -5.0}
    rank.score_all(cards, prefs, NOW, seen={"s3"}, loved=set())
    s1, s2, s3 = cards
    assert s1.score > s2.score and s1.score > s3.score
    rank.score_all(cards, prefs, NOW, seen={"s3"}, loved={"s3"})
    assert cards[2].score == pytest.approx(cards[0].score)


def test_creator_posts_get_a_small_boost():
    plain, boosted = _card("p1"), _card("p2", creator=True)
    rank.score_all([plain, boosted], {}, NOW, set(), set())
    assert boosted.score == pytest.approx(plain.score + rank.CREATOR_BOOST)


def test_select_explores_and_never_repeats_an_author_in_a_row():
    cards = [_card(f"p{i}", "piano", author=1 if i % 2 else 2) for i in range(20)]
    cards += [_card(f"s{i}", "guitare", author=None) for i in range(5)]
    prefs = {"i:piano": 10.0}
    rank.score_all(cards, prefs, NOW, set(), set())
    picked = rank.select(cards, prefs, n_events=100, rng=random.Random(1))
    assert len(picked) == rank.PAGE
    assert sum(c.instrument == "guitare" for c in picked) == rank.EXPLORE
    assert all(a.author_id != b.author_id for a, b in zip(picked, picked[1:]))
    newcomer = rank.select(cards, prefs, n_events=0, rng=random.Random(1))
    assert sum(c.instrument == "guitare" for c in newcomer) == rank.EXPLORE_NEW


def test_rhythm_buckets():
    assert [rank.tempo_bucket(b) for b in (70, 110, 160, None)] == ["slow", "mid", "fast", None]
    assert [rank.density_bucket(d) for d in (1.0, 4.0, 9.0)] == ["calm", "busy", "dense"]


def _png(w=300, h=600):
    out = BytesIO()
    Image.new("RGB", (w, h), (40, 90, 200)).save(out, "PNG")
    return out.getvalue()


async def _published(db, ref, **kw):
    s = await _sheet(db, ref, **kw)
    s.has_notes = True
    path = ms.notes_path(s.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"bpm": 120, "duration": 10.0, "notes": [[i * 0.5, 0.2, 60, 90, 1, 1] for i in range(20)]}))
    return s


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_feed_mixes_catalog_and_posts_with_likes_comments_and_tabs(pg_session, ghapp):
    me, other, friend = (await _user(pg_session, "feed-me@t.dev"), await _user(pg_session, "feed-o@t.dev"),
                         await _user(pg_session, "feed-f@t.dev"))
    s1 = await _published(pg_session, "feed-1", piece="Swan Lake")
    s2 = await _published(pg_session, "feed-2", piece="Für Elise", instrument="piano")
    hidden = await _sheet(pg_session, "feed-3", published=False)
    p = await _post(pg_session, other, "Groove")
    mine = await _post(pg_session, me, "Mine")
    fp = await _post(pg_session, friend, "Friend song")
    await pg_session.commit()
    async with Client(pg_session) as c:
        tm, to, tf = await _link(c, me), await _link(c, other), await _link(c, friend)
        await _profile(c, tm, "mefeed")
        await _profile(c, to, "otherfeed")
        await _profile(c, tf, "friendfeed")
        h = _bearer(tm)
        assert (await c.http.put(f"{APP}/friends/friendfeed", headers=h)).status_code in (200, 204)
        assert (await c.http.put(f"{APP}/friends/mefeed", headers=_bearer(tf))).status_code in (200, 204)

        out = (await c.http.get(f"{APP}/feed", params={"install_id": "install-feed-1"})).json()
        keys = {i["key"] for i in out["items"]}
        assert {f"s{s1.id}", f"s{s2.id}", f"p{p.id}"} <= keys and f"s{hidden.id}" not in keys
        sheet = next(i for i in out["items"] if i["key"] == f"s{s1.id}")
        assert sheet["author"]["official"] and sheet["bpm"] == 120 and sheet["kind"] == "sheet"
        assert f"p{mine.id}" not in {i["key"] for i in (await c.http.get(f"{APP}/feed", headers=h)).json()["items"]}

        assert (await c.http.put(f"{APP}/sheets/{s1.id}/like")).status_code == 401
        assert (await c.http.put(f"{APP}/sheets/{s1.id}/like", headers=h)).json() == {"likes": 1, "liked": True}
        assert (await c.http.put(f"{APP}/sheets/{s1.id}/like", headers=h)).json() == {"likes": 1, "liked": True}
        await c.http.put(f"{APP}/sheets/{s1.id}/like", headers=_bearer(tf))
        assert (await c.http.put(f"{APP}/sheets/{hidden.id}/like", headers=h)).status_code == 404
        likers = (await c.http.get(f"{APP}/feed/s{s1.id}/likers", headers=h)).json()
        assert [x["handle"] for x in likers["items"]] == ["friendfeed", "mefeed"] and likers["items"][0]["friend"]
        assert (await c.http.get(f"{APP}/feed/x1/likers")).status_code == 422

        r = await c.http.post(f"{APP}/sheets/{s1.id}/comments", headers=h, json={"body": "  Superbe  "})
        assert r.status_code == 201 and r.json()["body"] == "Superbe"
        listed = (await c.http.get(f"{APP}/sheets/{s1.id}/comments")).json()["items"]
        assert [x["body"] for x in listed] == ["Superbe"]
        assert (await c.http.delete(f"{APP}/comments/{listed[0]['id']}", headers=_bearer(to))).status_code == 404

        top = (await c.http.get(f"{APP}/feed", params={"tab": "top"}, headers=h)).json()["items"]
        assert top[0]["key"] == f"s{s1.id}" and top[0]["likes_today"] == 2 and top[0]["comments"] == 1
        friends = (await c.http.get(f"{APP}/feed", params={"tab": "friends"}, headers=h)).json()["items"]
        assert [i["key"] for i in friends] == [f"p{fp.id}"]
        assert (await c.http.get(f"{APP}/feed", params={"tab": "friends"})).json()["items"] == []

        ev = {"install_id": "install-feed-1", "events": [{"item": f"s{s2.id}", "action": "nope"},
                                                         {"item": f"p{p.id}", "action": "view", "ms": 900}]}
        assert (await c.http.post(f"{APP}/feed/events", headers=h, json=ev)).status_code == 204
        bad = {"install_id": "install-feed-1", "events": [{"item": "z1", "action": "view"}]}
        assert (await c.http.post(f"{APP}/feed/events", json=bad)).status_code == 422
        after = {i["key"] for i in (await c.http.get(f"{APP}/feed", headers=h)).json()["items"]}
        assert f"s{s2.id}" not in after
        skipped = (await c.http.get(f"{APP}/feed", headers=h, params={"skip": f"s{s1.id},bad"})).json()["items"]
        assert f"s{s1.id}" not in {i["key"] for i in skipped}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_background_follows_the_post_and_is_hidden_with_the_image(pg_session, ghapp):
    a = await _user(pg_session, "bg-a@t.dev")
    pg_session.add(MusicProGift(user_id=a.id, plan="creator"))
    await pg_session.commit()
    song = {"title": "Bg", "bpm": 90, "beats_per_bar": 4, "steps_per_beat": 4, "bars": 2, "instrument": "piano",
            "notes": [[0, 60, 90], [8, 64, 90]]}
    async with Client(pg_session) as c:
        t = await _link(c, a)
        await _profile(c, t, "bgmaker")
        cid = (await c.http.post(f"{APP}/compositions", headers=_bearer(t), json=song)).json()["id"]
        url = f"{APP}/compositions/{cid}/background"
        bg = (await c.http.put(url, headers=_bearer(t), files={"file": ("x.png", _png(), "image/png")})).json()["background"]
        name = bg.rsplit("/", 1)[-1]
        with Image.open(BytesIO((await c.http.get(bg)).content)) as im:
            assert im.size == (720, 1280)
        assert (await c.http.get(f"{APP}/compositions/{cid}", headers=_bearer(t))).json()["background"] == bg
        r = await c.http.put(f"{APP}/compositions/{cid}/submission", headers=_bearer(t),
                             json={"terms": mc.CONSENT_TERMS, "credit_name": "A", "consent": True})
        assert r.status_code == 200, r.text
        sub = (await pg_session.execute(select(Sub).where(Sub.composition_id == cid))).scalar_one()
        sid = sub.id
        assert (await c.http.get(f"{APP}/community/{sid}")).json()["background"] == bg
        moderation.hide("image", sub)
        assert moderation.is_hidden("image", sub)
        moderation.unhide("image", sub, {"background": name})
        assert sub.snapshot["background"] == name
        assert (await c.http.delete(url, headers=_bearer(t))).json() == {"background": None}


def test_feed_look_keeps_old_photos_and_ignores_unknown_decors():
    assert backdrops.feed_look({"background": "x.jpg"}) == ("photo", None)
    assert backdrops.feed_look({}) == ("ride", None)
    assert backdrops.feed_look({"backdrop": "auto", "background": "x.jpg"}) == ("ride", None)
    assert backdrops.feed_look({"backdrop": "photo"}) == ("ride", None)
    assert backdrops.feed_look({"backdrop": "basic"}) == ("basic", None)
    assert backdrops.feed_look({"backdrop": "neon"}) == ("ride", "neon")
    assert backdrops.feed_look({"backdrop": "moon"}) == ("ride", None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_only_a_creator_picks_the_feed_backdrop_and_it_stays_on_the_post(pg_session, ghapp):
    a = await _user(pg_session, "look-a@t.dev")
    b = await _user(pg_session, "look-b@t.dev")
    gift = MusicProGift(user_id=a.id, plan="creator")
    pg_session.add(gift)
    await pg_session.commit()
    song = {"title": "Look", "bpm": 90, "beats_per_bar": 4, "steps_per_beat": 4, "bars": 2, "instrument": "piano",
            "notes": [[0, 60, 90], [8, 64, 90]]}
    send = {"terms": mc.CONSENT_TERMS, "credit_name": "A", "consent": True}
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        await _profile(c, ta, "lookmaker")
        await _profile(c, tb, "lookfree")
        ca = (await c.http.post(f"{APP}/compositions", headers=_bearer(ta), json=song)).json()["id"]
        cb = (await c.http.post(f"{APP}/compositions", headers=_bearer(tb), json=song)).json()["id"]
        r = await c.http.put(f"{APP}/compositions/{cb}/backdrop", headers=_bearer(tb), json={"backdrop": "neon"})
        assert r.status_code == 403 and r.json()["detail"] == "pro_required"
        r = await c.http.put(f"{APP}/compositions/{ca}/backdrop", headers=_bearer(ta), json={"backdrop": "moon"})
        assert r.status_code == 422
        r = await c.http.put(f"{APP}/compositions/{ca}/backdrop", headers=_bearer(ta), json={"backdrop": "neon"})
        assert r.json() == {"backdrop": "neon"}
        assert (await c.http.get(f"{APP}/compositions/{ca}", headers=_bearer(ta))).json()["backdrop"] == "neon"
        for cid, t in ((ca, ta), (cb, tb)):
            r = await c.http.put(f"{APP}/compositions/{cid}/submission", headers=_bearer(t), json=send)
            assert r.status_code == 200, r.text
        await pg_session.delete(gift)
        await pg_session.commit()
        subs = {s.composition_id: s for s in (await pg_session.execute(select(Sub).where(Sub.composition_id.in_([ca, cb])))).scalars()}
        assert backdrops.feed_look(subs[ca].snapshot) == ("ride", "neon")
        assert subs[cb].snapshot["backdrop"] == "auto"
