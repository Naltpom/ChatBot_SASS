"""Proto Cut, mise en page par calques (compose.py) et suivi d'objet (reframe.track_object, detect_candidates) :
modèles, graphe ffmpeg, zoom, taille suivie, formes libres, vrais rendus courts (ffmpeg + Pillow), suivi sur des vidéos
de synthèse réalistes (objet texturé sur fond texturé, bruit de caméra, panoramique, compression x264) et sur un visage
(portrait NASA du domaine public, tests/fixtures/visage_nasa.jpg)."""
import json
import shutil
import subprocess

import pytest

from src.cm.apps.clip import compose, config
from helpers.paths import TESTS_DIR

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
    # le suivi : crop dont la position dépend de t, en temps relatif au clip (10 s → 0) ; zone src 384×288 réduite au
    # rapport de la place (1080×1152 : 0,9375) → 270×288
    assert "crop=270:288:clip(if(lt(t\\,0.000)" in graph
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
    from src.cm.apps.clip import render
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
    from src.cm.apps.clip import reframe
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
    for t, cx, cy, w, h in pts:
        i = round(t * 25)
        ex, ey = (100 + i * 3 + 30) / 640, (100 + i + 30) / 360
        assert abs(cx - ex) < 0.04 and abs(cy - ey) < 0.06, (t, cx, ex, cy, ey)


def test_track_object_stops_when_lost(tmp_path):
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from src.cm.apps.clip import reframe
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



# --------------------------------------------------------------------------- vidéos de synthèse

FIXTURES = TESTS_DIR / "fixtures"


