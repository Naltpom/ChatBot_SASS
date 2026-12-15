"""Proto Cut (cm.chapote.fr/admin/proto-cut) : fonctions pures (filtres de recherche YouTube, pics d'audience,
recalage des clips, sous-titres mot à mot, cadrage, projet HyperFrames, plages HTTP) et API (superadmins seulement,
secrets jamais renvoyés, import par morceaux, lecture des fichiers par plages). Sans base, sans réseau, sans ffmpeg."""
import base64
import json

import httpx
import pytest
from fastapi import FastAPI

from src.core.database import get_db
from src.core.security import get_current_user


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Proto Cut pointé sur un dossier jetable, sans lancer de processus de travail."""
    from src.cm.apps.clip import config, pipeline
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "HEAVY_LOCK", tmp_path / ".heavy.lock")
    from src.cm.apps.clip import notify
    class Calls(list):
        pass
    launched = Calls()
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": launched.append((job_id, mode)))
    monkeypatch.setattr(pipeline, "launch_review", lambda job_id: launched.append((job_id, "review-render")))
    notices = []
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: notices.append((job.get("id"), event, job.get("owner_user_id"))))
    launched.notices = notices
    from src.cm.apps.clip import publications

    async def no_publications(db, jobs):   # sans base : état de publication testé par test_clip_publications.py
        return None
    monkeypatch.setattr(publications, "attach", no_publications)
    return launched


class _User:
    def __init__(self, superadmin=True):
        # admin de cm : le propriétaire de la plateforme (pas de base dans ces tests)
        self.id, self.email, self.is_superadmin, self.is_platform_owner = 1, "admin@test", superadmin, superadmin


def _client(superadmin=True):
    from src.cm.apps.clip.router import router
    app = FastAPI()
    app.include_router(router)

    async def _db():
        yield None
    app.dependency_overrides[get_current_user] = lambda: _User(superadmin)
    app.dependency_overrides[get_db] = _db
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


BASE = "/api/cm/admin/proto-cut"


# --------------------------------------------------------------------------- fonctions pures

def test_search_filter_matches_youtube_codes():
    from src.cm.apps.clip.source import search_filter
    assert search_filter("relevance", cc=True) == "EgIwAQ=="           # filtre « Creative Commons » de YouTube
    assert search_filter("views", cc=False) == "CAM="                  # tri par nombre de vues
    raw = base64.b64decode(search_filter("views", cc=True, duration="long", upload="month"))
    assert raw == bytes([0x08, 3, 0x12, 6, 0x08, 4, 0x18, 2, 0x30, 1])


def test_peaks_skip_intro_and_keep_distinct_maxima():
    from src.cm.apps.clip.source import peaks
    hm = [[i * 10, i * 10 + 10, v] for i, v in enumerate([1.0, .2, .3, .9, .3, .2, .25, .8, .79, .2] + [.1] * 10)]
    p = peaks(hm, n=5)
    assert [x["t"] for x in p] == [35.0, 75.0]          # pic du tout début ignoré, 80 s trop près de 75 s
    assert peaks([]) == []


def test_snap_aligns_on_sentences_within_bounds():
    from src.cm.apps.clip.analyze import finalize, snap
    segs = [{"s": i * 5.0, "e": i * 5.0 + 4.8, "t": f"Phrase {i}."} for i in range(40)]
    s, e = snap({"start": 21.0, "end": 52.0}, segs, 20, 40, 200)
    assert s == pytest.approx(19.92) and 20 <= e - s <= 41
    clips = finalize({"clips": [{"start": 10, "end": 40, "score": 40, "title": "b", "hook": "", "hashtags": ["x y"]},
                                {"start": 12, "end": 42, "score": 90, "title": "a", "hook": "", "hashtags": ["#ok"]},
                                {"start": 100, "end": 130, "score": 60, "title": "c", "hook": "", "hashtags": []}]},
                     segs, {"clips": 5, "min_sec": 20, "max_sec": 40}, 200)
    assert [c["title"] for c in clips] == ["a", "c"]    # meilleur score d'abord, chevauchement écarté
    assert [c["id"] for c in clips] == ["c1", "c2"] and clips[0]["hashtags"] == ["#ok"]


def test_heuristic_uses_peaks_without_key():
    from src.cm.apps.clip.analyze import heuristic
    segs = [{"s": i * 5.0, "e": i * 5.0 + 4.8, "t": f"Mot{i} deux trois"} for i in range(60)]
    raw = heuristic({"duration": 300, "peaks": [{"t": 150, "value": 1}]}, segs, {"clips": 3, "min_sec": 20, "max_sec": 40})
    assert len(raw["clips"]) == 3 and raw["clips"][0]["start"] == 135.0


def test_ass_highlights_spoken_word_and_hook():
    from src.cm.apps.clip.subtitles import build_ass, groups
    words = [{"w": w, "s": 10 + i * 0.4, "e": 10.35 + i * 0.4} for i, w in enumerate("Salut à tous. On {va} voir ça".split())]
    g = groups(words, 3, 20)
    assert [len(x) for x in g] == [3, 3, 1]             # coupé après « tous. » puis à 3 mots
    ass = build_ass(words, 10, 14, "karaoke", "Le secret")
    assert "PlayResX: 1080" in ass and "Montserrat ExtraBold" in ass
    assert ass.count("Style: Hook") == 1 and "Le secret" in ass
    assert "{\\c&H0000D4FF&\\fscx112\\fscy112}SALUT" in ass   # 1er mot surligné en jaune, en majuscules
    assert "(VA)" in ass                                       # accolades neutralisées (pas de balise ASS injectée)
    sobre = build_ass(words, 10, 14, "sobre")
    assert "\\c&H" not in sobre.split("[Events]")[1]


def test_crop_filter_follows_shots():
    from src.cm.apps.clip.reframe import crop_filter, plan
    f = crop_filter([(0.0, 0.3), (4.0, 0.7)], 1920, 1080, 1080, 1920)
    assert f.startswith("crop=608:1080:if(lt(t\\,4.00)\\,272\\,1040):0,scale=1080:1920")
    assert plan([(0, None)], 0.3) == [(0.0, 0.5)]
    still = plan([(t / 2, 0.5) for t in range(20)], 0.3)
    assert len(still) == 1


def test_hyperframes_composition():
    from src.cm.apps.clip.hyperframes import composition
    words = [{"w": "Bonjour", "s": 5.0, "e": 5.4}, {"w": "<tous>", "s": 5.5, "e": 5.9}]
    html = composition(words, {"start": 5.0, "end": 9.0, "hook": "Écoute ça", "title": "T"}, "karaoke")
    assert 'data-composition-id="main"' in html and 'data-duration="4.0"' in html
    assert 'src="assets/video.mp4"' in html and 'data-has-audio="true"' in html
    assert "&lt;TOUS&gt;" in html and 'window.__timelines["main"] = tl' in html
    assert 'id="hook"' in html


def test_parse_range():
    from src.cm.apps.clip.router import parse_range
    assert parse_range("bytes=0-99", 1000) == (0, 99)
    assert parse_range("bytes=900-", 1000) == (900, 999)
    assert parse_range("bytes=-100", 1000) == (900, 999)
    assert parse_range("bytes=2000-", 1000) is None
    assert parse_range(None, 1000) is None


# --------------------------------------------------------------------------- API

@pytest.mark.asyncio
async def test_person_with_clip_not_admin_cannot_change_settings(pc):
    """Clip sans être admin de CM (accès complet testé sur une vraie base : test_clip_access.py) : réglages
    refusés, et ceux qui restent visibles sans aucun secret."""
    from src.cm.apps.clip.router import Person, clip_person
    async with _client(superadmin=False) as c:
        c._transport.app.dependency_overrides[clip_person] = lambda: Person(_User(False), admin=False, relay=False)
        assert (await c.put(f"{BASE}/settings", json={"clips": 3})).status_code == 403
        assert (await c.get(f"{BASE}/costs")).status_code == 403
        body = (await c.get(f"{BASE}/settings")).json()
        assert body["access"] == {"admin": False, "relay": False} and body["quota"]["left"]["projects"] == 3
        assert not {"has_key", "key_hint", "pc_url", "model", "effort", "guest_keep"} & set(body)


@pytest.mark.asyncio
async def test_settings_never_return_secrets(pc):
    async with _client() as c:
        r = await c.put(f"{BASE}/settings", json={"anthropic_key": "nope"})
        assert r.status_code == 422
        r = await c.put(f"{BASE}/settings", json={"anthropic_key": "sk-ant-api03-SECRETSECRET-abcd", "cookies": "# cookies",
                                                  "clips": 4, "model": "claude-sonnet-5-5"})
        assert r.status_code == 200
        body = r.json()
        assert body["has_key"] and body["key_hint"] == "sk-ant-…abcd" and body["has_cookies"] and body["clips"] == 4
        assert "SECRET" not in r.text
        from src.cm.apps.clip import config, store
        assert "SECRET" not in config.SETTINGS_FILE.read_text()     # chiffré sur disque
        assert store.secret("anthropic_key") == "sk-ant-api03-SECRETSECRET-abcd"
        r = await c.put(f"{BASE}/settings", json={"anthropic_key": ""})   # effacer la clé
        assert r.json()["has_key"] is False


@pytest.mark.asyncio
async def test_upload_in_chunks_then_job(pc):
    async with _client() as c:
        r = await c.post(f"{BASE}/uploads", json={"name": "../../ma vidéo.mp4", "size": 10})
        uid = r.json()["upload_id"]
        assert (await c.post(f"{BASE}/jobs", json={"upload_id": uid})).status_code == 409   # incomplet
        assert (await c.put(f"{BASE}/uploads/{uid}?offset=4", content=b"x")).status_code == 409
        assert (await c.put(f"{BASE}/uploads/{uid}?offset=0", content=b"01234")).json()["received"] == 5
        assert (await c.put(f"{BASE}/uploads/{uid}?offset=0", content=b"01234")).json()["received"] == 5   # renvoi
        assert (await c.put(f"{BASE}/uploads/{uid}?offset=5", content=b"56789")).json()["complete"] is True
        r = await c.post(f"{BASE}/jobs", json={"upload_id": uid, "clips": 2, "min_sec": 15, "max_sec": 30})
        assert r.status_code == 200
        job = r.json()
        assert job["source"]["file_name"] == "ma vidéo.mp4" and job["options"]["clips"] == 2
        assert pc == [(job["id"], "full")]
        assert pc.notices == [(job["id"], "started", 1)]                    # notification « Projet lancé » au superadmin
        listed = (await c.get(f"{BASE}/jobs")).json()["items"]
        assert [j["id"] for j in listed] == [job["id"]]
        assert (await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "min_sec": 40, "max_sec": 30})).status_code == 422


@pytest.mark.asyncio
async def test_clip_files_served_by_range_and_edit(pc):
    from src.cm.apps.clip import store
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 120, "title": "Vidéo"},
                        {"clips": 3, "min_sec": 20, "max_sec": 60, "style": "karaoke", "layout": "auto"})
    jid = job["id"]
    store.update_job(jid, lambda j: j.update(status="done", clips=[{"id": "c1", "start": 10, "end": 40, "title": "Un titre !",
                                                                    "hook": "", "status": "done"}]))
    d = store.job_dir(jid) / "clips" / "c1"
    d.mkdir(parents=True)
    (d / "clip.mp4").write_bytes(bytes(range(256)) * 4)
    async with _client() as c:
        r = await c.get(f"{BASE}/jobs/{jid}/clips/c1/clip.mp4", headers={"Range": "bytes=1000-"})
        assert r.status_code == 206 and r.headers["content-range"] == "bytes 1000-1023/1024" and len(r.content) == 24
        r = await c.get(f"{BASE}/jobs/{jid}/clips/c1/clip.mp4?dl=1")
        assert r.status_code == 200 and 'filename="un-titre.mp4"' in r.headers["content-disposition"]
        assert (await c.get(f"{BASE}/jobs/{jid}/clips/c1/source.mp4")).status_code == 404
        assert (await c.get(f"{BASE}/jobs/..%2Fx/clips/c1/clip.mp4")).status_code == 404
        r = await c.patch(f"{BASE}/jobs/{jid}/clips/c1", json={"caption": "Nouvelle légende"})
        assert r.json()["clips"][0]["status"] == "done" and pc == []          # texte seul : pas de re-rendu
        r = await c.patch(f"{BASE}/jobs/{jid}/clips/c1", json={"end": 45, "style": "pop"})
        assert r.json()["clips"][0]["status"] == "todo" and pc == [(jid, "render:c1")]
        assert (await c.patch(f"{BASE}/jobs/{jid}/clips/c1", json={"end": 500})).status_code in (409, 422)


def test_auto_clip_count_grows_with_duration():
    from src.cm.apps.clip.analyze import auto_count, build_user, heuristic, with_count
    assert auto_count(120, 20) == 3 and auto_count(600, 20) == 6 and auto_count(1800, 20) == 11
    assert auto_count(9000, 20) == 15 and auto_count(40, 20) == 1          # jamais plus que la vidéo ne contient
    o = with_count({"clips": 0, "min_sec": 20, "max_sec": 60}, 600)
    assert o["auto"] and o["clips"] == 6
    assert with_count({"clips": 4, "min_sec": 20, "max_sec": 60}, 600) == {"clips": 4, "min_sec": 20, "max_sec": 60, "auto": False}
    assert "6 au plus" in build_user({"title": "T", "duration": 600}, o)
    segs = [{"s": i * 5.0, "e": i * 5.0 + 4.8, "t": "Phrase."} for i in range(120)]
    raw = heuristic({"duration": 600, "peaks": [{"t": 300, "value": 1}]}, segs, o)
    assert len(raw["clips"]) == 1                                          # Auto + pics : seulement les pics


@pytest.mark.asyncio
async def test_most_popular_parses_videos(monkeypatch):
    from src.services import youtube_service as yt
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        return httpx.Response(200, json={"items": [
            {"id": "a1", "snippet": {"title": "Long", "channelTitle": "C", "publishedAt": "2026-12-02T08:00:00Z",
                                     "thumbnails": {"high": {"url": "https://i.ytimg.com/a1.jpg"}}},
             "statistics": {"viewCount": "123456"}, "contentDetails": {"duration": "PT12M3S"}, "status": {"license": "creativeCommon"}},
            {"id": "b2", "snippet": {"title": "Court"}, "statistics": {}, "contentDetails": {"duration": "PT45S"}, "status": {"license": "youtube"}}]})
    monkeypatch.setattr(yt, "_transport", httpx.MockTransport(handler))
    items = await yt.most_popular("tok", "FR", "27")
    assert seen["chart"] == "mostPopular" and seen["regionCode"] == "FR" and seen["videoCategoryId"] == "27"
    assert items[0]["duration"] == 723 and items[0]["views"] == 123456 and items[0]["license"] == "Creative Commons"
    assert items[1]["license"] is None


@pytest.mark.asyncio
async def test_trending_needs_a_connected_channel(pc):
    from src.cm.apps.clip.router import router

    class _Res:
        def scalars(self):
            return self

        def all(self):
            return []

    class _Db:
        async def execute(self, *_a, **_k):
            return _Res()

    app = FastAPI()
    app.include_router(router)

    async def _db():
        yield _Db()
    app.dependency_overrides[get_current_user] = lambda: _User()
    app.dependency_overrides[get_db] = _db
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get(f"{BASE}/trending?region=FR")
        assert r.status_code == 409 and "Connectez une chaîne YouTube" in r.json()["detail"]
        assert (await c.get(f"{BASE}/trending?region=france")).status_code == 422


def test_download_refuses_a_video_longer_than_the_cap(pc, monkeypatch, tmp_path):
    """yt-dlp reçoit un filtre de durée : vidéo plus longue que `max_seconds` → rien de téléchargé, erreur lisible ;
    plus courte, ou sans plafond : acceptée."""
    from contextlib import contextmanager
    from src.cm.apps.clip import source
    seen = []

    @contextmanager
    def ydl(opts=None):
        class Y:
            def extract_info(self, url, download):
                for d in (4000, 3000):
                    seen.append(opts["match_filter"]({"duration": d}, incomplete=False))
                if seen[0] is None:
                    (tmp_path / "source.mp4").write_bytes(b"v")
        yield Y()
    monkeypatch.setattr(source, "_ydl", ydl)
    with pytest.raises(source.SourceError, match=r"^Vidéo trop longue \(67 min\) : 60 min au plus\.$"):
        source.download("https://youtu.be/x", tmp_path / "source.mp4", lambda *a: None, 3600)
    assert seen[1] is None and not (tmp_path / "source.mp4").exists()
    seen.clear()
    assert source.download("https://youtu.be/x", tmp_path / "source.mp4", lambda *a: None) == tmp_path / "source.mp4"
    assert seen == [None, None]


def test_limited_links_skip_the_generic_extractor(pc, monkeypatch, tmp_path):
    """Lien d'une personne limitée : yt-dlp sans l'extracteur générique (qui suivrait une redirection vers le réseau
    du serveur), pour la fiche et le téléchargement ; option reconnue par la version installée."""
    from contextlib import contextmanager
    import yt_dlp
    from src.cm.apps.clip import source
    seen = []

    @contextmanager
    def ydl(opts=None):
        seen.append((opts or {}).get("allowed_extractors"))

        class Y:
            def extract_info(self, url, download):
                (tmp_path / "source.mp4").write_bytes(b"v")
                return {"id": "x", "title": "T"}
        yield Y()
    monkeypatch.setattr(source, "_ydl", ydl)
    source.probe("https://youtu.be/x", limited=True)
    source.download("https://youtu.be/x", tmp_path / "source.mp4", lambda *a: None, limited=True)
    source.probe("https://youtu.be/x")
    source.download("https://youtu.be/x", tmp_path / "source.mp4", lambda *a: None)
    assert seen == [["default", "-generic"]] * 2 + [None] * 2
    with yt_dlp.YoutubeDL({**source.LIMITED_EXTRACTORS, "quiet": True}) as y:
        assert "Generic" not in y._ies and "Youtube" in y._ies


def test_download_falls_back_to_pc_when_youtube_blocks(pc, monkeypatch, tmp_path):
    """YouTube refuse le serveur → le PC télécharge, cm rapatrie le fichier puis le fait effacer ; sans relais : l'erreur."""
    from src.cm.apps.clip import source, store
    calls = []

    def blocked(url, dest, progress, max_seconds=None, limited=False):
        raise source.SourceError(source.BLOCKED_HINT)
    monkeypatch.setattr(source, "_download_local", blocked)
    with pytest.raises(source.SourceError):
        source.download("https://youtu.be/x", tmp_path / "source.mp4", lambda *a: None)

    store.save_settings({"pc_url": "https://pc.test", "pc_token": "SECRETPC"})
    states = iter([{"etat": "en_cours", "progres": 0.5}, {"etat": "fini", "taille": 6}])

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, req.headers.get("authorization")))
        if req.method == "POST":
            return httpx.Response(202, json={"id": "a" * 32, "etat": "attente"})
        if req.url.path.endswith("/video"):
            return httpx.Response(200, content="vidéo".encode())
        if req.method == "DELETE":
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(200, json=next(states))
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(httpx, "request", lambda *a, **k: httpx.Client(transport=transport).request(*a, **{x: y for x, y in k.items() if x != "timeout"}))
    monkeypatch.setattr(httpx, "stream", lambda *a, **k: httpx.Client(transport=transport).stream(*a, **{x: y for x, y in k.items() if x != "timeout"}))
    monkeypatch.setattr(source.time, "sleep", lambda s: None)
    out = source.download("https://youtu.be/x", tmp_path / "source.mp4", lambda *a: None)
    assert out.read_bytes() == "vidéo".encode()
    assert [c[:2] for c in calls] == [("POST", "/relais/telechargements"), ("GET", f"/relais/telechargements/{'a' * 32}"),
                                      ("GET", f"/relais/telechargements/{'a' * 32}"), ("GET", f"/relais/telechargements/{'a' * 32}/video"),
                                      ("DELETE", f"/relais/telechargements/{'a' * 32}")]
    assert all(c[2] == "Bearer SECRETPC" for c in calls)
    assert store.public_settings()["has_pc_token"] and "SECRETPC" not in json.dumps(store.public_settings())


