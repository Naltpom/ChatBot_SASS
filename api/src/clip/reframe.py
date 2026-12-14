"""Recadrage 9:16 qui suit la personne qui parle, et suivi d'un élément choisi.

Cadrage « visage » : on regarde une image toutes les 0,5 s (réduite à 360 px de haut), on y cherche les visages
(YuNet, sinon détecteur de Haar), et on garde la place du nez du plus grand. La trajectoire est lissée puis
découpée en « plans fixes » : le cadre ne bouge que quand le visage s'éloigne nettement et durablement (comme un
cadreur), ce qui évite l'effet de tremblement. Sans visage trouvé : cadre au centre. Sortie : liste
[(t_début_relatif, x_centre 0-1), …] et une expression ffmpeg `crop` qui l'applique.

Suivi d'un élément (calques « compose », cadrage « cible ») : track_object (visage détecté à chaque image avec YuNet,
sinon VitTrack contrôlé par flot optique ; modèles ONNX d'opencv_zoo dans models/). Ce qui bouge dans un moment :
detect_candidates (visages, personnes, régions en mouvement, caméra compensée) et motion_heatmap.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional


def face_centers(video: Path, start: float, end: float, step: float = 0.5) -> list[tuple[float, float | None]]:
    """[(t relatif au début, x du nez du plus grand visage en parts de la largeur, ou None sans visage)], une mesure
    toutes les `step` secondes."""
    try:
        import cv2
    except ImportError:
        return []
    faces = Faces()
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
            scale = WORK_H / h
            small = cv2.resize(frame, (int(w * scale), WORK_H), interpolation=cv2.INTER_AREA)
            found = faces.detect(small, min_size=28)
            if found:
                f = max(found, key=lambda f: f[2] * f[3])
                out.append((round(t - start, 2), f[5] / small.shape[1]))
            else:
                out.append((round(t - start, 2), None))
            t += step
    finally:
        cap.release()
    return out


def track_centers(video: Path, start: float, end: float, target: dict, fps: float = 8.0) -> list[tuple[float, float | None]]:
    """Suit la cible touchée dans l'éditeur (cadrage « cible » : `target` = {t, x, y, w, h}, instant absolu, centre et
    taille en parts de l'image) avec track_object. Rend [(t relatif au début du clip, x centre 0-1)] sur la fenêtre où
    la cible est vue ; hors de cette fenêtre, plan() garde le dernier cadre."""
    w, h = float(target.get("w") or 0.15), float(target.get("h") or 0.25)
    x, y = float(target["x"]), float(target["y"])
    res = track_object(video, start, end, float(target.get("t", start)), (x - w / 2, y - h / 2, w, h), fps=fps)
    return [(round(p[0] - start, 2), p[1]) for p in res["points"]]


# --------------------------------------------------------------------------- suivi d'un élément (calques « compose »)

MODELS = Path(__file__).parent / "models"
YUNET_MODEL = MODELS / "face_detection_yunet_2023mar.onnx"      # YuNet, MIT (opencv_zoo, Shiqi Yu), 227 Ko
VIT_MODEL = MODELS / "object_tracking_vittrack_2023sep.onnx"     # VitTrack, Apache-2.0 (opencv_zoo), 698 Ko
WORK_H = 360          # hauteur des images de travail (la copie légère fait 360 px de haut)
LOST_S = 1.0          # élément introuvable plus longtemps que ça : suivi arrêté de ce côté
VIT_OK = 0.30         # score VitTrack au-dessous duquel l'élément est tenu pour perdu sur cette image
FLOW_OK = 0.7         # idem pour le suivi sans réseau (corrélation avec la vignette)
BACK_CHUNK_S = 4.0    # vers l'arrière : morceaux de 4 s décodés puis lus à l'envers (mémoire bornée)
# Visage plus petit que cette part de la zone : la zone montre autre chose qu'une personne (jeu avec une petite facecam)
# et n'est pas recentrée sur son nez.
NOSE_MIN_SHARE = 0.04


def _ppm_header(f) -> tuple[int, int] | None:
    tokens: list[bytes] = []
    cur = b""
    while len(tokens) < 4:
        c = f.read(1)
        if not c:
            return None
        if c == b"#" and not cur:
            while c not in (b"\n", b""):
                c = f.read(1)
            continue
        if c.isspace():
            if cur:
                tokens.append(cur)
                cur = b""
        else:
            cur += c
    if tokens[0] != b"P6":
        return None
    return int(tokens[1]), int(tokens[2])


def _cv_frames(video: Path, a: float, b: float, fps: float, height: int):
    """Secours sans ffmpeg : OpenCV (images à `fps` par seconde entre a et b)."""
    import cv2
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, a) * 1000)
        nxt = a
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if t > b + 1e-3:
                break
            if t + 0.5 / fps >= nxt:
                h, w = frame.shape[:2]
                yield nxt, cv2.resize(frame, (max(2, int(round(w * height / h / 2)) * 2), height), interpolation=cv2.INTER_AREA)
                nxt += 1 / fps
    finally:
        cap.release()


def _iter_frames(video: Path, a: float, b: float, fps: float, height: int = WORK_H):
    """Images (t absolu, BGR uint8 de `height` px de haut) de a à b, `fps` par seconde, décodées par ffmpeg (PPM sur un
    tube ; la rotation des vidéos de téléphone est appliquée). Générateur : le fermer arrête ffmpeg."""
    import shutil
    import subprocess

    import cv2
    import numpy as np
    if b - a <= 0:
        return
    if not shutil.which("ffmpeg"):
        yield from _cv_frames(video, a, b, fps, height)
        return
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, a):.3f}", "-t", f"{b - a + 0.5 / fps:.3f}",
           "-i", str(video), "-an", "-sn", "-dn", "-vf", f"fps={fps:g}:start_time=0:round=up,scale=-2:{height}:flags=area",
           "-f", "image2pipe", "-vcodec", "ppm", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    k = 0
    try:
        while True:
            head = _ppm_header(proc.stdout)
            if head is None:
                break
            w, h = head
            buf = proc.stdout.read(w * h * 3)
            if len(buf) < w * h * 3:
                break
            t = a + k / fps
            if t > b + 1e-3:
                break
            yield t, cv2.cvtColor(np.frombuffer(buf, np.uint8).reshape(h, w, 3), cv2.COLOR_RGB2BGR)
            k += 1
    finally:
        proc.kill()
        proc.stdout.close()
        proc.wait()


def _iter_back(video: Path, start: float, t0: float, fps: float):
    """Images de t0 - 1/fps jusqu'à start, à l'envers, décodées par morceaux de BACK_CHUNK_S secondes."""
    step = 1 / fps
    j = 1
    per = max(1, int(BACK_CHUNK_S * fps))
    while t0 - j * step >= start - 1e-6:
        n = min(per, int((t0 - j * step - start) / step + 1e-6) + 1)
        a = t0 - (j + n - 1) * step
        chunk = list(_iter_frames(video, a, a + (n - 1) * step, fps))[:n]
        if not chunk:
            return
        for i in range(len(chunk) - 1, -1, -1):
            yield a + i * step, chunk[i][1]
        j += n


class Faces:
    """Détecteur de visages : YuNet (réseau ONNX d'opencv_zoo) si possible, sinon Haar (livré avec OpenCV).
    `detect` rend la place du nez, `landmarks` aussi les coins de la bouche ; `__call__` et `near` rendent
    (x, y, w, h, score), `near(…, nose=True)` y ajoute le nez."""

    # Haar ne donne pas de repères : place moyenne du bout du nez et du coin gauche de la bouche dans la boîte d'un
    # visage de face.
    HAAR_NOSE = (0.5, 0.58)
    HAAR_MOUTH = (0.35, 0.78)

    def __init__(self, threshold: float = 0.7):
        import cv2
        self.cv2 = cv2
        self.yn = None
        self.haar = None
        if YUNET_MODEL.exists() and hasattr(cv2, "FaceDetectorYN_create"):
            try:
                self.yn = cv2.FaceDetectorYN_create(str(YUNET_MODEL), "", (320, 320), threshold, 0.3, 50)
            except Exception:
                self.yn = None
        if self.yn is None:
            self.haar = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        self.method = "yunet" if self.yn is not None else "haar"

    def near(self, img, box, k: float = 2.2, nose: bool = False) -> list[tuple]:
        """Visages dans la région autour de `box` (centre ± k × son côté) : bien plus rapide que l'image entière.
        [(x, y, w, h, score)] en pixels de l'image, plus (x du nez, y du nez) si `nose`."""
        H, W = img.shape[:2]
        x, y, w, h = box[:4]
        r = k * max(w, h, 24.0)
        x0, y0 = int(max(0, x + w / 2 - r)), int(max(0, y + h / 2 - r))
        x1, y1 = int(min(W, x + w / 2 + r)), int(min(H, y + h / 2 + r))
        if x1 - x0 < 24 or y1 - y0 < 24:
            return []
        return [(f[0] + x0, f[1] + y0, f[2], f[3], f[4]) + ((f[5] + x0, f[6] + y0) if nose else ())
                for f in self.detect(img[y0:y1, x0:x1])]

    def __call__(self, img) -> list[tuple[float, float, float, float, float]]:
        """[(x, y, w, h, score)] en pixels de l'image."""
        return [f[:5] for f in self.detect(img)]

    def detect(self, img, min_size: int = 20) -> list[tuple[float, float, float, float, float, float, float]]:
        """[(x, y, w, h, score, x du nez, y du nez)] en pixels de l'image (BGR). `min_size` : côté minimal (px) d'un
        visage de Haar, plus grand pour moins de faux visages ; YuNet trie par son score."""
        return [f[:7] for f in self.landmarks(img, min_size)]

    def landmarks(self, img, min_size: int = 20) -> list[tuple[float, ...]]:
        """Comme `detect`, plus les deux coins de la bouche : [(x, y, w, h, score, x du nez, y du nez, x et y d'un coin,
        x et y de l'autre)]."""
        h, w = img.shape[:2]
        if self.yn is not None:
            self.yn.setInputSize((w, h))
            _, found = self.yn.detect(img)
            if found is None:
                return []
            # Ligne YuNet : boîte (0-3), yeux (4-7), nez (8-9), coins de la bouche (10-13), score (14).
            return [tuple(float(v) for v in (*f[0:4], f[14], *f[8:14])) for f in found if f[2] > 4 and f[3] > 4]
        gray = self.cv2.equalizeHist(self.cv2.cvtColor(img, self.cv2.COLOR_BGR2GRAY))
        found = self.haar.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_size, min_size))
        nx, ny = self.HAAR_NOSE
        (lx, my), rx = self.HAAR_MOUTH, 1 - self.HAAR_MOUTH[0]
        return [(float(x), float(y), float(fw), float(fh), 0.8, float(x + fw * nx), float(y + fh * ny),
                 float(x + fw * lx), float(y + fh * my), float(x + fw * rx), float(y + fh * my))
                for x, y, fw, fh in found]


