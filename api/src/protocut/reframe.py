"""Recadrage 9:16 qui suit la personne qui parle.

On regarde une image toutes les 0,5 s (réduite à 360 px de haut), on y cherche les visages (OpenCV, détecteur de
Haar, rapide sur processeur), et on garde le centre du plus grand. La trajectoire est lissée puis découpée en
« plans fixes » : le cadre ne bouge que quand le visage s'éloigne nettement et durablement (comme un cadreur), ce qui
évite l'effet de tremblement. Sans visage trouvé : cadre au centre.

Sortie : liste [(t_début_relatif, x_centre 0-1), …] et une expression ffmpeg `crop` qui l'applique.
"""
from __future__ import annotations

from pathlib import Path


def face_centers(video: Path, start: float, end: float, step: float = 0.5) -> list[tuple[float, float | None]]:
    try:
        import cv2
    except ImportError:
        return []
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return []
    out: list[tuple[float, float | None]] = []
    t = start
    try:
        while t < end:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            scale = 360 / h
            small = cv2.resize(frame, (int(w * scale), 360))
            gray = cv2.equalizeHist(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
            faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(28, 28))
            if len(faces):
                x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                out.append((round(t - start, 2), (x + fw / 2) / small.shape[1]))
            else:
                out.append((round(t - start, 2), None))
            t += step
    finally:
        cap.release()
    return out


def track_centers(video: Path, start: float, end: float, target: dict, fps: float = 5.0) -> list[tuple[float, float | None]]:
    """Suit la cible touchée dans l'éditeur (`target` : {t, x, y, w, h}, instant absolu et boîte en parts de l'image) vers
    l'avant et vers l'arrière depuis son instant, avec le traqueur MIL d'OpenCV sur des images réduites (5 par seconde).
    Rend [(t relatif au début du clip, x centre 0-1 ou None)]. Cible perdue : le dernier centre connu est gardé."""
    try:
        import cv2
    except ImportError:
        return []
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return []
    frames: list = []
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 25
        every = max(1, round(src_fps / fps))
        n = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if t > end:
                break
            if n % every == 0:
                h, w = frame.shape[:2]
                scale = 360 / h
                frames.append((t, cv2.resize(frame, (int(w * scale), 360))))
            n += 1
    finally:
        cap.release()
    if not frames:
        return []
    fw, fh = frames[0][1].shape[1], frames[0][1].shape[0]
    t0 = float(target.get("t", start))
    k0 = min(range(len(frames)), key=lambda i: abs(frames[i][0] - t0))
    bw, bh = max(8, int(float(target.get("w", 0.15)) * fw)), max(8, int(float(target.get("h", 0.25)) * fh))
    box = (int(float(target["x"]) * fw - bw / 2), int(float(target["y"]) * fh - bh / 2), bw, bh)
    centers: dict[int, float | None] = {k0: float(target["x"])}
    for order in (range(k0 + 1, len(frames)), range(k0 - 1, -1, -1)):
        tracker = cv2.TrackerMIL_create()
        tracker.init(frames[k0][1], box)
        last = float(target["x"])
        for i in order:
            ok, b = tracker.update(frames[i][1])
            if ok:
                last = (b[0] + b[2] / 2) / fw
            centers[i] = last
    return [(round(frames[i][0] - start, 2), centers.get(i)) for i in range(len(frames))]


def _small_frames(video: Path, start: float, end: float, fps: float) -> list:
    """[(t absolu, image réduite à 360 px de haut)], `fps` images par seconde entre start et end."""
    import cv2
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return []
    frames: list = []
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start) * 1000)
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 25
        every = max(1, round(src_fps / fps))
        n = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if t > end + 1e-3:
                break
            if t >= start - 1e-3 and n % every == 0:
                h, w = frame.shape[:2]
                scale = 360 / h
                frames.append((t, cv2.resize(frame, (max(2, int(round(w * scale))), 360))))
            n += 1
    finally:
        cap.release()
    return frames


