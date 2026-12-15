"""Proto Cut, réglages choisis par l'IA (option `auto_settings` du projet, mode « Clips + montage ») : options et
contrôles de l'API, décision par clip gardée dans job.json avec ses raisons, consigne de la personne, images de la
source envoyées à Claude, suivi perdu corrigé par la relecture, écran avec facecam jamais recadré et cadrage sûr après
un montage raté, projet sans l'option inchangé. Claude simulé ; le cas
du texte incrusté rend un vrai clip (ffmpeg)."""
import base64
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from src.core.database import get_db
from src.core.security import get_current_user

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
BASE = "/api/cm/admin/proto-cut"
KEY = "sk-ant-test-0123456789"
USAGE = SimpleNamespace(input_tokens=1000, output_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=0)


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Proto Cut pointé sur un dossier jetable, sans processus de travail ni notification."""
    from src.cm.apps.clip import config, notify, pipeline, publications
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "HEAVY_LOCK", tmp_path / ".heavy.lock")
    launched = []
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": launched.append((job_id, mode)))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: None)

    async def no_publications(db, jobs):
        return None
    monkeypatch.setattr(publications, "attach", no_publications)
    return launched


class Claude:
    """Claude simulé : répond selon la consigne système (sélection, réglages, relecture, montage) et garde chaque requête.
    Une liste de réponses se lit dans l'ordre ; la dernière resservie ensuite."""

    def __init__(self, monkeypatch, **answers):
        import anthropic
        self.calls: list[tuple[str, dict]] = []
        claude = self

        class Messages:
            def create(self, **kw):
                kind = claude.kind(kw["system"])
                claude.calls.append((kind, kw))
                queue = answers[kind]
                data = queue.pop(0) if isinstance(queue, list) and len(queue) > 1 else (queue[0] if isinstance(queue, list) else queue)
                return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(data))],
                                       model=kw["model"], usage=USAGE)

        class Client:
            def __init__(self, **kw):
                self.beta = SimpleNamespace(messages=Messages())
        monkeypatch.setattr(anthropic, "Anthropic", Client)

    @staticmethod
    def kind(system: str) -> str:
        from src.cm.apps.clip import analyze, review
        if system == analyze.SYSTEM:
            return "selection"
        if system == analyze.SETTINGS_SYSTEM:
            return "reglages"
        if system == review.SYSTEM:
            return "relecture"
        return "montage"

    def of(self, kind: str) -> list[dict]:
        return [kw for k, kw in self.calls if k == kind]


class _User:
    id, email, is_superadmin, is_platform_owner = 1, "admin@test", True, True


def _client():
    from src.cm.apps.clip.router import router
    app = FastAPI()
    app.include_router(router)

    async def _db():
        yield None
    app.dependency_overrides[get_current_user] = lambda: _User()
    app.dependency_overrides[get_db] = _db
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


def _decision(value, reason="raison"):
    return {"value": value, "reason": reason}


def _settings(cid, style="karaoke", sub_bottom=0.7, hook_top=0.12, framing="auto", tracking=False):
    return {"id": cid, "style": _decision(style, f"style de {cid}"), "sub_bottom": _decision(sub_bottom, "hors du texte"),
            "hook_top": _decision(hook_top, "sous l'en-tête"), "framing": _decision(framing, "cadrage"),
            "tracking": _decision(tracking, "suivi")}


def _selection(*bounds):
    scores = {"hook": 80, "flow": 70, "payoff": 70, "emotion": 60, "share": 60, "trend": 50, "why": "ok"}
    return {"summary": "Résumé", "clips": [
        {"start": s, "end": e, "title": f"Clip {i}", "hook": "Accroche", "reason": "fort", "advice": [], "platforms": [],
         "caption": "", "hashtags": [], "duration_reason": f"durée {i}", "scores": {**scores, "hook": 90 - i * 10}}
        for i, (s, e) in enumerate(bounds)]}


