"""Twitch dans Clip Maker : listes des clips et des streams d'une chaîne connectée, projets depuis des clips ou un
passage de stream, lien temporaire des clips jamais gardé, copies des streams (récupération, plafond, conservation,
place libre), déconnexion, accès. Vraie base jetable, vraie session (cookie) sur l'application complète ; Twitch
simulé par un httpx.MockTransport, yt-dlp, ffmpeg et le téléchargement des fichiers remplacés par des fonctions qui
notent tout appel (aucun appel réseau)."""
import asyncio
import fcntl
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.routing import APIRoute
from sqlalchemy import update

from app_admins import make_admin
from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.twitch import TwitchAccount
from src.models.user import User, UserApp
from src.cm.apps.clip import (
    config, notify, pipeline, render, source, store, twitch, twitch_copies, twitch_router,
)
from src.services import safe_fetch
from src.cm.core import features as cm_features
from src.services import twitch_service as tw
from src.services.crypto import encrypt_secret

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")

BASE = "/api/cm/admin/proto-cut"
ACCESS = "acc-tok-SECRET-1"
LINK = "https://production.assets.clips.twitchcdn.net/SECRET-LINK-abc/clip.mp4?sig=SECRET-SIG"
THUMB = "https://static-cdn.jtvnw.net/cf_vods/x/thumb/thumb0-%{width}x%{height}.jpg"


class FakeTwitch:
    """Réponses programmées par (méthode, chemin) : la dernière se répète ; une réponse peut être une fonction de la
    requête ; chaque requête est notée."""

    def __init__(self):
        self.routes: dict = {}
        self.requests: list[httpx.Request] = []

    def on(self, method: str, path: str, *responses) -> None:
        self.routes[(method, path)] = list(responses)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        queue = self.routes.get((request.method, request.url.path))
        if not queue:
            return httpx.Response(404, json={"message": "inconnu"})
        r = queue.pop(0) if len(queue) > 1 else queue[0]
        status, body = r(request) if callable(r) else r
        return httpx.Response(status, json=body)

    def calls(self, path: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path == path]


def query(request: httpx.Request) -> dict:
    return parse_qs(request.url.query.decode())


def clip(cid, views=10, duration=29.5, broadcaster="4242", **kw):
    return {"id": cid, "url": f"https://clips.twitch.tv/{cid}", "broadcaster_id": broadcaster,
            "broadcaster_name": "Streamer", "creator_name": "fan_1", "title": f"Clip {cid}", "view_count": views,
            "created_at": "2026-12-01T20:00:00Z", "thumbnail_url": "https://clips-media-assets2.twitch.tv/t.jpg",
            "duration": duration, **kw}


def video(vid, created="2026-12-04T20:00:00Z", type_="archive", duration="1h0m0s", stream_id=None,
          title="Partie classée"):
    return {"id": vid, "stream_id": stream_id, "user_id": "4242", "title": title, "created_at": created,
            "duration": duration, "type": type_, "thumbnail_url": THUMB, "view_count": 5,
            "url": f"https://www.twitch.tv/videos/{vid}"}


def clips_by_id(request: httpx.Request):
    q = query(request)
    if "id" in q:
        return 200, {"data": [clip(i, duration=12.0 if i.startswith("Short") else 29.5,
                                   broadcaster="999" if i.startswith("Other") else "4242") for i in q["id"]]}
    return 200, {"data": [], "pagination": {}}


@pytest.fixture
def pc(tmp_path, monkeypatch, pg_session):
    """Clip Maker sur un dossier jetable, sans processus de travail ; Twitch simulé, appels sortants notés."""
    for name, sub in (("ROOT", ""), ("JOBS", "jobs"), ("UPLOADS", "uploads"), ("MODELS", "models"),
                      ("SETTINGS_FILE", "settings.json"), ("HEAVY_LOCK", ".heavy.lock"), ("TWITCH", "twitch")):
        monkeypatch.setattr(config, name, tmp_path / sub if sub else tmp_path)
    fake = FakeTwitch()
    monkeypatch.setattr(tw, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(settings, "TWITCH_CLIENT_ID", "cid-test")
    monkeypatch.setattr(settings, "TWITCH_CLIENT_SECRET", "csecret-SECRET")
    monkeypatch.setattr(settings, "DATABASE_URL", pg_session.bind.url.render_as_string(hide_password=False))
    twitch._cache.clear()
    calls = SimpleNamespace(launched=[], notices=[], downloads=[], direct=[], max_bytes=[], fake=fake, root=tmp_path)
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": calls.launched.append((job_id, mode)))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: calls.notices.append(event))
    monkeypatch.setattr(twitch_copies, "free_bytes", lambda: 10**15)

    def direct(url, dest, progress, section=None, max_bytes=None):
        calls.direct.append((url, section))
        calls.max_bytes.append(max_bytes)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"v" * 100)
        return dest
    monkeypatch.setattr(source, "download_direct", direct)

    async def _db():
        yield pg_session
    app.dependency_overrides[get_db] = _db
    yield calls
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email, *features, admin=False) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    db.add(UserApp(user_id=u.id, app="cm"))
    await db.flush()
    if admin:
        await make_admin(db, u, ("cm",))
    await db.commit()
    for key in features:
        await cm_features.set_user(db, u.id, key, True)
    return u


def _client(user: User) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id))
    return c


async def _account(db, owner: User, twitch_id="4242", **kw) -> TwitchAccount:
    from datetime import timedelta
    acc = TwitchAccount(owner_user_id=owner.id, twitch_user_id=twitch_id, login=f"l{twitch_id}",
                        display_name="Streamer", access_token_enc=encrypt_secret(ACCESS),
                        refresh_token_enc=encrypt_secret("ref-SECRET"),
                        access_token_expires_at=utcnow() + timedelta(hours=3), **kw)
    db.add(acc)
    await db.commit()
    return acc