@pytest.mark.asyncio
async def test_pc_url_must_be_https(pc):
    async with _client() as c:
        assert (await c.put(f"{BASE}/settings", json={"pc_url": "http://pc.test"})).status_code == 422
        r = await c.put(f"{BASE}/settings", json={"pc_url": "https://pc.test/", "pc_always": True})
        assert r.json()["pc_url"] == "https://pc.test" and r.json()["pc_always"] is True


@pytest.mark.asyncio
async def test_suggestions_need_a_key_then_use_title_and_thumbnail(pc, monkeypatch):
    import anthropic
    from types import SimpleNamespace
    seen = {}

    class FakeMessages:
        def create(self, **kw):
            seen.update(kw)
            text = json.dumps({"suggestions": [{"label": "Les conseils", "instruction": "Garde les conseils concrets."}]})
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)], model=kw["model"],
                                   usage=SimpleNamespace(input_tokens=2000, output_tokens=300, cache_read_input_tokens=0,
                                                         cache_creation_input_tokens=0))

    class FakeClient:
        def __init__(self, **kw):
            self.beta = SimpleNamespace(messages=FakeMessages())
    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    src = {"title": "Podcast business", "description": "On parle d'argent", "thumbnail": "https://i.ytimg.com/vi/x/hq.jpg",
           "chapters": [{"start": 0, "title": "Intro"}], "evil": "x"}
    async with _client() as c:
        assert (await c.post(f"{BASE}/suggestions", json={"source": src})).status_code == 409
        await c.put(f"{BASE}/settings", json={"anthropic_key": "sk-ant-api03-XYZXYZXYZXYZ"})
        r = await c.post(f"{BASE}/suggestions", json={"source": src})
        assert r.status_code == 200 and r.json()["items"] == [{"label": "Les conseils", "instruction": "Garde les conseils concrets."}]
        assert r.json()["cost"]["model"] == "claude-haiku-5-5" and r.json()["cost"]["usd"] == round((2000 * 0.1 + 300 * 0.5) / 1e6, 6)
    from src.cm.apps.clip import costs
    assert [(e["tool"], e["user_id"]) for e in costs.entries()] == [("idees", 1)]   # relevé avec la personne
    content = seen["messages"][0]["content"]
    assert content[0] == {"type": "image", "source": {"type": "url", "url": "https://i.ytimg.com/vi/x/hq.jpg"}}
    assert "Podcast business" in content[1]["text"] and "On parle d'argent" in content[1]["text"] and "evil" not in content[1]["text"]
    assert seen["output_config"]["format"]["type"] == "json_schema"