def _auto_job(media_size=(1920, 1080), instructions=""):
    from src.cm.apps.clip import store
    store.save_settings({"anthropic_key": KEY})
    opts = {"auto_settings": True, "montage": "ai", "clips": 0, "min_sec": 15, "max_sec": 90, "style": "karaoke",
            "layout": "auto", "instructions": instructions, "whisper_model": "base"}
    jid = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "Match commenté"}, opts)["id"]
    w, h = media_size
    segs = [{"s": i * 5.0, "e": i * 5.0 + 4.8, "t": f"Phrase {i}."} for i in range(60)]
    words = [{"w": f"Phrase{i}.", "s": i * 5.0, "e": i * 5.0 + 4.8} for i in range(60)]
    store.write_json(jid, "transcript.json", {"language": "fr", "segments": segs, "words": words, "duration": 300})
    store.update_job(jid, lambda j: j.update(media={"width": w, "height": h, "duration": 300},
                                             steps={**j["steps"], "transcribe": {"status": "done", "progress": 1.0}}))
    (store.job_dir(jid) / "proxy.mp4").write_bytes(b"x")
    return jid


# --------------------------------------------------------------------------- API (CA10, CA23)

@pytest.mark.asyncio
async def test_auto_settings_needs_a_key_and_montage(pc):
    """Sans clé Anthropic : 422 avec le message des réglages ; avec la clé : nombre et durées laissés à l'IA, montage
    par l'IA ; « Clips seulement » refusé avec l'option. Même contrôle pour une nouvelle sélection."""
    async with _client() as c:
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "auto_settings": True})
        assert r.status_code == 422 and "Ajoutez une clé Anthropic dans les réglages" in r.json()["detail"]
        await c.put(f"{BASE}/settings", json={"anthropic_key": KEY})
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "auto_settings": True, "montage": "simple"})
        assert r.status_code == 422
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "auto_settings": True, "clips": 4, "min_sec": 30,
                                               "max_sec": 40, "instructions": "sous-titres sobres"})
        assert r.status_code == 200, r.text
        opts = r.json()["options"]
        assert opts["auto_settings"] is True and opts["montage"] == "ai"
        assert (opts["clips"], opts["min_sec"], opts["max_sec"]) == (0, 15, 90)
        assert opts["instructions"] == "sous-titres sobres"
        jid = r.json()["id"]
        from src.cm.apps.clip import store
        store.update_job(jid, lambda j: j.update(status="done", steps={**j["steps"], "transcribe": {"status": "done", "progress": 1}}))
        await c.put(f"{BASE}/settings", json={"anthropic_key": ""})
        r = await c.post(f"{BASE}/jobs/{jid}/analyze", json={"instructions": "autre"})
        assert r.status_code == 422 and "clé Anthropic" in r.json()["detail"]


@pytest.mark.asyncio
async def test_model_review_setting(pc):
    async with _client() as c:
        assert (await c.get(f"{BASE}/settings")).json()["model_review"] == "claude-sonnet-5-5"
        assert (await c.put(f"{BASE}/settings", json={"model_review": "gpt"})).status_code == 422
        assert (await c.put(f"{BASE}/settings", json={"model_review": "claude-haiku-5-5"})).json()["model_review"] == "claude-haiku-5-5"