def _iou(a, b) -> float:
    ax, ay, aw, ah = a[:4]
    bx, by, bw, bh = b[:4]
    ix = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    return inter / max(1e-6, aw * ah + bw * bh - inter)


def _gray_patch(gray, box, size=(32, 32)):
    import cv2
    import numpy as np
    H, W = gray.shape[:2]
    x, y, w, h = box
    x0, y0 = int(round(max(0, min(W - 2, x)))), int(round(max(0, min(H - 2, y))))
    x1, y1 = int(round(max(x0 + 2, min(W, x + w)))), int(round(max(y0 + 2, min(H, y + h))))
    return cv2.resize(gray[y0:y1, x0:x1], size, interpolation=cv2.INTER_AREA).astype(np.float32)


def _ncc(a, b) -> float:
    import cv2
    if float(a.std()) < 1.0 or float(b.std()) < 1.0:
        return 0.5
    return float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0][0])


class _VitTracker:
    """VitTrack (opencv_zoo) : réseau siamois léger, suit position et taille, donne un score (bas : élément perdu)."""

    def __init__(self, img, box):
        import cv2
        p = cv2.TrackerVit_Params()
        p.net = str(VIT_MODEL)
        self.t = cv2.TrackerVit_create(p)
        self.t.init(img, tuple(int(round(v)) for v in box))

    def update(self, img):
        _, b = self.t.update(img)
        return tuple(float(v) for v in b), float(self.t.getTrackingScore())


