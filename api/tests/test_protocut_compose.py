"""Proto Cut, mise en page par calques (compose.py) et suivi d'objet (reframe.track_object) : modèles, graphe ffmpeg,
vrai rendu court d'un clip composé (ffmpeg + Pillow), suivi d'un carré qui bouge (OpenCV)."""
import json
import shutil
import subprocess

import pytest

from src.protocut import compose, config

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


@pytest.mark.parametrize("ratio", [16 / 9, 4 / 3, 9 / 16])
@pytest.mark.parametrize("name", [t["id"] for t in compose.TEMPLATES])
def test_templates_fractions_and_ratios(name, ratio):
    faces = [(0.1, 0.1, 0.1, 0.15)] if name.startswith("facecam") else None
    comp = compose.apply_template(name, ratio, faces)
    assert comp["template"] == name
    assert comp["background"]["type"] in ("blur", "fill", "color")
    assert comp["layers"]
    for layer in comp["layers"]:
        for key in ("src", "dst"):
            b = layer[key]
            assert all(0 <= b[k] <= 1.0001 for k in "xywh"), (key, b)
            assert b["x"] + b["w"] <= 1.001 and b["y"] + b["h"] <= 1.001, (key, b)
        if name == "flou_centre":
            continue   # la source entière, posée à son propre rapport
        src_px = layer["src"]["w"] * ratio / layer["src"]["h"]
        dst_px = layer["dst"]["w"] * config.OUT_W / (layer["dst"]["h"] * config.OUT_H)
        assert src_px == pytest.approx(dst_px, rel=0.02), (layer["name"], src_px, dst_px)


def test_template_layouts():
    haut = compose.apply_template("facecam_haut", 16 / 9)
    assert [l["name"] for l in haut["layers"]] == ["Jeu", "Tête"]
    assert haut["layers"][0]["dst"] == {"x": 0.0, "y": 0.4, "w": 1.0, "h": 0.6}
    assert haut["layers"][1]["dst"] == {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.4}
    assert haut["layers"][1]["src"]["x"] > 0.5   # sans visage : coin haut droit
    bas = compose.apply_template("facecam_bas", 16 / 9)
    assert bas["layers"][0]["dst"]["y"] == 0.0 and bas["layers"][1]["dst"]["y"] == 0.6
    face = compose.apply_template("facecam_haut", 16 / 9, [(0.05, 0.5, 0.1, 0.2)])
    s = face["layers"][1]["src"]
    assert s["x"] <= 0.05 and s["x"] + s["w"] >= 0.15 and s["y"] <= 0.5 + 0.2   # le visage est dans la zone
    inc = compose.apply_template("incrustation", 16 / 9)
    assert inc["layers"][1]["shape"] == "circle" and inc["layers"][1]["border"]
    duo = compose.apply_template("duo", 16 / 9)
    assert duo["layers"][0]["src"]["x"] + duo["layers"][0]["src"]["w"] <= 0.5 + 1e-6
    assert duo["layers"][1]["src"]["x"] >= 0.5 - 1e-6
    flou = compose.apply_template("flou_centre", 16 / 9)
    assert flou["background"]["type"] == "blur"
    assert flou["layers"][0]["dst"]["h"] == pytest.approx(0.5625 / (16 / 9), abs=1e-3)
    assert compose.apply_template("inconnu", 16 / 9)["template"] == "plein"


def _two_layers():
    return {
        "template": "custom",
        "background": {"type": "color", "color": "#203040"},
        "layers": [
            {"id": "a", "name": "Suivi", "src": {"x": 0.3, "y": 0.3, "w": 0.3, "h": 0.4},
             "dst": {"x": 0.0, "y": 0.4, "w": 1.0, "h": 0.6}, "shape": "rect", "border": False,
             "track": {"t": 10.5, "points": [[10.0, 0.3, 0.4], [11.0, 0.6, 0.5], [12.0, 0.4, 0.6]]},
             "start": None, "end": None, "enter": "fade", "exit": "fade"},
            {"id": "b", "name": "Rond", "src": {"x": 0.7, "y": 0.05, "w": 0.25, "h": 0.25 * (16 / 9) * 0.34 * 1080 / (0.19 * 1920)},
             "dst": {"x": 0.06, "y": 0.07, "w": 0.34, "h": 0.19}, "shape": "circle", "border": True,
             "border_color": "#ff0000", "track": None, "start": 0.5, "end": 2.2, "enter": "pop", "exit": "pop"},
        ],
    }