@pytest.mark.asyncio
async def test_without_option_nothing_changes(pc, monkeypatch):
    """App d'une version sans la fiche « IA de A à Z » : options sans `auto_settings`, réglages envoyés respectés,
    aucun appel de réglages ni de relecture."""
    from src.cm.apps.clip import pipeline, render, store
    async with _client() as c:
        await c.put(f"{BASE}/settings", json={"anthropic_key": KEY})
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "montage": "ai", "clips": 3, "min_sec": 20,
                                               "max_sec": 40, "style": "pop", "layout": "blur"})
        opts = r.json()["options"]
        assert "auto_settings" not in opts and (opts["clips"], opts["min_sec"], opts["max_sec"]) == (3, 20, 40)
    jid = r.json()["id"]
    segs = [{"s": i * 5.0, "e": i * 5.0 + 4.8, "t": f"Phrase {i}."} for i in range(60)]
    store.write_json(jid, "transcript.json", {"language": "fr", "segments": segs, "words": [{"w": "a", "s": 0, "e": 1}]})
    store.update_job(jid, lambda j: (j["source"].update(duration=300), j.update(media={"width": 1920, "height": 1080})))
    claude = Claude(monkeypatch, selection=_selection((10, 40), (100, 130)))
    pipeline.step_analyze(pipeline.Job(jid))
    clips = store.raw_job(jid)["clips"]
    assert [x["style"] for x in clips] == ["pop", "pop"] and [x["layout"] for x in clips] == ["blur", "blur"]
    assert not any("ai_settings" in x for x in clips)
    assert "duration_reason" not in json.dumps(claude.of("selection")[0]["output_config"])
    (store.job_dir(jid) / "source.mp4").write_bytes(b"x")
    monkeypatch.setattr(render, "render_clip", lambda *a, **k: (a[1].mkdir(parents=True, exist_ok=True), {"file": "clip.mp4", "size": 1})[1])
    pipeline.step_render(pipeline.Job(jid))
    pipeline.step_review(pipeline.Job(jid))
    assert [k for k, _ in claude.calls] == ["selection"]
    assert not any("ai_review" in x for x in store.raw_job(jid)["clips"])


# --------------------------------------------------------------------------- décision par clip (CA4, CA5)

def test_settings_decided_per_clip_with_reasons(pc, monkeypatch):
    """Sélection puis réglages : durée, style, sous-titres, accroche, cadrage et suivi gardés par clip avec leur raison ;
    deux clips de natures différentes ont des réglages différents ; seul le clip « compose » passe au montage."""
    from src.cm.apps.clip import costs, montage, pipeline, store
    jid = _auto_job()
    monkeypatch.setattr(montage, "frames", lambda v, a, b, n=5: [(a + 1.0, b"\xff\xd8src")])
    claude = Claude(monkeypatch, selection=_selection((10, 40), (100, 160)),
                    reglages={"screen": "Score en haut à droite, chat à gauche.",
                              "clips": [_settings("c1", "karaoke", 0.62, 0.1, "auto", False),
                                        _settings("c2", "sobre", 0.75, 0.2, "compose", True),
                                        _settings("zz", "pop")]})
    pipeline.step_analyze(pipeline.Job(jid))
    j = store.raw_job(jid)
    c1, c2 = j["clips"]
    assert (c1["style"], c1["sub_bottom"], c1["hook_top"], c1["layout"]) == ("karaoke", 0.62, 0.1, "auto")
    assert (c2["style"], c2["sub_bottom"], c2["hook_top"], c2["layout"]) == ("sobre", 0.75, 0.2, "blur")
    for c in (c1, c2):
        assert set(c["ai_settings"]) == {"duration", "style", "sub_bottom", "hook_top", "framing", "tracking", "facecam"}
        assert all(d["reason"] for d in c["ai_settings"].values())
    assert c1["ai_settings"]["duration"] == {"value": pytest.approx(c1["end"] - c1["start"], abs=0.05), "reason": "durée 0"}
    assert c2["ai_settings"]["framing"]["value"] == "compose" and c2["ai_settings"]["tracking"]["value"] is True
    assert j["analysis"]["screen"] == "Score en haut à droite, chat à gauche."
    # Sélection : durée laissée à l'IA, dans les bornes ; réglages : modèle des réglages, images de chaque clip.
    sel = claude.of("selection")[0]
    assert "duration_reason" in sel["output_config"]["format"]["schema"]["properties"]["clips"]["items"]["required"]
    assert "entre 15 et 90 secondes" in sel["messages"][0]["content"][-1]["text"]
    reg = claude.of("reglages")[0]
    assert reg["model"] == "claude-sonnet-5-5"
    assert sum(1 for b in reg["messages"][0]["content"] if b["type"] == "image") == 2
    by_tool = costs.of_job(jid)["by_tool"]
    assert by_tool["selection"]["calls"] == 1 and by_tool["reglages"]["calls"] == 1
    # Montage : seulement le clip dont le cadrage décidé est « compose », avec le contenu affiché et le suivi décidés.
    seen = []

    def fake_for_clip(key, model, effort, job, clip, video, words, templates, instructions=""):
        seen.append((clip["id"], montage.ai_context(job, clip)))
        return {"template": "incrustation", "layers": [{"id": "l1", "name": "Jeu"}], "background": {"type": "blur"}}, \
            {"model": model, "input_tokens": 1, "output_tokens": 1, "cache_read": 0, "cache_write": 0, "usd": 0.0}
    monkeypatch.setattr(montage, "for_clip", fake_for_clip)
    pipeline.step_montage(pipeline.Job(jid))
    assert [s[0] for s in seen] == ["c2"]
    assert "Score en haut à droite" in seen[0][1] and "suis l'élément qui bouge" in seen[0][1]
    c1, c2 = store.raw_job(jid)["clips"]
    assert c2["layout"] == "compose" and c1["layout"] == "auto" and not c1.get("composition")


