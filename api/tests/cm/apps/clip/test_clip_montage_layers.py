"""Proto Cut, calques du montage de Claude (montage.to_composition) : zone du calque qui montre une personne recalée sur
son nez, un seul calque par visage, cadrage des têtes (incrustation, coin, duo), calques qui gardent la zone de Claude.
Les cas sur vidéo utilisent une vidéo de synthèse où un portrait de 3/4 change de place par paliers.

Portrait : portrait de 3/4 du domaine public (Wikimedia Commons), réduit à 300 × 421 px en niveaux de gris :
tests/fixtures/portrait_3_4.jpg."""
import shutil
import subprocess
from pathlib import Path

import pytest
from helpers.paths import TESTS_DIR

PORTRAIT = TESTS_DIR / "fixtures" / "portrait_3_4.jpg"
NOSE_PX = (137, 182)          # bout du nez sur la photo de 300 × 421 px
W, H, FPS = 640, 360, 25
SPRITE_H = 300                # hauteur du portrait dans la vidéo (tête et épaules)
CY = 190
# Paliers (début, fin, centre x du portrait en px) ; glissement de 0,3 s entre deux paliers.
STEPS = [(0.0, 2.5, 150), (2.8, 5.3, 470), (5.6, 8.1, 230), (8.4, 10.9, 500)]
DUR = 10.9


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
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg absent")
    pytest.importorskip("cv2")
    return _video(tmp_path_factory.mktemp("montage_layers") / "portrait.mp4")


def _layer(name: str, src: dict, dst: dict, track: bool = False, track_t: float = 0.0) -> dict:
    return {"name": name, "src": src, "dst": dst, "shape": "rect", "border": False, "track": track, "track_t": track_t,
            "start": -1, "end": -1, "enter": "cut", "exit": "cut"}


def _zone(cx: float, cy: float, dst: dict, h: float) -> dict:
    """Zone src (parts) de hauteur h, centrée sur (cx, cy), au rapport de la place dst."""
    w = h * (dst["w"] * 1080) / (dst["h"] * 1920) / (W / H)
    return {"x": cx - w / 2, "y": cy - h / 2, "w": w, "h": h}


def _nose_offset(layer: dict, t: float | None = None, t_nose: float = 0.0) -> tuple[float, tuple]:
    """Écart horizontal entre le nez et le centre de la zone prise (compose.taken_area), en parts de sa largeur."""
    from src.cm.apps.clip import compose
    area = compose.taken_area(layer, W, H, compose._aspect(layer["dst"]), t)
    ax, _, aw, _ = area
    return abs(ax + aw / 2 - _nose_x(t if t is not None else t_nose) * W) / aw, area


def test_layer_centred_on_nose(video):
    """Claude centre la zone sur l'épaule d'un calque qui n'a pas un nom de tête ; la zone est recalée, nez à
    ±5 % de sa largeur de son centre, tête entière (marge au-dessus)."""
    from src.cm.apps.clip import montage
    clip = {"start": 3.0, "end": 5.1}
    face_list = montage.faces(montage.frames(video, clip["start"], clip["end"]))
    dst = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
    shoulder = (_portrait_x(4.0) + 70) / W
    src = _zone(shoulder, 0.55, dst, 0.57)
    assert abs(src["x"] + src["w"] / 2 - _nose_x(4.0)) > 0.15 * src["w"]   # vraiment décentrée
    raw = {"template": "custom", "background": "blur",
           "layers": [_layer("Écran", {"x": 0, "y": 0, "w": 1, "h": 1}, {"x": 0, "y": 0.5, "w": 1, "h": 0.5}),
                      _layer("Invité", src, dst)]}
    layer = montage.to_composition(raw, clip, face_list, W / H)["layers"][1]
    off, (_, ay, _, _) = _nose_offset(layer, t_nose=4.0)
    assert off <= 0.05, (off, layer["src"])
    face_top = min(b[1] for _, boxes in face_list for b in boxes) * H
    assert ay < face_top