def test_stale_jobs_resume_after_restart(pc, monkeypatch):
    """Projet « en cours » sans signe de vie (déploiement) : relancé une fois, à son mode, clips en cours remis à faire ;
    projet vivant ou fini : rien ; trop de reprises : erreur."""
    from src.cm.apps.clip import pipeline, store
    launched = []
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": launched.append((job_id, mode, message)))
    dead = store.new_job({"kind": "url", "url": "https://x.test/a"}, {})["id"]
    alive = store.new_job({"kind": "url", "url": "https://x.test/b"}, {})["id"]
    done = store.new_job({"kind": "url", "url": "https://x.test/c"}, {})["id"]
    old = store.now() - 600
    store.update_job(dead, lambda j: j.update(status="running", heartbeat=old, mode="render:c2",
                                              clips=[{"id": "c2", "status": "running"}]))
    store.update_job(alive, lambda j: j.update(status="running", heartbeat=store.now()))
    store.update_job(done, lambda j: j.update(status="done", heartbeat=old))
    assert store.read_job(dead)["status"] == "interrupted"
    assert pipeline.resume_stale() == [dead]
    assert launched[0][:2] == (dead, "render:c2") and "Reprise" in launched[0][2]
    j = store.raw_job(dead)
    assert j["resumes"] == 1 and j["clips"][0]["status"] == "todo"
    assert pipeline.resume_stale() == []                      # heartbeat rafraîchi : pas deux fois
    store.update_job(dead, lambda j: j.update(heartbeat=old, resumes=pipeline.MAX_RESUMES))
    assert pipeline.resume_stale() == [] and store.raw_job(dead)["status"] == "error"