def test_person_instruction_reaches_claude_and_is_applied(pc, monkeypatch):
    """Consigne « sous-titres sobres » : envoyée comme prioritaire à la sélection et aux réglages ; la décision rendue
    (Sobre partout) est posée sur chaque clip ; une valeur hors bornes est ramenée dans les bornes."""
    from src.cm.apps.clip import analyze, montage, pipeline, store
    jid = _auto_job(instructions="sous-titres sobres")
    monkeypatch.setattr(montage, "frames", lambda v, a, b, n=5: [(a, b"\xff\xd8")])
    claude = Claude(monkeypatch, selection=_selection((10, 40), (100, 160), (200, 230)),
                    reglages={"screen": "", "clips": [_settings("c1", "sobre", 0.99), _settings("c2", "sobre"),
                                                      _settings("c3", "sobre", 0.1)]})
    pipeline.step_analyze(pipeline.Job(jid))
    clips = store.raw_job(jid)["clips"]
    assert [c["style"] for c in clips] == ["sobre"] * 3
    assert clips[0]["sub_bottom"] == analyze.SUB_BOTTOM_RANGE[1] and clips[2]["sub_bottom"] == analyze.SUB_BOTTOM_RANGE[0]
    text = claude.of("reglages")[0]["messages"][0]["content"][-1]["text"]
    assert "Consigne de la personne (prioritaire) : sous-titres sobres" in text
    assert "Consigne de la personne : sous-titres sobres" in claude.of("selection")[0]["messages"][0]["content"][-1]["text"]
    assert "Les consignes de la personne priment" in analyze.SETTINGS_SYSTEM


def test_settings_failure_keeps_defaults(pc, monkeypatch):
    """Réglages illisibles : les clips gardent les réglages par défaut, le projet continue."""
    from src.cm.apps.clip import analyze, montage, pipeline, store
    jid = _auto_job()
    monkeypatch.setattr(montage, "frames", lambda v, a, b, n=5: [])

    def boom(*a, **k):
        raise analyze.AnalyzeError("Réponse de Claude illisible : réglages des clips.")
    Claude(monkeypatch, selection=_selection((10, 40)))
    monkeypatch.setattr(analyze, "decide_settings", boom)
    pipeline.step_analyze(pipeline.Job(jid))
    (c1,) = store.raw_job(jid)["clips"]
    assert c1["style"] == "karaoke" and c1["layout"] == "auto" and set(c1["ai_settings"]) == {"duration"}


# --------------------------------------------------------------------------- texte incrusté (CA6), vrai rendu