def test_tracked_layer_follows_nose(video):
    """Même zone sur l'épaule, calque suivi tout le moment (la personne change quatre fois de place) : nez à ±8 %
    de la largeur de la zone prise sur au moins 90 % des points où la zone n'est pas arrêtée par le bord de la source ;
    zone arrêtée par un bord : nez du côté de ce bord."""
    from src.cm.apps.clip import montage
    clip = {"start": 0.0, "end": DUR}
    face_list = montage.faces(montage.frames(video, clip["start"], clip["end"]))
    dst = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
    raw = {"template": "facecam_haut", "background": "blur",
           "layers": [_layer("Invité", _zone((_portrait_x(1.0) + 70) / W, 0.45, dst, 0.7), dst, track=True, track_t=1.0)]}
    comp = montage.fill_tracks(montage.to_composition(raw, clip, face_list, W / H), video, clip)
    layer = comp["layers"][0]
    points = layer["track"]["points"]
    assert points[0][0] <= 0.2 and points[-1][0] >= DUR - 0.2
    good = inner = 0
    for p in points:
        off, (ax, _, aw, _) = _nose_offset(layer, p[0])
        nose = _nose_x(p[0]) * W
        if ax <= 0.5:
            assert nose <= ax + aw / 2 + 0.08 * aw, (p, ax, aw)
        elif ax + aw >= W - 0.5:
            assert nose >= ax + aw / 2 - 0.08 * aw, (p, ax, aw)
        else:
            inner += 1
            good += off <= 0.08
    assert inner >= len(points) // 2, (inner, len(points))
    assert good / inner >= 0.9, (good, inner)


def test_plein_takes_full_width(video):
    """Personne seule, modèle « plein » : le calque couvre toute la largeur (dst x = 0, w = 1) et la zone est
    centrée sur le nez comme pour une zone fixe. Deux personnes dans le moment : la place choisie par Claude est gardée."""
    from src.cm.apps.clip import montage
    clip = {"start": 0.2, "end": 2.3}
    face_list = montage.faces(montage.frames(video, clip["start"], clip["end"]))
    assert face_list and all(len(boxes) == 1 for _, boxes in face_list)
    dst = {"x": 0.05, "y": 0.0, "w": 0.9, "h": 1.0}
    raw = {"template": "plein", "background": "blur",
           "layers": [_layer("Image", _zone((_portrait_x(1.0) + 70) / W, 0.5, dst, 1.0), dst)]}
    layer = montage.to_composition(raw, clip, face_list, W / H)["layers"][0]
    assert layer["dst"]["x"] == 0.0 and layer["dst"]["w"] == 1.0
    off, _ = _nose_offset(layer, t_nose=1.0)
    assert off <= 0.05, (off, layer["src"])
    duo = [(t, boxes + [[0.8, 0.3, 0.1, 0.2, 0.85, 0.4]]) for t, boxes in face_list]
    assert montage.to_composition(raw, clip, duo, W / H)["layers"][0]["dst"]["x"] == 0.05


def test_game_layer_keeps_small_facecam_zone():
    """Un calque « Jeu » plein cadre contient une petite facecam (visage < 4 % de sa zone) : sa zone reste celle de
    Claude ; seul le calque de la tête est recalé sur le nez."""
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from src.cm.apps.clip import montage
    rng = np.random.default_rng(7)
    frame = cv2.resize(rng.normal(90, 30, (45, 80, 3)).clip(0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
    cam_h = 150
    cam_w = int(round(300 * cam_h / 421))
    x0, y0 = W - cam_w - 110, 20
    frame[y0:y0 + cam_h, x0:x0 + cam_w] = cv2.resize(cv2.imread(str(PORTRAIT)), (cam_w, cam_h), interpolation=cv2.INTER_AREA)
    jpg = cv2.imencode(".jpg", frame)[1].tobytes()
    face_list = montage.faces([(10.0 + i * 0.4, jpg) for i in range(5)])
    boxes = [b for _, bs in face_list for b in bs]
    assert boxes and all(b[2] * b[3] < 0.04 for b in boxes)
    nose_x = (x0 + NOSE_PX[0] * cam_h / 421) / W
    game = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}
    head_dst = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.4}
    head_src = _zone((x0 + cam_w * 0.85) / W, (y0 + cam_h * 0.6) / H, head_dst, 0.26)
    raw = {"template": "facecam_haut", "background": "blur",
           "layers": [_layer("Jeu", game, {"x": 0.0, "y": 0.4, "w": 1.0, "h": 0.6}), _layer("Tête", head_src, head_dst)]}
    jeu, tete = montage.to_composition(raw, {"start": 10.0, "end": 12.0}, face_list, W / H)["layers"]
    assert jeu["src"] == game
    from src.cm.apps.clip import compose
    ax, _, aw, _ = compose.taken_area(tete, W, H, compose._aspect(head_dst))
    assert abs(ax + aw / 2 - nose_x * W) <= 0.05 * aw, (tete["src"], nose_x)
    assert tete["src"] != montage._clamp_box(head_src)