@pytest.mark.asyncio
async def test_upload_state_for_resume(pc):
    async with _client() as c:
        uid = (await c.post(f"{BASE}/uploads", json={"name": "v.mp4", "size": 10})).json()["upload_id"]
        await c.put(f"{BASE}/uploads/{uid}?offset=0", content=b"01234")
        assert (await c.get(f"{BASE}/uploads/{uid}")).json() == {"received": 5, "size": 10}
        assert (await c.get(f"{BASE}/uploads/zz")).status_code == 404


def test_costs_by_model_and_job(pc):
    from src.cm.apps.clip import costs
    assert costs.usd("claude-opus-5-5", 1_000_000, 100_000) == 6.0
    assert costs.usd("claude-haiku-5-5", 10_000, 1_000) == round((10_000 * 0.10 + 1_000 * 0.50) / 1e6, 6)
    assert costs.usd("claude-haiku-5-5", 200_000, 0) == 0.1                     # tarif long contexte
    assert costs.usd("claude-opus-5-5", 0, 0, cache_read=1_000_000) == 0.2       # lecture du cache : 5 %
    a = costs.record("idees", {"model": "claude-haiku-5-5", "input_tokens": 1000, "output_tokens": 200, "usd": 0.0002})
    costs.record("selection", {"model": "claude-opus-5-5", "input_tokens": 50000, "output_tokens": 2000, "usd": 0.24}, "job1")
    costs.attach([a["id"]], "job1")
    s = costs.of_job("job1")
    assert s["calls"] == 2 and s["usd"] == 0.2402 and set(s["by_model"]) == {"claude-haiku-5-5", "claude-opus-5-5"}
    assert s["by_tool"]["idees"]["calls"] == 1


