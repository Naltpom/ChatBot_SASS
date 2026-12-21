"""Compositions de l'app Ghost Hands (/api/music/app/compositions) et propositions pour les comptes Ghost Hands
(/api/admin/music/submissions), sur la vraie base jetable."""
import pytest

from src.models.music import MusicProGift
from src.services import music_compositions as mc

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

BASE = "/api/music/app/compositions"
SONG = {"title": "  First   groove ", "bpm": 96, "beats_per_bar": 4, "steps_per_beat": 4, "bars": 2,
        "notes": [[0, 8, 100], [0, 1, 90], [4, 3, 120], [4, 3, 60], [32, 1, 90], [2, 9, 90], [1, 1, 0], [3, 1]]}


def test_clean_notes_dedupes_and_drops_out_of_grid_cells():
    body = mc.CompositionIn(**SONG)
    assert body.title == "First groove"
    assert body.clean_notes() == [[0, 1, 90], [0, 8, 100], [4, 3, 60]]


def test_extra_tracks_keep_their_instrument_sound_and_grid():
    body = mc.CompositionIn(**{**SONG, "tracks": [
        {"instrument": "piano", "sound": "electric", "notes": [[0, 60, 90], [0, 8, 90], [40, 64, 90]]},
        {"instrument": "violon", "sound": "nope", "notes": []},
    ]})
    assert body.clean_tracks() == [{"instrument": "piano", "sound": "electric", "notes": [[0, 60, 90]]},
                                   {"instrument": "violon", "sound": None, "notes": []}]
    assert mc.CompositionIn(**SONG).clean_tracks() is None
    snap = {"notes": [[0, 1, 90]], "tracks": body.clean_tracks()}
    assert mc.track_cells(snap, 0) == [[0, 1, 90]] and mc.track_cells(snap, 1) == [[0, 60, 90]]
    assert mc.track_cells(snap, 3) is None
    with pytest.raises(ValueError):
        mc.CompositionIn(**{**SONG, "tracks": [{"instrument": "piano"}] * 4})


def test_production_notes_times_lanes_and_limbs():
    snap = {**SONG, "title": "G", "instrument": "batterie", "notes": [[0, 8, 100], [4, 3, 60], [6, 0, 80]]}
    out = mc.production_notes(snap)
    assert out["mesure"] == "4/4" and out["duree"] == 5.0
    assert out["notes"][0] == {"t": 0.0, "d": 0.1, "p": 36, "v": 100, "main": "D", "element": "grosse_caisse",
                               "membre": "pied_D"}
    assert out["notes"][1]["t"] == 0.625 and out["notes"][1]["membre"] == "G"
    assert out["notes"][2]["element"] == "charleston_pied" and out["notes"][2]["main"] == "G"


def test_pitched_grids_keep_notes_in_range_and_hold_until_the_next_one():
    body = mc.CompositionIn(**{**SONG, "instrument": "piano", "notes": [[0, 60, 90], [0, 8, 90], [4, 64, 90], [8, 48, 80], [1, 120, 90]]})
    assert body.clean_notes() == [[0, 60, 90], [4, 64, 90], [8, 48, 80]]
    with pytest.raises(ValueError):
        mc.CompositionIn(**{**SONG, "instrument": "ukulele"})
    out = mc.production_notes({**SONG, "title": "P", "instrument": "piano", "notes": body.clean_notes()})
    assert [(n["p"], n["main"], n["d"]) for n in out["notes"]] == [(60, "D", 0.625), (64, "D", 2.5), (48, "G", 2.5)]
    assert out["notes"][0]["role"] == "instrument"
    guitar = mc.production_notes({**SONG, "title": "G", "instrument": "guitare", "notes": [[0, 45, 90], [0, 64, 90]]})
    assert [n["main"] for n in guitar["notes"]] == ["G", "D"]