def _code(r) -> str:
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


def _copies(account_id: int, records: dict, files: dict | None = None) -> None:
    d = config.TWITCH / str(account_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / "copies.json").write_text(json.dumps(records), "utf-8")
    for name, size in (files or {}).items():
        (d / name).write_bytes(b"x" * size)


def _ready(vid, fetched_at, **kw):
    return {"state": "ready", "file": f"{vid}.mp4", "fetched_at": fetched_at, "title": "Vieux stream",
            "created_at": "2026-12-04T20:00:00Z", "duration": 3600, "expires_at": "2026-12-11T20:00:00Z", **kw}


def _media(monkeypatch, duration=29.5):
    monkeypatch.setattr(render, "probe_media", lambda path: {"duration": duration, "width": 1920, "height": 1080,
                                                             "has_audio": True})
    monkeypatch.setattr(render, "make_proxy", lambda src, dest, media: Path(dest).write_bytes(b"p"))
    monkeypatch.setattr(pipeline, "subprocess", SimpleNamespace(run=lambda *a, **k: None))


async def _clip_job(c, acc, ids=("AwesomeClip",)) -> list[str]:
    r = await c.post(f"{BASE}/twitch/clips/jobs", json={"account_id": acc.id, "clip_ids": list(ids)})
    assert r.status_code == 200, r.text
    return [j["id"] for j in r.json()["items"]]


def _job_text(job_id: str) -> str:
    return "\n".join(p.read_bytes().decode("utf-8", "replace") for p in store.job_dir(job_id).rglob("*")
                     if p.is_file())


# --------------------------------------------------------------------------- clips


async def test_clips_of_the_channel_on_two_pages_without_file_links(pg_session, pc):
    """F2 : clips de la chaîne faits par tout le monde, page suivante par le curseur, déjà un projet ou non ; aucune
    adresse de fichier ; période envoyée à Twitch en dates UTC ; chaîne d'une autre personne : 404."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    other = await _user(pg_session, "o@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    foreign = await _account(pg_session, other, "777")

    def pages(request):
        q = query(request)
        if "id" in q:
            return clips_by_id(request)
        if q.get("after") == ["CUR-2"]:
            return 200, {"data": [clip("SecondPage", views=3)], "pagination": {}}
        return 200, {"data": [clip("FirstClip", views=900), clip("bad/../id")], "pagination": {"cursor": "CUR-2"}}
    pc.fake.on("GET", "/helix/clips", pages)
    async with _client(boss) as c:
        r = await c.get(f"{BASE}/twitch/clips", params={"account_id": acc.id, "period": "7d"})
        assert r.status_code == 200, r.text
        first = r.json()
        assert first["cursor"] == "CUR-2" and [i["id"] for i in first["items"]] == ["FirstClip"]
        item = first["items"][0]
        assert item == {"id": "FirstClip", "title": "Clip FirstClip", "creator_name": "fan_1", "views": 900,
                        "duration": 29.5, "created_at": "2026-12-01T20:00:00Z",
                        "thumbnail_url": "https://clips-media-assets2.twitch.tv/t.jpg",
                        "url": "https://clips.twitch.tv/FirstClip", "has_job": False, "job_id": None}
        second = (await c.get(f"{BASE}/twitch/clips", params={"account_id": acc.id, "period": "7d",
                                                              "after": "CUR-2"})).json()
        assert [i["id"] for i in second["items"]] == ["SecondPage"] and second["cursor"] is None
        [jid] = await _clip_job(c, acc, ["FirstClip"])
        again = (await c.get(f"{BASE}/twitch/clips", params={"account_id": acc.id, "period": "7d"})).json()
        assert again["items"][0]["has_job"] is True and again["items"][0]["job_id"] == jid
        r = await c.get(f"{BASE}/twitch/clips", params={"account_id": foreign.id})
        assert r.status_code == 404 and _code(r) == "twitch_not_found"
    listing = [query(r) for r in pc.fake.calls("/helix/clips") if "broadcaster_id" in query(r)]
    assert len(listing) == 2   # la première page est gardée en mémoire
    assert listing[0]["broadcaster_id"] == ["4242"] and listing[0]["started_at"][0].endswith("Z")
    assert listing[0]["ended_at"][0].endswith("Z") and listing[1]["after"] == ["CUR-2"]
    assert all("download_url" not in json.dumps(p) for p in (first, second))


async def test_one_project_per_clip_and_at_most_ten(pg_session, pc):
    """F3 : 1 à 10 clips → un projet par clip (source `twitch_clip`, lancé) ; 11 → 422 ; clip d'une autre chaîne →
    404, aucun projet."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/clips", clips_by_id)
    async with _client(boss) as c:
        r = await c.post(f"{BASE}/twitch/clips/jobs", json={"account_id": acc.id,
                                                            "clip_ids": [f"Clip{i}" for i in range(11)]})
        assert r.status_code == 422 and _code(r) == "twitch_too_many_clips"
        r = await c.post(f"{BASE}/twitch/clips/jobs", json={"account_id": acc.id, "clip_ids": ["../etc"]})
        assert r.status_code == 422 and _code(r) == "twitch_bad_clip"
        r = await c.post(f"{BASE}/twitch/clips/jobs", json={"account_id": acc.id, "clip_ids": ["A1", "OtherChan"]})
        assert r.status_code == 404 and _code(r) == "twitch_clip_not_found"
        assert store.list_jobs() == []
        r = await c.post(f"{BASE}/twitch/clips/jobs", json={"account_id": acc.id,
                                                            "clip_ids": [f"Clip{i}" for i in range(10)],
                                                            "review": True, "clips": 2})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) == 10 and body["refused"] is None
    j = store.raw_job(body["items"][0]["id"])
    assert j["source"]["kind"] == "twitch_clip" and j["source"]["clip_id"] == "Clip0"
    assert j["source"]["account_id"] == acc.id and j["options"]["clips"] == 2
    assert "account_id" not in j["options"] and "clip_ids" not in j["options"]
    assert sorted(x for x, _ in pc.launched) == sorted(i["id"] for i in body["items"])
    assert pc.notices.count("started") == 10