def _has_vit() -> bool:
    try:
        import cv2
    except ImportError:
        return False
    return VIT_MODEL.exists() and hasattr(cv2, "TrackerVit_create")


class _FlowTracker:
    """Flot optique (Lucas-Kanade pyramidal, aller-retour vérifié) sur les points saillants de la boîte : déplacement
    médian, échelle par l'écart entre les points. Quand le flot ne tient plus : recherche par corrélation (3 tailles)
    autour de la dernière place. Score = corrélation avec la vignette (mise à jour lentement quand elle est sûre)."""

    def __init__(self, img, box):
        import cv2
        self.cv2 = cv2
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        self.box = tuple(float(v) for v in box)
        self.prev = g
        self.tmpl = _gray_patch(g, self.box)
        self.pts = self._features(g, self.box)

    def _features(self, g, box):
        import numpy as np
        x, y, w, h = box
        x0, y0 = int(max(0, x + w * 0.1)), int(max(0, y + h * 0.1))
        x1, y1 = int(min(g.shape[1], x + w * 0.9)), int(min(g.shape[0], y + h * 0.9))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None
        pts = self.cv2.goodFeaturesToTrack(np.ascontiguousarray(g[y0:y1, x0:x1]), 80, 0.01, 3)
        return None if pts is None else (pts + np.array([x0, y0], np.float32)).astype(np.float32)

    def _search(self, g, box):
        import numpy as np
        cv2 = self.cv2
        x, y, w, h = box
        H, W = g.shape[:2]
        best = (-1.0, box)
        for s in (0.87, 1.0, 1.15):
            tw, th = max(8, int(w * s)), max(8, int(h * s))
            sx0, sy0 = int(max(0, x + w / 2 - tw * 2)), int(max(0, y + h / 2 - th * 2))
            sx1, sy1 = int(min(W, x + w / 2 + tw * 2)), int(min(H, y + h / 2 + th * 2))
            if sx1 - sx0 <= tw or sy1 - sy0 <= th:
                continue
            tmpl = cv2.resize(self.tmpl, (tw, th)).astype(np.float32)
            res = cv2.matchTemplate(g[sy0:sy1, sx0:sx1].astype(np.float32), tmpl, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(res)
            if mx > best[0]:
                best = (float(mx), (float(sx0 + loc[0]), float(sy0 + loc[1]), float(tw), float(th)))
        return best

    def reset(self, img, box):
        g = self.cv2.cvtColor(img, self.cv2.COLOR_BGR2GRAY)
        self.box, self.prev = tuple(float(v) for v in box), g
        self.pts = self._features(g, self.box)

    def update(self, img, search: bool = True):
        """(boîte, score de corrélation -1..1, vrai si le flot a tenu)."""
        import numpy as np
        cv2 = self.cv2
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        x, y, w, h = self.box
        cand, flow_ok = None, False
        if self.pts is not None and len(self.pts) >= 6:
            lk = dict(winSize=(21, 21), maxLevel=3, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))
            nxt, st, _ = cv2.calcOpticalFlowPyrLK(self.prev, g, self.pts, None, **lk)
            back, st2, _ = cv2.calcOpticalFlowPyrLK(g, self.prev, nxt, None, **lk)
            fb = np.linalg.norm((self.pts - back).reshape(-1, 2), axis=1)
            good = (st.ravel() == 1) & (st2.ravel() == 1) & (fb < 1.0)
            if good.sum() >= 5:
                p0, p1 = self.pts.reshape(-1, 2)[good], nxt.reshape(-1, 2)[good]
                d = np.median(p1 - p0, axis=0)
                i, j = np.triu_indices(len(p0), 1)
                d0 = np.linalg.norm(p0[i] - p0[j], axis=1)
                d1 = np.linalg.norm(p1[i] - p1[j], axis=1)
                keep = d0 > 3
                s = float(np.clip(np.median(d1[keep] / d0[keep]), 0.85, 1.18)) if keep.sum() >= 3 else 1.0
                cx, cy = x + w / 2 + float(d[0]), y + h / 2 + float(d[1])
                cand, flow_ok = (cx - w * s / 2, cy - h * s / 2, w * s, h * s), True
        score = _ncc(_gray_patch(g, cand), self.tmpl) if cand else -1.0
        if search and score < 0.6:
            ms, mbox = self._search(g, cand or self.box)
            if ms > score:
                score, cand, flow_ok = ms, mbox, False
        self.prev = g
        if cand is None:
            return self.box, -1.0, False
        if score >= FLOW_OK:
            self.box = cand
            self.pts = self._features(g, cand)
            if score > 0.8:
                self.tmpl = 0.9 * self.tmpl + 0.1 * _gray_patch(g, cand)
        return cand, score, flow_ok