@pytest.mark.asyncio
async def test_link_with_own_file_keeps_youtube_sheet(pc):
    """Lien YouTube + fichier importé : la fiche (titre, courbe) vient du lien, la vidéo du fichier."""
    async with _client() as c:
        uid = (await c.post(f"{BASE}/uploads", json={"name": "telecharge.mp4", "size": 3})).json()["upload_id"]
        await c.put(f"{BASE}/uploads/{uid}?offset=0", content=b"abc")
        src = {"url": "https://www.youtube.com/watch?v=x", "title": "Le vrai titre", "heatmap": [[0, 1, 0.5]], "views": 10}
        job = (await c.post(f"{BASE}/jobs", json={"url": src["url"], "source": src, "upload_id": uid})).json()
        assert job["source"]["kind"] == "url" and job["source"]["upload_id"] == uid and job["source"]["title"] == "Le vrai titre"
        assert job["source"]["file_name"] == "telecharge.mp4" and job["source"]["probed"] is True


def test_notification_texts_and_catalog():
    from src.cm.apps.clip.notify import _body
    from src.services import cm_notif_catalog as catalog
    t = catalog.TYPES["protocut"]
    assert t.feature == "app_clip" and t.category == "clip" and catalog.BELL_KINDS["protocut"] == "protocut"
    job = {"id": "j1", "source": {"title": "Podcast"}, "clips": [{"status": "done"}, {"status": "done"}, {"status": "error"}]}
    assert _body(job, "done") == "« Podcast » : 2 clips prêts"
    assert _body({**job, "error": "YouTube refuse"}, "blocked") == "« Podcast » : YouTube refuse"
    assert "redémarrage" in _body(job, "resumed")