async def test_clip_file_link_is_used_once_and_never_kept(pg_session, pc, monkeypatch):
    """F3 : au téléchargement, Get Clips Download est appelé avec le jeton de la chaîne et le fichier paysage est
    téléchargé ; le lien temporaire n'est ni dans job.json, ni dans le dossier du projet, ni dans une réponse."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/clips", clips_by_id)
    pc.fake.on("GET", "/helix/clips/downloads", (200, {"data": [{
        "clip_id": "AwesomeClip", "landscape_download_url": LINK, "portrait_download_url": LINK + "-portrait"}]}))
    got = []

    async def download(url, dest, max_bytes, accept, **kw):
        got.append(url)
        Path(dest).write_bytes(b"clip")
    monkeypatch.setattr(safe_fetch, "download", download)
    _media(monkeypatch)
    async with _client(boss) as c:
        [jid] = await _clip_job(c, acc)
        await asyncio.to_thread(pipeline.step_download, pipeline.Job(jid))
        detail = (await c.get(f"{BASE}/jobs/{jid}")).text
        listing = (await c.get(f"{BASE}/jobs")).text
    assert got == [LINK]
    [req] = pc.fake.calls("/helix/clips/downloads")
    assert query(req) == {"editor_id": ["4242"], "broadcaster_id": ["4242"], "clip_id": ["AwesomeClip"]}
    assert req.headers["authorization"] == f"Bearer {ACCESS}"
    j = store.raw_job(jid)
    assert j["steps"]["download"]["status"] == "done" and (store.job_dir(jid) / "source.mp4").read_bytes() == b"clip"
    for text in (_job_text(jid), detail, listing):
        assert "SECRET-LINK" not in text and "SECRET-SIG" not in text


async def test_expired_link_is_asked_once_more_then_retry_resumes(pg_session, pc, monkeypatch):
    """F4 : fichier refusé (403, 404) → un seul nouveau lien et un nouvel essai ; second refus → projet en erreur
    « Lien … expiré », que « Relancer » reprend ; un 404 suivi d'un succès passe."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/clips", clips_by_id)
    pc.fake.on("GET", "/helix/clips/downloads", (200, {"data": [{"clip_id": "AwesomeClip",
                                                                 "landscape_download_url": LINK}]}))
    answers = [403, 404, 404, None]

    async def download(url, dest, max_bytes, accept, **kw):
        status = answers.pop(0)
        if status:
            raise safe_fetch.HttpError(status)
        Path(dest).write_bytes(b"clip")
    monkeypatch.setattr(safe_fetch, "download", download)
    _media(monkeypatch)
    for step in ("step_transcribe", "step_analyze", "step_montage", "step_derush"):
        monkeypatch.setattr(pipeline, step, lambda job: None)
    async with _client(boss) as c:
        [jid] = await _clip_job(c, acc)
        store.update_job(jid, lambda j: j["options"].update(review=True))
        await asyncio.to_thread(pipeline.run, jid)
        j = store.raw_job(jid)
        assert j["status"] == "error" and j["error"] == twitch.LINK_EXPIRED
        assert j["error_code"] == "twitch_link_expired" and "SECRET" not in _job_text(jid)
        assert len(pc.fake.calls("/helix/clips/downloads")) == 2
        r = await c.post(f"{BASE}/jobs/{jid}/retry")
        assert r.status_code == 200, r.text
        assert pc.launched[-1] == (jid, "full")
    await asyncio.to_thread(pipeline.run, jid)
    j = store.raw_job(jid)
    assert j["status"] == "review" and j["steps"]["download"]["status"] == "done"
    assert len(pc.fake.calls("/helix/clips/downloads")) == 4 and answers == []


