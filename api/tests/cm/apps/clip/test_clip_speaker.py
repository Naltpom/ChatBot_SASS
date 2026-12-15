"""Proto Cut, cadrage « Qui parle » (speaker.py) : valeur acceptée par les routes, plan de coupe (règles R1 à R4, temps
du clip final avec coupes du dérush, déterminisme), activité de la bouche sur des images de synthèse (détecteur
simulé), repli sur le cadrage « auto » sous deux personnes, plan gardé sur le clip, vrai rendu ffmpeg et temps de
calcul sur un moment de 60 s."""
import re
import shutil
import subprocess
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi import FastAPI

from src.core.database import get_db
from src.core.security import get_current_user
from helpers.paths import TESTS_DIR

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent")
BASE = "/api/cm/admin/proto-cut"
A, B = 0, 1
FACE_Y, FACE = 100, 80


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Proto Cut pointé sur un dossier jetable, sans processus de travail ni notification ni base."""
    from src.cm.apps.clip import config, notify, pipeline, publications
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "HEAVY_LOCK", tmp_path / ".heavy.lock")
    launched = []
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": launched.append((job_id, mode)))
    monkeypatch.setattr(pipeline, "launch_review", lambda job_id: launched.append((job_id, "review-render")))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: None)

    async def no_publications(db, jobs):
        return None
    monkeypatch.setattr(publications, "attach", no_publications)
    return launched


@pytest.fixture
def small(monkeypatch):
    """Image de sortie réduite (216×384) : mêmes graphes, rendus bien plus rapides."""
    from src.cm.apps.clip import config
    monkeypatch.setattr(config, "OUT_W", 216)
    monkeypatch.setattr(config, "OUT_H", 384)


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


def _job(clips=(), status="done"):
    from src.cm.apps.clip import store
    store.save_settings({})
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "Interview"},
                        {"clips": 3, "min_sec": 20, "max_sec": 60, "style": "karaoke", "layout": "auto", "review": True})
    store.update_job(job["id"], lambda j: (j["steps"]["transcribe"].update(status="done"),
                                           j.update(status=status, baselines={}, clips=[dict(c) for c in clips])))
    return job["id"]


class Detector:
    """Détecteur simulé : un visage par x (centre en parts de la largeur), nez et coins de la bouche à leur place."""

    def __init__(self, xs=(0.3, 0.7)):
        self.xs = xs

    def landmarks(self, img, min_size=20):
        width = img.shape[1]
        out = []
        for x in self.xs:
            cx = x * width
            out.append((cx - FACE / 2, FACE_Y, FACE, FACE, 0.9, cx, FACE_Y + 40, cx - 20, FACE_Y + 65, cx + 20, FACE_Y + 65))
        return out


def _talk(turns, step=0.5, length=0.4):
    """Mots tous les `step` s sur chaque tour de parole (début, fin, personne), un segment Whisper par tour."""
    words = []
    for seg, (s, e, _) in enumerate(turns):
        t = s
        while t < e - 1e-6:
            words.append({"w": "mot", "s": round(t, 3), "e": round(min(t + length, e), 3), "seg": seg})
            t += step
    return words


def _final(kept):
    def at(t):
        off = 0.0
        for a, b in kept:
            if t < a:
                return off
            if t < b:
                return off + t - a
            off += b - a
        return off
    return at


def _check_rules(shots, kept, starts):
    """R1 (≥ 2 s sur le temps du clip final), R2 (coupes aux débuts de mots gardés), réaction jamais première ni
    dernière, plans bout à bout du début à la fin du clip."""
    final = _final(kept)
    assert shots[0]["start"] == kept[0][0] and shots[-1]["end"] == kept[-1][1]
    assert shots[0]["role"] == "speaker" and shots[-1]["role"] == "speaker"
    for prev, nxt in zip(shots, shots[1:]):
        assert prev["end"] == nxt["start"] and prev["person"] != nxt["person"]
    for sh in shots:
        assert final(sh["end"]) - final(sh["start"]) >= 2.0 - 1e-3, sh
    for sh in shots[1:]:
        assert sh["start"] in starts
        assert any(a <= sh["start"] < b for a, b in kept), sh


def test_layout_value_accepted_by_routes():
    from src.cm.apps.clip import router
    assert "speaker" in router.Layout.__args__


@pytest.mark.asyncio
async def test_speaker_layout_saved_and_read_back(pc):
    """CA1 : PUT draft et PATCH d'un moment en `layout: "speaker"` → relu par GET /jobs/{id} ; valeur inconnue → 422 ;
    lancement avec ce cadrage gardé dans les options."""
    done = {"id": "c1", "start": 10.0, "end": 40.0, "title": "Un", "hook": "", "status": "done", "file": "clip.mp4",
            "style": "karaoke", "layout": "auto"}
    jid = _job([done], status="review")
    async with _client() as c:
        clip = {"id": "c1", "start": 10.0, "end": 40.0, "title": "Un", "style": "karaoke"}
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{**clip, "layout": "speaker"}]})
        assert r.status_code == 200 and r.json()["clips"][0]["layout"] == "speaker"
        assert r.json()["clips"][0]["status"] == "draft"                          # cadrage changé : à valider
        got = (await c.get(f"{BASE}/jobs/{jid}")).json()
        assert got["clips"][0]["layout"] == "speaker"
        bad = await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{**clip, "layout": "qui-parle"}]})
        assert bad.status_code == 422

    jid = _job([done])
    async with _client() as c:
        r = await c.patch(f"{BASE}/jobs/{jid}/clips/c1", json={"layout": "speaker"})
        assert r.status_code == 200 and r.json()["clips"][0]["layout"] == "speaker" and pc[-1] == (jid, "render:c1")
        assert (await c.get(f"{BASE}/jobs/{jid}")).json()["clips"][0]["layout"] == "speaker"
        assert (await c.patch(f"{BASE}/jobs/{jid}/clips/c1", json={"layout": "parle"})).status_code == 422
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/w", "layout": "speaker"})
        assert r.status_code == 200 and r.json()["options"]["layout"] == "speaker"


def test_plan_two_people_with_reaction():
    """CA2 : A 0-10 s, B 10-14 s, A 14-30 s → plans ≥ 2 s, coupe vers B à 10 s, retour vers A à 14 s, une réaction de
    2 à 3 s sur B pendant 14-30 s, ni première ni dernière ; A plus longtemps à l'écran que B."""
    from src.cm.apps.clip import speaker
    said = [(0.0, 10.0, A), (10.0, 14.0, B), (14.0, 30.0, A)]
    words = _talk(said)
    starts = [w["s"] for w in words]
    shots = speaker.cut_plan(said, starts, [(0.0, 30.0)], 2)
    _check_rules(shots, [(0.0, 30.0)], starts)
    assert (shots[1]["start"], shots[1]["person"], shots[1]["role"]) == (10.0, B, "speaker")
    assert (shots[2]["start"], shots[2]["person"]) == (14.0, A)
    reactions = [s for s in shots if s["role"] == "reaction"]
    assert reactions and all(s["person"] == B and 14.0 <= s["start"] and s["end"] <= 30.0
                             and 2.0 <= s["end"] - s["start"] <= 3.0 for s in reactions)
    on_screen = {p: sum(s["end"] - s["start"] for s in shots if s["person"] == p) for p in (A, B)}
    assert on_screen[A] > on_screen[B]
    assert shots == [{"start": 0.0, "end": 10.0, "person": A, "role": "speaker"},
                     {"start": 10.0, "end": 14.0, "person": B, "role": "speaker"},
                     {"start": 14.0, "end": 22.0, "person": A, "role": "speaker"},
                     {"start": 22.0, "end": 24.5, "person": B, "role": "reaction"},
                     {"start": 24.5, "end": 30.0, "person": A, "role": "speaker"}]