FACECAM = [0.80, 0.62, 0.12, 0.2, 0.86, 0.75]     # facecam en bas à droite : visage et nez, en parts


def _compose(layers: list, face_list: list, template: str = "custom", clip: dict | None = None) -> list:
    from src.cm.apps.clip import montage
    raw = {"template": template, "background": "blur", "layers": layers}
    return montage.to_composition(raw, clip or {"start": 10.0, "end": 12.0}, face_list, W / H)["layers"]


def test_game_beside_facecam_keeps_zone():
    """Un « Jeu » recadré à côté de la facecam (visage de plus de 4 % de sa zone, nez juste hors de la zone) garde la
    zone de Claude ; un calque de tête dont la zone frôle le nez est, lui, recalé dessus."""
    from src.cm.apps.clip import montage
    face_list = [(10.0 + i * 0.4, [FACECAM]) for i in range(5)]
    dst = {"x": 0.0, "y": 0.05, "w": 1.0, "h": 1080 / (W / H * 1920)}   # même rapport que la zone : zone prise = src
    for game in ({"x": 0.0, "y": 0.0, "w": 0.76, "h": 0.76}, {"x": 0.1, "y": 0.1, "w": 0.72, "h": 0.72}):
        assert FACECAM[2] * FACECAM[3] >= 0.04 * game["w"] * game["h"]
        assert game["x"] + game["w"] < FACECAM[4] <= game["x"] + game["w"] + 0.1
        (jeu,) = _compose([_layer("Jeu", game, dst)], face_list)
        assert jeu["src"] == montage._clamp_box(game)
    head_dst = {"x": 0.55, "y": 0.05, "w": 0.4, "h": 0.25}
    head_src = _zone(0.70, 0.75, head_dst, 0.3)
    assert head_src["x"] + head_src["w"] < FACECAM[4]
    jeu, tete = _compose([_layer("Jeu", {"x": 0.0, "y": 0.0, "w": 0.76, "h": 0.76}, dst), _layer("Tête", head_src, head_dst)],
                         face_list)
    assert abs(tete["src"]["x"] + tete["src"]["w"] / 2 - FACECAM[4]) < 0.01, tete["src"]


def test_face_snapped_on_one_layer_only():
    """Un visage n'est recalé que sur un calque : le calque de tête s'il y en a un, sinon celui où il tient la plus
    grande part de la zone. Les autres calques qui le contiennent gardent leur zone."""
    from src.cm.apps.clip import montage
    face = [0.40, 0.30, 0.10, 0.18, 0.45, 0.40]
    face_list = [(10.0, [face])]
    dst = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1080 / (W / H * 1920)}
    wide = {"x": 0.2, "y": 0.1, "w": 0.6, "h": 0.6}
    tight = {"x": 0.3, "y": 0.2, "w": 0.4, "h": 0.4}
    head_dst = {"x": 0.6, "y": 0.05, "w": 0.35, "h": 0.25}
    head = _zone(0.47, 0.45, head_dst, 0.5)
    wide_l, tete = _compose([_layer("Objet", wide, dst), _layer("Tête", head, head_dst)], face_list)
    assert wide_l["src"] == montage._clamp_box(wide)
    assert abs(tete["src"]["x"] + tete["src"]["w"] / 2 - face[4]) < 0.01
    wide_l, tight_l = _compose([_layer("Écran", wide, dst), _layer("Objet", tight, dst)], face_list)
    assert wide_l["src"] == montage._clamp_box(wide)
    assert tight_l["src"] != montage._clamp_box(tight)
    assert abs(tight_l["src"]["x"] + tight_l["src"]["w"] / 2 - face[4]) < 0.01