async def test_download_refused_by_twitch_is_a_named_error(pg_session, pc, monkeypatch):
    """F5 : Get Clips Download refusé (403 : ni la chaîne ni éditeur) → projet en erreur `twitch_forbidden` avec un
    message qui le dit, jamais une erreur inattendue ; la fiche du projet se lit."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/clips", clips_by_id)
    pc.fake.on("GET", "/helix/clips/downloads", (403, {"message": "user is not the broadcaster or an editor"}))
    monkeypatch.setattr(safe_fetch, "download", lambda *a, **k: pytest.fail("aucun fichier à télécharger"))
    async with _client(boss) as c:
        [jid] = await _clip_job(c, acc)
        await asyncio.to_thread(pipeline.run, jid)
        r = await c.get(f"{BASE}/jobs/{jid}")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "error" and j["error_code"] == "twitch_forbidden"
    assert "éditeurs" in j["error"] and "inattendue" not in j["error"]


async def test_short_clip_reaches_review_as_one_whole_moment(pg_session, pc, monkeypatch):
    """F6 : clip de 12 s (plus court que la durée minimale) → projet à valider avec un moment qui couvre tout le
    clip, sans sélection par Claude ni par les pics."""
    from src.cm.apps.clip import analyze
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/clips", clips_by_id)
    monkeypatch.setattr(analyze, "heuristic", lambda *a: pytest.fail("pas de sélection"))
    monkeypatch.setattr(analyze, "with_claude", lambda *a: pytest.fail("pas de sélection"))

    def download(job):
        (job.dir / "source.mp4").write_bytes(b"v")
        job.update(lambda j: j.update(media={"duration": 12.0, "width": 1920, "height": 1080, "has_audio": True}))
        job.step("download", "done", 1.0)

    def transcribe(job):
        store.write_json(job.id, "transcript.json", {"language": "fr", "segments": [{"s": 0, "e": 4, "t": "GG"}],
                                                     "words": [{"w": "GG", "s": 0, "e": 1}]})
        job.step("transcribe", "done", 1.0)
    monkeypatch.setattr(pipeline, "step_download", download)
    monkeypatch.setattr(pipeline, "step_transcribe", transcribe)
    async with _client(boss) as c:
        [jid] = await _clip_job(c, acc, ["ShortClip"])
    await asyncio.to_thread(pipeline.run, jid)
    j = store.raw_job(jid)
    assert j["status"] == "review" and j["error"] is None
    [moment] = j["clips"]
    assert (moment["start"], moment["end"], moment["status"]) == (0.0, 12.0, "draft")
    assert moment["title"] == "Clip ShortClip" and j["analysis"]["by"] == "whole"


# --------------------------------------------------------------------------- streams


async def test_streams_with_expiry_live_and_copy_state(pg_session, pc):
    """F7, F11 : archives, temps forts et vidéos importées avec durée, date, date d'effacement (+7 j ; +60 j pour un
    partenaire ; autres : aucune) et état de la copie ; l'archive du stream en cours est « en direct » ; un stream
    effacé par Twitch reste utilisable avec sa copie, `expired` sans."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    partner = await _account(pg_session, boss, "5151", broadcaster_type="partner")
    pc.fake.on("GET", "/helix/videos", (200, {"data": [
        video("100", "2026-12-06T18:00:00Z", stream_id="S-LIVE", duration="2h0m0s"),
        video("101", "2026-12-05T20:00:00Z", duration="3h21m5s"),
        video("102", "2026-12-04T20:00:00Z"), video("103", "2026-12-03T20:00:00Z"),
        video("104", "2026-12-02T20:00:00Z"), video("105", "2026-12-01T20:00:00Z"),
        video("200", "2026-11-20T20:00:00Z", type_="highlight"),
        video("300", "2026-11-10T20:00:00Z", type_="upload")]}))
    pc.fake.on("GET", "/helix/streams", (200, {"data": [{"id": "S-LIVE", "type": "live"}]}))
    now = store.now()
    _copies(acc.id, {"102": _ready("102", now), "103": {"state": "queued"},
                     "104": {"state": "skipped_disk", "error": "Place libre insuffisante sur le serveur."},
                     "105": {"state": "downloading", "progress": 0.4},
                     "90": _ready("90", now, created_at="2026-11-25T20:00:00Z", expires_at="2026-12-02T20:00:00Z"),
                     "91": {"state": "removed", "created_at": "2026-11-24T20:00:00Z",
                            "expires_at": "2026-12-01T20:00:00Z", "title": "Effacé", "duration": 600}},
            {"102.mp4": 300, "90.mp4": 50})
    async with _client(boss) as c:
        r = await c.get(f"{BASE}/twitch/videos", params={"account_id": acc.id})
        assert r.status_code == 200, r.text
        items = {i["id"]: i for i in r.json()["items"]}
        p = (await c.get(f"{BASE}/twitch/videos", params={"account_id": partner.id})).json()["items"]
    assert items["100"]["live"] is True and items["100"]["copy"]["state"] == "none"
    assert items["101"]["duration"] == 12065 and items["101"]["expires_at"] == "2026-12-12T20:00:00Z"
    assert items["101"]["thumbnail_url"].endswith("thumb0-320x180.jpg") and items["101"]["copy"]["state"] == "none"
    assert items["102"]["copy"]["state"] == "ready" and items["102"]["copy"]["bytes"] == 300
    assert items["102"]["copy"]["keep_until"]
    assert items["103"]["copy"]["state"] == "queued"
    assert items["104"]["copy"]["state"] == "skipped_disk"
    assert items["104"]["copy"]["note"] == "Place libre insuffisante sur le serveur."
    assert items["105"]["copy"]["state"] == "downloading" and items["105"]["copy"]["progress"] == 0.4
    assert items["200"]["expires_at"] is None and items["300"]["expires_at"] is None
    assert items["90"]["gone"] is True and items["90"]["copy"]["state"] == "ready"
    assert items["91"]["gone"] is True and items["91"]["copy"]["state"] == "expired"
    assert p[0]["expires_at"] == "2027-02-04T18:00:00Z"
    assert all("download_url" not in json.dumps(i) for i in items.values())