class _Tracker:
    """Suivi générique : flot optique (précis image à image) contrôlé par VitTrack (tient les grands déplacements, les
    changements d'aspect et dit quand l'élément a disparu). Rend (boîte, confiance 0-1) ou (boîte, None) si perdu."""

    def __init__(self, img, box):
        import cv2
        self.cv2 = cv2
        self.flow = _FlowTracker(img, box)
        self.vit = _VitTracker(img, box) if _has_vit() else None
        self.name = "vit" if self.vit else "flow"
        self.first = _gray_patch(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), box)

    def looks_like_start(self, img, box) -> float:
        """Ressemblance (corrélation) de la boîte avec l'élément de départ : sert à refuser une fausse reprise."""
        return _ncc(_gray_patch(self.cv2.cvtColor(img, self.cv2.COLOR_BGR2GRAY), box), self.first)

    def reset(self, img, box):
        self.flow = _FlowTracker(img, box)
        if self.vit:
            self.vit = _VitTracker(img, box)

    def update(self, img):
        if self.vit is None:
            fb, fs, _ = self.flow.update(img)
            return (fb, min(1.0, (fs - FLOW_OK) / (1 - FLOW_OK) * 0.7 + 0.3)) if fs >= FLOW_OK else (fb, None)
        g = self.cv2.cvtColor(img, self.cv2.COLOR_BGR2GRAY)
        vb, vs = self.vit.update(img)
        like = _ncc(_gray_patch(g, vb), self.first)
        fb, fs, flow_ok = self.flow.update(img, search=False)
        flow_good = flow_ok and fs >= 0.8
        if flow_good and _iou(vb, fb) >= 0.3 and vs >= VIT_OK * 0.6:
            # D'accord tous les deux : centre moyen (le flot est précis image à image), taille de VitTrack.
            cx = (vb[0] + vb[2] / 2 + fb[0] + fb[2] / 2) / 2
            cy = (vb[1] + vb[3] / 2 + fb[1] + fb[3] / 2) / 2
            box, conf = (cx - vb[2] / 2, cy - vb[3] / 2, vb[2], vb[3]), 0.75 + min(0.25, vs)
        elif vs >= VIT_OK or (vs >= VIT_OK * 0.6 and like >= 0.45):
            # VitTrack sûr, ou hésitant mais l'image ressemble à l'élément du départ (grands déplacements).
            box, conf = vb, min(1.0, 0.3 + vs + 0.4 * max(0.0, like - 0.3))
        elif flow_good:
            # VitTrack perdu, le flot tient nettement : on garde le flot et on recale VitTrack dessus.
            self.vit = _VitTracker(img, fb)
            return fb, 0.45
        else:
            # Dernière chance : recherche par corrélation autour de la dernière place, contrôlée par l'élément du départ.
            ms, mb = self.flow._search(g, self.flow.box)
            if ms >= 0.75 and _ncc(_gray_patch(g, mb), self.first) >= 0.5:
                self.vit = _VitTracker(img, mb)
                self.flow.reset(img, mb)
                return mb, 0.4
            return vb, None
        self.flow.reset(img, box)
        return box, conf


def _follow(frames, seed_img, seed_box, face_mode: bool, faces, fps: float, nose: bool = False) -> list:
    """Suit `seed_box` (pixels, x, y, w, h) sur les images de `frames` (qui s'éloignent de l'image de départ). En mode
    visage, la boîte est le visage : détecté à chaque image (le plus proche de la place prévue, taille voisine), le
    traqueur ne fait que boucher les trous. Rend [(t, boîte, confiance 0-1 ou None si perdu sur cette image)] jusqu'à
    ce que l'élément soit perdu plus de LOST_S secondes (images perdues de la fin retirées). Avec `nose`, la boîte d'un
    visage détecté porte la place du nez en 5e et 6e valeur."""
    seed_box = tuple(seed_box[:4])
    tracker = None if face_mode else _Tracker(seed_img, seed_box)
    last_img = seed_img
    prev = seed_box
    vel = (0.0, 0.0)
    out: list = []
    miss = 0
    for t, img in frames:
        H, W = img.shape[:2]
        pcx, pcy = prev[0] + prev[2] / 2 + vel[0], prev[1] + prev[3] / 2 + vel[1]
        box, conf = None, None
        tb, tconf = None, None
        if face_mode:
            best, best_cost = None, 9.0
            pred = (pcx - prev[2] / 2, pcy - prev[3] / 2, prev[2], prev[3])
            for f in faces.near(img, pred, nose=nose):
                dist = ((f[0] + f[2] / 2 - pcx) ** 2 + (f[1] + f[3] / 2 - pcy) ** 2) ** 0.5 / max(prev[2], prev[3])
                sr = f[2] / max(prev[2], 1e-6)
                if dist < 1.5 and 0.6 < sr < 1.65:
                    cost = dist + abs(sr - 1)
                    if cost < best_cost:
                        best, best_cost = f, cost
            if best is not None:
                box, conf = tuple(best[:4]) + tuple(best[5:7]), min(1.0, 0.5 + best[4] / 2)
                tracker = None
            else:
                # Pas de visage (profil, flou, main devant) : le traqueur générique part du dernier visage vu.
                if tracker is None:
                    tracker = _Tracker(last_img, prev)
                tb, tconf = tracker.update(img)
        else:
            tb, tconf = tracker.update(img)
        if box is None and tconf is not None:
            tcx, tcy = tb[0] + tb[2] / 2, tb[1] + tb[3] / 2
            jump = ((tcx - pcx) ** 2 + (tcy - pcy) ** 2) ** 0.5 / max(prev[2], prev[3])
            ok = jump < 2.5 and 0.5 < tb[2] / max(prev[2], 1e-6) < 2.0
            if ok and miss and not face_mode:
                # Reprise après des images perdues : seulement si c'est bien l'élément du départ.
                ok = tracker.looks_like_start(img, tb) >= 0.5
            if ok:
                box, conf = tb, tconf * (0.8 if face_mode else 1.0)
        # Sorti de l'image : la place prévue (vitesse comprise) est hors champ de plus d'un cinquième de boîte.
        if pcx < -prev[2] * 0.2 or pcx > W + prev[2] * 0.2 or pcy < -prev[3] * 0.2 or pcy > H + prev[3] * 0.2:
            out.append((t, None, None))
            break
        if box is None:
            out.append((t, None, None))
            miss += 1
            if miss / fps > LOST_S:
                break
            continue
        miss = 0
        ncx, ncy = box[0] + box[2] / 2, box[1] + box[3] / 2
        vel = (0.6 * (ncx - (prev[0] + prev[2] / 2)) + 0.4 * vel[0], 0.6 * (ncy - (prev[1] + prev[3] / 2)) + 0.4 * vel[1])
        prev = tuple(box[:4])
        last_img = img
        out.append((t, tuple(box), conf))
    while out and out[-1][1] is None:
        out.pop()
    return out


def _smooth(ts: list[float], vals: list[float], sigma: float) -> list[float]:
    """Lissage sans retard : médiane sur 3 (pics isolés), puis régression linéaire locale pondérée par une gaussienne
    en temps (écart-type `sigma` secondes) ; garde les virages francs mieux qu'une moyenne glissante."""
    import numpy as np
    n = len(vals)
    if n < 3:
        return list(vals)
    v = np.asarray(vals, dtype=np.float64)
    med = v.copy()
    med[1:-1] = np.median(np.stack([v[:-2], v[1:-1], v[2:]]), axis=0)
    t = np.asarray(ts, dtype=np.float64)
    out = np.empty(n)
    for i in range(n):
        lo, hi = np.searchsorted(t, t[i] - 3 * sigma), np.searchsorted(t, t[i] + 3 * sigma, side="right")
        tt, vv = t[lo:hi] - t[i], med[lo:hi]
        w = np.exp(-0.5 * (tt / sigma) ** 2)
        sw, st, stt = w.sum(), (w * tt).sum(), (w * tt * tt).sum()
        sv, stv = (w * vv).sum(), (w * tt * vv).sum()
        det = sw * stt - st * st
        out[i] = (sv * stt - st * stv) / det if det > 1e-9 else sv / sw
    return out.tolist()


