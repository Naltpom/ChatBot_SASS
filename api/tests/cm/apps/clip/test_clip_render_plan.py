"""Proto Cut, plan de cadrage gardé sur le clip au rendu (`frame_plan`) : plans passés à `reframe.crop_filter` pour
chaque cadrage, vidéo entière (fond flou, source verticale), calques et repli taille fixe, passages gardés du dérush,
réglages du rendu, retrait au début d'un nouveau rendu et en erreur, lecture par GET /jobs/{id}. ffmpeg simulé : la
commande est enregistrée, clip.mp4 écrit à la place."""
import json
import subprocess
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from src.core.database import get_db
from src.core.security import get_current_user
from src.cm.apps.clip import compose, config, notify, pipeline, publications, reframe, render, speaker, store
from src.cm.apps.clip.router import router

BASE = "/api/cm/admin/proto-cut"
MEDIA = {"width": 640, "height": 360, "duration": 60, "has_audio": True}
SETTINGS = ("start", "end", "layout", "crop_x", "target", "composition", "derush", "cuts")


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Proto Cut pointé sur un dossier jetable, sans processus de travail ni notification ni base."""
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "HEAVY_LOCK", tmp_path / ".heavy.lock")
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": None)
    monkeypatch.setattr(pipeline, "launch_review", lambda job_id: None)
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: None)

    async def no_publications(db, jobs):
        return None
    monkeypatch.setattr(publications, "attach", no_publications)


class FakeFfmpeg:
    """run_ffmpeg simulé (clip.mp4 écrit dans le dossier du rendu) ; `fail` premiers appels en RenderError."""

    def __init__(self, fail: int = 0):
        self.calls: list[list[str]] = []
        self.fail = fail

    def __call__(self, args, duration, progress=None, cwd=None):
        self.calls.append(list(args))
        if len(self.calls) <= self.fail:
            raise render.RenderError("ffmpeg : zoompan refusé")
        (Path(cwd) / args[-1]).write_bytes(b"mp4")


@pytest.fixture
def ffmpeg(monkeypatch):
    """ffmpeg, ffprobe (images par seconde) et l'affiche simulés ; `crop_filter` espionné."""
    fake = FakeFfmpeg()
    monkeypatch.setattr(render, "run_ffmpeg", fake)
    monkeypatch.setattr(render, "fps_of", lambda path: 25.0)
    monkeypatch.setattr(render.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"", b""))
    crops: list[list] = []
    real = reframe.crop_filter

    def spy(shots, *a):
        crops.append([list(s) for s in shots])
        return real(shots, *a)
    monkeypatch.setattr(reframe, "crop_filter", spy)
    fake.crops = crops
    return fake


class _User:
    id, email, is_superadmin, is_platform_owner = 1, "admin@test", True, True


def _client():
    app = FastAPI()
    app.include_router(router)

    async def _db():
        yield None
    app.dependency_overrides[get_current_user] = lambda: _User()
    app.dependency_overrides[get_db] = _db
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


def _job(clip: dict, media: dict = MEDIA):
    store.save_settings({})
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "Interview"},
                        {"clips": 3, "min_sec": 20, "max_sec": 60, "style": "karaoke", "layout": "auto", "review": True})
    base = {"id": "c1", "start": 10.0, "end": 20.0, "title": "Un", "hook": "", "status": "todo"}
    store.update_job(job["id"], lambda j: (j["steps"]["transcribe"].update(status="done"),
                                           j.update(status="done", baselines={}, media=dict(media),
                                                    clips=[{**base, **clip}])))
    (store.job_dir(job["id"]) / "source.mp4").write_bytes(b"x")
    store.write_json(job["id"], "transcript.json", {"words": [{"w": "bonjour", "s": 11.0, "e": 11.5}], "segments": []})
    return job["id"]


def _render(jid):
    pipeline.step_render(pipeline.Job(jid))
    clip = store.raw_job(jid)["clips"][0]
    assert clip["status"] == "done", clip.get("error")
    return clip


