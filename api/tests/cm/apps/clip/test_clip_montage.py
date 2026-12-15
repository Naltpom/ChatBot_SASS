"""Proto Cut, visages du montage et du cadrage « visage » : détection YuNet avec le repère du nez (repli Haar), sur une
vidéo de synthèse où un portrait de 3/4 change de place par paliers sans jamais être au centre.

Portrait : portrait de 3/4 du domaine public (Wikimedia Commons), réduit à 300 × 421 px en niveaux de gris :
tests/fixtures/portrait_3_4.jpg."""
import shutil
import subprocess
from pathlib import Path

import pytest
from helpers.paths import TESTS_DIR

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")

PORTRAIT = TESTS_DIR / "fixtures" / "portrait_3_4.jpg"
NOSE_PX = (137, 182)          # bout du nez sur la photo de 300 × 421 px
W, H, FPS = 640, 360, 25
SPRITE_H = 300                # hauteur du portrait dans la vidéo (tête et épaules)
CY = 190
# Paliers (début, fin, centre x du portrait en px) ; glissement de 0,3 s entre deux paliers.
STEPS = [(0.0, 2.5, 150), (2.8, 5.3, 470), (5.6, 8.1, 230), (8.4, 10.9, 500)]
DUR = 10.9
CROP_FRAC = (H * 9 / 16) / W  # cadre 9:16 sur la hauteur entière de la source


def _portrait_x(t: float) -> float:
    for i, (a, b, x) in enumerate(STEPS):
        if t <= b:
            if t >= a or i == 0:
                return x
            pa, pb, px = STEPS[i - 1]
            return px + (x - px) * (t - pb) / (a - pb)
    return STEPS[-1][2]


def _scale() -> float:
    return SPRITE_H / 421


def _nose_x(t: float) -> float:
    """Place x du nez (parts de la largeur) à l'instant t."""
    s = _scale()
    return (_portrait_x(t) - 300 * s / 2 + NOSE_PX[0] * s) / W


def _nose_y() -> float:
    s = _scale()
    return (CY - SPRITE_H / 2 + NOSE_PX[1] * s) / H


def _on_step(t: float, margin: float = 0.3) -> bool:
    return any(a + margin <= t <= b - margin for a, b, _ in STEPS)