def track_object(video: Path, start: float, end: float, t0: float, box, fps: float = 8.0, on_nose: bool = False) -> dict:
    """Suit l'élément de la zone `box` ({x, y, w, h} ou (x, y, w, h) : coin haut-gauche et taille en parts de l'image),
    juste à l'instant absolu `t0`, vers l'avant jusqu'à `end` et vers l'arrière jusqu'à `start`, sur des images de
    360 px de haut décodées par ffmpeg (`fps` par seconde).

    - La zone contient un visage (YuNet, sinon Haar) : le visage est détecté à chaque image et relié au précédent
      (place prévue, taille voisine) ; la boîte garde sa place et sa taille par rapport au visage. VitTrack bouche les
      images sans détection (visage de profil, flou). Avec `on_nose`, un visage d'au moins NOSE_MIN_SHARE de la zone
      et son nez dans la zone, le centre horizontal de la boîte est le nez à chaque image (hauteur et taille gardées
      par rapport au visage) ; sans, la zone choisie garde son décalage par rapport au visage.
    - Sinon : VitTrack (réseau siamois d'opencv_zoo : position, taille et score), ou à défaut flot optique + corrélation.
    Perdu plus de LOST_S s : le suivi s'arrête de ce côté. Trajectoire lissée sans retard, trous bouchés, gardée dans
    l'image.

    Rend {"points": [[t_abs, cx, cy, w, h], …] (centre et taille de la boîte en parts, une par image suivie),
    "window": [t_premier, t_dernier] (élément vu avec assurance) ou None, "quality": 0-1 (confiance moyenne sur la
    fenêtre, images perdues comptées 0), "method": "face" | "vit" | "flow" | "none"}."""
    if isinstance(box, dict):
        bx, by, bw, bh = (float(box[k]) for k in ("x", "y", "w", "h"))
    else:
        bx, by, bw, bh = (float(v) for v in box)
    bw, bh = max(bw, 0.005), max(bh, 0.005)
    t0 = min(max(float(t0), float(start)), float(end))
    seed_pt = [round(t0, 3), round(bx + bw / 2, 4), round(by + bh / 2, 4), round(bw, 4), round(bh, 4)]
    empty = {"points": [seed_pt], "window": None, "quality": 0.0, "method": "none"}
    try:
        import cv2  # noqa: F401
    except ImportError:
        return empty
    fps = min(max(float(fps), 1.0), 30.0)
    fwd = _iter_frames(video, t0, max(end, t0 + 0.5 / fps), fps)
    try:
        seed = next(fwd, None)
        if seed is None:
            return empty
        seed_img = seed[1]
        fh, fw = seed_img.shape[:2]
        sbox = (bx * fw, by * fh, bw * fw, bh * fh)
        faces = Faces()
        face_mode = False
        rel = None
        nose_mode = False
        cands = []
        for f in faces.detect(seed_img):
            fcx, fcy, area = f[0] + f[2] / 2, f[1] + f[3] / 2, f[2] * f[3]
            if (sbox[0] - 0.1 * sbox[2] <= fcx <= sbox[0] + 1.1 * sbox[2] and sbox[1] - 0.1 * sbox[3] <= fcy <= sbox[1] + 1.1 * sbox[3]
                    and 0.03 * sbox[2] * sbox[3] <= area <= 4 * sbox[2] * sbox[3]):
                cands.append(f)
        if cands:
            f = max(cands, key=lambda f: (_iou(f, sbox), f[2] * f[3]))
            face_mode = True
            nose_mode = (on_nose and f[2] * f[3] >= NOSE_MIN_SHARE * sbox[2] * sbox[3]
                         and sbox[0] < f[5] < sbox[0] + sbox[2] and sbox[1] < f[6] < sbox[1] + sbox[3])
            if nose_mode:
                # Décalage vertical et taille rapportés au nez ; horizontalement, la boîte est centrée sur lui.
                rel = (0.0, (sbox[1] + sbox[3] / 2 - f[6]) / f[3], sbox[2] / f[2], sbox[3] / f[3])
                tbox = tuple(f[:4]) + (f[5], f[6])
            else:
                rel = ((sbox[0] + sbox[2] / 2 - (f[0] + f[2] / 2)) / f[2], (sbox[1] + sbox[3] / 2 - (f[1] + f[3] / 2)) / f[3],
                       sbox[2] / f[2], sbox[3] / f[3])
                tbox = tuple(f[:4])
        else:
            tbox = sbox
        forward = _follow((fr for fr in fwd if fr[0] <= end + 1e-3), seed_img, tbox, face_mode, faces, fps, nose_mode)
    finally:
        fwd.close()
    backward = (_follow(_iter_back(video, start, t0, fps), seed_img, tbox, face_mode, faces, fps, nose_mode)
                if t0 > start + 0.5 / fps else [])
    seq = list(reversed(backward)) + [(seed[0], tbox, 1.0)] + forward
    method = "face" if face_mode else ("vit" if _has_vit() else "flow")

    # Boîte suivie → boîte du calque (en mode visage : place et taille gardées par rapport au visage, ou au nez), en
    # parts.
    rows = []
    # Place du nez dans la boîte du visage (parts de la boîte), reprise de la dernière détection quand le traqueur
    # bouche un trou et ne donne que la boîte.
    nose_off = ((tbox[4] - tbox[0]) / tbox[2] - 0.5, (tbox[5] - tbox[1]) / tbox[3] - 0.5) if nose_mode else None
    for t, b, conf in seq:
        if b is None:
            rows.append((t, None, 0.0))
            continue
        x, y, w, h = b[:4]
        if nose_mode:
            if len(b) >= 6:
                nose_off = ((b[4] - x) / w - 0.5, (b[5] - y) / h - 0.5)
            cx, cy = x + w / 2 + nose_off[0] * w, y + h / 2 + nose_off[1] * h + rel[1] * h
            w, h = rel[2] * w, rel[3] * h
        elif rel:
            cx, cy = x + w / 2 + rel[0] * w, y + h / 2 + rel[1] * h
            w, h = rel[2] * w, rel[3] * h
        else:
            cx, cy = x + w / 2, y + h / 2
        rows.append((t, (cx / fw, cy / fh, w / fw, h / fh), conf))
    if not rel:
        # Le traqueur ajuste sa boîte à l'objet dès les premières images : on garde la boîte tracée (place du centre suivi,
        # forme de la zone) et on n'en prend que l'échelle, relative aux boîtes vues autour de t0.
        near = [r[1][2] * r[1][3] for r in rows if r[1] is not None and r[0] != seed[0] and abs(r[0] - seed[0]) <= 0.6]
        ref = sorted(near)[len(near) // 2] if near else bw * bh
        rows = [(t, None if b is None else (b[0], b[1], bw, bh) if t == seed[0] else
                 (b[0], b[1], bw * (b[2] * b[3] / ref) ** 0.5, bh * (b[2] * b[3] / ref) ** 0.5), c) for t, b, c in rows]
    known = [i for i, r in enumerate(rows) if r[1] is not None]
    rows = rows[known[0]: known[-1] + 1]
    # Trous bouchés (interpolation linéaire), puis lissage : centre ~0,12 s, taille ~0,35 s.
    ts = [r[0] for r in rows]
    vals = [list(r[1]) if r[1] else None for r in rows]
    for i, v in enumerate(vals):
        if v is None:
            a = max(j for j in range(i) if vals[j] is not None and rows[j][1] is not None)
            b = min(j for j in range(i + 1, len(vals)) if rows[j][1] is not None)
            k = (ts[i] - ts[a]) / max(ts[b] - ts[a], 1e-6)
            vals[i] = [vals[a][c] + (list(rows[b][1])[c] - vals[a][c]) * k for c in range(4)]
    cols = list(zip(*vals))
    sig = max(0.12, 1.0 / fps)
    cx = _smooth(ts, list(cols[0]), sig)
    cy = _smooth(ts, list(cols[1]), sig)
    sw = _smooth(ts, list(cols[2]), max(0.35, 2.5 / fps))
    sh = _smooth(ts, list(cols[3]), max(0.35, 2.5 / fps))
    points = []
    for i, t in enumerate(ts):
        w = min(max(sw[i], 0.005), 1.0)
        h = min(max(sh[i], 0.005), 1.0)
        points.append([round(t, 3), round(min(max(cx[i], 0.0), 1.0), 4), round(min(max(cy[i], 0.0), 1.0), 4),
                       round(w, 4), round(h, 4)])
    confs = [r[2] or 0.0 for r in rows]
    quality = round(sum(confs) / len(confs), 3) if confs else 0.0
    return {"points": points, "window": [points[0][0], points[-1][0]], "quality": quality, "method": method}


# --------------------------------------------------------------------------- ce qui bouge dans le moment (éditeur)

def _scan_frames(video: Path, start: float, end: float, max_frames: int = 240) -> tuple[float, list]:
    """Images du moment pour la détection : 8 par seconde au plus, `max_frames` au plus (2 par seconde au moins)."""
    dur = max(end - start, 0.25)
    fps = min(8.0, max(2.0, max_frames / dur))
    frames = list(_iter_frames(video, start, end, fps))
    return fps, frames[:max_frames + 1]


def _link(per_frame: list[tuple[int, list[tuple]]], gate: float = 1.0, max_gap: int = 2,
          min_size: float = 0.0) -> list[list[tuple]]:
    """Relie les boîtes d'une image à l'autre. `per_frame` : [(k, [((x, y, w, h), valeur), …])] dans l'ordre du temps
    (images échantillonnées seulement). Une boîte suit la piste dont la dernière boîte (`max_gap` images échantillonnées
    d'écart au plus) la recouvre le mieux, ou dont le centre est à moins de `gate` × sa taille (au moins `min_size`) par
    image d'écart. Rend les pistes
    [(k, boîte, valeur), …]."""
    tracks: list[list[tuple]] = []
    last_pos: list[int] = []
    for pos, (k, items) in enumerate(per_frame):
        used = set()
        for box, val in sorted(items, key=lambda it: -it[1]):
            best, best_s = None, 0.0
            for ti, tr in enumerate(tracks):
                if ti in used or pos - last_pos[ti] > max_gap:
                    continue
                lb = tr[-1][1]
                d = (((box[0] + box[2] / 2) - (lb[0] + lb[2] / 2)) ** 2 + ((box[1] + box[3] / 2) - (lb[1] + lb[3] / 2)) ** 2) ** 0.5
                g = gate * (pos - last_pos[ti])   # plus l'écart est grand, plus l'élément a pu aller loin
                s = _iou(box, lb) + max(0.0, 1 - d / (g * max(lb[2], lb[3], box[2], box[3], min_size)))
                if s > best_s:
                    best, best_s = ti, s
            if best is not None and best_s > 0.15:
                tracks[best].append((k, box, val))
                last_pos[best] = pos
                used.add(best)
            else:
                tracks.append([(k, box, val)])
                last_pos.append(pos)
                used.add(len(tracks) - 1)
    return tracks


def _motion_scan(frames: list, grid: tuple[int, int] = (16, 9)) -> tuple[list[list[tuple]], "object"]:
    """Mouvement propre de chaque image, mouvement de la caméra retiré : déplacement global (points saillants suivis
    par flot optique, transformation affine estimée par RANSAC) compensé, puis différence avec l'image d'avant ET celle
    d'après (l'objet est localisé à sa place du moment, pas sur sa traînée). Rend (boîtes par image [((x, y, w, h) en
    parts, énergie)], carte de chaleur grid[1] × grid[0] non normalisée)."""
    import cv2
    import numpy as np
    if len(frames) < 3:
        return [[] for _ in frames], np.zeros((grid[1], grid[0]), np.float32)
    small = []
    for _, img in frames:
        h, w = img.shape[:2]
        sw = 320
        sh = max(2, int(round(h * sw / w)))
        small.append(cv2.GaussianBlur(cv2.cvtColor(cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA),
                                                   cv2.COLOR_BGR2GRAY), (5, 5), 0))
    sh, sw = small[0].shape
    area = float(sw * sh)
    eye = np.array([[1, 0, 0], [0, 1, 0]], np.float32)

    def motion(a, b):
        """Affine (a → b) du fond, ou None si la scène change (coupe)."""
        p0 = cv2.goodFeaturesToTrack(a, 200, 0.01, 8)
        if p0 is None or len(p0) < 8:
            return eye
        p1, st, _ = cv2.calcOpticalFlowPyrLK(a, b, p0, None, winSize=(21, 21), maxLevel=3)
        ok = st.ravel() == 1
        if ok.sum() < 8:
            return None
        m, inl = cv2.estimateAffinePartial2D(p0[ok], p1[ok], method=cv2.RANSAC, ransacReprojThreshold=2.0)
        if m is None or inl is None or inl.sum() < max(6, 0.3 * ok.sum()):
            return None
        return m.astype(np.float32)

    fwd = [motion(small[i], small[i + 1]) for i in range(len(small) - 1)]
    ones = np.full((sh, sw), 255, np.uint8)

    def diff_to(i, j, m):
        """|image i − image j ramenée sur i| et zone valide (bords hors champ exclus)."""
        warped = cv2.warpAffine(small[j], m, (sw, sh), flags=cv2.INTER_LINEAR)
        valid = cv2.warpAffine(ones, m, (sw, sh), flags=cv2.INTER_NEAREST)
        d = cv2.absdiff(small[i], warped)
        d[valid < 255] = 0
        return d

    heat = np.zeros((grid[1], grid[0]), np.float32)
    out: list[list[tuple]] = [[] for _ in frames]
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    k9 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    for i in range(1, len(small) - 1):
        a, b = fwd[i - 1], fwd[i]
        if a is None or b is None:
            continue   # coupe de plan d'un côté : pas de mesure
        d1 = diff_to(i, i - 1, a)                               # image d'avant ramenée sur i
        d2 = diff_to(i, i + 1, cv2.invertAffineTransform(b))    # image d'après ramenée sur i
        d = cv2.min(d1, d2)
        thr = max(18.0, 3.0 * float(np.median(d1)) + 6.0)
        mask = (d > thr).astype(np.uint8) * 255
        if mask.mean() > 0.35 * 255:
            continue   # presque tout bouge : zoom ou coupe, rien à en tirer
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k3)
        mask = cv2.dilate(mask, k9, iterations=2)
        soft = np.clip(d.astype(np.float32) - thr, 0, None)
        heat += cv2.resize(soft, grid, interpolation=cv2.INTER_AREA)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
        for c in range(1, n):
            x, y, w, h, px = stats[c]
            if px < 0.002 * area or w * h > 0.6 * area:
                continue
            energy = float(soft[labels == c].sum()) / (255.0 * area)
            # La dilatation agrandit la boîte de ~8 px : on la resserre.
            x, y, w, h = x + 4, y + 4, max(2, w - 8), max(2, h - 8)
            out[i].append(((x / sw, y / sh, w / sw, h / sh), energy))
    return out, heat