def test_plan_is_deterministic():
    """CA3 : même entrée → même plan, quel que soit l'ordre des mots ; analyse des mêmes images → mêmes phrases."""
    from src.cm.apps.clip import speaker
    said = [(0.0, 9.0, A), (9.0, 21.0, B), (21.0, 24.0, A), (24.0, 45.0, B)]
    starts = [w["s"] for w in _talk(said, step=0.7)]
    first = speaker.cut_plan(said, starts, [(0.0, 45.0)], 2)
    assert all(speaker.cut_plan(said, starts, [(0.0, 45.0)], 2) == first for _ in range(5))
    assert speaker.cut_plan(said, list(reversed(starts)), [(0.0, 45.0)], 2) == first
    frames = [(k / 6, _mouth_frame(k, moving=(A,))) for k in range(18)]
    words = _talk([(0.0, 3.0, A)])
    runs = [speaker.analyze(iter(frames), Detector(), words)[2] for _ in range(3)]
    assert runs[0] == runs[1] == runs[2]


def test_change_shortly_after_cut_waits_for_two_seconds():
    """CA4 : la parole revient à A 1 s après la coupe vers B → coupe vers A au premier début de mot après 2 s de
    plan."""
    from src.cm.apps.clip import speaker
    said = [(0.0, 10.0, A), (10.0, 11.0, B), (11.0, 20.0, A)]
    words = _talk(said[:2]) + _talk([(11.0, 20.0, A)], step=0.7)
    starts = [w["s"] for w in words]
    shots = speaker.cut_plan(said, starts, [(0.0, 20.0)], 2)
    _check_rules(shots, [(0.0, 20.0)], starts)
    assert [(s["start"], s["person"]) for s in shots[:2]] == [(0.0, A), (10.0, B)]
    assert shots[2]["person"] == A and shots[2]["start"] == min(s for s in starts if s >= 12.0) == 12.4


