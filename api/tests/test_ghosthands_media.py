"""Écoute, image et niveau des morceaux de l'app Ghost Hands (src/ghosthands/catalog, src/ghosthands/images)."""
from datetime import datetime, timedelta
from io import BytesIO

import pytest
from PIL import Image

from src.ghosthands.catalog import difficulty
from src.ghosthands.catalog.service import clean_videos
from src.ghosthands.catalog import today
from src.models.music import MusicProGift
from src.services import music_compositions as mc
from src.services import music_service as ms

from helpers.music import Client, _sheet, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

APP = "/api/music/app"
MP3 = b"ID3" + b"\x00" * 64


def _notes(per_second: float, seconds: int, chord: int = 1, jump: int = 2) -> list:
    rows, step = [], 1 / per_second
    for i in range(int(per_second * seconds)):
        for k in range(chord):
            rows.append([round(i * step, 3), 0.1, 60 + (i % 2) * jump + k * 4, 90, 1, 1])
    return rows


def test_levels_grow_with_density_chords_and_jumps():
    assert difficulty.sheet_level({"notes": _notes(1, 30)}, "piano") == 1
    assert difficulty.sheet_level({"notes": _notes(6, 30)}, "piano") == 2
    assert difficulty.sheet_level({"notes": _notes(3, 30, chord=3)}, "piano") == 3
    assert difficulty.sheet_level({"notes": _notes(20, 30)}, "piano") == 5
    assert difficulty.sheet_level({"notes": _notes(3, 30)}, "violon") == 2
    assert difficulty.sheet_level({"notes": _notes(12, 30)}, "violon") == 5
    assert difficulty.sheet_level({"notes": _notes(3, 30, jump=14)}, "piano") > difficulty.sheet_level(
        {"notes": _notes(3, 30, jump=14)}, "batterie")
    backing = [[n[0], n[1], n[2], n[3], 0, 0] for n in _notes(12, 30)]
    assert difficulty.sheet_level({"notes": _notes(1, 30) + backing}, "piano") == 1
    assert difficulty.sheet_level({"notes": []}, "piano") == 1


def test_creator_moves_the_level_one_step_at_most():
    assert difficulty.adjusted(3, None) == 3
    assert difficulty.adjusted(3, 5) == 4 and difficulty.adjusted(3, 1) == 2 and difficulty.adjusted(1, 1) == 1


def test_video_links_keep_one_https_link_per_network():
    out = clean_videos(["https://www.instagram.com/reel/A", "http://youtube.com/x", "https://youtu.be/B",
                        "https://evil.com/tiktok.com", "https://www.tiktok.com/@g/video/1", "https://m.youtube.com/C"])
    assert out == [{"platform": "instagram", "url": "https://www.instagram.com/reel/A"},
                   {"platform": "youtube", "url": "https://youtu.be/B"},
                   {"platform": "tiktok", "url": "https://www.tiktok.com/@g/video/1"}]


def _png(w=1200, h=600) -> bytes:
    out = BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(out, "PNG")
    return out.getvalue()