def motion_heatmap(video: Path, start: float, end: float, grid=(16, 9)) -> list[list[float]]:
    """Carte du mouvement propre (caméra compensée) cumulé sur le moment : grid[1] lignes de grid[0] valeurs 0-1
    (1 = case qui bouge le plus), pour la superposer à l'image dans l'éditeur."""
    try:
        import cv2  # noqa: F401
    except ImportError:
        return [[0.0] * grid[0] for _ in range(grid[1])]
    _, frames = _scan_frames(video, start, end, 160)
    _, heat = _motion_scan(frames, (int(grid[0]), int(grid[1])))
    mx = float(heat.max()) if heat.size else 0.0
    if mx <= 0:
        return [[0.0] * int(grid[0]) for _ in range(int(grid[1]))]
    return [[round(float(v) / mx, 3) for v in row] for row in heat]


def _pick(track: list[tuple], frames: list, t, key) -> tuple:
    """(instant, boîte) d'une piste : à l'instant `t` (image de la piste la plus proche), sinon où `key` est maximal."""
    if t is not None:
        k, box, _ = min(track, key=lambda e: abs(frames[e[0]][0] - t))
    else:
        k, box, _ = max(track, key=key)
    return frames[k][0], box


def _side(cx: float) -> str:
    return "gauche" if cx < 0.36 else ("droite" if cx > 0.64 else "centre")


