"""Import de partitions de l'app Ghost Hands (src/ghosthands/imports) : conversion des notes lues et file d'attente."""
import httpx
import pytest

from src.ghosthands.imports import grid, service as imports
from src.ghosthands.imports.models import GhImport, GhImportPage
from src.models.music import MusicComposition

from helpers.music import Client, _user, music  # noqa: F401  (fixture)
from helpers.music_app import _bearer, _link, ghapp  # noqa: F401  (fixture)

BASE = "/api/music/app/imports"
READING = {"beats": 3, "beat_type": 4, "tempo": None,
           "parts": [[[0.0, 1.0, 72], [1.0, 2.0, 50], [6.0, 3.0, 76]], [[0.0, 3.0, 48], [3.0, 1.0, 40]]]}


def test_reading_becomes_a_grid_with_hands_and_lengths():
    body = grid.to_composition(READING, "piano", "Minuet")
    assert (body.beats_per_bar, body.steps_per_beat, body.bars, body.bpm) == (3, 4, 3, grid.DEFAULT_BPM)
    assert body.clean_notes() == [[0, 48, 90, 0, 12], [0, 72, 90, 0, 4], [4, 50, 90, 2, 8], [12, 40, 90, 0, 4],
                                  [24, 76, 90, 0, 12]]
    violin = grid.to_composition(READING, "violon", "Minuet").clean_notes()
    assert {c[1] for c in violin} == {72, 62, 76, 60, 64}
    triplets = grid.to_composition({"parts": [[[0, 1 / 3, 60], [1 / 3, 1 / 3, 62], [2 / 3, 1 / 3, 64]]]}, "piano", "T")
    assert triplets.steps_per_beat == 3 and [c[0] for c in triplets.clean_notes()] == [0, 1, 2]
    assert grid.clean_title("my_score-page.PDF") == "my score page" and grid.clean_title("") == "Imported score"


async def _pro(c, tokens):
    r = await c.http.post("/api/music/app/billing/google", headers=_bearer(tokens),
                          json={"purchase_token": f"mock-{tokens['access_token'][-12:]}", "product_id": "pro_monthly"})
    assert r.status_code == 200, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_import_queue_creates_a_composition_and_drops_the_pages(pg_session, ghapp):
    a = await _user(pg_session, "imp-a@t.dev")
    await pg_session.commit()
    png = ("files", ("page.png", b"\x89PNG fake", "image/png"))
    async with Client(pg_session) as c:
        ta = await _link(c, a)
        r = await c.http.post(BASE, headers=_bearer(ta), files=[png], data={"title": "Für Elise"})
        assert r.status_code == 202, r.text
        job_id = r.json()["id"]
        assert r.json()["status"] == "queued" and r.json()["title"] == "Für Elise"
        assert (await c.http.post(BASE, headers=_bearer(ta), files=[png])).json()["detail"] == "import_running"

        job = await pg_session.get(GhImport, job_id)
        await imports.process(pg_session, job, read=lambda pages: _fake(pages))
        done = (await c.http.get(f"{BASE}/{job_id}", headers=_bearer(ta))).json()
        assert done["status"] == "done" and done["composition_id"]
        comp = await pg_session.get(MusicComposition, done["composition_id"])
        assert comp.owner_id == a.id and comp.instrument == "piano" and comp.notes[0] == [0, 48, 90, 0, 12]
        assert (await pg_session.execute(GhImportPage.__table__.select())).first() is None
        song = f"/api/music/app/compositions/{comp.id}"
        assert (await c.http.get(song, headers=_bearer(ta))).json()["locked"] is True
        edit = {"title": "Mine", "bpm": 90, "bars": 1, "notes": [], "version": 1}
        assert (await c.http.put(song, headers=_bearer(ta), json=edit)).json()["detail"] == "pro_required"
        assert (await c.http.put(f"{song}/share", headers=_bearer(ta))).status_code == 403
        await _pro(c, ta)
        assert (await c.http.get(song, headers=_bearer(ta))).json()["locked"] is False
        assert (await c.http.put(song, headers=_bearer(ta), json=edit)).status_code == 200
        bad = ("files", ("x.gif", b"GIF", "image/gif"))
        assert (await c.http.post(BASE, headers=_bearer(ta), files=[bad])).json()["detail"] == "invalid_files"
        pdf = ("files", ("a.pdf", b"%PDF", "application/pdf"))
        assert (await c.http.post(BASE, headers=_bearer(ta), files=[pdf, png])).json()["detail"] == "one_pdf"
        audio = ("files", ("rec.m4a", b"m4a", "audio/mp4"))
        assert (await c.http.post(BASE, headers=_bearer(ta), files=[audio, png])).json()["detail"] == "one_pdf"

        r = await c.http.post(BASE, headers=_bearer(ta), files=[png])
        job = await pg_session.get(GhImport, r.json()["id"])
        await imports.process(pg_session, job, read=lambda pages: _fake(pages, {"parts": []}))
        failed = (await c.http.get(f"{BASE}/{job.id}", headers=_bearer(ta))).json()
        assert (failed["status"], failed["error"]) == ("failed", "no_notes")
        assert len((await c.http.get(BASE, headers=_bearer(ta))).json()["imports"]) == 2


async def _fake(pages, reading=READING):
    assert pages and pages[0].content_type == "image/png"
    return reading


@pytest.mark.asyncio
async def test_a_recording_goes_to_the_transcription(monkeypatch):
    calls = []

    class FakeClient:
        def __init__(self, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, files):
            calls.append((url.rsplit("/", 1)[-1], [f[0] for f in files]))
            return httpx.Response(200, json=READING, request=httpx.Request("POST", url))

    monkeypatch.setattr(imports.httpx, "AsyncClient", FakeClient)
    await imports._read([GhImportPage(position=0, content_type="audio/mp4", data=b"a")])
    await imports._read([GhImportPage(position=0, content_type="image/png", data=b"p"),
                         GhImportPage(position=1, content_type="image/png", data=b"q")])
    assert calls == [("transcribe", ["file"]), ("read", ["files", "files"])]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_an_interrupted_reading_goes_back_to_the_queue(pg_session):
    from src.ghosthands.imports import service
    u = await _user(pg_session, "cut@t.dev")
    await pg_session.commit()
    job = await service.create(pg_session, u.id, "Cut", "piano", [("image/png", b"x")])
    await service._claim(pg_session)
    assert await service._claim(pg_session) is None
    await service.requeue_interrupted(pg_session)
    assert (await service._claim(pg_session)).id == job.id