async def _none(db, now=None):
    return None

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_catalog_level_audio_and_videos(pg_session, ghapp, monkeypatch):
    monkeypatch.setattr(today, "free_sheet_id", _none)
    free = await _user(pg_session, "listen-free@t.dev")
    sub = await _user(pg_session, "listen-sub@t.dev")
    pg_session.add(MusicProGift(user_id=sub.id, plan="player"))
    s = await _sheet(pg_session, "listen-1", instrument="piano")
    s.public_domain = False
    s.reel_url = "https://www.instagram.com/reel/R"
    s.has_notes = ms.save_notes(s.id, {"instrument": "piano", "bpm": 120, "mesure": "4/4", "duree": 30.0, "notes": [
        {"t": i * 0.25, "d": 0.2, "p": 60 + i % 12, "v": 90, "main": "D"} for i in range(120)]})
    await pg_session.commit()
    async with Client(pg_session) as c:
        item = next(x for x in (await c.http.get(f"{APP}/catalog")).json()["sheets"] if x["id"] == s.id)
        assert item["level"] in difficulty.LEVELS and item["preview_audio"] is None
        ms.save_audio(s.id, MP3, MP3)
        item = next(x for x in (await c.http.get(f"{APP}/catalog")).json()["sheets"] if x["id"] == s.id)
        assert item["preview_audio"] == f"{APP}/sheets/{s.id}/preview.mp3"

        tf, ts = await _link(c, free), await _link(c, sub)
        d = (await c.http.get(f"{APP}/sheets/{s.id}/notes", headers=_bearer(tf))).json()
        assert d["audio"].endswith("/preview.mp3") and d["videos"] == [{"platform": "instagram", "url": s.reel_url}]
        assert (await c.http.get(f"{APP}/sheets/{s.id}/preview.mp3")).content == MP3
        assert (await c.http.get(f"{APP}/sheets/{s.id}/audio.mp3", headers=_bearer(tf))).status_code == 403
        d = (await c.http.get(f"{APP}/sheets/{s.id}/notes", headers=_bearer(ts))).json()
        assert d["audio"] == f"{APP}/sheets/{s.id}/audio.mp3"
        assert (await c.http.get(d["audio"], headers=_bearer(ts))).status_code == 200

        admin = await _user(pg_session, "listen-boss@t.dev", is_superadmin=True)
        await pg_session.commit()
        h = c.as_(admin)
        r = await h.patch(f"/api/admin/music/sheets/{s.id}", json={"videos": ["https://youtu.be/Y", "https://instagram.com/p/I"]})
        assert r.status_code == 200 and [v["platform"] for v in r.json()["videos"]] == ["youtube", "instagram"]
        h.cookies.clear()
        d = (await c.http.get(f"{APP}/sheets/{s.id}/notes")).json()
        assert d["videos"][1]["url"] == "https://instagram.com/p/I"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_composition_image_follows_the_post_and_level_filters_the_community(pg_session, ghapp):
    a = await _user(pg_session, "img-a@t.dev")
    pg_session.add(MusicProGift(user_id=a.id, plan="creator"))
    await pg_session.commit()
    song = {"title": "Pic", "bpm": 90, "beats_per_bar": 4, "steps_per_beat": 4, "bars": 2, "instrument": "piano",
            "notes": [[0, 60, 90], [8, 64, 90]]}
    async with Client(pg_session) as c:
        t = await _link(c, a)
        created = (await c.http.post(f"{APP}/compositions", headers=_bearer(t), json=song)).json()
        cid = created["id"]
        assert created["level_auto"] == 1 and created["image"] is None
        url = f"{APP}/compositions/{cid}/image"
        assert (await c.http.put(url, headers=_bearer(t), files={"file": ("x.png", b"nope", "image/png")})).status_code == 415
        first = (await c.http.put(url, headers=_bearer(t), files={"file": ("x.png", _png(), "image/png")})).json()["image"]
        img = await c.http.get(first)
        assert img.status_code == 200 and Image.open(BytesIO(img.content)).size == (768, 768)

        ok = {"credit_name": "Ana", "consent": True, "terms": mc.CONSENT_TERMS, "level": 5}
        r = await c.http.put(f"{APP}/compositions/{cid}/submission", headers=_bearer(t), json=ok)
        assert r.json()["submission"]["level"] == 2
        assert (await c.http.get(f"{APP}/compositions/{cid}", headers=_bearer(t))).json()["image"] == first
        post = (await c.http.get(f"{APP}/community?sort=easy")).json()["items"][0]
        assert post["image"] == first and post["level"] == 2
        assert (await c.http.get(f"{APP}/community?level=3")).json()["items"] == []
        assert len((await c.http.get(f"{APP}/community?level=2")).json()["items"]) == 1

        second = (await c.http.put(url, headers=_bearer(t), files={"file": ("y.png", _png(400, 900), "image/png")})).json()["image"]
        assert second != first and (await c.http.get(first)).status_code == 404
        assert (await c.http.get(f"{APP}/community/{post['id']}")).json()["image"] == second
        assert (await c.http.delete(url, headers=_bearer(t))).json() == {"image": None}
        assert (await c.http.get(second)).status_code == 404
        assert (await c.http.get(f"{APP}/community/{post['id']}")).json()["image"] is None
        assert (await c.http.get(f"{APP}/images/..%2Fx.jpg")).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_free_song_of_the_day_opens_in_full_for_everyone(pg_session, ghapp):
    a = await _sheet(pg_session, "gh/day-a", piece="Day A", instrument="batterie")
    b = await _sheet(pg_session, "gh/day-b", piece="Day B", instrument="batterie")
    a.public_domain = b.public_domain = False
    for s in (a, b):
        s.has_notes = ms.save_notes(s.id, {"instrument": "batterie", "bpm": 120, "mesure": "4/4", "duree": 60.0, "notes": [
            {"t": float(t), "d": 0.1, "p": 38, "v": 90, "element": "caisse_claire", "membre": "G"} for t in range(0, 60, 5)]})
    await pg_session.commit()
    day = await today.free_sheet_id(pg_session)
    assert day in (a.id, b.id)
    other = b.id if day == a.id else a.id
    async with Client(pg_session) as c:
        sheets = {s["id"]: s for s in (await c.http.get(f"{APP}/catalog")).json()["sheets"]}
        assert sheets[day]["free_today"] is True and sheets[other]["free_today"] is False
        r = (await c.http.get(f"{APP}/sheets/{day}/notes")).json()
        assert r["full"] is True and r["free_today"] is True
        assert (await c.http.get(f"{APP}/sheets/{other}/notes")).json()["full"] is False
    late = await _sheet(pg_session, "gh/day-c", piece="Day C", instrument="batterie")
    late.public_domain, late.has_notes = False, True
    await pg_session.commit()
    assert await today.free_sheet_id(pg_session) == day
    tomorrow = await today.free_sheet_id(pg_session, datetime.now(today.PARIS) + timedelta(days=1))
    assert tomorrow != day