def _texture(rng, h, w, base, amp):
    import cv2
    import numpy as np
    out = np.zeros((h, w, 3), np.float32)
    for scale, a in ((48, 1.0), (12, 0.6), (3, 0.35)):
        small = rng.normal(0, 1, (max(2, h // scale), max(2, w // scale), 3)).astype(np.float32)
        out += cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC) * a
    return np.clip(out / out.std() * amp / 2 + np.array(base, np.float32), 0, 255)


def _sprite(rng, w=70, h=45):
    """« Moto » : ellipse texturée avec deux roues et une vitre, bords adoucis."""
    import cv2
    import numpy as np
    tex = _texture(rng, h, w, (30, 60, 200), 120)
    cv2.circle(tex, (w // 4, int(h * 0.75)), h // 5, (20, 20, 20), -1)
    cv2.circle(tex, (3 * w // 4, int(h * 0.75)), h // 5, (20, 20, 20), -1)
    cv2.rectangle(tex, (w // 3, h // 6), (2 * w // 3, h // 2), (240, 240, 240), -1)
    alpha = np.zeros((h, w), np.float32)
    cv2.ellipse(alpha, (w // 2, h // 2), (w // 2 - 1, h // 2 - 1), 0, 0, 360, 1.0, -1)
    return tex, cv2.GaussianBlur(alpha, (5, 5), 0)


def _face_sprite():
    import cv2
    import numpy as np
    img = cv2.imread(str(FIXTURES / "visage_nasa.jpg")).astype(np.float32)
    img = cv2.resize(img, (80, 100), interpolation=cv2.INTER_AREA)
    return img, np.ones(img.shape[:2], np.float32)


def _synth(path, fn, dur, sprite=None, size=(640, 360), fps=25, pan=0.5, noise=5.0, seed=0, extra=None):
    """Vidéo H.264 : fond texturé qui défile (panoramique de `pan` px par image), bruit de caméra, et un objet posé à
    fn(t) = (cx, cy, échelle) en pixels (None : absent). `extra(t)` peut ajouter un 2e objet (même format, sprite[1])."""
    import cv2
    import numpy as np
    W, H = size
    rng = np.random.default_rng(seed)
    n = int(round(dur * fps))
    bg = _texture(rng, H + 20, W + int(pan * n) + 20, (80, 90, 70), 60)
    sprites = sprite if isinstance(sprite, list) else [sprite or _sprite(rng)]
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                          "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                          "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE)
    for i in range(n):
        t = i / fps
        off = int(pan * i)
        f = bg[10:10 + H, off:off + W].copy()
        for k, st in enumerate([fn(t)] + ([extra(t)] if extra else [])):
            if st is None:
                continue
            tex, alpha = sprites[min(k, len(sprites) - 1)]
            cx, cy, s = st
            sw, sh = max(4, int(tex.shape[1] * s)), max(4, int(tex.shape[0] * s))
            st_t, st_a = cv2.resize(tex, (sw, sh)), cv2.resize(alpha, (sw, sh))[..., None]
            x0, y0 = int(cx - sw / 2), int(cy - sh / 2)
            fx0, fy0, fx1, fy1 = max(0, x0), max(0, y0), min(W, x0 + sw), min(H, y0 + sh)
            if fx1 > fx0 and fy1 > fy0:
                a = st_a[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0]
                f[fy0:fy1, fx0:fx1] = f[fy0:fy1, fx0:fx1] * (1 - a) + st_t[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0] * a
        f += rng.normal(0, noise, f.shape).astype(np.float32)
        p.stdin.write(np.clip(f, 0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    assert p.wait() == 0


def _box_at(fn, t, w, h, W=640, H=360):
    cx, cy, s = fn(t)
    return {"x": (cx - w * s / 2) / W, "y": (cy - h * s / 2) / H, "w": w * s / W, "h": h * s / H}


needs_media = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent")


@needs_media
@pytest.mark.parametrize("vit", [True, False])
def test_track_fast_object_enters_and_leaves(tmp_path, monkeypatch, vit):
    """Cas où MIL décrochait : 40 px par image suivie (8 images/s, 360 px de haut), fond texturé qui défile. L'objet entre
    par la gauche et sort à droite : la fenêtre couvre son passage, les centres sont à moins de 3 % de l'image. Aussi
    sans le modèle VitTrack (suivi de secours : flot optique + corrélation)."""
    pytest.importorskip("cv2")
    from src.cm.apps.clip import reframe
    import math
    if not vit:
        monkeypatch.setattr(reframe, "_has_vit", lambda: False)
    fn = lambda t: (-35 + 320 * t, 150 + 30 * math.sin(t * 3), 1.0)   # 320 px/s = 40 px par image suivie
    video = tmp_path / "fast.mp4"
    _synth(video, lambda t: fn(t) if fn(t)[0] < 640 + 35 else None, 2.6, seed=1)
    res = reframe.track_object(video, 0.0, 2.6, 1.0, _box_at(fn, 1.0, 70, 45))
    assert res["method"] == ("vit" if vit else "flow")
    assert res["quality"] > 0.4
    win = res["window"]
    assert win[0] <= 0.25 and 1.85 <= win[1] <= 2.25, win      # entre vers 0,1 s, sort (centre au bord) vers 2,1 s
    checked = 0
    for t, cx, cy, w, h in res["points"]:
        ex, ey, _ = fn(t)
        if 40 < ex < 600:   # entièrement dans l'image
            checked += 1
            assert abs(cx - ex / 640) < 0.03 and abs(cy - ey / 360) < 0.03, (t, cx, ex / 640, cy, ey / 360)
            assert 0.8 < w / (70 / 640) < 1.25, (t, w)
    assert checked >= 12


def test_fill_tracks_uses_quality(monkeypatch):
    from src.cm.apps.clip import montage, reframe
    comp = {"layers": [{"id": "a", "src": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}, "track": {"t": 11.0, "points": []},
                        "start": None, "end": None, "enter": "cut", "exit": "cut"},
                       {"id": "b", "src": {"x": 0.5, "y": 0.1, "w": 0.2, "h": 0.2}, "track": {"t": 11.0, "points": []},
                        "start": None, "end": None, "enter": "cut", "exit": "cut"}]}
    calls = iter([
        {"points": [[10.5, 0.2, 0.2, 0.2, 0.2], [12.0, 0.4, 0.3, 0.25, 0.25]], "window": [10.5, 12.0], "quality": 0.8, "method": "vit"},
        {"points": [[11.0, 0.6, 0.2, 0.2, 0.2]], "window": [11.0, 11.0], "quality": 0.1, "method": "vit"},
    ])
    monkeypatch.setattr(reframe, "track_object", lambda *a, **k: next(calls))
    out = montage.fill_tracks(comp, "v.mp4", {"start": 10.0, "end": 20.0})
    a, b = out["layers"]
    assert a["track"]["points"][1] == [12.0, 0.4, 0.3, 0.25, 0.25]
    assert (a["start"], a["end"], a["enter"], a["exit"]) == (0.5, 2.0, "pop", "fade")
    assert b["track"] is None and b["start"] is None   # suivi trop incertain : calque fixe


@needs_media
@pytest.mark.parametrize("grow", [True, False])
def test_track_object_scale_change(tmp_path, grow):
    """L'objet grossit (0,6 → 2,4) ou rapetisse : la taille des points suit (à 15 % près), le centre aussi."""
    pytest.importorskip("cv2")
    from src.cm.apps.clip import reframe
    fn = (lambda t: (150 + 70 * t, 180 + 10 * t, 0.6 + 0.6 * t)) if grow else (lambda t: (450 - 60 * t, 200 - 15 * t, 2.4 - 0.6 * t))
    video = tmp_path / "scale.mp4"
    _synth(video, fn, 3.0, seed=2)
    t0 = 1.0
    res = reframe.track_object(video, 0.0, 3.0, t0, _box_at(fn, t0, 70, 45))
    assert res["window"][0] <= 0.2 and res["window"][1] >= 2.75
    ref = fn(t0)[2]
    for t, cx, cy, w, h in res["points"]:
        ex, ey, s = fn(t)
        assert abs(cx - ex / 640) < 0.03 and abs(cy - ey / 360) < 0.03, (t, cx, cy)
        expected = 70 * s / 640
        assert abs(w / expected - 1) < 0.15, (t, w, expected)
        assert w / h == pytest.approx((70 / 640) / (45 / 360), rel=0.02)   # la forme de la zone tracée est gardée
    sizes = [p[3] for p in res["points"]]
    assert (sizes[-1] > 2.5 * sizes[0]) if grow else (sizes[0] > 2.5 * sizes[-1])
    assert fn(0)[2] / ref * 0.85 < sizes[0] / (70 * ref / 640) < fn(0)[2] / ref * 1.15


@needs_media
def test_track_object_lost_when_it_vanishes(tmp_path):
    pytest.importorskip("cv2")
    from src.cm.apps.clip import reframe
    fn = lambda t: (200 + 50 * t, 180, 1.0)
    video = tmp_path / "vanish.mp4"
    _synth(video, lambda t: fn(t) if t < 1.4 else None, 3.0, seed=3)
    res = reframe.track_object(video, 0.0, 3.0, 0.5, _box_at(fn, 0.5, 70, 45))
    assert res["window"][0] <= 0.05 and 1.2 <= res["window"][1] < 1.6, res["window"]


@needs_media
def test_track_face_follows_head(tmp_path):
    """Visage dans la zone : suivi par détection (YuNet) image par image ; la zone tracée (tête + épaules) garde sa place
    et sa taille par rapport au visage, même quand la tête bouge vite et s'approche."""
    pytest.importorskip("cv2")
    from src.cm.apps.clip import reframe
    import math
    fn = lambda t: (320 + 190 * math.sin(t * 1.3), 180 + 60 * math.sin(t * 2.1), 1.0 + 0.35 * math.sin(t * 0.9))
    video = tmp_path / "face.mp4"
    _synth(video, fn, 6.0, sprite=_face_sprite(), seed=4)
    t0 = 2.0
    res = reframe.track_object(video, 0.0, 6.0, t0, _box_at(fn, t0, 80, 100))
    assert res["method"] == "face"
    assert res["quality"] > 0.7
    assert res["window"][0] <= 0.15 and res["window"][1] >= 5.8
    moved = max(p[1] for p in res["points"]) - min(p[1] for p in res["points"])
    assert moved > 0.4   # la tête traverse l'image : le suivi bouge avec elle
    for t, cx, cy, w, h in res["points"]:
        ex, ey, s = fn(t)
        assert abs(cx - ex / 640) < 0.04 and abs(cy - ey / 360) < 0.04, (t, cx, ex / 640, cy, ey / 360)
        assert abs(w / (80 * s / 640) - 1) < 0.15, (t, w)


@needs_media
def test_track_object_speed(tmp_path):
    """20 s de vidéo (copie légère 640×360) suivis en quelques secondes."""
    pytest.importorskip("cv2")
    import math
    import time
    from src.cm.apps.clip import reframe
    fn = lambda t: (320 + 230 * math.sin(t * 0.9), 180 + 90 * math.sin(t * 1.7), 1.0 + 0.3 * math.sin(t * 0.5))
    video = tmp_path / "long.mp4"
    _synth(video, fn, 20.0, seed=5)
    a = time.time()
    res = reframe.track_object(video, 0.0, 20.0, 10.0, _box_at(fn, 10.0, 70, 45))
    elapsed = time.time() - a
    assert len(res["points"]) >= 150 and res["window"][1] - res["window"][0] > 19
    assert elapsed < 12, elapsed   # ~2 s ici (4 cœurs) ; borne large pour les machines lentes
    err = max(max(abs(p[1] - fn(p[0])[0] / 640), abs(p[2] - fn(p[0])[1] / 360)) for p in res["points"])
    assert err < 0.05


@needs_media
def test_detect_candidates_face_and_motion(tmp_path):
    """Un visage presque immobile à gauche, un objet qui traverse à droite, la caméra qui défile : le visage est proposé
    d'abord, puis l'objet en mouvement (boîte sur lui à l'instant demandé) ; le fond qui défile n'est pas proposé."""
    pytest.importorskip("cv2")
    from src.cm.apps.clip import reframe
    import math
    face = lambda t: (120 + 6 * math.sin(t * 2), 170, 1.2)
    obj = lambda t: (330 + 100 * t, 250 - 20 * t, 1.0)
    rng = __import__("numpy").random.default_rng(6)
    video = tmp_path / "scene.mp4"
    _synth(video, face, 2.5, sprite=[_face_sprite(), _sprite(rng)], extra=obj, pan=2.0, seed=6)
    cands = reframe.detect_candidates(video, 0.0, 2.5, t=1.25)
    kinds = [c["kind"] for c in cands]
    assert kinds[0] == "face", cands
    f = cands[0]
    assert f["label"] == "Visage" and 0 <= f["score"] <= 1
    assert f["box"]["x"] < 120 / 640 < f["box"]["x"] + f["box"]["w"]
    motions = [c for c in cands if c["kind"] == "motion"]
    assert motions, cands
    m = motions[0]
    assert m["label"].startswith("Objet en mouvement")
    ex, ey, _ = obj(m["t"])
    b = m["box"]
    assert b["x"] - 0.03 <= ex / 640 <= b["x"] + b["w"] + 0.03 and b["y"] - 0.03 <= ey / 360 <= b["y"] + b["h"] + 0.03, (m, ex, ey)
    assert abs(m["t"] - 1.25) < 0.2
    # Panoramique seul : rien ne bouge vraiment.
    pan = tmp_path / "pan.mp4"
    _synth(pan, lambda t: None, 2.0, pan=4.0, seed=7)
    assert [c for c in reframe.detect_candidates(pan, 0.0, 2.0) if c["kind"] == "motion"] == []


@needs_media
def test_motion_heatmap(tmp_path):
    pytest.importorskip("cv2")
    from src.cm.apps.clip import reframe
    video = tmp_path / "heat.mp4"
    _synth(video, lambda t: (100 + 200 * t, 270, 1.0), 2.0, seed=8, pan=2.0)
    heat = reframe.motion_heatmap(video, 0.0, 2.0)
    assert len(heat) == 9 and all(len(r) == 16 for r in heat)
    hot_row = max(range(9), key=lambda r: sum(heat[r]))
    assert hot_row in (5, 6, 7)                 # y = 270 / 360 → ligne 6 sur 9
    assert max(max(r) for r in heat) == 1.0
    assert sum(heat[0]) < 0.2 * sum(heat[hot_row])


# --------------------------------------------------------------------------- zoom, taille suivie, formes libres

def _layer(**kw):
    l = {"id": "z", "name": "Z", "src": {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5},
         "dst": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}, "shape": "rect", "border": False, "track": None,
         "start": None, "end": None, "enter": "cut", "exit": "cut"}
    l.update(kw)
    return l


def test_taken_area_zoom_and_cover():
    aspect = 1080 / 960   # place 1080×960
    # src 640×360 (1280×720 × 0,5) → « cover » au rapport 1,125 : 405×360, centré sur (640, 360)
    x, y, w, h = compose.taken_area(_layer(), 1280, 720, aspect)
    assert (w, h) == pytest.approx((405, 360)) and (x + w / 2, y + h / 2) == pytest.approx((640, 360))
    x, y, w, h = compose.taken_area(_layer(zoom=2), 1280, 720, aspect)
    assert (w, h) == pytest.approx((202.5, 180)) and (x + w / 2, y + h / 2) == pytest.approx((640, 360))
    # zoom 0,5 : 810×720, tient dans l'image ; zoom arrière plus fort sur une zone plus grande : ramené dans l'image
    assert compose.taken_area(_layer(zoom=0.5), 1280, 720, aspect)[2:] == pytest.approx((810, 720))
    x, y, w, h = compose.taken_area(_layer(zoom=0.5, src={"x": 0, "y": 0, "w": 1, "h": 1}), 1280, 720, aspect)
    assert h == pytest.approx(720) and w == pytest.approx(810) and x == pytest.approx(235)
    assert compose.zoom_of({"zoom": 99}) == 4.0 and compose.zoom_of({"zoom": "x"}) == 1.0 and compose.zoom_of({}) == 1.0
    # centre suivi près du bord : zone poussée dans l'image
    tr = {"t": 0.0, "points": [[0.0, 0.02, 0.5], [1.0, 0.98, 0.5]]}
    x, y, w, h = compose.taken_area(_layer(track=tr), 1280, 720, aspect, 0.0)
    assert x == 0
    x, y, w, h = compose.taken_area(_layer(track=tr), 1280, 720, aspect, 1.0)
    assert x + w == pytest.approx(1280)


def test_follow_scale_and_size():
    tr = {"t": 1.0, "points": [[0.0, 0.5, 0.5, 0.1, 0.1], [1.0, 0.5, 0.5, 0.2, 0.2], [2.0, 0.5, 0.5, 0.4, 0.4]]}
    l = _layer(track=tr, follow_size=True, zoom=2)
    assert compose.follow_scale(l, 1.0) == pytest.approx(1.0)       # instant où la zone a été tracée
    assert compose.follow_scale(l, 2.0) == pytest.approx(2.0)
    assert compose.follow_scale(l, 0.0) == pytest.approx(0.5)
    assert compose.follow_scale(l, 1.5) == pytest.approx(1.5)        # tailles interpolées : 0,3 / 0,2
    assert compose.follow_scale({**l, "follow_size": False}, 2.0) == 1.0
    old = _layer(track={"t": 1.0, "points": [[0.0, 0.5, 0.5], [2.0, 0.6, 0.5]]}, follow_size=True)
    assert compose.follow_scale(old, 2.0) == 1.0                     # anciens points sans taille : taille fixe
    w1 = compose.taken_area(l, 1280, 720, 1080 / 960, 1.0)[2]
    w2 = compose.taken_area(l, 1280, 720, 1080 / 960, 2.0)[2]
    assert w1 == pytest.approx(405 / 2) and w2 == pytest.approx(405)


def test_graph_zoom_follow_and_free(tmp_path):
    star = [[0.5 + (0.5 if i % 2 == 0 else 0.2) * __import__("math").cos(-1.5708 + i * 0.6283),
             0.5 + (0.5 if i % 2 == 0 else 0.2) * __import__("math").sin(-1.5708 + i * 0.6283)] for i in range(10)]
    tr = {"t": 10.5, "points": [[10.0 + i * 0.125, 0.3 + 0.01 * i, 0.5, 0.1 + 0.005 * i, 0.12 + 0.006 * i] for i in range(20)]}
    comp = {"background": {"type": "blur"}, "layers": [
        _layer(id="a", zoom=2),
        _layer(id="b", track=tr, follow_size=True, dst={"x": 0, "y": 0.5, "w": 1, "h": 0.5}),
        _layer(id="c", shape="free", path=star, border=True, dst={"x": 0.1, "y": 0.1, "w": 0.4, "h": 0.25}),
        _layer(id="d", shape="free", path=[[0, 0], [1, 1]]),
    ]}
    inputs, graph = compose.build(comp, 1280, 720, 10.0, 2.5, tmp_path)
    parts = graph.split(";")
    a = next(p for p in parts if p.startswith("[s1]"))
    assert a.startswith("[s1]crop=202:180:539:270,")             # 405×360 / 2, centré
    b = next(p for p in parts if p.startswith("[s2]"))
    assert "fps=30,crop=" in b and "zoompan=z=" in b and ":d=1:s=1080x960:fps=30" in b and "lt(it\\," in b
    assert "mask-3.png" in inputs and "ring-3.png" in inputs and "mask-4.png" in inputs   # libre ; invalide → arrondi
    from PIL import Image
    m = Image.open(tmp_path / "mask-3.png")
    assert m.size == (432, 480)
    assert m.getpixel((216, 240)) == 255 and m.getpixel((5, 5)) == 0 and m.getpixel((216, 3)) > 0   # pointe du haut
    assert m.getpixel((40, 150)) < 30                                                               # entre deux branches
    ring = Image.open(tmp_path / "ring-3.png")
    alpha = ring.getchannel("A")
    assert alpha.getpixel((216, 240)) == 0 and max(alpha.getdata()) == 255
    assert all(av <= mv + 1 for av, mv in zip(alpha.getdata(), m.getdata()))   # le bord reste dans le masque
    assert compose.shape_of(comp["layers"][3]) == "round" and compose.shape_of(comp["layers"][2]) == "free"
    assert compose.free_path({"path": [[0, 0], [1, 0], ["a", 1]]}) is None
    assert compose.free_path({"path": [[0, 0]] * 201}) is None


def test_long_track_expression_is_bounded(tmp_path):
    import math
    pts = [[i / 8, 0.5 + 0.3 * math.sin(i / 20), 0.5 + 0.2 * math.cos(i / 15), 0.1, 0.1] for i in range(8 * 180)]
    comp = {"background": {"type": "color"}, "layers": [_layer(track={"t": 0.0, "points": pts}),
                                                        _layer(track={"t": 0.0, "points": pts}, follow_size=True)]}
    _, graph = compose.build(comp, 1280, 720, 0.0, 180.0, tmp_path)
    assert len(graph) < 60_000
    assert graph.count("if(lt(t\\,") <= 2 * (compose.MAX_TRACK_POINTS + 1) + 2 * (compose.MAX_TRACK_POINTS // 2 + 1)


@needs_media
def test_render_follow_size_keeps_object_size(tmp_path):
    """Rendu réel : un carré magenta grossit de 40 à 120 px dans la source ; avec follow_size, il garde la même taille
    à l'écran ; sans, il grossit 3 fois. Une forme libre (triangle) masque bien hors du contour."""
    import numpy as np
    from PIL import Image
    W, H, fps, dur = 640, 360, 25, 3.0
    sq = lambda t: (200 + 60 * t, 180 + 10 * t, 40 + 40 * t / 1.5)   # centre, côté (px)
    src = tmp_path / "sq.mp4"
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
                          "-i", "-", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(src)], stdin=subprocess.PIPE)
    for i in range(int(dur * fps)):
        cx, cy, side = sq(i / fps)
        f = np.full((H, W, 3), (40, 110, 60), np.uint8)
        f[int(cy - side / 2):int(cy + side / 2), int(cx - side / 2):int(cx + side / 2)] = (255, 0, 255)
        p.stdin.write(f.tobytes())
    p.stdin.close()
    assert p.wait() == 0
    pts = [[t / 8, sq(t / 8)[0] / W, sq(t / 8)[1] / H, sq(t / 8)[2] / W, sq(t / 8)[2] / H] for t in range(25)]
    t_ref = 1.5
    cx, cy, side = sq(t_ref)
    src_box = {"x": (cx - side) / W, "y": (cy - side) / H, "w": 2 * side / W, "h": 2 * side / H}   # zone 2× le carré
    dst = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
    tri = [[0.5, 0.0], [1.0, 1.0], [0.0, 1.0]]
    comp = {"background": {"type": "color", "color": "#000000"}, "layers": [
        _layer(id="f", src=src_box, dst=dst, track={"t": t_ref, "points": pts}, follow_size=True),
        _layer(id="n", src=src_box, dst={"x": 0.0, "y": 0.5, "w": 1.0, "h": 0.5}, track={"t": t_ref, "points": pts},
               shape="free", path=tri)]}
    inputs, graph = compose.build(comp, W, H, 0.0, dur, tmp_path)
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-t", str(dur), "-i", str(src), *inputs, "-filter_complex", graph,
                        "-map", "[v0]", "-c:v", "libx264", "-crf", "18", "out.mp4"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    assert _probe(tmp_path / "out.mp4")[:2] == (1080, 1920)

    def magenta_width(t, top):
        png = tmp_path / f"f{t}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", "out.mp4", "-frames:v", "1", png.name],
                       cwd=tmp_path, check=True)
        img = np.asarray(Image.open(png).convert("RGB")).astype(int)
        half = img[:960] if top else img[960:]
        m = (half[..., 0] > 180) & (half[..., 1] < 90) & (half[..., 2] > 180)
        cols = np.where(m.any(axis=0))[0]
        return (cols.max() - cols.min() + 1) if len(cols) else 0, img

    w_early, _ = magenta_width(0.3, True)
    w_late, _ = magenta_width(2.7, True)
    assert w_early == pytest.approx(540, rel=0.08) and w_late == pytest.approx(540, rel=0.08), (w_early, w_late)
    n_early, img = magenta_width(0.3, False)
    n_late, _ = magenta_width(2.7, False)
    assert n_late > 2.2 * n_early
    # triangle : coins hauts de sa place hors masque (fond noir), centre visible
    assert img[960 + 20, 20].max() < 30 and img[960 + 20, 1060].max() < 30


def test_layer_extras_and_clean_points():
    ex = compose.layer_extras({"shape": "free", "path": [[0, 0], [1, 0], [0.5, 1.2]], "zoom": "2", "follow_size": 1})
    assert ex == {"shape": "free", "zoom": 2.0, "follow_size": True, "path": [[0.0, 0.0], [1.0, 0.0], [0.5, 1.0]]}
    assert compose.layer_extras({"shape": "free", "path": "x"}) == {"shape": "round", "zoom": 1.0, "follow_size": False}
    assert compose.layer_extras({"shape": "hexagone", "zoom": 0.1})["shape"] == "rect"
    assert compose.layer_extras({"zoom": 0.1})["zoom"] == 0.5
    pts = compose.clean_points([[1, 2, -3], [1, 0.5, 0.5, 0.2, 0.3], ["x", 1, 1], [1, 2], [2, float("nan"), 0]])
    assert pts == [[1.0, 1.0, 0.0], [1.0, 0.5, 0.5, 0.2, 0.3]]