def test_tiktok_caps_hashtags_at_five():
    from src.services.platforms.base import _cap_hashtags, _with_hashtags
    t = _with_hashtags("Le piano #fantome joue", ["piano", "clair", "lune", "ghost", "music", "cover"])
    assert _cap_hashtags(t, 5) == "Le piano #fantome joue\n\n#piano #clair #lune #ghost"
    assert _cap_hashtags("Texte\n\n#a #b\n#c #d #e #f", 5) == "Texte\n\n#a #b\n#c #d #e"
    assert _cap_hashtags("Rien à couper #a", 5) == "Rien à couper #a"


@pytest.mark.asyncio
async def test_review_editor_draft_and_finalize(pc):
    """Mode « Je valide avant » : moments ajustés (bornes, cadrage, cible, sous-titres), ajoutés, retirés, puis validés."""
    from src.cm.apps.clip import store
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "V"},
                        {"clips": 3, "min_sec": 20, "max_sec": 60, "style": "karaoke", "layout": "auto", "review": True})
    jid = job["id"]
    store.update_job(jid, lambda j: j.update(status="review", clips=[
        {"id": "c1", "start": 10, "end": 40, "title": "Un", "hook": "H", "status": "draft"},
        {"id": "c2", "start": 100, "end": 130, "title": "Deux", "status": "draft"}]))
    async with _client() as c:
        body = {"clips": [{"id": "c1", "start": 12, "end": 45, "layout": "fixed", "crop_x": 0.3, "sub_bottom": 0.6},
                          {"start": 200, "end": 230, "title": "Nouveau", "layout": "track",
                           "target": {"t": 210, "x": 0.4, "y": 0.5}}]}
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json=body)
        assert r.status_code == 200, r.text
        clips = r.json()["clips"]
        assert [x["id"] for x in clips] == ["c1", "c3"]                     # c2 retiré, nouveau numéroté après les anciens
        assert clips[0]["title"] == "Un" and clips[0]["crop_x"] == 0.3 and clips[0]["sub_bottom"] == 0.6
        assert clips[1]["target"]["x"] == 0.4 and all(x["status"] == "draft" for x in clips)
        bad = {"clips": [{"start": 200, "end": 230, "layout": "track"}]}
        assert (await c.put(f"{BASE}/jobs/{jid}/draft", json=bad)).status_code == 200    # brouillon : on n'a pas encore touché la cible
        assert (await c.post(f"{BASE}/jobs/{jid}/finalize", json=bad)).status_code == 422  # validation : il la faut
        assert (await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{"start": 290, "end": 400}]})).status_code == 422
        r = await c.post(f"{BASE}/jobs/{jid}/finalize", json=body)
        assert r.status_code == 200 and pc[-1] == (jid, "review-render")
        assert r.json()["status"] == "review" and all(x["status"] == "todo" for x in r.json()["clips"])
        store.patch_job(jid, status="queued", heartbeat=store.now())         # ce que fait le vrai lancement
        assert (await c.put(f"{BASE}/jobs/{jid}/draft", json=body)).status_code == 409   # plus en validation
        store.update_job(jid, lambda j: j.update(status="done", steps={**j["steps"], "transcribe": {"status": "done", "progress": 1}}))
        assert (await c.post(f"{BASE}/jobs/{jid}/review")).json()["status"] == "review"


def test_pipeline_stops_on_review(pc, monkeypatch):
    from src.cm.apps.clip import pipeline, store
    sent = []
    monkeypatch.setattr(pipeline.notify, "send", lambda job, event, detail="", wait=False: sent.append(event))
    for name in ("step_source", "step_download", "step_transcribe"):
        monkeypatch.setattr(pipeline, name, lambda job: None)
    monkeypatch.setattr(pipeline, "step_analyze", lambda job: job.update(lambda j: j.update(clips=[{"id": "c1", "status": "todo"}])))
    rendered = []
    monkeypatch.setattr(pipeline, "step_render", lambda job, only=None: rendered.append(only))
    jid = store.new_job({"kind": "url", "url": "https://x.test/v"}, {"review": True})["id"]
    pipeline.run(jid, "full")
    j = store.raw_job(jid)
    assert j["status"] == "review" and j["clips"][0]["status"] == "draft" and rendered == [] and sent == ["review"]
    pipeline.run(jid, "finalize")
    assert rendered == [None] and store.raw_job(jid)["status"] == "done" and sent[-1] == "done"