def test_plan_on_final_time_with_derush_cuts():
    """CA5 : coupes actives du dérush → aucun plan de moins de 2 s sur le temps du clip final (un plan de 2,5 s dans
    la source mais 1,7 s une fois coupé est prolongé) ; chaque coupe tombe hors des passages coupés."""
    from src.cm.apps.clip import cuts, speaker
    clip = {"start": 0.0, "end": 30.0, "derush": cuts.preset("normal"),
            "cuts": [{"start": 9.5, "end": 10.5, "kind": "silence", "reason": "", "active": True},
                     {"start": 13.0, "end": 13.8, "kind": "silence", "reason": "", "active": True}]}
    kept = cuts.kept_ranges(clip)
    assert kept == [(0.0, 9.5), (10.5, 13.0), (13.8, 30.0)]
    said = [(0.0, 11.5, A), (11.5, 14.0, B), (14.0, 30.0, A)]
    starts = [round(0.5 * i, 3) for i in range(60)] + [13.9]
    shots = speaker.cut_plan(said, starts, kept, 2)
    _check_rules(shots, kept, starts)
    to_b = next(s for s in shots if s["person"] == B and s["role"] == "speaker")
    assert to_b["start"] == 11.5
    final = _final(kept)
    assert final(14.0) - final(11.5) < 2.0                                       # la coupe de la source serait trop tôt
    assert to_b["end"] == min(s for s in starts if final(s) - final(11.5) >= 2.0 - 1e-6 and any(a <= s < b for a, b in kept))
    assert not any(9.5 <= s["start"] < 10.5 or 13.0 <= s["start"] < 13.8 for s in shots)


def test_no_cut_left_shorter_than_two_seconds_at_the_end():
    from src.cm.apps.clip import speaker
    said = [(0.0, 9.0, A), (9.0, 11.0, B), (11.0, 12.5, A)]
    starts = [w["s"] for w in _talk(said)]
    shots = speaker.cut_plan(said, starts, [(0.0, 12.5)], 2)
    _check_rules(shots, [(0.0, 12.5)], starts)
    assert [s["person"] for s in shots] == [A, B]


def test_sentences_split_on_segments_and_silences():
    from src.cm.apps.clip import speaker
    words = [{"s": 0.0, "e": 0.4, "seg": 0}, {"s": 0.5, "e": 0.9, "seg": 0}, {"s": 1.4, "e": 1.8, "seg": 0},
             {"s": 1.9, "e": 2.2, "seg": 1}, {"s": 2.3, "e": 2.6, "seg": 1}]
    assert speaker.sentences(words) == [(0.0, 0.9), (1.4, 1.8), (1.9, 2.6)]


def test_turns_keep_previous_speaker_without_clear_lead():
    from src.cm.apps.clip import speaker
    times = [k / 6 for k in range(36)]
    act = [{k: 1.0 for k in range(1, 36)}, {k: (0.1 if k < 18 else 1.2) for k in range(1, 36)}]
    said = speaker.turns([(0.0, 2.8), (3.1, 5.8)], times, act)
    assert [p for _, _, p in said] == [A, A]                                     # 1,2 / 1,0 : pas d'écart net
    act[1] = {k: (0.1 if k < 18 else 1.4) for k in range(1, 36)}
    assert [p for _, _, p in speaker.turns([(0.0, 2.8), (3.1, 5.8)], times, act)] == [A, B]
    assert speaker.turns([(0.0, 2.8)], times, [{}, {}]) == []