async def test_passage_of_a_stream_becomes_a_project(pg_session, pc):
    """F10 : passage plus long que la limite → 422 avec la limite ; sinon projet `twitch_vod` titré « Stream du
    <date> : <titre> (<début>–<fin>) » ; fin après la fin du stream → 422."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("101", "2026-12-05T20:00:00Z", duration="3h0m0s")]}))
    url = f"{BASE}/twitch/videos/101/jobs"
    async with _client(boss) as c:
        r = await c.post(url, json={"account_id": acc.id, "start": 0, "end": 91 * 60})
        assert r.status_code == 422 and _code(r) == "twitch_bad_passage"
        assert "90 min au plus" in r.json()["detail"]["message"]
        r = await c.post(url, json={"account_id": acc.id, "start": 10, "end": 5})
        assert r.status_code == 422 and _code(r) == "twitch_bad_passage"
        r = await c.post(url, json={"account_id": acc.id, "start": 3 * 3600 - 60, "end": 3 * 3600 + 120})
        assert r.status_code == 422 and "fin du stream" in r.json()["detail"]["message"]
        r = await c.post(f"{BASE}/twitch/videos/1x1/jobs", json={"account_id": acc.id, "start": 0, "end": 60})
        assert r.status_code == 404
        r = await c.post(url, json={"account_id": acc.id, "start": 3600, "end": 4800, "review": True})
    assert r.status_code == 200, r.text
    s = store.raw_job(r.json()["id"])["source"]
    assert s["kind"] == "twitch_vod" and (s["video_id"], s["start"], s["end"], s["duration"]) == ("101", 3600, 4800,
                                                                                                   1200)
    assert s["title"] == "Stream du 05/12/2026 : Partie classée (1:00:00–1:20:00)"


async def test_passage_is_cut_from_the_copy_or_downloaded_alone(pg_session, pc, monkeypatch):
    """F10 : copie sur le serveur → passage coupé par ffmpeg sans téléchargement ; sans copie (ou coupe ratée) →
    yt-dlp limité au passage."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    job = {"source": {"kind": "twitch_vod", "account_id": acc.id, "video_id": "101", "start": 60.0, "end": 90.0}}
    _copies(acc.id, {"101": _ready("101", store.now())}, {"101.mp4": 100})
    runs = []

    def ffmpeg(cmd, **kw):
        runs.append(cmd)
        Path(cmd[-1]).write_bytes(b"cut")
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(twitch, "subprocess", SimpleNamespace(run=ffmpeg, TimeoutExpired=subprocess.TimeoutExpired))
    dest = pc.root / "a" / "source.mp4"
    dest.parent.mkdir()
    assert twitch.fetch_vod(job, dest, lambda p, d=None: None) == dest and dest.read_bytes() == b"cut"
    assert runs[0][runs[0].index("-ss") + 1] == "60.00" and runs[0][runs[0].index("-t") + 1] == "30.00"
    assert str(config.TWITCH / str(acc.id) / "101.mp4") in runs[0] and pc.direct == []
    monkeypatch.setattr(twitch, "subprocess", SimpleNamespace(
        run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1), TimeoutExpired=subprocess.TimeoutExpired))
    twitch.fetch_vod(job, dest, lambda p, d=None: None)
    shutil.rmtree(config.TWITCH)
    twitch.fetch_vod(job, dest, lambda p, d=None: None)
    assert pc.direct == [("https://www.twitch.tv/videos/101", (60.0, 90.0))] * 2


@needs_ffmpeg
async def test_passage_cut_by_ffmpeg(pg_session, pc, tmp_path):
    """Vrai ffmpeg : passage de 2 s coupé dans une copie de 6 s."""
    copy = config.TWITCH / "1" / "5.mp4"
    copy.parent.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=6:size=160x90:rate=10",
                    "-g", "5", str(copy)], check=True)
    _copies(1, {"5": _ready("5", store.now())})
    dest = tmp_path / "cut.mp4"
    twitch.fetch_vod({"source": {"account_id": 1, "video_id": "5", "start": 2.0, "end": 4.0}}, dest,
                     lambda p, d=None: None)
    assert 1.5 <= render.probe_media(dest)["duration"] <= 2.6 and pc.direct == []