def _faces(monkeypatch):
    """Visage à gauche puis à droite (bascule toutes les 4 s) : plusieurs plans fixes."""
    monkeypatch.setattr(reframe, "face_centers", lambda video, start, end, step=0.5:
                        [(i * 0.5, 0.2 + 0.6 * (i // 8 % 2)) for i in range(int((end - start) * 2))])


@pytest.mark.asyncio
async def test_face_plan_is_the_one_passed_to_crop_filter(pc, ffmpeg, monkeypatch):
    """Visage → plans identiques à ceux passés à crop_filter (même nombre que `shots`), taille de la source, pas
    de `kept` sans coupe ; GET /jobs/{id} rend le plan sur le clip."""
    _faces(monkeypatch)
    jid = _job({"layout": "auto"})
    clip = _render(jid)
    plan = clip["frame_plan"]
    assert len(ffmpeg.crops) == 1 and len(ffmpeg.crops[0]) > 1
    assert plan["kind"] == "crop" and plan["shots"] == ffmpeg.crops[0]
    assert len(plan["shots"]) == clip["shots"]
    assert plan["source"] == {"w": 640, "h": 360}
    assert "kept" not in plan and "fixed_size" not in plan
    async with _client() as c:
        assert (await c.get(f"{BASE}/jobs/{jid}")).json()["clips"][0]["frame_plan"] == plan


def test_speaker_plan_and_fallback_on_faces(pc, ffmpeg, monkeypatch):
    """Qui parle avec deux personnes → plans du speaker ; moins de deux personnes → plans de Visage."""
    _faces(monkeypatch)
    sp = {"persons": 2, "shots": [{"start": 10.0, "end": 14.0, "person": 0, "role": "speaker"},
                                  {"start": 14.0, "end": 20.0, "person": 1, "role": "speaker"}]}
    monkeypatch.setattr(speaker, "layout", lambda *a, **k: ([(0.0, 0.3), (4.0, 0.7)], sp))
    plan = _render(_job({"layout": "speaker"}))["frame_plan"]
    assert plan["kind"] == "crop" and plan["shots"] == [[0.0, 0.3], [4.0, 0.7]] == ffmpeg.crops[-1]

    monkeypatch.setattr(speaker, "layout", lambda *a, **k: ([], {"persons": 1, "shots": []}))
    plan = _render(_job({"layout": "speaker"}))["frame_plan"]
    assert plan["shots"] == ffmpeg.crops[-1] and len(plan["shots"]) > 1


def test_track_plan(pc, ffmpeg, monkeypatch):
    """Cible → plans du suivi de la cible."""
    seen = []

    def track(video, start, end, target):
        seen.append(target)
        return [(i * 0.5, 0.25 if i < 10 else 0.75) for i in range(20)]
    monkeypatch.setattr(reframe, "track_centers", track)
    target = {"t": 12.0, "x": 0.2, "y": 0.3, "w": 0.1, "h": 0.2}
    plan = _render(_job({"layout": "track", "target": target}))["frame_plan"]
    assert seen == [target]
    assert plan["kind"] == "crop" and plan["shots"] == ffmpeg.crops[-1] and len(plan["shots"]) == 2


@pytest.mark.parametrize("layout,crop_x,x", [("fixed", 0.6, 0.6), ("fixed", 0.95, None), ("left", None, 0.3),
                                             ("center", None, 0.5), ("right", None, 0.7)])
def test_static_plans(pc, ffmpeg, layout, crop_x, x):
    """Fixe, Gauche, Centre, Droite → un seul plan à 0 s, le x passé à crop_filter (borné dans l'image)."""
    clip = {"layout": layout} if crop_x is None else {"layout": layout, "crop_x": crop_x}
    plan = _render(_job(clip))["frame_plan"]
    half = (360 * 1080 / 1920) / 640 / 2
    assert plan["kind"] == "crop" and plan["shots"] == ffmpeg.crops[-1]
    assert plan["shots"] == [[0.0, pytest.approx(x if x is not None else 1 - half)]]


@pytest.mark.parametrize("layout,media", [("blur", MEDIA), ("auto", {**MEDIA, "width": 360, "height": 640})])
def test_whole_video_has_no_shots(pc, ffmpeg, monkeypatch, layout, media):
    """Flou, ou source verticale en Visage → vidéo entière, sans plans ; crop_filter jamais appelé."""
    _faces(monkeypatch)
    plan = _render(_job({"layout": layout}, media))["frame_plan"]
    assert plan["kind"] == "whole" and "shots" not in plan
    assert plan["source"] == {"w": media["width"], "h": media["height"]}
    assert ffmpeg.crops == []


def _composition(follow_size: bool):
    return {"template": "custom", "background": {"type": "color", "color": "#203040"},
            "layers": [{"id": "a", "name": "Suivi", "src": {"x": 0.3, "y": 0.3, "w": 0.3, "h": 0.4},
                        "dst": {"x": 0.0, "y": 0.4, "w": 1.0, "h": 0.6}, "shape": "rect", "border": False,
                        "track": {"t": 12.0, "points": [[11.0, 0.4, 0.5, 0.3, 0.4], [13.0, 0.6, 0.5, 0.2, 0.3]]},
                        "follow_size": follow_size, "start": None, "end": None, "enter": "fade", "exit": "fade"}]}


@pytest.fixture
def builds(monkeypatch):
    seen: list[dict] = []

    def build(comp, w, h, start, dur, out_dir):
        seen.append(comp)
        return [], "[0:v]null[v0]"
    monkeypatch.setattr(compose, "build", build)
    return seen


def test_compose_plan(pc, ffmpeg, builds):
    """Calques → plan « compose » sans plans ni repli taille fixe."""
    plan = _render(_job({"layout": "compose", "composition": _composition(False)}))["frame_plan"]
    assert plan["kind"] == "compose" and "shots" not in plan and "fixed_size" not in plan
    assert len(builds) == 1 and ffmpeg.crops == []


def test_compose_fixed_size_fallback_noted(pc, ffmpeg, builds):
    """Calque à taille suivie refusé par ffmpeg → rendu en taille fixe, noté `fixed_size` ; les réglages gardés
    sont ceux du clip reçu (taille suivie)."""
    ffmpeg.fail = 1
    comp = _composition(True)
    plan = _render(_job({"layout": "compose", "composition": comp}))["frame_plan"]
    assert [l["follow_size"] for b in builds for l in b["layers"]] == [True, False]
    assert plan["kind"] == "compose" and plan["fixed_size"] is True
    assert plan["settings"]["composition"] == comp


def test_derush_kept_is_the_render_timeline(pc, ffmpeg):
    """Clip dérushé → `kept` = passages gardés de cut_timeline (bords calés sur les images, s de la source)."""
    cuts = [{"start": 12.01, "end": 13.0, "kind": "silence", "reason": "", "active": True},
            {"start": 15.0, "end": 16.5, "kind": "filler", "reason": "", "active": True},
            {"start": 18.0, "end": 18.5, "kind": "silence", "reason": "", "active": False}]
    jid = _job({"layout": "center", "derush": {"rhythm": "normal"}, "cuts": cuts})
    clip = _render(jid)
    raw = store.raw_job(jid)["clips"][0]
    expected = render.cut_timeline(raw, Path("source.mp4"), MEDIA)["kept"]
    assert clip["frame_plan"]["kept"] == [list(k) for k in expected]
    assert clip["frame_plan"]["kept"][0] == [10.0, pytest.approx(12.04)]


def test_clip_without_layout_renders_auto(pc, ffmpeg, monkeypatch):
    """Clip sans champ `layout` (rendu en Visage) → `settings.layout` null, plan « crop » de Visage."""
    _faces(monkeypatch)
    jid = _job({})
    plan = _render(jid)["frame_plan"]
    assert plan["settings"]["layout"] is None
    assert plan["kind"] == "crop" and plan["shots"] == ffmpeg.crops[-1] and len(plan["shots"]) > 1


def test_settings_are_the_rendered_clip_values(pc, ffmpeg):
    """`settings` : les huit réglages du clip rendu, absents à null, rien d'autre."""
    plan = _render(_job({"layout": "fixed", "crop_x": 0.4, "hook": "Accroche"}))["frame_plan"]
    assert plan["settings"] == {"start": 10.0, "end": 20.0, "layout": "fixed", "crop_x": 0.4, "target": None,
                                "composition": None, "derush": None, "cuts": None}
    assert tuple(plan["settings"]) == SETTINGS


def test_plan_removed_while_rendering_again(pc, ffmpeg, monkeypatch):
    """Relance du rendu → pendant le rendu (statut running), le clip n'a plus de plan dans job.json."""
    jid = _job({"layout": "center"})
    assert "frame_plan" in _render(jid)
    real = render.render_clip
    seen = []

    def spy(src, out_dir, clip, *a, **k):
        stored = json.loads((store.job_dir(jid) / "job.json").read_text("utf-8"))["clips"][0]
        seen.append((stored["status"], "frame_plan" in stored))
        return real(src, out_dir, clip, *a, **k)
    monkeypatch.setattr(render, "render_clip", spy)
    store.update_job(jid, lambda j: j["clips"][0].update(status="todo", layout="right"))
    plan = _render(jid)["frame_plan"]
    assert seen == [("running", False)]
    assert plan["shots"] == ffmpeg.crops[-1] and plan["settings"]["layout"] == "right"


def test_failed_render_leaves_no_plan(pc, ffmpeg):
    """Rendu en erreur → statut error et pas de plan (celui du rendu d'avant retiré)."""
    jid = _job({"layout": "center"})
    assert "frame_plan" in _render(jid)
    ffmpeg.fail = len(ffmpeg.calls) + 1
    store.update_job(jid, lambda j: j["clips"][0].update(status="todo"))
    with pytest.raises(render.RenderError):
        pipeline.step_render(pipeline.Job(jid))
    clip = store.raw_job(jid)["clips"][0]
    assert clip["status"] == "error" and "frame_plan" not in clip