def test_tracked_object_near_face_not_on_nose(monkeypatch):
    """Un « Objet » suivi à côté d'un visage (nez juste hors de sa zone) n'est pas recentré et son suivi n'est pas calé
    sur le nez ; même chose quand un calque de tête montre déjà le visage que l'objet contient. Le calque de tête suivi,
    lui, l'est. La marque `nose` ne reste pas dans la composition."""
    from src.cm.apps.clip import montage, reframe
    face = [0.25, 0.25, 0.20, 0.35, 0.35, 0.42]
    face_list = [(10.0 + i * 0.4, [face]) for i in range(5)]
    obj = {"x": 0.45, "y": 0.35, "w": 0.10, "h": 0.12}
    obj_dst = {"x": 0.3, "y": 0.3, "w": 0.4, "h": 0.2}
    calls = []

    def fake(video, start, end, t0, box, fps=8.0, on_nose=False):
        calls.append((box, on_nose))
        return {"points": [[start, 0.5, 0.5, 0.1, 0.1], [end, 0.5, 0.5, 0.1, 0.1]], "window": [start, end],
                "quality": 0.9, "method": "face"}
    monkeypatch.setattr(reframe, "track_object", fake)
    clip = {"start": 10.0, "end": 12.0}
    (objet,) = _compose([_layer("Objet", obj, obj_dst, track=True, track_t=0.5)], face_list, clip=clip)
    assert objet["src"] == montage._clamp_box(obj)
    comp = montage.fill_tracks({"layers": [objet]}, Path("v.mp4"), clip)
    assert calls == [(objet["src"], False)] and "nose" not in comp["layers"][0]["track"]
    calls.clear()
    holding = {"x": 0.30, "y": 0.30, "w": 0.30, "h": 0.30}
    head_dst = {"x": 0.6, "y": 0.05, "w": 0.35, "h": 0.25}
    same = {"x": 0.0, "y": 0.05, "w": 1.0, "h": 1080 / (W / H * 1920)}   # même rapport que la zone : zone prise = src
    layers = _compose([_layer("Objet", holding, same, track=True, track_t=0.5),
                       _layer("Personne", _zone(0.36, 0.45, head_dst, 0.6), head_dst, track=True, track_t=0.5)],
                      face_list, clip=clip)
    assert holding["x"] < face[4] < holding["x"] + holding["w"] and holding["y"] < face[5] < holding["y"] + holding["h"]
    assert layers[0]["src"] == montage._clamp_box(holding)
    montage.fill_tracks({"layers": layers}, Path("v.mp4"), clip)
    assert [on for _, on in calls] == [False, True]


def test_share_measured_on_taken_area():
    """La part du visage se mesure sur la zone réellement prise (src réduite au rapport de dst) : un visage de 1,5 % de
    l'image entière mais de 9 % de la bande étroite prise au centre est recalé ; un nez dans src mais hors de la bande
    prise ne l'est pas."""
    full = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}
    narrow = {"x": 0.0, "y": 0.0, "w": 0.5, "h": 1.0}
    centred = [0.45, 0.30, 0.10, 0.15, 0.50, 0.38]
    (layer,) = _compose([_layer("Image", full, narrow)], [(10.0, [centred])])
    assert layer["src"] != full
    assert abs(layer["src"]["x"] + layer["src"]["w"] / 2 - 0.50) < 0.01
    aside = [0.15, 0.30, 0.10, 0.15, 0.20, 0.38]
    (layer,) = _compose([_layer("Image", full, narrow)], [(10.0, [aside])])
    assert layer["src"] == full