def track_object(video: Path, start: float, end: float, t0: float, box, fps: float = 5.0) -> dict:
    """Suit un objet d'un calque (« track » de la composition) : `box` = zone touchée à l'instant absolu `t0`
    ({x, y, w, h} ou (x, y, w, h), coin haut-gauche et taille en parts de l'image). Traqueur MIL d'OpenCV vers l'avant
    puis vers l'arrière depuis t0, borné à [start, end], sur des images réduites à 360 px de haut (`fps` par seconde).
    L'objet est « perdu » quand la ressemblance (corrélation normalisée) avec la vignette 32×32 en gris du départ reste
    sous 0,35 trois fois de suite : le suivi s'arrête alors de ce côté (les points ratés sont retirés).
    Rend {"points": [[t_abs, cx, cy], …] (centres en parts), "window": [t_premier, t_dernier]}."""
    if isinstance(box, dict):
        bx, by, bw, bh = (float(box[k]) for k in ("x", "y", "w", "h"))
    else:
        bx, by, bw, bh = (float(v) for v in box)
    cx0, cy0 = bx + bw / 2, by + bh / 2
    empty = {"points": [[round(float(t0), 3), round(cx0, 4), round(cy0, 4)]], "window": [float(t0), float(t0)]}
    try:
        import cv2
        import numpy as np
    except ImportError:
        return empty
    frames = _small_frames(video, start, end, fps)
    if not frames:
        return empty
    fh, fw = frames[0][1].shape[:2]
    k0 = min(range(len(frames)), key=lambda i: abs(frames[i][0] - t0))
    pw, ph = max(8, int(round(bw * fw))), max(8, int(round(bh * fh)))
    px = int(min(max(0, round(bx * fw)), fw - pw))
    py = int(min(max(0, round(by * fh)), fh - ph))

    def patch(img, x, y, w, h):
        x, y = int(max(0, min(fw - 2, x))), int(max(0, min(fh - 2, y)))
        w, h = int(max(2, min(fw - x, w))), int(max(2, min(fh - y, h)))
        g = cv2.cvtColor(img[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
        return cv2.resize(g, (32, 32)).astype(np.float32)

    ref = patch(frames[k0][1], px, py, pw, ph)
    flat = float(ref.std()) < 2.0   # vignette unie : la ressemblance ne veut rien dire, on ne la contrôle pas

    def ncc(a) -> float:
        return float(cv2.matchTemplate(a, ref, cv2.TM_CCOEFF_NORMED)[0][0])

    pts: dict[int, tuple[float, float]] = {k0: (cx0, cy0)}
    for order in (range(k0 + 1, len(frames)), range(k0 - 1, -1, -1)):
        tracker = cv2.TrackerMIL_create()
        tracker.init(frames[k0][1], (px, py, pw, ph))
        bad: list[int] = []
        for i in order:
            ok, b = tracker.update(frames[i][1])
            if not ok:
                bad.append(i)
            else:
                cx, cy = (b[0] + b[2] / 2) / fw, (b[1] + b[3] / 2) / fh
                pts[i] = (min(1.0, max(0.0, cx)), min(1.0, max(0.0, cy)))
                if flat or ncc(patch(frames[i][1], b[0], b[1], b[2], b[3])) >= 0.35:
                    bad = []
                else:
                    bad.append(i)
            if len(bad) >= 3:
                for j in bad:
                    pts.pop(j, None)
                break
    keys = sorted(pts)
    points = [[round(frames[i][0], 3), round(pts[i][0], 4), round(pts[i][1], 4)] for i in keys]
    return {"points": points, "window": [points[0][0], points[-1][0]]}


def plan(samples: list[tuple[float, float | None]], crop_frac: float, hold: float = 1.5) -> list[tuple[float, float]]:
    """Plans fixes : [(t, x_centre)] — un nouveau plan quand le visage reste à plus de 30 % de largeur de cadre du
    centre actuel pendant au moins `hold` secondes. `crop_frac` = largeur du cadre / largeur de la source."""
    pts = [(t, x) for t, x in samples if x is not None]
    if not pts:
        return [(0.0, 0.5)]
    # Lissage (médiane glissante sur 7 mesures).
    xs = [x for _, x in pts]
    smooth = []
    for i in range(len(xs)):
        win = sorted(xs[max(0, i - 3): i + 4])
        smooth.append(win[len(win) // 2])
    half = crop_frac / 2

    def clamp(x: float) -> float:
        return min(max(x, half), 1 - half)

    shots = [(0.0, clamp(smooth[0]))]
    away_since = None
    for (t, _), x in zip(pts, smooth):
        cur = shots[-1][1]
        if abs(x - cur) > crop_frac * 0.30:
            away_since = t if away_since is None else away_since
            # Visage presque hors du cadre : on recadre vite ; sinon on attend qu'il se soit vraiment déplacé.
            if t - away_since >= (0.5 if abs(x - cur) > crop_frac * 0.42 else hold):
                shots.append((round(away_since, 2), clamp(x)))
                away_since = None
        else:
            away_since = None
    # Fusionne les plans presque identiques.
    merged = [shots[0]]
    for t, x in shots[1:]:
        if abs(x - merged[-1][1]) > crop_frac * 0.10:
            merged.append((t, x))
    return merged


def crop_filter(shots: list[tuple[float, float]], src_w: int, src_h: int, out_w: int, out_h: int) -> str:
    """Filtre ffmpeg : rogne la source au ratio de sortie (hauteur entière) en suivant les plans, puis met à l'échelle."""
    ratio = out_w / out_h
    cw = min(src_w, int(round(src_h * ratio / 2)) * 2)
    ch = src_h if cw < src_w else int(round(src_w / ratio / 2)) * 2
    def xpix(x: float) -> int:
        return int(min(max(x * src_w - cw / 2, 0), src_w - cw))
    expr = str(xpix(shots[-1][1]))
    for i in range(len(shots) - 2, -1, -1):
        expr = f"if(lt(t\\,{shots[i + 1][0]:.2f})\\,{xpix(shots[i][1])}\\,{expr})"
    y = max(0, (src_h - ch) // 2)
    return f"crop={cw}:{ch}:{expr}:{y},scale={out_w}:{out_h}:flags=lanczos,setsar=1"