def test_subtitle_placement_margins():
    from src.cm.apps.clip.subtitles import build_ass, margins
    assert margins(None, {}) == (557, 151, 250)
    assert margins({"sub_bottom": 0.5, "sub_side": 0.1, "hook_top": 0.2}, {}) == (960, 108, 384)
    ass = build_ass([{"w": "Salut", "s": 1, "e": 1.4}], 0, 5, "karaoke", "Hook", {"sub_bottom": 0.5})
    assert "Style: Cap," in ass and ",2,151,151,960,1" in ass


LAYERED = {"template": "incrustation", "background": {"type": "fill", "color": "#000000"}, "layers": [
    {"id": "l1", "name": "Jeu", "src": {"x": 0, "y": 0, "w": 1, "h": 1}, "dst": {"x": 0, "y": 0, "w": 1, "h": 1}},
    {"id": "l2", "name": "Moto", "src": {"x": 0.9, "y": 0.2, "w": 0.5, "h": 0.3}, "dst": {"x": 0.1, "y": 0.6, "w": 0.5, "h": 0.2},
     "shape": "triangle", "enter": "pop", "exit": "boing", "start": 4, "end": 12,
     "track": {"t": 105, "points": [[104, 0.5, 0.4], [106, 1.7, 0.5]]}}]}


@pytest.mark.asyncio
async def test_composition_saved_checked_and_ai_montage(pc, monkeypatch):
    """Calques : composition vérifiée et bornée à l'enregistrement, modèle avec visage, suivi, montage par l'IA (coût compté)."""
    from src.cm.apps.clip import costs, montage, reframe, store
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "V"}, {"review": True})
    jid = job["id"]
    store.update_job(jid, lambda j: j.update(status="review", media={"width": 1920, "height": 1080, "duration": 300},
                                             clips=[{"id": "c1", "start": 100, "end": 130, "title": "Un", "status": "draft"}]))
    (store.job_dir(jid) / "proxy.mp4").write_bytes(b"x")
    async with _client() as c:
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{"id": "c1", "start": 100, "end": 130, "layout": "compose", "composition": LAYERED}]})
        assert r.status_code == 200, r.text
        comp = r.json()["clips"][0]["composition"]
        moto = comp["layers"][1]
        assert moto["shape"] == "rect" and moto["enter"] == "pop" and moto["exit"] == "cut"       # valeurs inconnues remplacées
        assert moto["src"]["x"] == 0.9 and moto["src"]["w"] <= 0.1 + 1e-9                           # zone gardée dans l'image
        assert moto["track"]["points"][1][1] == 1.0 and moto["start"] == 4                          # centres bornés
        # Modèle : la tête va sur le visage trouvé dans le moment.
        monkeypatch.setattr(montage, "frames", lambda v, a, b, n=5: [(a, b"jpg")])
        monkeypatch.setattr(montage, "faces", lambda imgs: [(imgs[0][0], [[0.1, 0.1, 0.1, 0.2]])])
        r = await c.post(f"{BASE}/jobs/{jid}/clips/c1/template", json={"name": "facecam_haut"})
        head = r.json()["composition"]["layers"][1]
        assert r.status_code == 200 and head["name"] == "Tête" and head["src"]["x"] < 0.2
        # Suivi d'une zone (sur la copie légère).
        seen = {}
        def fake_track(video, start, end, t0, box, fps=5.0):
            seen.update(video=video.name, t0=t0, box=box)
            return {"points": [[t0, 0.5, 0.5]], "window": [t0, t0 + 3]}
        monkeypatch.setattr(reframe, "track_object", fake_track)
        r = await c.post(f"{BASE}/jobs/{jid}/track", json={"t": 110, "box": {"x": 0.4, "y": 0.4, "w": 0.2, "h": 0.2}, "start": 100, "end": 130})
        assert r.json()["window"] == [110, 113] and seen["video"] == "proxy.mp4"
        # Montage par l'IA : sans clé → 409 ; avec clé → composition + coût relevé (outil « montage »).
        assert (await c.post(f"{BASE}/jobs/{jid}/clips/c1/montage")).status_code == 409
        await c.put(f"{BASE}/settings", json={"anthropic_key": "sk-ant-test-0123456789"})
        calls = []
        def fake_for_clip(key, model, effort, job, clip, video, words, templates, instructions=""):
            calls.append((key, model, clip["id"]))
            return LAYERED, {"model": model, "input_tokens": 1000, "output_tokens": 100, "cache_read": 0, "cache_write": 0, "usd": 0.003}
        monkeypatch.setattr(montage, "for_clip", fake_for_clip)
        r = await c.post(f"{BASE}/jobs/{jid}/clips/c1/montage")
        assert r.status_code == 200 and r.json()["composition"]["template"] == "incrustation"
        assert calls == [("sk-ant-test-0123456789", "claude-sonnet-5-5", "c1")]
        assert costs.of_job(jid)["by_tool"]["montage"]["calls"] == 1
        # Validation : cadrage « compose » sans calque refusé.
        empty = {"clips": [{"id": "c1", "start": 100, "end": 130, "layout": "compose", "composition": {"layers": []}}]}
        assert (await c.post(f"{BASE}/jobs/{jid}/finalize", json=empty)).status_code == 422