def _mouth_frame(k, moving=(), nodding=(), xs=(0.3, 0.7)):
    """Image 640×360 : visages texturés (bruit fixe), bouche sombre qui s'ouvre et se ferme pour `moving`, visage
    entier qui monte et descend de 3 px sous un détecteur immobile pour `nodding`."""
    img = np.full((360, 640, 3), 128, np.uint8)
    texture = np.random.default_rng(7).integers(60, 200, (FACE, FACE), dtype=np.uint8)
    for p, x in enumerate(xs):
        cx = int(x * 640)
        face = texture.copy()
        face[58:58 + (14 if p in moving and k % 2 else 4), 25:55] = 30
        dy = 3 if p in nodding and k % 2 else 0
        img[FACE_Y + dy:FACE_Y + dy + FACE, cx - FACE // 2:cx + FACE // 2] = face[:, :, None]
    return img


@pytest.mark.parametrize("moving,nodding,expected", [((A,), (), A), ((B,), (), B), ((A,), (B,), A)])
def test_mouth_activity_designates_speaker(moving, nodding, expected):
    """CA8 : bouche qui bouge sur une personne, immobile sur l'autre (têtes immobiles, ou l'autre qui hoche la tête
    sans parler) → la personne dont la bouche bouge est désignée sur la phrase."""
    from src.cm.apps.clip import speaker
    frames = [(k / 6, _mouth_frame(k, moving, nodding)) for k in range(24)]
    words = _talk([(0.0, 3.5, A)])
    times, people, said = speaker.analyze(iter(frames), Detector(), words)
    assert len(people) == 2 and [round(p.x, 2) for p in people] == [0.3, 0.7]
    assert [p for _, _, p in said] == [expected]
    act = [speaker.mouth_activity(p) for p in people]
    means = [sum(a.values()) / len(a) for a in act]
    assert means[expected] > speaker.LEAD_RATIO * means[1 - expected]


def test_rare_face_is_not_a_person():
    from src.cm.apps.clip import speaker

    class Flicker(Detector):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def landmarks(self, img, min_size=20):
            self.calls += 1
            found = super().landmarks(img, min_size)
            return found if self.calls % 5 == 0 else found[:1]    # le second visage sur 20 % des images
    frames = [(k / 6, _mouth_frame(k, (A,))) for k in range(30)]
    _, people, said = speaker.analyze(iter(frames), Flicker(), _talk([(0.0, 4.0, A)]))
    assert len(people) == 1 and said == []


def _fake_frames(build):
    def frames(video, a, b, fps, height=360):
        k = 0
        while a + k / fps <= b + 1e-3:
            yield a + k / fps, build(k)
            k += 1
    return frames


@pytest.mark.parametrize("xs", [(0.3,), ()])
def test_under_two_people_same_as_auto(monkeypatch, xs):
    """CA6 : une seule personne (ou aucune) → mêmes plans et même graphe que le cadrage `auto` sur la même source ;
    `speaker_plan.persons` < 2."""
    from src.cm.apps.clip import reframe, render
    monkeypatch.setattr(reframe, "Faces", lambda *a, **k: Detector(xs))
    monkeypatch.setattr(reframe, "_iter_frames", _fake_frames(lambda k: _mouth_frame(k, (A,), xs=xs)))
    monkeypatch.setattr(reframe, "face_centers", lambda video, start, end, step=0.5:
                        [(i * 0.5, 0.2 + 0.6 * (i // 8 % 2)) for i in range(int((end - start) * 2))])
    clip = {"start": 0.0, "end": 12.0}
    words = _talk([(0.0, 12.0, A)])
    out: dict = {}
    got = render.video_filter("speaker", Path("x.mp4"), 0.0, 12.0, 640, 360, clip, words, None, out)
    assert got == render.video_filter("auto", Path("x.mp4"), 0.0, 12.0, 640, 360, clip)
    assert len(got[1]) > 1
    assert out["speaker_plan"] == {"persons": len(xs), "shots": []}


def test_other_layouts_ignore_words_and_plan(monkeypatch):
    from src.cm.apps.clip import reframe, render, speaker

    def boom(*a, **k):
        raise AssertionError("cadrage « Qui parle » calculé pour un autre cadrage")
    monkeypatch.setattr(speaker, "layout", boom)
    monkeypatch.setattr(reframe, "face_centers", lambda video, start, end, step=0.5: [(0.0, 0.4)])
    out: dict = {}
    for layout in ("auto", "center", "fixed", "blur"):
        assert render.video_filter(layout, Path("x.mp4"), 0.0, 8.0, 640, 360, {}, [{"s": 1, "e": 2}], None, out)
    assert out == {}


def test_kpis_score_speaker_like_auto():
    from src.cm.apps.clip import kpis
    base = {"start": 0.0, "end": 30.0, "hook": "Le secret", "score": 70}
    auto = kpis.montage_score({**base, "layout": "auto"}, None, {})
    spk = kpis.montage_score({**base, "layout": "speaker"}, None, {})
    assert spk["score"] == auto["score"] and spk["details"]["face"]["points"] == 15
    assert "personne qui parle" in spk["details"]["face"]["note"]


@pytest.mark.asyncio
async def test_plan_kept_on_clip_and_cleared_on_other_layout(pc, monkeypatch):
    """CA7 (sans ffmpeg) : le plan rendu par render_clip est gardé sur le clip et rendu par GET /jobs/{id} ; un
    nouveau rendu dans un autre cadrage le retire."""
    from src.cm.apps.clip import pipeline, render, store
    plan = {"persons": 2, "shots": [{"start": 10.0, "end": 14.0, "person": 0, "role": "speaker"},
                                    {"start": 14.0, "end": 20.0, "person": 1, "role": "speaker"}]}

    def fake_render(src, out_dir, clip, words, media, source, style, layout, progress=None):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "clip.mp4").write_bytes(b"mp4")
        res = {"file": "clip.mp4", "size": 3}
        return {**res, "speaker_plan": plan} if layout == "speaker" else res
    monkeypatch.setattr(render, "render_clip", fake_render)
    jid = _job([{"id": "c1", "start": 10.0, "end": 20.0, "title": "Un", "status": "todo", "layout": "speaker"}])
    store.update_job(jid, lambda j: j.update(media={"width": 640, "height": 360, "duration": 60, "has_audio": True}))
    (store.job_dir(jid) / "source.mp4").write_bytes(b"x")
    pipeline.step_render(pipeline.Job(jid))
    async with _client() as c:
        assert (await c.get(f"{BASE}/jobs/{jid}")).json()["clips"][0]["speaker_plan"] == plan
    store.update_job(jid, lambda j: j["clips"][0].update(layout="auto", status="todo"))
    pipeline.step_render(pipeline.Job(jid))
    assert "speaker_plan" not in store.raw_job(jid)["clips"][0]


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def _interview(path, dur, turns):
    """Vidéo 640×360 de synthèse : deux bouches (rectangles blancs) à x 0,3 et 0,7 qui s'ouvrent et se ferment
    (environ 2,5 fois par seconde) pendant les tours de parole de chacune."""
    boxes = []
    for p, x in ((A, 0.3), (B, 0.7)):
        on = "+".join(f"between(t,{s},{e - 0.01})" for s, e, who in turns if who == p) or "0"
        boxes.append(f"drawbox=x={int(x * 640) - 15}:y={FACE_Y + 58}:w=30:h=14:c=white:t=fill:"
                     f"enable='lt(mod(t,0.4),0.2)*({on})'")
    _ffmpeg("-f", "lavfi", "-i", f"color=c=gray:s=640x360:r=25:d={dur}," + ",".join(boxes),
            "-f", "lavfi", "-i", f"anullsrc=r=16000:cl=mono:d={dur}", "-c:v", "libx264", "-preset", "ultrafast",
            "-pix_fmt", "yuv420p", "-g", "25", "-c:a", "aac", "-shortest", str(path))
    return path


@needs_ffmpeg
@pytest.mark.asyncio
async def test_render_speaker_clip(pc, small, monkeypatch):
    """CA7 : rendu d'un moment « Qui parle » (détection simulée, deux personnes à x 0,3 et 0,7) → frame.txt porte
    l'expression crop avec un changement de x à chaque coupe du plan, clip.mp4 produit, `speaker_plan.shots` rendu
    par GET /jobs/{id}."""
    from src.cm.apps.clip import pipeline, reframe, render, store
    monkeypatch.setattr(reframe, "Faces", lambda *a, **k: Detector())
    said = [(0.0, 9.0, A), (9.0, 13.0, B), (13.0, 30.0, A)]
    words = _talk(said)
    jid = _job([{"id": "c1", "start": 0.0, "end": 30.0, "title": "Un", "hook": "", "status": "todo",
                 "layout": "speaker"}])
    src = _interview(store.job_dir(jid) / "source.mp4", 30, said)
    store.write_json(jid, "transcript.json", {"words": words, "segments": []})
    store.update_job(jid, lambda j: j.update(media=render.probe_media(src)))
    pipeline.step_render(pipeline.Job(jid))
    clip = store.raw_job(jid)["clips"][0]
    assert clip["status"] == "done", clip.get("error")
    out = store.job_dir(jid) / "clips" / "c1"
    assert (out / "clip.mp4").stat().st_size > 0
    shots = clip["speaker_plan"]["shots"]
    assert clip["speaker_plan"]["persons"] == 2
    assert [(s["start"], s["person"], s["role"]) for s in shots] == [
        (0.0, A, "speaker"), (9.0, B, "speaker"), (13.0, A, "speaker"), (21.0, B, "reaction"), (23.5, A, "speaker")]
    vf = (out / "frame.txt").read_text("utf-8")
    cuts_at = [float(t) for t in re.findall(r"lt\(t\\,([\d.]+)\)", vf)]
    xs = [int(x) for x in re.findall(r"\\,(\d+)\\,", vf)] + [int(re.search(r"\\,(\d+)\)+:\d+,scale", vf).group(1))]
    assert cuts_at == [s["start"] for s in shots[1:]]
    assert xs == [91, 347, 91, 347, 91]                                          # nez à 0,3 puis 0,7 de 640 px
    async with _client() as c:
        assert (await c.get(f"{BASE}/jobs/{jid}")).json()["clips"][0]["speaker_plan"]["shots"] == shots


@needs_ffmpeg
def test_real_faces_and_speed_on_sixty_seconds(tmp_path):
    """CA14 (mesure locale) et vrai détecteur : deux portraits réels (tests/fixtures/visage_nasa.jpg) dans une vidéo
    1280×720 de 60 s, la bouche de A qui s'ouvre et se ferme les 30 premières secondes, celle de B ensuite → deux
    personnes, coupe vers B à 30 s, réactions, et le plan est calculé en moins de 20 s."""
    import cv2
    from src.cm.apps.clip import speaker
    canvas = np.full((720, 1280, 3), 128, np.uint8)
    face = cv2.resize(cv2.imread(str(TESTS_DIR / "fixtures" / "visage_nasa.jpg")), (240, 300),
                      interpolation=cv2.INTER_AREA)
    centers = (384, 896)
    for cx in centers:
        canvas[200:500, cx - 120:cx + 120] = face
    src = tmp_path / "duo.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1280x720",
                            "-r", "25", "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                            str(src)], stdin=subprocess.PIPE)
    for i in range(61 * 25):
        frame = canvas.copy()
        if i / 25 % 0.4 < 0.2:
            cx = centers[A if i < 30 * 25 else B] + 4                 # centre de la bouche du portrait (YuNet)
            frame[336:350, cx - 16:cx + 16] = (frame[336:350, cx - 16:cx + 16] * 0.35).astype(np.uint8)
        enc.stdin.write(frame.tobytes())
    enc.stdin.close()
    assert enc.wait() == 0
    said = [(0.0, 30.0, A), (30.0, 60.0, B)]
    began = time.monotonic()
    crop, plan = speaker.layout(src, 0.0, 60.0, _talk(said), [(0.0, 60.0)], 0.32)
    elapsed = time.monotonic() - began
    print(f"plan « Qui parle » de 60 s : {elapsed:.1f} s")
    assert elapsed <= 20.0
    assert plan["persons"] == 2
    speakers = [(s["start"], s["person"]) for s in plan["shots"] if s["role"] == "speaker"]
    assert speakers[0] == (0.0, A) and (30.0, B) in speakers
    assert all(s["person"] == (A if s["start"] < 30 else B) for s in plan["shots"] if s["role"] == "speaker")
    assert any(s["role"] == "reaction" for s in plan["shots"])
    assert [round(x, 1) for _, x in crop[:2]] == [0.3, 0.7]