def test_small_head_inset_bounded_by_face():
    """Tête en incrustation (place de moins de 0,6 de large) : zone de 4 hauteurs de visage au plus, pour que le
    visage reste lisible ; une tête sur toute la largeur garde la taille proposée."""
    face = [0.40, 0.25, 0.08, 0.14, 0.44, 0.33]
    face_list = [(10.0, [face])]
    small = {"x": 0.6, "y": 0.05, "w": 0.35, "h": 0.25}
    (tete,) = _compose([_layer("Tête", _zone(0.44, 0.5, small, 0.62), small)], face_list)
    assert tete["src"]["h"] <= 4 * face[3] + 1e-3, tete["src"]
    assert abs(tete["src"]["x"] + tete["src"]["w"] / 2 - face[4]) < 0.01
    big = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
    (tete,) = _compose([_layer("Tête", _zone(0.47, 0.5, big, 0.62), big)], face_list)
    assert abs(tete["src"]["x"] + tete["src"]["w"] / 2 - face[4]) < 0.01
    assert tete["src"]["h"] == pytest.approx(0.62, abs=1e-3)


def test_duo_each_head_keeps_its_person():
    """Duo : deux calques de tête, chacun sur une personne, la seconde plus grande. Chaque calque est recentré sur le
    nez de sa propre personne, même sans mot de tête dans son nom ; aucun ne prend le plus grand visage d'à côté."""
    a = [0.35, 0.30, 0.10, 0.18, 0.40, 0.40]
    b = [0.55, 0.28, 0.11, 0.20, 0.60, 0.39]
    face_list = [(10.0 + i * 0.4, [a, b]) for i in range(5)]
    top = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
    bottom = {"x": 0.0, "y": 0.5, "w": 1.0, "h": 0.5}
    for names in (("Personne 1", "Personne 2"), ("Invité", "Hôte")):
        first, second = _compose([_layer(names[0], _zone(0.40, 0.45, top, 0.5), top),
                                  _layer(names[1], _zone(0.60, 0.45, bottom, 0.5), bottom)], face_list, template="duo")
        assert abs(first["src"]["x"] + first["src"]["w"] / 2 - a[4]) < 0.01, (names, first["src"])
        assert abs(second["src"]["x"] + second["src"]["w"] / 2 - b[4]) < 0.01, (names, second["src"])


def test_corner_head_full_width_centred_on_nose():
    """Facecam dans un coin, calque de tête sur toute la largeur : la zone qui buterait sur les bords droit et bas de
    la source est réduite autour du nez jusqu'à le centrer (à 5 % de la zone prise) ; nez trop près du bord pour cela :
    zone de 1,8 hauteur de visage, pas moins."""
    dst = {"x": 0.0, "y": 0.6, "w": 1.0, "h": 0.4}
    face = [0.80, 0.60, 0.10, 0.18, 0.85, 0.71]
    (tete,) = _compose([_layer("Tête", _zone(0.80, 0.70, dst, 0.6), dst)], [(10.0, [face])], template="facecam_bas")
    src = tete["src"]
    assert src["x"] + src["w"] <= 1.0 + 1e-6 and src["y"] + src["h"] <= 1.0 + 1e-6
    assert abs(src["x"] + src["w"] / 2 - face[4]) <= 0.05 * src["w"], src
    assert src["h"] >= 1.8 * face[3] - 1e-3
    edge = [0.89, 0.60, 0.10, 0.18, 0.95, 0.71]
    (tete,) = _compose([_layer("Tête", _zone(0.85, 0.72, dst, 0.4), dst)], [(10.0, [edge])], template="facecam_bas")
    assert tete["src"]["h"] == pytest.approx(1.8 * edge[3], abs=1e-3), tete["src"]


def test_duo_close_each_on_own_nose():
    """Duo aux nez proches (écart de 0,12) : la zone de chaque calque contient les deux nez ; chacun est recentré sur
    le nez le plus proche du centre de sa zone, le sien, quel que soit le nom des calques et la taille des visages."""
    from src.cm.apps.clip import montage
    a = [0.35, 0.30, 0.10, 0.18, 0.40, 0.40]
    b = [0.465, 0.28, 0.11, 0.20, 0.52, 0.39]
    face_list = [(10.0 + i * 0.4, [a, b]) for i in range(5)]
    top = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
    bottom = {"x": 0.0, "y": 0.5, "w": 1.0, "h": 0.5}
    zones = (_zone(0.40, 0.45, top, 0.5), _zone(0.52, 0.45, bottom, 0.5))
    for z, dst in zip(zones, (top, bottom)):
        taken = montage._taken(z, dst, W / H)
        assert all(taken["x"] < n[4] < taken["x"] + taken["w"] for n in (a, b))
    for names in (("Invité", "Hôte"), ("Personne 1", "Personne 2"), ("Gauche", "Droite")):
        first, second = _compose([_layer(names[0], zones[0], top), _layer(names[1], zones[1], bottom)], face_list,
                                 template="duo")
        assert abs(first["src"]["x"] + first["src"]["w"] / 2 - a[4]) < 0.01, (names, first["src"])
        assert abs(second["src"]["x"] + second["src"]["w"] / 2 - b[4]) < 0.01, (names, second["src"])