def _gray_rows(clip_mp4, t: float, top: float, bottom: float) -> bytes:
    """Lignes [top, bottom] (parts de la hauteur) d'une image du clip, en niveaux de gris, colonnes du centre."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(clip_mp4), "-frames:v", "1",
                        "-vf", f"crop=760:{int((bottom - top) * 1920)}:160:{int(top * 1920)},format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, check=True)
    return r.stdout


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent")
def test_burned_text_seen_by_claude_and_kept_clear_of_subtitles(pc, monkeypatch):
    """Source avec un bandeau de texte incrusté entre 60 et 70 % de la hauteur : des images de la source partent dans
    la consigne des réglages ; un clip rendu avec ses sous-titres sur ce bandeau est signalé par la relecture, corrigé
    une fois (sous-titres remontés), et dans le clip.mp4 final aucun sous-titre ne touche plus le bandeau."""
    from src.cm.apps.clip import analyze, montage, pipeline, store
    jid = _auto_job(media_size=(1280, 720))
    d = store.job_dir(jid)
    (d / "proxy.mp4").unlink()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x203060:size=1280x720:rate=25:duration=6",
                    "-vf", "drawbox=x=0:y=432:w=1280:h=72:color=white:t=fill", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(d / "source.mp4")], check=True)
    # Réglages : les images envoyées sont celles de la source (JPEG), avec le calcul de hauteur du fond flou.
    claude = Claude(monkeypatch, reglages={"screen": "Bandeau de texte blanc entre 60 et 70 % de la hauteur.",
                                           "clips": [_settings("c1", "karaoke", 0.71, 0.12, "center")]},
                    relecture=[{"ok": False, "problems": [{"kind": "sub_on_text", "detail": "Sous-titres sur le bandeau."}],
                                "fix": {"style": "keep", "sub_bottom": 0.45, "hook_top": -1, "framing": "keep", "remove_layers": []}},
                               {"ok": True, "problems": [], "fix": {"style": "keep", "sub_bottom": -1, "hook_top": -1,
                                                                    "framing": "keep", "remove_layers": []}}])
    clip = {"id": "c1", "start": 1.0, "end": 4.0, "title": "Clip", "hook": "", "status": "todo"}
    images = {"c1": montage.frames(d / "source.mp4", 1.0, 4.0, 3)}
    decided, _ = analyze.decide_settings(KEY, "claude-sonnet-5-5", "medium", {"title": "Match"}, [clip], [], images, 1280 / 720)
    blocks = claude.of("reglages")[0]["messages"][0]["content"]
    jpegs = [b for b in blocks if b["type"] == "image"]
    assert len(jpegs) == 3 and all(base64.b64decode(b["source"]["data"])[:2] == b"\xff\xd8" for b in jpegs)
    assert "Avec « blur », un point à la hauteur y de la source tombe à 0.342 + y × 0.316" in blocks[-1]["text"]
    analyze.apply_settings(clip, decided["clips"]["c1"])
    words = [{"w": w, "s": 1.1 + i * 0.5, "e": 1.5 + i * 0.5} for i, w in enumerate("Regardez bien ce bandeau maintenant".split())]
    store.write_json(jid, "transcript.json", {"language": "fr", "segments": [], "words": words})
    store.update_job(jid, lambda j: j.update(clips=[clip]))
    job = pipeline.Job(jid)
    pipeline.step_render(job)
    band = _gray_rows(d / "clips" / "c1" / "clip.mp4", 0.6, 0.62, 0.68)
    assert sum(1 for p in band if p < 110) > 200          # premier rendu : sous-titres (contour noir) sur le bandeau
    pipeline.step_review(job)
    c1 = store.raw_job(jid)["clips"][0]
    assert c1["ai_review"] == {"ok": True, "problems": [], "fixed": True, "reviews": 2, "changes": {"sub_bottom": 0.45}}
    assert c1["sub_bottom"] == 0.45 and c1["status"] == "done"
    band = _gray_rows(d / "clips" / "c1" / "clip.mp4", 0.6, 0.62, 0.68)
    assert sum(1 for p in band if p < 110) < 20           # rendu corrigé : le bandeau est intact
    second = claude.of("relecture")[1]["messages"][0]["content"]
    assert any(b["type"] == "image" for b in second) and "Sous-titres entre 0.33 et 0.45" in second[-1]["text"]


# --------------------------------------------------------------------------- suivi perdu (CA7)

def _composed(lost_only: bool = False) -> dict:
    layers = [{"id": "l1", "name": "Jeu", "src": {"x": 0, "y": 0, "w": 1, "h": 1}, "dst": {"x": 0, "y": 0, "w": 1, "h": 1},
               "track": None},
              {"id": "l2", "name": "Moto", "src": {"x": 0.6, "y": 0.3, "w": 0.2, "h": 0.2},
               "dst": {"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.2}, "track": {"t": 12.0, "points": [], "nose": False},
               "start": None, "end": None, "enter": "cut", "exit": "cut"}]
    return {"template": "custom", "background": {"type": "blur"}, "layers": layers[1:] if lost_only else layers}


@pytest.mark.parametrize("lost_only", [False, True])
def test_lost_tracking_is_fixed_by_review(pc, monkeypatch, lost_only):
    """Calque suivi dont le suivi est perdu (qualité < 0,3) : noté par fill_tracks, vu par la relecture même si Claude
    ne le signale pas ; la correction retire le calque (ou repasse en recadrage s'il était seul) ; clip final sans zone
    vide et relu bon."""
    from src.cm.apps.clip import montage, pipeline, reframe, render, store
    monkeypatch.setattr(reframe, "track_object", lambda *a, **k: {"points": [[12.0, 0.7, 0.4]], "window": [10, 20], "quality": 0.2})
    clip = {"id": "c1", "start": 10.0, "end": 20.0}
    comp = montage.fill_tracks(_composed(lost_only), Path("v.mp4"), clip)
    lost = comp["layers"][-1]
    assert lost["track"] is None and lost["track_lost"] == 0.2
    jid = _auto_job()
    (store.job_dir(jid) / "source.mp4").write_bytes(b"x")
    store.update_job(jid, lambda j: j.update(clips=[{**clip, "title": "T", "hook": "", "status": "done", "style": "karaoke",
                                                     "layout": "compose", "composition": comp}]))
    renders = []

    def fake_render(src, out_dir, c, words, media, source, style, layout, progress=None):
        renders.append((layout, [l["id"] for l in (c.get("composition") or {}).get("layers") or []]))
        out_dir.mkdir(parents=True, exist_ok=True)
        return {"file": "clip.mp4", "size": 1}
    monkeypatch.setattr(render, "render_clip", fake_render)
    monkeypatch.setattr(montage, "frames", lambda v, a, b, n=5: [(0.5, b"\xff\xd8clip")])
    keep = {"style": "keep", "sub_bottom": -1, "hook_top": -1, "framing": "keep", "remove_layers": []}
    claude = Claude(monkeypatch, relecture={"ok": True, "problems": [], "fix": keep})
    pipeline.step_review(pipeline.Job(jid))
    c1 = store.raw_job(jid)["clips"][0]
    first = claude.of("relecture")[0]["messages"][0]["content"][-1]["text"]
    assert "suivi perdu (qualité 0.20)" in first
    assert c1["ai_review"]["ok"] is True and c1["ai_review"]["fixed"] is True and c1["ai_review"]["reviews"] == 2
    if lost_only:
        assert c1["layout"] == "auto" and renders == [("auto", ["l2"])] and c1["ai_review"]["changes"] == {"layout": "auto"}
    else:
        assert [l["id"] for l in c1["composition"]["layers"]] == ["l1"] and renders == [("compose", ["l1"])]
        assert c1["ai_review"]["changes"] == {"removed_layers": ["l2"]}
    shown = ((c1.get("composition") or {}).get("layers") or []) if c1["layout"] == "compose" else []
    assert not any(l.get("track_lost") is not None for l in shown)      # plus aucune zone au suivi perdu à l'image


# --------------------------------------------------------------------------- écran avec facecam

CORNER_FACE = [0.82, 0.05, 0.08, 0.12, 0.86, 0.1]   # petit visage en haut à droite de la source


def _facecam_run(monkeypatch, framing, claude_facecam=None, faces=(), fails=0, passes=1):
    """Projet auto_settings d'un clip : réglages simulés (cadrage `framing`, champ `facecam` absent si None), visages
    simulés sur chacune des 3 images (`faces` None : le repérage lève), `passes` étapes de montage dont les `fails`
    premiers appels ratent, puis rendu. Rend (clip, montages, layouts rendus)."""
    from src.cm.apps.clip import analyze, montage, pipeline, render, store
    jid = _auto_job()

    def fake_faces(images):
        if faces is None:
            raise RuntimeError("détecteur de visages indisponible")
        return [(t, [list(f) for f in faces]) for t, _ in images]
    monkeypatch.setattr(montage, "frames", lambda v, a, b, n=5: [(a + i, b"\xff\xd8") for i in range(n)])
    monkeypatch.setattr(montage, "faces", fake_faces)
    decided = _settings("c1", framing=framing)
    if claude_facecam is not None:
        decided["facecam"] = _decision(claude_facecam, "webcam en haut à droite")
    Claude(monkeypatch, selection=_selection((10, 40)), reglages={"screen": "Jeu, facecam en haut à droite.", "clips": [decided]})
    pipeline.step_analyze(pipeline.Job(jid))
    montages, layouts = [], []

    def fake_for_clip(key, model, effort, job, clip, video, words, templates, instructions=""):
        montages.append(clip["id"])
        if len(montages) <= fails:
            raise analyze.AnalyzeError("Images du moment illisibles.")
        return {"template": "facecam_bas", "layers": [{"id": "l1", "name": "Jeu"}], "background": {"type": "blur"}}, \
            {"model": model, "input_tokens": 1, "output_tokens": 1, "cache_read": 0, "cache_write": 0, "usd": 0.0}
    monkeypatch.setattr(montage, "for_clip", fake_for_clip)
    for _ in range(passes):
        pipeline.step_montage(pipeline.Job(jid))

    def fake_render(src, out_dir, c, words, media, source, style, layout, progress=None):
        layouts.append(layout)
        out_dir.mkdir(parents=True, exist_ok=True)
        return {"file": "clip.mp4", "size": 1}
    monkeypatch.setattr(render, "render_clip", fake_render)
    (store.job_dir(jid) / "source.mp4").write_bytes(b"x")
    pipeline.step_render(pipeline.Job(jid))
    return store.raw_job(jid)["clips"][0], montages, layouts


@pytest.mark.parametrize("by", ["claude", "faces"])
@pytest.mark.parametrize("asked", ["auto", "center", "left", "right"])
def test_facecam_clip_is_never_cropped(pc, monkeypatch, asked, by):
    """Recadrage décidé sur un clip facecam (dit par Claude, ou visages en coin et réponse sans champ `facecam`) :
    montage par calques, décision de Claude gardée dans `asked`, jamais rendu en « auto »."""
    c1, montages, layouts = _facecam_run(monkeypatch, asked, claude_facecam=True if by == "claude" else None,
                                         faces=() if by == "claude" else (CORNER_FACE,))
    framing = c1["ai_settings"]["framing"]
    assert framing["value"] == "compose" and framing["asked"] == asked and "facecam" in framing["reason"].lower()
    assert c1["ai_settings"]["facecam"]["value"] is True
    assert ("boxes" in c1["ai_settings"]["facecam"]) == (by == "faces")
    assert montages == ["c1"] and layouts == ["compose"] and "montage_fallback" not in c1


@pytest.mark.parametrize("framing,faces,layout", [("blur", (CORNER_FACE,), "blur"), ("auto", (), "auto")],
                         ids=["facecam-blur", "face-camera-auto"])
def test_blur_and_plain_auto_are_kept(pc, monkeypatch, framing, faces, layout):
    """« blur » gardé sur un clip facecam ; « auto » gardé quand rien ne montre de facecam (réponse sans champ)."""
    c1, montages, layouts = _facecam_run(monkeypatch, framing, faces=faces)
    assert c1["ai_settings"]["framing"] == {"value": framing, "reason": "cadrage"}
    assert c1["ai_settings"]["facecam"]["value"] is bool(faces)
    assert montages == [] and layouts == [layout]


@pytest.mark.parametrize("claude_facecam,value,layout", [(True, "compose", "compose"), (None, "auto", "auto")],
                         ids=["claude-dit-facecam", "reponse-sans-champ"])
def test_failed_face_detection_keeps_claude_signal(pc, monkeypatch, claude_facecam, value, layout):
    """Repérage des visages en échec : réglages posés quand même, signal de Claude seul, sans boîtes."""
    c1, montages, layouts = _facecam_run(monkeypatch, "auto", claude_facecam=claude_facecam, faces=None)
    assert c1["ai_settings"]["framing"]["value"] == value and layouts == [layout]
    assert c1["ai_settings"]["facecam"]["value"] is bool(claude_facecam) and "boxes" not in c1["ai_settings"]["facecam"]


FALLBACK_ERROR = "Images du moment illisibles."


def test_failed_montage_puts_the_head_on_the_facecam(pc, monkeypatch):
    """Montage raté d'un clip facecam décidé « compose » : tête en haut sur la facecam repérée, trace `montage_fallback` ;
    le passage suivant ne refait pas le montage d'un clip qui a déjà ses calques."""
    c1, montages, layouts = _facecam_run(monkeypatch, "compose", faces=(CORNER_FACE,), fails=1, passes=2)
    assert c1["layout"] == "compose" and c1["composition"]["template"] == "facecam_haut" and layouts == ["compose"]
    head = next(lay for lay in c1["composition"]["layers"] if lay["name"] == "Tête")["src"]
    assert head["x"] <= 0.86 <= head["x"] + head["w"] and head["y"] <= 0.11 <= head["y"] + head["h"]
    assert c1["montage_fallback"] == {"layout": "compose", "template": "facecam_haut", "error": FALLBACK_ERROR}
    assert montages == ["c1"]


def test_failed_montage_without_facecam_is_blur_until_a_montage_succeeds(pc, monkeypatch):
    """Sans facecam : fond flou et trace ; un montage réussi au passage suivant retire la trace."""
    c1, montages, layouts = _facecam_run(monkeypatch, "compose", fails=1)
    assert c1["layout"] == "blur" and layouts == ["blur"] and "composition" not in c1
    assert c1["montage_fallback"] == {"layout": "blur", "template": None, "error": FALLBACK_ERROR}
    c1, montages, layouts = _facecam_run(monkeypatch, "compose", fails=1, passes=2)
    assert montages == ["c1", "c1"] and layouts == ["compose"]
    assert c1["composition"]["template"] == "facecam_bas" and "montage_fallback" not in c1


def test_failed_montage_of_a_whole_twitch_clip_is_blur(pc, monkeypatch):
    """Clip Twitch entier (aucun réglage par clip) dont le montage rate : fond flou et trace, jamais « auto »."""
    from src.cm.apps.clip import analyze, montage, pipeline, store
    jid = _auto_job()
    store.update_job(jid, lambda j: j.update(source={"kind": "twitch_clip", "duration": 12}, media={"duration": 12}))

    def fail(*args, **kwargs):
        raise analyze.AnalyzeError(FALLBACK_ERROR)
    monkeypatch.setattr(montage, "for_clip", fail)
    pipeline.step_analyze(pipeline.Job(jid))
    pipeline.step_montage(pipeline.Job(jid))
    c1 = store.raw_job(jid)["clips"][0]
    assert "Twitch entier" in c1["reason"] and "ai_settings" not in c1 and c1["layout"] == "blur"
    assert c1["montage_fallback"] == {"layout": "blur", "template": None, "error": FALLBACK_ERROR}