def test_graph_structure(tmp_path):
    inputs, graph = compose.build(_two_layers(), 1280, 720, 10.0, 2.5, tmp_path)
    assert graph.startswith("[0:v]split=3") and graph.endswith("[v0]")
    # masque + bord du rond : deux PNG bouclés, nommés en relatif
    assert inputs.count("-loop") == 2 and "mask-2.png" in inputs and "ring-2.png" in inputs
    assert (tmp_path / "mask-2.png").exists() and (tmp_path / "ring-2.png").exists()
    assert "[1:v]" in graph and "[2:v]" in graph and "alphamerge" in graph
    assert "drawbox" in graph and "0x203040" in graph
    # le suivi : crop dont la position dépend de t, en temps relatif au clip (10 s → 0)
    assert "crop=384:288:if(lt(t\\,0.000)" in graph
    assert "fade=t=in:st=0.000:d=0.3:alpha=1" in graph and "fade=t=out:st=2.200" in graph
    assert "eval=frame" in graph and "between(t\\,0.500\\,2.200)" in graph


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    return d["streams"][0]["width"], d["streams"][0]["height"], float(d["format"]["duration"])


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent")
def test_render_composed_clip(tmp_path, monkeypatch):
    from src.protocut import render
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=25:duration=14",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=14", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    media = render.probe_media(src)
    clip = {"start": 10.0, "end": 12.5, "hook": "Accroche", "layout": "compose", "composition": _two_layers()}
    words = [{"w": "bonjour", "s": 10.2, "e": 10.6}, {"w": "le", "s": 10.7, "e": 10.9}, {"w": "monde", "s": 11.0, "e": 11.6}]
    out = tmp_path / "clip"
    res = render.render_clip(src, out, clip, words, media, {}, "karaoke", "compose")
    assert (out / "clip.mp4").exists() and res["size"] > 0
    w, h, dur = _probe(out / "clip.mp4")
    assert (w, h) == (1080, 1920)
    assert dur == pytest.approx(2.5, abs=0.15)
    assert json.loads((out / "frame_inputs.json").read_text()) and (out / "frame.txt").read_text().endswith("[v0]")
    # Image du milieu : rond rouge en haut à gauche, fond de la couleur choisie ailleurs.
    png = out / "frame.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1.2", "-i", str(out / "clip.mp4"), "-frames:v", "1", str(png)], check=True)
    from PIL import Image
    img = Image.open(png).convert("RGB")
    r, g, b = img.getpixel((540, 760))          # bande de fond entre le rond et le calque suivi
    assert abs(r - 0x20) < 20 and abs(g - 0x30) < 20 and abs(b - 0x40) < 20
    ring = img.getpixel((int(0.06 * 1080 + 0.34 * 1080 / 2), int(0.07 * 1920) + 3))   # haut du bord du rond
    assert ring[0] > 180 and ring[1] < 90 and ring[2] < 90
    corner = img.getpixel((int(0.06 * 1080) + 4, int(0.07 * 1920) + 4))              # coin hors du cercle : fond
    assert abs(corner[0] - 0x20) < 25 and abs(corner[2] - 0x40) < 25
    # La version sans texte (HyperFrames) se refait avec les mêmes entrées.
    zpath = render.hyperframes_project(src, out, clip, words, media, {})
    assert zpath.exists()


def _moving_square(path, n=50, fps=25):
    import cv2
    import numpy as np
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (640, 360))
    rng = np.random.default_rng(1)
    bg = (rng.integers(0, 60, (360, 640, 3))).astype("uint8")
    for i in range(n):
        f = bg.copy()
        x = 100 + i * 3   # 15 px par image suivie (5 par seconde)
        y = 100 + i
        f[y:y + 60, x:x + 60] = (0, 200, 255)
        cv2.rectangle(f, (x + 10, y + 10), (x + 30, y + 30), (255, 0, 0), -1)
        vw.write(f)
    vw.release()


def test_track_object_follows_square(tmp_path):
    cv2 = pytest.importorskip("cv2")
    from src.protocut import reframe
    video = tmp_path / "sq.mp4"
    _moving_square(video)
    cap = cv2.VideoCapture(str(video))
    ok = cap.isOpened()
    cap.release()
    if not ok:
        pytest.skip("OpenCV sans codec mp4v")
    # à t0 = 0,8 s (image 20) : carré en x = 160-220, y = 120-180 (image 640×360)
    t0 = 0.8
    box = {"x": 160 / 640, "y": 120 / 360, "w": 60 / 640, "h": 60 / 360}
    res = reframe.track_object(video, 0.0, 1.96, t0, box)
    pts = res["points"]
    assert len(pts) >= 8
    assert res["window"][0] <= 0.2 and res["window"][1] >= 1.6
    for t, cx, cy in pts:
        i = round(t * 25)
        ex, ey = (100 + i * 3 + 30) / 640, (100 + i + 30) / 360
        assert abs(cx - ex) < 0.04 and abs(cy - ey) < 0.06, (t, cx, ex, cy, ey)


def test_track_object_stops_when_lost(tmp_path):
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from src.protocut import reframe
    video = tmp_path / "gone.mp4"
    vw = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 25, (640, 360))
    bg = np.random.default_rng(2).integers(0, 60, (360, 640, 3)).astype("uint8")
    for i in range(75):
        f = bg.copy()
        if i < 30:   # le carré disparaît à 1,2 s
            f[100:160, 200:260] = (0, 200, 255)
            cv2.rectangle(f, (210, 110), (230, 130), (255, 0, 0), -1)
        vw.write(f)
    vw.release()
    res = reframe.track_object(video, 0.0, 2.96, 0.4, {"x": 200 / 640, "y": 100 / 360, "w": 60 / 640, "h": 60 / 360})
    assert res["window"][0] <= 0.05
    assert 1.0 <= res["window"][1] < 1.6