def _video(path: Path) -> Path:
    """H.264 640 × 360 : fond texturé qui défile, bruit de caméra, portrait collé à _portrait_x(t)."""
    import cv2
    import numpy as np
    rng = np.random.default_rng(3)
    n = int(round(DUR * FPS))
    bg = np.zeros((H, W + n + 20, 3), np.float32)
    for scale, amp in ((48, 1.0), (12, 0.6), (3, 0.35)):
        small = rng.normal(0, 1, (H // scale + 2, (W + n + 20) // scale + 2, 3)).astype(np.float32)
        bg += cv2.resize(small, (W + n + 20, H), interpolation=cv2.INTER_CUBIC) * amp
    bg = np.clip(bg / bg.std() * 30 + np.array((80, 90, 70), np.float32), 0, 255)
    sprite = cv2.imread(str(PORTRAIT)).astype(np.float32)
    sw = int(round(300 * _scale()))
    sprite = cv2.resize(sprite, (sw, SPRITE_H), interpolation=cv2.INTER_AREA)
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                          "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE)
    for i in range(n):
        t = i / FPS
        f = bg[:, i // 2:i // 2 + W].copy()
        x0, y0 = int(round(_portrait_x(t) - sw / 2)), CY - SPRITE_H // 2
        f[y0:y0 + SPRITE_H, x0:x0 + sw] = sprite
        f += rng.normal(0, 5.0, f.shape).astype(np.float32)
        p.stdin.write(np.clip(f, 0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    assert p.wait() == 0
    return path


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    pytest.importorskip("cv2")
    return _video(tmp_path_factory.mktemp("montage") / "portrait.mp4")


def test_fixture_is_three_quarter():
    """Sur la photo, le nez est nettement à côté du milieu de la boîte du visage (visage tourné)."""
    cv2 = pytest.importorskip("cv2")
    from src.cm.apps.clip import reframe
    faces = reframe.Faces()
    assert faces.method == "yunet"
    found = faces.detect(cv2.imread(str(PORTRAIT)))
    assert len(found) == 1
    x, y, w, h, score, nx, ny = found[0]
    assert abs(nx - NOSE_PX[0]) < 6 and abs(ny - NOSE_PX[1]) < 8
    assert abs(nx - (x + w / 2)) > 0.08 * w


def test_montage_faces_gives_nose(video):
    """Visage trouvé sur au moins 90 % des images, nez en parts à côté du vrai ; les 4 premières valeurs restent
    la boîte."""
    from src.cm.apps.clip import montage
    images = montage.frames(video, 0.0, DUR, 12)
    assert len(images) == 12
    found = montage.faces(images)
    assert len(found) == 12
    hits = 0
    for t, boxes in found:
        if not boxes:
            continue
        hits += 1
        x, y, w, h, nx, ny = max(boxes, key=lambda b: b[2] * b[3])
        assert x <= nx <= x + w and y <= ny <= y + h
        if _on_step(t):
            assert abs(nx - _nose_x(t)) < 0.015, (t, nx, _nose_x(t))
            assert abs(ny - _nose_y()) < 0.03, (t, ny, _nose_y())
    assert hits / len(found) >= 0.9


def test_montage_faces_feed_template(video):
    """Les visages de montage.faces (nez compris) placent la tête des modèles, comme le fait la route du modèle."""
    from src.cm.apps.clip import compose, montage
    found = [b for _, boxes in montage.faces(montage.frames(video, 0.0, 2.5, 3)) for b in boxes]
    assert found
    head = compose.apply_template("facecam_haut", W / H, found)["layers"][1]["src"]
    nose = _nose_x(1.0)
    assert head["x"] <= nose <= head["x"] + head["w"]


def test_face_centers_gives_nose(video):
    """Une mesure toutes les 0,5 s, visage trouvé sur au moins 90 % d'entre elles, x du nez."""
    from src.cm.apps.clip import reframe
    samples = reframe.face_centers(video, 0.0, DUR)
    assert len(samples) == int(DUR / 0.5) + 1
    seen = [(t, x) for t, x in samples if x is not None]
    assert len(seen) / len(samples) >= 0.9
    for t, x in seen:
        if _on_step(t):
            assert abs(x - _nose_x(t)) < 0.015, (t, x, _nose_x(t))


def test_face_centers_takes_nose_of_biggest_face(video, monkeypatch):
    """Le cadre vise le nez du plus grand visage, pas le milieu de sa boîte (visage de profil : écart d'une demi-boîte)."""
    from src.cm.apps.clip import reframe
    monkeypatch.setattr(reframe.Faces, "detect", lambda self, img, **k: [
        (400.0, 40.0, 60.0, 70.0, 0.9, 430.0, 80.0),
        (100.0, 50.0, 100.0, 120.0, 0.9, 190.0, 110.0)])
    samples = reframe.face_centers(video, 0.0, 2.0)
    assert len(samples) == 4
    assert all(x == pytest.approx(190 / W) for _, x in samples)


def test_haar_fallback(video, monkeypatch):
    """Sans FaceDetectorYN (OpenCV sans le module dnn), Haar prend le relais, mêmes formats, sans erreur."""
    import cv2
    from src.cm.apps.clip import montage, reframe
    monkeypatch.delattr(cv2, "FaceDetectorYN_create")
    assert reframe.Faces().method == "haar"
    found = montage.faces(montage.frames(video, 0.0, DUR, 6))
    assert len(found) == 6
    for _, boxes in found:
        for x, y, w, h, nx, ny in boxes:
            assert x <= nx <= x + w and y <= ny <= y + h
    samples = reframe.face_centers(video, 0.0, DUR)
    assert len(samples) == int(DUR / 0.5) + 1
    assert all(x is None or 0.0 <= x <= 1.0 for _, x in samples)


def test_plan_follows_nose(video):
    """Cadrage « visage » sans calques. Un plan par palier (le cadreur ne bouge pas tant que le visage reste),
    et chaque plan est centré sur le nez à ±5 % de la largeur du cadre (sauf cadre arrêté par le bord de la source)."""
    from src.cm.apps.clip import reframe
    shots = reframe.plan(reframe.face_centers(video, 0.0, DUR), CROP_FRAC)
    assert len(shots) == len(STEPS), shots
    half = CROP_FRAC / 2
    ends = [t for t, _ in shots[1:]] + [DUR]
    for (t0, x), t1 in zip(shots, ends):
        a, b, _ = max(STEPS, key=lambda s: min(t1, s[1]) - max(t0, s[0]))
        expected = min(max(_nose_x((a + b) / 2), half), 1 - half)
        assert abs(x - expected) <= 0.05 * CROP_FRAC, (t0, x, expected)


def test_faces_contract_five_values():
    """`Faces()(img)` et `near` (suivi, détection des candidats) rendent (x, y, w, h, score) en pixels de l'image ;
    `near(…, nose=True)` y ajoute le nez, au même endroit que `detect`."""
    cv2 = pytest.importorskip("cv2")
    from src.cm.apps.clip import reframe
    faces = reframe.Faces()
    img = cv2.copyMakeBorder(cv2.imread(str(PORTRAIT)), 60, 60, 200, 200, cv2.BORDER_REPLICATE)
    full = faces.detect(img)
    assert len(full) == 1 and len(full[0]) == 7
    assert [tuple(f) for f in faces(img)] == [tuple(full[0][:5])]
    near = faces.near(img, full[0][:4])
    assert len(near) == 1 and len(near[0]) == 5
    with_nose = faces.near(img, full[0][:4], nose=True)
    assert len(with_nose) == 1 and len(with_nose[0]) == 7
    for got, want in zip(with_nose[0][:4] + with_nose[0][5:], full[0][:4] + full[0][5:]):
        assert abs(got - want) < 6, (with_nose[0], full[0])


def test_haar_stricter_for_face_centers(video, monkeypatch):
    """Sans YuNet, le cadrage « visage » demande des visages de Haar d'au moins 28 px (moins de faux visages)."""
    import cv2
    from src.cm.apps.clip import reframe
    monkeypatch.delattr(cv2, "FaceDetectorYN_create")
    seen = []
    detect = reframe.Faces.detect

    def spy(self, img, min_size=20):
        seen.append(min_size)
        found = detect(self, img, min_size=min_size)
        assert all(f[2] >= min_size and f[3] >= min_size for f in found)
        return found
    monkeypatch.setattr(reframe.Faces, "detect", spy)
    reframe.face_centers(video, 0.0, 2.0)
    assert seen and set(seen) == {28}


def _zone(cx: float, cy: float, dst: dict, h: float) -> dict:
    """Zone src (parts) de hauteur h, centrée sur (cx, cy), au rapport de la place dst."""
    w = h * (dst["w"] * 1080) / (dst["h"] * 1920) / (W / H)
    return {"x": cx - w / 2, "y": cy - h / 2, "w": w, "h": h}


def test_track_object_keeps_offset_without_on_nose(video):
    """Suivi demandé par l'éditeur (POST /track, sans on_nose), zone sur l'épaule : la zone garde son décalage par
    rapport au visage, elle n'est pas recentrée sur le nez."""
    from src.cm.apps.clip import reframe
    zone = _zone((_portrait_x(1.0) + 70) / W, 0.45, {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}, 0.7)
    offset = zone["x"] + zone["w"] / 2 - _nose_x(1.0)
    assert offset > 0.08
    res = reframe.track_object(video, 0.0, DUR, 1.0, zone)
    assert res["method"] == "face"
    checked = 0
    for t, cx, _, _, _ in res["points"]:
        if _on_step(t) and cx < 0.999:
            checked += 1
            assert abs(cx - _nose_x(t) - offset) < 0.03, (t, cx, _nose_x(t))
    assert checked >= 40


def test_track_object_on_nose_needs_nose_in_zone(video):
    """Avec on_nose, une zone qui contient le milieu du visage mais pas son nez garde son décalage ; la même zone qui
    contient le nez est centrée dessus."""
    from src.cm.apps.clip import reframe
    nose = _nose_x(1.0)
    for x, centred in ((nose + 0.005, False), (nose - 0.01, True)):
        res = reframe.track_object(video, 0.0, 2.5, 1.0, {"x": x, "y": 0.3, "w": 0.2, "h": 0.4}, on_nose=True)
        cxs = [cx for t, cx, *_ in res["points"] if _on_step(t)]
        assert cxs
        mean = sum(cxs) / len(cxs)
        if centred:
            assert abs(mean - nose) < 0.01, mean
        else:
            assert abs(mean - (x + 0.1)) < 0.01, mean


def test_montage_faces_haar_min_size(monkeypatch):
    """montage.faces demande à Haar des visages d'au moins 24 px."""
    cv2 = pytest.importorskip("cv2")
    from src.cm.apps.clip import montage, reframe
    monkeypatch.delattr(cv2, "FaceDetectorYN_create")
    seen = []
    detect = reframe.Faces.detect

    def spy(self, img, min_size=20):
        seen.append(min_size)
        return detect(self, img, min_size=min_size)
    monkeypatch.setattr(reframe.Faces, "detect", spy)
    img = cv2.copyMakeBorder(cv2.imread(str(PORTRAIT)), 60, 60, 200, 200, cv2.BORDER_REPLICATE)
    found = montage.faces([(0.0, cv2.imencode(".jpg", img)[1].tobytes())] * 2)
    assert seen == [24, 24] and len(found) == 2