def test_pipeline_montage_per_clip(pc, monkeypatch):
    """Montage automatique après la sélection : chaque moment passe en calques ; un échec garde le cadrage simple."""
    from src.cm.apps.clip import montage, pipeline, store
    store.save_settings({"anthropic_key": "sk-ant-test-0123456789"})
    jid = store.new_job({"kind": "url", "url": "https://x.test/v"}, {"review": True})["id"]
    store.update_job(jid, lambda j: j.update(media={"width": 1920, "height": 1080}, clips=[
        {"id": "c1", "start": 0, "end": 30, "layout": "auto"}, {"id": "c2", "start": 40, "end": 70, "layout": "auto"}]))
    (store.job_dir(jid) / "proxy.mp4").write_bytes(b"x")

    def fake(key, model, effort, job, clip, video, words, templates, instructions=""):
        if clip["id"] == "c2":
            raise RuntimeError("raté")
        return LAYERED, {"model": model, "input_tokens": 10, "output_tokens": 10, "cache_read": 0, "cache_write": 0, "usd": 0.0}
    monkeypatch.setattr(montage, "for_clip", fake)
    pipeline.step_montage(pipeline.Job(jid))
    c1, c2 = store.raw_job(jid)["clips"]
    assert c1["layout"] == "compose" and c1["composition"]["template"] == "incrustation"
    assert c2["layout"] == "auto" and not c2.get("composition") and "montage_fallback" not in c2
    store.save_settings({"montage_auto": False})
    store.update_job(jid, lambda j: j["clips"][0].pop("composition"))
    pipeline.step_montage(pipeline.Job(jid))
    assert not store.raw_job(jid)["clips"][0].get("composition")


@pytest.mark.asyncio
async def test_validate_clip_by_clip_keeps_editor_open(pc, monkeypatch):
    """Validation clip par clip : le clip validé est créé seul, l'éditeur reste ouvert, l'enregistrement automatique ne
    touche plus à un clip en rendu ; le projet passe « terminé » quand plus rien n'attend."""
    from src.cm.apps.clip import pipeline, store
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "V"}, {"review": True})
    jid = job["id"]
    store.update_job(jid, lambda j: j.update(status="review", clips=[
        {"id": "c1", "start": 10, "end": 40, "title": "Un", "status": "draft", "scores": {"hook": 80}},
        {"id": "c2", "start": 100, "end": 130, "title": "Deux", "status": "draft"}]))
    async with _client() as c:
        r = await c.post(f"{BASE}/jobs/{jid}/clips/c1/validate", json={"clip": {"start": 11, "end": 40, "hook": "Ha"}})
        assert r.status_code == 200, r.text
        j = r.json()
        c1, c2 = j["clips"]
        assert j["status"] == "review" and c1["status"] == "todo" and c1["start"] == 11 and c1["scores"] == {"hook": 80}
        assert c2["status"] == "draft" and pc[-1] == (jid, "review-render") and j["render_active"]
        # Validé une 2e fois pendant le rendu : pas de 2e processus.
        n = len(pc)
        await c.post(f"{BASE}/jobs/{jid}/clips/c2/validate", json={"clip": {"start": 100, "end": 130}})
        assert len(pc) == n
        # L'éditeur (état ancien) enregistre : les clips validés ne bougent pas et ne disparaissent pas.
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{"id": "c1", "start": 5, "end": 40}]})
        assert [(x["id"], x["status"], x["start"]) for x in r.json()["clips"]] == [("c1", "todo", 11), ("c2", "todo", 100)]
    rendered = []

    def fake_render(job, only=None):
        rendered.append(only)
        job.update(lambda j: [x.update(status="done", rendered_at=1) for x in j["clips"] if x["id"] == only])
    monkeypatch.setattr(pipeline, "step_render", fake_render)
    sent = []
    monkeypatch.setattr(pipeline.notify, "send", lambda job, event, detail="", wait=False: sent.append(event))
    pipeline.run_review(jid)
    j = store.raw_job(jid)
    assert rendered == ["c1", "c2"] and j["status"] == "done" and not j["render_active"] and sent == ["done"]


@pytest.mark.asyncio
async def test_clip_scheduled_is_kept(pc):
    """Clip programmé dans le planning : retenu dans le projet, gardé par l'enregistrement de l'éditeur."""
    from src.cm.apps.clip import store
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "V"}, {"review": True})
    jid = job["id"]
    store.update_job(jid, lambda j: j.update(status="review", clips=[{"id": "c1", "start": 10, "end": 40, "status": "done", "rendered_at": 1}]))
    async with _client() as c:
        r = await c.post(f"{BASE}/jobs/{jid}/clips/c1/scheduled", json={"post_id": 42, "at": "2026-12-10T08:25:00Z", "accounts": ["TikTok @x"]})
        assert r.status_code == 200 and r.json()["clips"][0]["scheduled"]["post_id"] == 42
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{"id": "c1", "start": 10, "end": 40}]})
        assert r.json()["clips"][0]["scheduled"]["at"] == "2026-12-10T08:25:00Z"
        assert (await c.post(f"{BASE}/jobs/{jid}/clips/zz/scheduled", json={"post_id": 1, "at": "x"})).status_code == 404