async def test_stream_erased_by_twitch_needs_a_copy(pg_session, pc):
    """F11 : stream effacé chez Twitch et sans copie → 409 `twitch_vod_expired` ; avec une copie → projet."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/videos", (404, {"message": "Not Found"}))
    async with _client(boss) as c:
        r = await c.post(f"{BASE}/twitch/videos/90/jobs", json={"account_id": acc.id, "start": 0, "end": 60})
        assert r.status_code == 409 and _code(r) == "twitch_vod_expired"
        _copies(acc.id, {"90": _ready("90", store.now())}, {"90.mp4": 10})
        r = await c.post(f"{BASE}/twitch/videos/90/jobs", json={"account_id": acc.id, "start": 0, "end": 60})
    assert r.status_code == 200, r.text
    assert store.raw_job(r.json()["id"])["source"]["title"].startswith("Stream du 04/12/2026 : Vieux stream")


# --------------------------------------------------------------------------- copies des streams


async def test_new_finished_archives_are_copied_when_the_switch_is_on(pg_session, pc):
    """F8 : interrupteur allumé → chaque archive terminée copiée (pas celle du stream en cours, ni une archive déjà
    effacée) dans twitch/<chaîne>/<vidéo>.mp4, une à la fois, sous un verrou qu'un second tour respecte ;
    interrupteur éteint → rien."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    recent = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
    older = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 86400))
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("100", recent, stream_id="S-LIVE"),
                                                       video("101", recent), video("102", older),
                                                       video("50", "2026-10-01T20:00:00Z")]}))
    pc.fake.on("GET", "/helix/streams", (200, {"data": [{"id": "S-LIVE", "type": "live"}]}))
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 2
    assert pc.direct == [("https://www.twitch.tv/videos/102", None), ("https://www.twitch.tv/videos/101", None)]
    d = config.TWITCH / str(acc.id)
    assert sorted(p.name for p in d.glob("*.mp4")) == ["101.mp4", "102.mp4"]
    copies = twitch.read_copies(acc.id)
    assert copies["101"]["state"] == "ready" and "100" not in copies and "50" not in copies
    [vq] = [query(r) for r in pc.fake.calls("/helix/videos")]
    assert vq["type"] == ["archive"] and vq["user_id"] == ["4242"]
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 0 and len(pc.direct) == 2
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("103", recent)]}))
    with open(config.TWITCH / ".fetch.lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert await asyncio.to_thread(twitch_copies.fetch_round) == 0
    async with _client(boss) as c:
        r = await c.put(f"{BASE}/twitch/storage/{acc.id}", json={"fetch": False})
        assert r.json() == {"account_id": acc.id, "fetch": False, "fetch_auto": True, "copies": 2, "used_bytes": 200}
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 0 and len(pc.direct) == 2


async def test_cap_retention_and_free_space(pg_session, pc, monkeypatch):
    """F9 : plafond dépassé → copies prêtes effacées de la plus ancienne à la plus récente, jamais celle d'un projet
    en cours ; copie plus vieille que la conservation effacée ; place libre sous le seuil → aucun téléchargement,
    `skipped_disk`."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    now = store.now()
    _copies(acc.id, {"1": _ready("1", now - 400), "2": _ready("2", now - 300), "3": _ready("3", now - 200),
                     "4": _ready("4", now - 100), "9": _ready("9", now - 8 * 86400)},
            {"1.mp4": 100, "2.mp4": 100, "3.mp4": 100, "4.mp4": 100, "9.mp4": 100, "4.f137.mp4.part": 5})
    busy = store.new_job({"kind": "twitch_vod", "account_id": acc.id, "video_id": "1", "start": 0, "end": 60}, {},
                         owner_user_id=boss.id)
    monkeypatch.setattr(config, "TWITCH_MAX_BYTES", 250)
    twitch_copies.cleanup({acc.id})
    copies = twitch.read_copies(acc.id)
    assert {k: v["state"] for k, v in copies.items()} == {"1": "ready", "2": "removed", "3": "removed",
                                                          "4": "ready", "9": "removed"}
    assert "plafond" in copies["2"]["error"] and "conservation" in copies["9"]["error"]
    d = config.TWITCH / str(acc.id)
    assert sorted(p.name for p in d.iterdir() if p.suffix != ".lock") == ["1.mp4", "4.mp4", "copies.json"]
    store.patch_job(busy["id"], status="done")
    monkeypatch.setattr(config, "TWITCH_MAX_BYTES", 150)
    twitch_copies.cleanup({acc.id})
    assert twitch.read_copies(acc.id)["1"]["state"] == "removed"
    twitch_copies.cleanup(set())
    assert not d.exists()
    monkeypatch.setattr(twitch_copies, "free_bytes", lambda: config.TWITCH_MIN_FREE_BYTES + 10)
    monkeypatch.setattr(config, "TWITCH_MAX_BYTES", 10**12)
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("7", time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7200)))]}))
    pc.fake.on("GET", "/helix/streams", (200, {"data": []}))
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 0 and pc.direct == []
    assert twitch.read_copies(acc.id)["7"]["state"] == "skipped_disk"
    async with _client(boss) as c:
        items = (await c.get(f"{BASE}/twitch/videos", params={"account_id": acc.id})).json()["items"]
    assert items[0]["copy"]["state"] == "skipped_disk"
    monkeypatch.setattr(twitch_copies, "free_bytes", lambda: 10**15)
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 1


async def test_stream_too_long_for_the_cap_is_not_downloaded(pg_session, pc, monkeypatch):
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    monkeypatch.setattr(config, "TWITCH_MAX_BYTES", 10**9)
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("8", time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7200)), duration="2h0m0s")]}))
    pc.fake.on("GET", "/helix/streams", (200, {"data": []}))
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 0
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 0 and pc.direct == []
    rec = twitch.read_copies(acc.id)["8"]
    assert rec["state"] == "skipped_disk" and rec["too_big"] is True


def _recent(hours=2):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 3600))


async def test_only_channels_of_cm_admins_are_copied(pg_session, pc):
    """Les streams d'un invité, ou d'une personne qui n'est plus admin de CM, ne sont pas copiés ; l'interrupteur
    reste réglable et `fetch_auto` le dit."""
    guest = await _user(pg_session, "g@t.dev", "app_clip")
    former = await _user(pg_session, "f@t.dev", "app_clip", admin=True)
    acc_guest = await _account(pg_session, guest, "1001")
    acc_former = await _account(pg_session, former, "1002")
    await pg_session.execute(update(UserApp).where(UserApp.user_id == former.id, UserApp.app == "cm")
                             .values(role="member"))
    await pg_session.commit()
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("7", _recent())]}))
    pc.fake.on("GET", "/helix/streams", (200, {"data": []}))
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 0
    assert pc.direct == [] and pc.fake.calls("/helix/videos") == []
    assert twitch.read_copies(acc_guest.id) == {} and twitch.read_copies(acc_former.id) == {}
    async with _client(guest) as c:
        r = await c.put(f"{BASE}/twitch/storage/{acc_guest.id}", json={"fetch": True})
    assert r.status_code == 200 and r.json()["fetch_auto"] is False


async def test_a_cut_download_counts_as_an_attempt(pg_session, pc, monkeypatch):
    """Téléchargement coupé (processus tué) : l'essai est déjà compté ; il repart au tour suivant, jamais plus de trois
    fois. La raison brute d'un échec va au journal, la note reste un message fixe."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("7", _recent())]}))
    pc.fake.on("GET", "/helix/streams", (200, {"data": []}))
    cuts = []

    class Killed(BaseException):
        pass

    def killed(url, dest, progress, section=None, max_bytes=None):
        cuts.append(url)
        raise Killed
    monkeypatch.setattr(source, "download_direct", killed)
    for n in (1, 2, 3):
        with pytest.raises(Killed):
            await asyncio.to_thread(twitch_copies.fetch_round)
        rec = twitch.read_copies(acc.id)["7"]
        assert (rec["state"], rec["attempts"]) == ("downloading", n)
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 0 and len(cuts) == 3
    rec = twitch.read_copies(acc.id)["7"]
    assert rec["state"] == "error" and rec["error"] == twitch_copies.FAILED


async def test_failed_copy_keeps_a_fixed_note(pg_session, pc, monkeypatch, caplog):
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("7", _recent())]}))
    pc.fake.on("GET", "/helix/streams", (200, {"data": []}))

    def fails(url, dest, progress, section=None, max_bytes=None):
        raise source.SourceError("détail brut de yt-dlp RAW-42")
    monkeypatch.setattr(source, "download_direct", fails)
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 0
    rec = twitch.read_copies(acc.id)["7"]
    assert (rec["state"], rec["error"], rec["attempts"]) == ("error", twitch_copies.FAILED, 1)
    assert "RAW-42" not in (config.TWITCH / str(acc.id) / "copies.json").read_text("utf-8")
    assert "RAW-42" in caplog.text