def test_duo_person_near_edge_centred_whatever_name():
    """Duo, seconde personne près du bord droit (nez à 0,79) : la zone de Claude, trop large, décentrerait le nez de
    plus de 5 % ; recalée, elle est réduite jusqu'à le centrer à 5 % de la zone prise, que les calques aient un nom de
    tête ou non (« Gauche » / « Droite » du modèle duo, « Invité » / « Hôte »)."""
    from src.cm.apps.clip import compose
    a = [0.25, 0.25, 0.10, 0.18, 0.30, 0.40]
    b = [0.72, 0.20, 0.14, 0.25, 0.79, 0.33]
    face_list = [(10.0 + i * 0.4, [a, b]) for i in range(5)]
    top = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
    bottom = {"x": 0.0, "y": 0.5, "w": 1.0, "h": 0.5}
    right = _zone(0.70, 0.45, bottom, 0.8)
    assert (right["w"] - 2 * (1 - b[4])) / 2 > 0.05 * right["w"]
    for names in (("Gauche", "Droite"), ("Invité", "Hôte"), ("Personne 1", "Personne 2")):
        for layer, face in zip(_compose([_layer(names[0], _zone(0.30, 0.45, top, 0.6), top),
                                         _layer(names[1], right, bottom)], face_list, template="duo"), (a, b)):
            ax, _, aw, _ = compose.taken_area(layer, W, H, compose._aspect(layer["dst"]))
            assert abs(ax + aw / 2 - face[4] * W) <= 0.05 * aw, (names, layer["src"])
            assert layer["src"]["h"] >= 1.8 * face[3] - 1e-3


def test_unsnapped_layer_at_edge_keeps_size():
    """Un calque qui ne montre pas de personne (nez juste hors de sa zone, nom qui n'est pas de tête) et dont la zone
    bute sur le bord droit de la source garde la zone de Claude, sans réduction."""
    from src.cm.apps.clip import montage
    dst = {"x": 0.0, "y": 0.05, "w": 1.0, "h": 1080 / (W / H * 1920)}   # même rapport que la zone : zone prise = src
    zone = {"x": 0.6, "y": 0.1, "w": 0.4, "h": 0.4}
    face = [0.52, 0.20, 0.10, 0.18, 0.58, 0.28]
    assert face[2] * face[3] >= 0.04 * zone["w"] * zone["h"] and face[4] < zone["x"]
    (objet,) = _compose([_layer("Objet", zone, dst)], [(10.0 + i * 0.4, [face]) for i in range(5)])
    assert objet["src"] == montage._clamp_box(zone)


def test_tracked_layer_reduced_only_if_person_stays_at_edge():
    """Calque suivi : la réduction au bord se mesure sur la place du nez la plus éloignée du bord parmi les images du
    moment. Personne au bord à l'instant `track_t` puis au centre : zone de Claude gardée ; au bord tout le moment :
    zone réduite."""
    edge = [0.85, 0.25, 0.10, 0.15, 0.90, 0.33]
    centre = [0.45, 0.25, 0.10, 0.15, 0.50, 0.33]
    dst = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
    zone = _zone(0.75, 0.45, dst, 0.7)
    layer = _layer("Invité", zone, dst, track=True, track_t=0.4)
    moving = [(10.0, [edge]), (10.4, [edge])] + [(10.8 + i * 0.4, [centre]) for i in range(3)]
    (tete,) = _compose([layer], moving)
    assert tete["src"]["h"] == pytest.approx(0.7, abs=1e-3), tete["src"]
    staying = [(10.0 + i * 0.4, [edge]) for i in range(5)]
    (tete,) = _compose([layer], staying)
    assert tete["src"]["h"] < 0.5, tete["src"]
    assert abs(tete["src"]["x"] + tete["src"]["w"] / 2 - edge[4]) <= 0.05 * tete["src"]["w"], tete["src"]