async def _pro(c, tokens):
    r = await c.http.post("/api/music/app/billing/google", headers=_bearer(tokens),
                          json={"purchase_token": f"mock-{tokens['access_token'][-12:]}", "product_id": "pro_monthly"})
    assert r.status_code == 200 and r.json()["entitlement"]["pro"], r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_compositions_crud_for_any_account_version_and_owner_only(pg_session, ghapp):
    a = await _user(pg_session, "comp-a@t.dev")
    b = await _user(pg_session, "comp-b@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert (await c.http.get(BASE)).status_code == 401
        ta, tb = await _link(c, a), await _link(c, b)
        r = await c.http.post(BASE, headers=_bearer(ta), json=SONG)
        assert r.status_code == 201, r.text
        comp = r.json()
        assert comp["title"] == "First groove" and comp["version"] == 1 and comp["note_count"] == 3
        assert comp["notes"] == [[0, 1, 90], [0, 8, 100], [4, 3, 60]] and comp["tracks"] == []
        cid = comp["id"]
        assert (await c.http.post(BASE, headers=_bearer(ta), json={**SONG, "steps_per_beat": 5})).status_code == 422
        assert (await c.http.post(BASE, headers=_bearer(ta), json={**SONG, "bars": 999})).status_code == 422

        piano = {"instrument": "piano", "sound": None, "notes": [[40, 60, 80]]}
        upd = {**SONG, "title": "Second", "bars": 4, "notes": [[40, 3, 110]], "tracks": [piano], "version": 1}
        r = await c.http.put(f"{BASE}/{cid}", headers=_bearer(ta), json=upd)
        assert r.status_code == 403 and r.json()["detail"] == "pro_required"
        assert (await c.http.post(BASE, headers=_bearer(tb), json={**SONG, "tracks": [piano]})).status_code == 403
        await _pro(c, ta)
        r = await c.http.put(f"{BASE}/{cid}", headers=_bearer(ta), json=upd)
        assert r.status_code == 200 and r.json()["version"] == 2 and r.json()["notes"] == [[40, 3, 110]]
        assert r.json()["tracks"] == [piano]
        r = await c.http.put(f"{BASE}/{cid}", headers=_bearer(ta), json={**SONG, "title": "Second", "bars": 4, "version": 2})
        assert r.status_code == 200 and r.json()["tracks"] == [piano]
        r = await c.http.put(f"{BASE}/{cid}", headers=_bearer(ta), json=upd)
        assert r.status_code == 409 and r.json()["detail"] == {"code": "version_conflict", "version": 3}

        r = await c.http.get(BASE, headers=_bearer(ta))
        assert [x["title"] for x in r.json()["compositions"]] == ["Second"]
        assert "notes" not in r.json()["compositions"][0]
        assert (await c.http.get(f"{BASE}/{cid}", headers=_bearer(tb))).status_code == 404
        assert (await c.http.delete(f"{BASE}/{cid}", headers=_bearer(tb))).status_code == 404
        assert (await c.http.get(BASE, headers=_bearer(tb))).json()["compositions"] == []
        assert (await c.http.delete(f"{BASE}/{cid}", headers=_bearer(ta))).status_code == 204
        assert (await c.http.get(f"{BASE}/{cid}", headers=_bearer(ta))).status_code == 404


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_submission_consent_snapshot_admin_review_and_export(pg_session, ghapp):
    author = await _user(pg_session, "author@t.dev")
    admin = await _user(pg_session, "boss@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        t = await _link(c, author)
        await _pro(c, t)
        comp = (await c.http.post(BASE, headers=_bearer(t), json=SONG)).json()
        sub = f"{BASE}/{comp['id']}/submission"
        ok = {"credit_name": " DJ  Ana ", "consent": True, "terms": mc.CONSENT_TERMS}
        assert (await c.http.put(sub, headers=_bearer(t), json={**ok, "consent": False})).status_code == 422
        r = await c.http.put(sub, headers=_bearer(t), json={**ok, "terms": "old"})
        assert r.status_code == 409 and r.json()["detail"] == "terms_outdated"
        r = await c.http.put(sub, headers=_bearer(t), json=ok)
        assert r.status_code == 200, r.text
        assert r.json()["submission"]["status"] == "pending" and r.json()["submission"]["credit_name"] == "DJ Ana"

        await c.http.put(f"{BASE}/{comp['id']}", headers=_bearer(t), json={**SONG, "title": "Edited", "version": 1})
        assert (await c.http.get(f"{BASE}/{comp['id']}", headers=_bearer(t))).json()["submission"]["version"] == 1

        h = c.as_(author)
        assert (await h.get("/api/admin/music/submissions")).status_code == 403
        h = c.as_(admin)
        d = (await h.get("/api/admin/music/submissions?status=pending")).json()
        assert d["counts"] == {"all": 1, "pending": 1} and d["total"] == 1
        item = d["items"][0]
        assert item["title"] == "First groove" and item["email"] == "author@t.dev"
        assert item["consent_terms"] == mc.CONSENT_TERMS and item["notes"] == [[0, 1, 90], [0, 8, 100], [4, 3, 60]]
        r = await h.get(f"/api/admin/music/submissions/{item['id']}/notes.json")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        assert r.json()["credit"] == "DJ Ana" and len(r.json()["notes"]) == 3
        assert (await h.patch(f"/api/admin/music/submissions/{item['id']}", json={"status": "nope"})).status_code == 422
        r = await h.patch(f"/api/admin/music/submissions/{item['id']}", json={"status": "selected"})
        assert r.status_code == 200 and r.json()["status"] == "selected"
        h.cookies.clear()

        assert (await c.http.delete(sub, headers=_bearer(t))).status_code == 409
        assert (await c.http.put(sub, headers=_bearer(t), json=ok)).status_code == 409
        r = await c.http.get(BASE, headers=_bearer(t))
        assert r.json()["compositions"][0]["submission"]["status"] == "selected"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_share_link_remix_and_community_votes(pg_session, ghapp):
    a = await _user(pg_session, "share-a@t.dev")
    b = await _user(pg_session, "share-b@t.dev")
    admin = await _user(pg_session, "share-boss@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        ta, tb = await _link(c, a), await _link(c, b)
        await _pro(c, ta)
        bass = {"instrument": "guitare", "sound": "steel", "notes": [[0, 45, 90]]}
        comp = (await c.http.post(BASE, headers=_bearer(ta), json={**SONG, "tracks": [bass]})).json()
        assert comp["share_url"] is None
        r = await c.http.put(f"{BASE}/{comp['id']}/share", headers=_bearer(ta))
        url = r.json()["share_url"]
        assert url.startswith("https://music.test/g/")
        assert (await c.http.put(f"{BASE}/{comp['id']}/share", headers=_bearer(ta))).json()["share_url"] == url
        token = url.rsplit("/", 1)[1]
        r = await c.http.get(f"/api/music/app/shared/{token}")
        assert r.status_code == 200 and r.json()["title"] == "First groove" and "owner_id" not in r.json()
        assert len(r.json()["notes"]) == 3 and r.json()["tracks"] == [bass]

        r = await c.http.post(f"{BASE}/remix", headers=_bearer(tb), json={"token": token})
        assert r.status_code == 403
        await _pro(c, tb)
        r = await c.http.post(f"{BASE}/remix", headers=_bearer(tb), json={"token": token})
        assert r.status_code == 201 and r.json()["title"] == "First groove (remix)" and r.json()["remix_of_id"] == comp["id"]
        assert r.json()["notes"] == comp["notes"] and r.json()["tracks"] == comp["tracks"]
        assert (await c.http.post(f"{BASE}/remix", headers=_bearer(tb), json={"token": "nope"})).status_code == 404

        assert (await c.http.delete(f"{BASE}/{comp['id']}/share", headers=_bearer(ta))).json()["share_url"] is None
        assert (await c.http.get(f"/api/music/app/shared/{token}")).status_code == 404

        ok = {"credit_name": "Ana", "consent": True, "terms": mc.CONSENT_TERMS}
        await c.http.put(f"{BASE}/{comp['id']}/submission", headers=_bearer(ta), json=ok)
        d = (await c.http.get("/api/music/app/community")).json()
        assert len(d["items"]) == 1 and d["items"][0]["votes"] == 0 and "notes" not in d["items"][0]
        assert "tracks" not in d["items"][0]
        sid = d["items"][0]["id"]
        assert (await c.http.put(f"/api/music/app/community/{sid}/vote")).status_code == 401
        assert (await c.http.put(f"/api/music/app/community/{sid}/vote", headers=_bearer(ta))).status_code == 409
        r = await c.http.put(f"/api/music/app/community/{sid}/vote", headers=_bearer(tb))
        assert r.json()["votes"] == 1 and r.json()["voted"] is True and len(r.json()["notes"]) == 3
        r = await c.http.put(f"/api/music/app/community/{sid}/vote", headers=_bearer(tb))
        assert r.json()["votes"] == 1
        h = c.as_(admin)
        assert (await h.get("/api/admin/music/submissions?sort=votes")).json()["items"][0]["votes"] == 1
        await h.post(f"/api/admin/music/social/reviews/{sid}", json={"action": "hide_post", "motive": "copyright"})
        h.cookies.clear()
        assert (await c.http.get("/api/music/app/community")).json()["items"] == []
        assert (await c.http.get(f"/api/music/app/community/{sid}")).status_code == 404
        r = await c.http.post(f"{BASE}/remix", headers=_bearer(tb), json={"submission_id": sid})
        assert r.status_code == 404


def test_pitched_cells_keep_a_forced_hand():
    body = mc.CompositionIn(**{**SONG, "instrument": "piano", "notes": [[0, 72, 90, 1], [0, 48, 90, 2], [4, 50, 90, 3], [8, 64, 90]]})
    assert body.clean_notes() == [[0, 48, 90, 2], [0, 72, 90, 1], [4, 50, 90], [8, 64, 90]]
    drums = mc.CompositionIn(**{**SONG, "notes": [[0, 1, 90, 1]]})
    assert drums.clean_notes() == [[0, 1, 90]]
    out = mc.production_notes({**SONG, "title": "P", "instrument": "piano", "notes": body.clean_notes()})
    assert [(n["p"], n["main"]) for n in out["notes"]] == [(48, "D"), (72, "G"), (50, "G"), (64, "D")]


def test_pitched_cells_keep_a_held_length():
    body = mc.CompositionIn(**{**SONG, "instrument": "violon", "notes": [[0, 72, 90, 0, 40], [2, 70, 90, 2, 3], [4, 70, 90, 0, 0]]})
    end = SONG["bars"] * SONG["beats_per_bar"] * 4
    assert body.clean_notes() == [[0, 72, 90, 0, min(40, end)], [2, 70, 90, 0, 3], [4, 70, 90]]
    drums = mc.CompositionIn(**{**SONG, "notes": [[0, 1, 90, 0, 8]]})
    assert drums.clean_notes() == [[0, 1, 90]]
    out = mc.production_notes({**SONG, "title": "V", "instrument": "violon", "notes": body.clean_notes()})
    step = 60.0 / SONG["bpm"] / 4
    assert [round(n["d"] / step) for n in out["notes"]] == [min(40, end), 3, 16]


def test_sound_kept_only_when_the_instrument_offers_it():
    from src.models.music import MusicComposition
    c = MusicComposition()
    mc.apply(c, mc.CompositionIn(**{**SONG, "instrument": "guitare", "sound": "steel"}))
    assert c.sound == "steel"
    assert mc.grid_out(mc.snapshot(c))["sound"] == "steel"
    for instrument, sound in (("guitare", "nylon"), ("piano", "steel"), ("batterie", None)):
        mc.apply(c, mc.CompositionIn(**{**SONG, "instrument": instrument, "sound": sound}))
        assert c.sound is None
    old = {k: v for k, v in mc.snapshot(c).items() if k != "sound"}
    assert mc.grid_out(old)["sound"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_shares_per_month_follow_the_plan(pg_session, ghapp):
    free, player, creator = [await _user(pg_session, f"quota-{n}@t.dev") for n in ("free", "player", "creator")]
    pg_session.add(MusicProGift(user_id=player.id, plan="player"))
    await pg_session.commit()
    ok = {"credit_name": "Ana", "consent": True, "terms": mc.CONSENT_TERMS}
    async with Client(pg_session) as c:
        async def share_all(user, n):
            t = await _link(c, user)
            ids = [(await c.http.post(BASE, headers=_bearer(t), json=SONG)).json()["id"] for _ in range(n)]
            return t, ids, [await c.http.put(f"{BASE}/{i}/submission", headers=_bearer(t), json=ok) for i in ids]

        t, ids, out = await share_all(free, 2)
        assert out[0].status_code == 200
        assert out[1].status_code == 403 and out[1].json()["detail"] == {"code": "share_limit", "message": "Monthly share limit reached.", "used": 1, "limit": 1}
        assert (await c.http.put(f"{BASE}/{ids[0]}/share", headers=_bearer(t))).status_code == 200
        assert (await c.http.put(f"{BASE}/{ids[1]}/share", headers=_bearer(t))).status_code == 403
        assert (await c.http.put(f"{BASE}/{ids[0]}/submission", headers=_bearer(t), json=ok)).status_code == 200
        assert (await c.http.delete(f"{BASE}/{ids[0]}/submission", headers=_bearer(t))).status_code == 200
        assert (await c.http.put(f"{BASE}/{ids[1]}/submission", headers=_bearer(t), json=ok)).status_code == 403
        assert (await c.http.get(BASE, headers=_bearer(t))).json()["shares"] == {"used": 1, "limit": 1}

        _, _, out = await share_all(player, 4)
        assert [r.status_code for r in out] == [200, 200, 200, 403]

        t = await _link(c, creator)
        await _pro(c, t)
        _, _, out = await share_all(creator, 4)
        assert [r.status_code for r in out] == [200] * 4
        assert (await c.http.get(BASE, headers=_bearer(t))).json()["shares"]["limit"] is None