def detect_candidates(video: Path, start: float, end: float, t: Optional[float] = None, max_items: int = 6) -> list[dict]:
    """Ce qui peut être suivi dans le moment, pour le proposer d'un geste dans l'éditeur :
    - visages (YuNet, sinon Haar), les plus grands et les plus présents d'abord ;
    - personnes (détecteur HOG d'OpenCV) ;
    - régions qui bougent vraiment : mouvement de la caméra compensé, différence sur 3 images, régions reliées d'une
      image à l'autre, classées par énergie du mouvement × présence.
    Rend [{"kind": "face"|"person"|"motion", "label": "Visage"|"Personne"|"Objet en mouvement" (+ « (gauche) »… s'il y
    en a plusieurs), "t": instant absolu de la boîte, "box": {x, y, w, h} (parts de l'image), "score": 0-1,
    "motion": 0-1}], `max_items` au plus. Boîtes à l'instant `t` (absolu) s'il est donné, sinon là où chaque élément est
    le plus visible."""
    try:
        import cv2
        import numpy as np  # noqa: F401
    except ImportError:
        return []
    _, frames = _scan_frames(video, start, end)
    if not frames:
        return []
    fh, fw = frames[0][1].shape[:2]
    n = len(frames)

    def frac(b):
        return (b[0] / fw, b[1] / fh, b[2] / fw, b[3] / fh)

    def as_box(b):
        x, y = min(max(b[0], 0.0), 0.99), min(max(b[1], 0.0), 0.99)
        return {"x": round(x, 4), "y": round(y, 4), "w": round(min(max(b[2], 0.005), 1 - x), 4),
                "h": round(min(max(b[3], 0.005), 1 - y), 4)}

    def move(track):
        """Déplacement du centre (écart-type rapporté à la taille), 0-1."""
        if len(track) < 2:
            return 0.0
        cs = [(b[0] + b[2] / 2, b[1] + b[3] / 2) for _, b, _ in track]
        size = sum(max(b[2], b[3]) for _, b, _ in track) / len(track)
        mx = sum(c[0] for c in cs) / len(cs)
        my = sum(c[1] for c in cs) / len(cs)
        sd = (sum((c[0] - mx) ** 2 + (c[1] - my) ** 2 for c in cs) / len(cs)) ** 0.5
        return min(1.0, sd / max(size, 1e-6))

    items: list[dict] = []
    # Visages : une image sur deux au plus (24 au plus).
    faces = Faces(threshold=0.75)
    fstep = max(1, n // 24)
    per = [(k, [(frac(f[:4]), f[4]) for f in faces(frames[k][1])]) for k in range(0, n, fstep)]
    sampled = len(per)
    known_tracks: list[list[tuple]] = []
    for tr in _link(per, gate=2.0, max_gap=max(3, int(2.0 * sampled / max(end - start, 0.25))), min_size=0.08):
        pres = len(tr) / sampled
        if pres < 0.15 and sampled >= 4:
            continue
        known_tracks.append(tr)
        size = sum(b[2] * b[3] for _, b, _ in tr) / len(tr)
        tt, box = _pick(tr, frames, t, key=lambda e: e[1][2] * e[1][3] * e[2])
        items.append({"kind": "face", "t": round(tt, 3), "box": as_box(box), "motion": round(move(tr), 3),
                      "score": round(min(1.0, sum(v for _, _, v in tr) / len(tr) * pres ** 0.5), 3),
                      "_rank": pres * size ** 0.5})
    # Personnes : 8 images au plus.
    hog = cv2.HOGDescriptor()
    hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
    pstep = max(1, n // 8)
    per = []
    for k in range(0, n, pstep):
        per.append((k, []))
        rects, weights = hog.detectMultiScale(frames[k][1], winStride=(8, 8), padding=(8, 8), scale=1.05)
        for r, wgt in zip(rects, weights):
            wv = float(wgt[0] if hasattr(wgt, "__len__") else wgt)
            if wv > 0.5:
                # Le détecteur HOG rend une boîte large autour de la silhouette : on la resserre un peu.
                x, y, w, h = (float(v) for v in r)
                per[-1][1].append((frac((x + w * 0.1, y + h * 0.05, w * 0.8, h * 0.9)), min(1.0, wv / 2)))
    psampled = len(per)
    for tr in _link(per, gate=1.5, max_gap=2):
        pres = len(tr) / max(psampled, 1)
        if len(tr) < 2 and psampled >= 3:
            continue
        known_tracks.append(tr)
        tt, box = _pick(tr, frames, t, key=lambda e: e[2])
        items.append({"kind": "person", "t": round(tt, 3), "box": as_box(box), "motion": round(move(tr), 3),
                      "score": round(min(1.0, sum(v for _, _, v in tr) / len(tr) * pres ** 0.5 + 0.2), 3), "_rank": pres})
    # Mouvement propre.
    blobs, _ = _motion_scan(frames)
    tracks = [tr for tr in _link(list(enumerate(blobs)), gate=1.5, max_gap=max(2, int(len(frames) / max(end - start, 0.25))))
              if len(tr) >= 2]

    def same_as_known(tr) -> bool:
        """Région qui bouge qui n'est qu'un visage ou une personne déjà proposés (leur centre dedans la moitié du temps)."""
        hits = 0
        for k, b, _ in tr:
            for kt in known_tracks:
                kb = min(kt, key=lambda e: abs(e[0] - k))
                if abs(kb[0] - k) > max(fstep, pstep) or not kb:
                    continue
                cx, cy = kb[1][0] + kb[1][2] / 2, kb[1][1] + kb[1][3] / 2
                if b[0] - b[2] * 0.2 <= cx <= b[0] + b[2] * 1.2 and b[1] - b[3] * 0.2 <= cy <= b[1] + b[3] * 1.2:
                    hits += 1
                    break
        return hits >= 0.5 * len(tr)

    tracks = [tr for tr in tracks if not same_as_known(tr)]
    if tracks:
        energies = [sum(v for _, _, v in tr) for tr in tracks]
        means = [e / len(tr) for e, tr in zip(energies, tracks)]
        emax, mmax = max(energies) or 1.0, max(means) or 1.0
        for tr, e, m in zip(tracks, energies, means):
            tt, box = _pick(tr, frames, t, key=lambda e: e[2])
            items.append({"kind": "motion", "t": round(tt, 3), "box": as_box(box), "motion": round(m / mmax, 3),
                          "score": round(e / emax, 3), "_rank": e / emax})
    faces_l = sorted([i for i in items if i["kind"] == "face"], key=lambda i: -i["_rank"])[:3]
    persons = sorted([i for i in items if i["kind"] == "person"], key=lambda i: -i["_rank"])[:2]
    known = faces_l + persons
    motions = []
    for i in sorted([i for i in items if i["kind"] == "motion"], key=lambda i: -i["_rank"]):
        b = i["box"]
        bb = (b["x"], b["y"], b["w"], b["h"])
        if any(_iou(bb, (k["box"]["x"], k["box"]["y"], k["box"]["w"], k["box"]["h"])) > 0.35 for k in known + motions):
            continue
        if i["score"] < 0.05:
            continue
        motions.append(i)
    out = (faces_l + persons + motions)[:max_items] if len(faces_l + persons) < max_items else (faces_l + persons)[:max_items]
    if motions and len(faces_l + persons) >= max_items:   # garder au moins le mouvement principal
        out = out[:max_items - 1] + motions[:1]
    names = {"face": "Visage", "person": "Personne", "motion": "Objet en mouvement"}
    for kind in names:
        same = [i for i in out if i["kind"] == kind]
        for i in same:
            i["label"] = names[kind] + (f" ({_side(i['box']['x'] + i['box']['w'] / 2)})" if len(same) > 1 else "")
    return [{"kind": i["kind"], "label": i["label"], "t": i["t"], "box": i["box"], "score": i["score"], "motion": i["motion"]}
            for i in out]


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