def _faces_comp(layers: list, face_list: list, template: str = "custom") -> dict:
    from src.cm.apps.clip import montage
    raw = {"template": template, "background": "blur", "layers": layers}
    return montage.to_composition(raw, {"start": 10.0, "end": 12.0}, face_list, W / H)


FACE = [0.40, 0.20, 0.12, 0.25, 0.46, 0.34]


def test_prompt_cites_subtitle_band():
    from src.cm.apps.clip import montage
    text = montage.system_prompt(0.71)
    assert "entre 59 % et 71 %" in text and "au-delà de 80 %" in text and "70 %" not in text


def test_head_at_bottom_lifted_out_of_subtitles():
    """Tête posée en bas (dst y 0,6 → 1,0) sous un jeu court : la place monte, même taille, jusqu'à sortir le visage de
    la bande, sans recouvrir le jeu."""
    from src.cm.apps.clip import montage
    game = _layer("Jeu", {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}, {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.3})
    head = _layer("Tête", {"x": 0.3, "y": 0.1, "w": 0.4, "h": 0.4}, {"x": 0.0, "y": 0.6, "w": 1.0, "h": 0.4})
    comp = _faces_comp([game, head], [(10.0, [FACE])])
    assert montage.clear_faces(comp, W / H, 0.71) is None
    moved = comp["layers"][1]
    assert moved["dst"]["h"] == 0.4 and moved["dst"]["y"] < 0.6 and "_faces" not in comp
    top, bottom = montage._face_span(moved, FACE, W / H)
    assert bottom <= 0.59 + 1e-6
    assert comp["layers"][0]["dst"]["y"] == 0.0


def test_head_under_game_not_lifted_over_it():
    """Jeu en haut (0 → 0,6), tête en bas : remonter la tête couvrirait le jeu, les sous-titres passent au-dessus du
    visage, entre les deux calques."""
    from src.cm.apps.clip import montage
    game = _layer("Jeu", {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}, {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.6})
    head = _layer("Tête", {"x": 0.3, "y": 0.1, "w": 0.4, "h": 0.4}, {"x": 0.0, "y": 0.6, "w": 1.0, "h": 0.4})
    comp = _faces_comp([game, head], [(10.0, [FACE])])
    sb = montage.clear_faces(comp, W / H, 0.71)
    top, _ = montage._face_span(comp["layers"][1], FACE, W / H)
    assert comp["layers"][1]["dst"]["y"] == 0.6
    assert sb is not None and 0.6 <= sb <= top


def test_full_frame_face_proposes_sub_bottom():
    """Plein cadre : la place ne peut pas monter, un bas des sous-titres qui dégage le visage est proposé."""
    from src.cm.apps.clip import montage
    full = _layer("Personne", {"x": 0.3, "y": 0.0, "w": 0.4, "h": 1.0}, {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})
    comp = _faces_comp([full], [(10.0, [[0.40, 0.35, 0.15, 0.30, 0.47, 0.50]])], "plein")
    sb = montage.clear_faces(comp, W / H, 0.71)
    top, bottom = montage._face_span(comp["layers"][0], [0.40, 0.35, 0.15, 0.30], W / H)
    assert sb is not None and comp["layers"][0]["dst"]["y"] == 0.0
    assert bottom <= sb - 0.12 or top >= sb


def test_no_face_keeps_composition():
    from src.cm.apps.clip import montage
    head = _layer("Tête", {"x": 0.3, "y": 0.1, "w": 0.4, "h": 0.4}, {"x": 0.0, "y": 0.6, "w": 1.0, "h": 0.4})
    comp = _faces_comp([head], [(10.0, [])])
    before = [dict(l["dst"]) for l in comp["layers"]]
    assert montage.clear_faces(comp, W / H, 0.71) is None
    assert [l["dst"] for l in comp["layers"]] == before