async def test_unknown_duration_is_skipped_and_size_is_bounded(pg_session, pc, monkeypatch):
    """Durée absente : pas de copie (`skipped` avec une note). Sinon `max_filesize` = min(plafond moins les copies lues
    par un projet, place libre moins le seuil)."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    _copies(acc.id, {"1": _ready("1", store.now())}, {"1.mp4": 400})
    store.new_job({"kind": "twitch_vod", "account_id": acc.id, "video_id": "1", "start": 0, "end": 60}, {},
                  owner_user_id=boss.id)
    pc.fake.on("GET", "/helix/videos", (200, {"data": [video("8", _recent(3), duration=""),
                                                       video("9", _recent(), duration="0h0m1s")]}))
    pc.fake.on("GET", "/helix/streams", (200, {"data": []}))
    monkeypatch.setattr(config, "TWITCH_MAX_BYTES", 10**7)
    monkeypatch.setattr(config, "TWITCH_MIN_FREE_BYTES", 10**6)
    monkeypatch.setattr(twitch_copies, "free_bytes", lambda: 5 * 10**6)
    assert await asyncio.to_thread(twitch_copies.fetch_round) == 1
    copies = twitch.read_copies(acc.id)
    assert copies["8"]["state"] == "skipped" and copies["8"]["error"]
    assert pc.direct == [("https://www.twitch.tv/videos/9", None)] and pc.max_bytes == [4 * 10**6]
    monkeypatch.setattr(twitch_copies, "free_bytes", lambda: 10**9)
    monkeypatch.setattr(config, "TWITCH_MAX_BYTES", 3 * 10**6)
    _copies(acc.id, {**twitch.read_copies(acc.id), "9": {"state": "queued", "duration": 0.5}})
    twitch_copies._fetch_one(acc.id, "9")
    assert pc.max_bytes[-1] == 3 * 10**6 - 400


async def test_drop_deletes_only_a_valid_copy_name(pg_session, pc):
    d = config.TWITCH / "5"
    outside = config.TWITCH / "6" / "1.mp4"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"x")
    _copies(5, {"1": _ready("1", store.now(), file="../6/1.mp4"), "2": _ready("2", store.now(), file="2.mp4\n")},
            {"2.mp4": 3})
    twitch_copies._drop(5, "1", "test")
    twitch_copies._drop(5, "2", "test")
    assert outside.exists() and (d / "2.mp4").exists()
    assert {r["state"] for r in twitch.read_copies(5).values()} == {"removed"}


async def test_round_runs_in_a_detached_low_priority_process(pc, monkeypatch):
    started = []
    monkeypatch.setattr(twitch_copies, "subprocess", SimpleNamespace(
        Popen=lambda cmd, **kw: started.append((cmd, kw)), STDOUT=subprocess.STDOUT, DEVNULL=subprocess.DEVNULL))
    assert twitch_copies.launch_round() is True
    [(cmd, kw)] = started
    assert cmd == ["nice", "-n", "10", sys.executable, "-m", "src.cm.apps.clip.twitch_copies"]
    assert kw["start_new_session"] is True and kw["stdin"] == subprocess.DEVNULL
    with open(config.TWITCH / ".fetch.lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert twitch_copies.launch_round() is False
    assert len(started) == 1


async def test_list_cache_stays_bounded(monkeypatch):
    twitch._cache.clear()
    monkeypatch.setitem(twitch._cache, ("old",), (time.time() - twitch.LIST_TTL_S - 1, {}))

    async def page():
        return {}
    for i in range(300):
        await twitch._cached((i,), page)
    assert len(twitch._cache) <= twitch.LIST_CACHE_MAX and ("old",) not in twitch._cache and (299,) in twitch._cache
    twitch._cache.clear()


async def test_disconnect_erases_copies_and_keeps_projects(pg_session, pc):
    """F12 : déconnexion → copies des streams de la chaîne effacées du disque, interrupteur oublié, projets gardés."""
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    keep = await _account(pg_session, boss, "5151")
    _copies(acc.id, {"1": _ready("1", store.now())}, {"1.mp4": 10})
    _copies(keep.id, {"2": _ready("2", store.now())}, {"2.mp4": 10})
    store.set_twitch_fetch(acc.id, False)
    job = store.new_job({"kind": "twitch_vod", "account_id": acc.id, "video_id": "1", "start": 0, "end": 60}, {},
                        owner_user_id=boss.id)
    pc.fake.on("POST", "/oauth2/revoke", (200, {}))
    async with _client(boss) as c:
        assert (await c.delete(f"/api/cm/twitch/accounts/{acc.id}")).json() == {"ok": True}
    assert not (config.TWITCH / str(acc.id)).exists() and (config.TWITCH / str(keep.id) / "2.mp4").exists()
    assert store.raw_job(job["id"]) is not None
    assert "twitch_fetch_off" in store.raw_settings() and store.raw_settings()["twitch_fetch_off"] == []


# --------------------------------------------------------------------------- accès et erreurs


def _twitch_routes():
    for r in twitch_router.router.routes:
        if isinstance(r, APIRoute):
            for m in sorted(r.methods - {"HEAD"}):
                yield m, r.path


async def test_access_follows_the_import_rights(pg_session, pc):
    """F13 : sans app Clip → 403 `clip_off` partout ; un invité avec l'app Clip (sans « recherche et liens ») liste et
    lance comme pour un fichier importé, avec les limites des invités ; la chaîne d'une autre personne → 404 partout."""
    anna = await _user(pg_session, "anna@t.dev")
    guest = await _user(pg_session, "g@t.dev", "app_clip")
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    mine = await _account(pg_session, guest, "8080")
    routes = list(_twitch_routes())
    assert len(routes) == 6
    bodies = {"POST": {"account_id": acc.id, "clip_ids": ["A1"], "start": 0, "end": 60}, "PUT": {"fetch": True}}

    def url(path):
        return BASE + path.replace("{video_id}", "101").replace("{account_id}", str(acc.id))
    async with _client(anna) as c:
        for method, path in routes:
            r = await c.request(method, url(path), params={"account_id": acc.id}, json=bodies.get(method))
            assert r.status_code == 403 and _code(r) == "clip_off", (method, path, r.text)
    async with _client(guest) as c:
        for method, path in routes:
            if path == "/twitch/storage":
                continue
            r = await c.request(method, url(path), params={"account_id": acc.id}, json=bodies.get(method))
            assert r.status_code == 404 and _code(r) == "twitch_not_found", (method, path, r.text)
        assert (await c.get(f"{BASE}/twitch/storage")).json()["accounts"] == [
            {"account_id": mine.id, "fetch": True, "fetch_auto": False, "copies": 0, "used_bytes": 0}]
        pc.fake.on("GET", "/helix/clips", lambda req: (200, {"data": [clip(i, broadcaster="8080")
                                                                       for i in query(req)["id"]]}))
        r = await c.post(f"{BASE}/twitch/clips/jobs", json={"account_id": mine.id, "clip_ids": ["A1", "A2"]})
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(body["items"]) == 1 and body["refused"]["count"] == 1 and body["refused"]["limit"] == "active"
        assert store.raw_job(body["items"][0]["id"])["limited"] is True
        r = await c.post(f"{BASE}/twitch/clips/jobs", json={"account_id": mine.id, "clip_ids": ["A3"]})
        assert r.status_code == 429 and _code(r) == "clip_quota"
    assert store.quota(guest.id)["used"] == {"projects": 1, "minutes": 0.5, "claude": 0, "active": 1}
    assert pc.fake.calls("/helix/videos") == []


@pytest.mark.parametrize("reply, status, code", [
    ((429, {"message": "Too Many Requests"}), 429, "twitch_rate_limited"),
    ((503, {"message": "down"}), 502, "twitch_unavailable"),
])
async def test_twitch_errors_become_named_errors(pg_session, pc, reply, status, code):
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss)
    pc.fake.on("GET", "/helix/clips", reply)
    async with _client(boss) as c:
        r = await c.get(f"{BASE}/twitch/clips", params={"account_id": acc.id})
    assert r.status_code == status and _code(r) == code


async def test_channel_to_reconnect_and_twitch_not_configured(pg_session, pc, monkeypatch):
    boss = await _user(pg_session, "boss@t.dev", admin=True)
    acc = await _account(pg_session, boss, needs_reconnect=True)
    async with _client(boss) as c:
        r = await c.get(f"{BASE}/twitch/videos", params={"account_id": acc.id})
        assert r.status_code == 409 and _code(r) == "twitch_reconnect"
        monkeypatch.setattr(settings, "TWITCH_CLIENT_ID", None)
        r = await c.get(f"{BASE}/twitch/clips", params={"account_id": acc.id})
        assert r.status_code == 503 and _code(r) == "twitch_disabled"
        assert (await c.put(f"{BASE}/twitch/storage/{acc.id}", json={"fetch": False})).status_code == 200
    assert pc.fake.requests == []


async def test_passage_download_asks_yt_dlp_for_the_passage_only(monkeypatch, tmp_path):
    """yt-dlp limité au passage, 1080p au plus, jamais par le relais du PC (même réglé « toujours »)."""
    seen = {}

    class YDL:
        def __init__(self, opts):
            seen.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            seen["url"] = url
            Path(seen["outtmpl"].replace("%(ext)s", "mp4")).write_bytes(b"v")
    for name, sub in (("ROOT", ""), ("JOBS", "jobs"), ("UPLOADS", "uploads"), ("MODELS", "models"),
                      ("SETTINGS_FILE", "settings.json")):
        monkeypatch.setattr(config, name, tmp_path / sub if sub else tmp_path)
    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=YDL))
    monkeypatch.setattr(source, "_download_pc", lambda *a, **k: pytest.fail("pas de relais du PC"))
    store.save_settings({"pc_url": "https://pc.test", "pc_token": "t", "pc_always": True})
    dest = tmp_path / "v" / "source.mp4"
    assert source.download_direct("https://www.twitch.tv/videos/101", dest, lambda p, d=None: None,
                                  section=(60.0, 90.0)) == dest
    assert seen["url"] == "https://www.twitch.tv/videos/101" and "height<=1080" in seen["format"]
    assert seen["download_ranges"]({}, None) == [{"start_time": 60.0, "end_time": 90.0}]


async def test_stream_refused_by_twitch_has_its_own_message(monkeypatch, tmp_path):
    class YDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            raise RuntimeError("ERROR: HTTP Error 403: Forbidden")
    for name, sub in (("ROOT", ""), ("SETTINGS_FILE", "settings.json")):
        monkeypatch.setattr(config, name, tmp_path / sub if sub else tmp_path)
    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=YDL))
    with pytest.raises(source.SourceError) as e:
        source.download_direct("https://www.twitch.tv/videos/101", tmp_path / "s.mp4", lambda p, d=None: None)
    assert str(e.value) == source.TWITCH_REFUSED
    with pytest.raises(source.SourceError) as e:
        source.download_direct("https://vimeo.com/1", tmp_path / "s.mp4", lambda p, d=None: None)
    assert str(e.value) == source.BLOCKED_HINT
