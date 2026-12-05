"""Mise en page par calques d'un clip vertical (« compose ») : un fond, puis des zones de la vidéo empilées.

Format (champ `composition` d'un clip dont `layout` vaut « compose ») :
    {"template": str,
     "background": {"type": "blur"|"fill"|"color", "color": "#000000"},
     "layers": [ {"id", "name",
                  "src": {x, y, w, h},   # zone de la source (coin haut-gauche + taille, parts 0-1) ; suivi : la boîte à track.t
                  "dst": {x, y, w, h},   # place sur l'image verticale 1080×1920 (parts 0-1)
                  "shape": "rect"|"round"|"circle"|"free", "border": bool, "border_color": "#ffffff",
                  "path": [[x, y], …],   # forme « free » : contour (3 à 200 points, parts 0-1 DE LA BOÎTE dst) ;
                                         #   absent ou invalide → « round »
                  "zoom": 1.0,           # 0,5 à 4 : > 1 grossit (zone prise plus petite), < 1 élargit (gardée dans l'image)
                  "follow_size": False,  # vrai : la zone prise suit la taille de l'élément suivi (points à 5 valeurs)
                  "track": None | {"t": abs, "points": [[t_abs, cx, cy, w, h], …]},  # suivi (reframe.track_object) :
                                         #   centre et taille de l'élément en parts ; [t, cx, cy] (ancien format) accepté
                  "start": rel|None, "end": rel|None,                           # fenêtre d'affichage (s depuis le début du clip)
                  "enter": "cut"|"fade"|"slide"|"pop", "exit": idem}, …]}
L'ordre des calques est l'ordre d'empilement (premier = dessous). Les sous-titres et l'accroche sont ajoutés au-dessus
par render.render_clip.

Zone prise à l'instant t (taken_area, même calcul dans l'aperçu du navigateur) : zone src en pixels réduite au rapport
de la place dst (« cover », centrée), × follow_scale(t) / zoom, ramenée dans l'image (réduite d'un bloc), centrée sur
le point suivi interpolé à t (sinon sur le centre de src) et poussée dans l'image. follow_scale(t) =
√(w·h(t) / w·h(track.t)), borné à [0,25 ; 4]. Rendu : taille fixe → crop (x, y en expressions de t) + mise à l'échelle ;
taille suivie → fenêtre fixe (la plus grande zone du moment) + zoompan à 30 images/s.

`build()` rend le graphe ffmpeg de [0:v] (la source, lue avec -ss/-t : t part de 0 au début du clip) jusqu'à [v0]
(1080×1920), les entrées ffmpeg en plus (masques et bords en PNG, écrits dans out_dir) et rien d'autre : l'audio et les
sous-titres restent à render_clip. `apply_template()` fabrique une composition à partir d'un modèle ; `layer_extras()`
et `clean_points()` vérifient les champs ajoutés (zoom, follow_size, path, points) d'un calque reçu de l'éditeur.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import config

EFFECT_S = 0.3        # durée des effets d'entrée et de sortie
SLIDE_FRAC = 0.15     # glissé : 15 % de la hauteur
BORDER_PX = 6
MAX_TRACK_POINTS = 100  # au-delà, trajectoire simplifiée (graphe ffmpeg en argument : < 128 Ko)
ZOOM_MIN, ZOOM_MAX = 0.5, 4.0
FOLLOW_MIN, FOLLOW_MAX = 0.25, 4.0   # bornes du facteur de taille suivie
FOLLOW_FPS = 30                       # taille suivie : cadence du calque (zoompan numérote ses images)
PATH_MIN, PATH_MAX = 3, 200           # points d'une forme libre
SHAPES = ("rect", "round", "circle", "free")

TEMPLATES = [
    {"id": "plein", "label": "Plein cadre"},
    {"id": "facecam_haut", "label": "Tête en haut, jeu en bas"},
    {"id": "facecam_bas", "label": "Jeu en haut, tête en bas"},
    {"id": "incrustation", "label": "Tête en incrustation"},
    {"id": "duo", "label": "Deux personnes haut / bas"},
    {"id": "flou_centre", "label": "Fond flou, vidéo au centre"},
]


# --------------------------------------------------------------------------- modèles

def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _fit(aspect_px: float, ratio: float, cx: float = 0.5, cy: float = 0.5,
         bounds: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)) -> dict:
    """Plus grande zone de la source au rapport `aspect_px` (largeur/hauteur en pixels), centrée sur (cx, cy), dans
    `bounds` (x, y, w, h en parts). ratio = largeur/hauteur de la source."""
    bx, by, bw, bh = bounds
    a = aspect_px / ratio          # rapport largeur/hauteur en parts
    w, h = bw, bw / a
    if h > bh:
        h, w = bh, bh * a
    x = _clamp(cx - w / 2, bx, bx + bw - w)
    y = _clamp(cy - h / 2, by, by + bh - h)
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def _around(box: tuple[float, float, float, float], aspect_px: float, ratio: float, margin: float = 0.6) -> dict:
    """Zone autour d'une boîte (visage) agrandie de `margin`, au rapport voulu, gardée dans l'image."""
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    w, h = w * (1 + margin), h * (1 + margin)
    a = aspect_px / ratio
    if w / h < a:
        w = h * a
    else:
        h = w / a
    if w > 1:
        w, h = 1.0, 1.0 / a
    if h > 1:
        h, w = 1.0, a
    return {"x": round(_clamp(cx - w / 2, 0, 1 - w), 4), "y": round(_clamp(cy - h / 2, 0, 1 - h), 4),
            "w": round(w, 4), "h": round(h, 4)}


def _aspect(dst: dict) -> float:
    return (dst["w"] * config.OUT_W) / (dst["h"] * config.OUT_H)


def _layer(lid: str, name: str, src: dict, dst: dict, shape: str = "rect", border: bool = False) -> dict:
    return {"id": lid, "name": name, "src": src, "dst": dst, "shape": shape, "border": border,
            "border_color": "#ffffff", "track": None, "start": None, "end": None, "enter": "cut", "exit": "cut"}


def apply_template(name: str, ratio: float, faces: Optional[list] = None) -> dict:
    """Composition d'un modèle pour une source de rapport `ratio` (largeur/hauteur). `faces` : boîtes de visages
    [(x, y, w, h, …) en parts, valeurs suivantes ignorées], la plus grande sert à placer la tête."""
    ratio = ratio or 16 / 9
    face = max(faces, key=lambda f: f[2] * f[3]) if faces else None
    full = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}

    def head(dst: dict, default: tuple[float, float, float, float] = (0.72, 0.04, 0.26, 0.32)) -> dict:
        if face:
            return _around(tuple(face[:4]), _aspect(dst), ratio)
        x, y, w, h = default
        return _around((x, y, w / 1.6, h / 1.6), _aspect(dst), ratio)   # même zone que la boîte par défaut

    if name == "facecam_haut" or name == "facecam_bas":
        top = name == "facecam_haut"
        game_dst = {"x": 0.0, "y": 0.4 if top else 0.0, "w": 1.0, "h": 0.6}
        head_dst = {"x": 0.0, "y": 0.0 if top else 0.6, "w": 1.0, "h": 0.4}
        layers = [_layer("l1", "Jeu", _fit(_aspect(game_dst), ratio), game_dst),
                  _layer("l2", "Tête", head(head_dst), head_dst)]
        return {"template": name, "background": {"type": "color", "color": "#000000"}, "layers": layers}
    if name == "incrustation":
        head_dst = {"x": 0.06, "y": 0.07, "w": 0.34, "h": 0.19}
        layers = [_layer("l1", "Jeu", _fit(_aspect(full), ratio), dict(full)),
                  _layer("l2", "Tête", head(head_dst), head_dst, shape="circle", border=True)]
        return {"template": name, "background": {"type": "fill", "color": "#000000"}, "layers": layers}
    if name == "duo":
        top = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 0.5}
        bottom = {"x": 0.0, "y": 0.5, "w": 1.0, "h": 0.5}
        layers = [_layer("l1", "Gauche", _fit(_aspect(top), ratio, 0.25, 0.5, (0.0, 0.0, 0.5, 1.0)), top),
                  _layer("l2", "Droite", _fit(_aspect(bottom), ratio, 0.75, 0.5, (0.5, 0.0, 0.5, 1.0)), bottom)]
        return {"template": name, "background": {"type": "color", "color": "#000000"}, "layers": layers}
    if name == "flou_centre":
        h = 0.5625 / ratio
        dst = {"x": 0.0, "y": round((1 - h) / 2, 4), "w": 1.0, "h": round(h, 4)} if h <= 1 else \
              {"x": round((1 - ratio / 0.5625) / 2, 4), "y": 0.0, "w": round(ratio / 0.5625, 4), "h": 1.0}
        return {"template": name, "background": {"type": "blur", "color": "#000000"},
                "layers": [_layer("l1", "Image", dict(full), dst)]}
    # « plein » (et modèle inconnu)
    return {"template": "plein", "background": {"type": "fill", "color": "#000000"},
            "layers": [_layer("l1", "Image", _fit(_aspect(full), ratio), dict(full))]}


# --------------------------------------------------------------------------- rendu ffmpeg

def _even(v: float) -> int:
    return max(2, int(round(v / 2)) * 2)


def _color(c: str) -> str:
    c = (c or "#000000").strip()
    if c.startswith("#") and len(c) in (4, 7) and all(ch in "0123456789abcdefABCDEF" for ch in c[1:]):
        return "0x" + (c[1:] if len(c) == 7 else "".join(ch * 2 for ch in c[1:]))
    return "0x000000"


def _rgb(c: str) -> tuple[int, int, int]:
    h = _color(c)[2:]
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def free_path(layer: dict) -> Optional[list[tuple[float, float]]]:
    """Contour d'une forme libre (`path`, parts 0-1 de la boîte dst), ou None s'il est inutilisable (moins de 3 ou plus
    de 200 points, valeurs non numériques, surface quasi nulle) : la forme retombe alors sur « round »."""
    import math
    path = layer.get("path")
    if not isinstance(path, (list, tuple)) or not (PATH_MIN <= len(path) <= PATH_MAX):
        return None
    pts = []
    for p in path:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            return None
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        pts.append((_clamp(x, 0.0, 1.0), _clamp(y, 0.0, 1.0)))
    area = abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))) / 2
    return pts if area >= 0.002 else None


def shape_of(layer: dict) -> str:
    """Forme rendue : « free » sans contour valable devient « round » ; inconnue : « rect »."""
    shape = layer.get("shape") or "rect"
    if shape == "free":
        return "free" if free_path(layer) else "round"
    return shape if shape in SHAPES else "rect"


def clean_points(points) -> list[list[float]]:
    """Points de suivi reçus de l'éditeur : [t, cx, cy] ou [t, cx, cy, w, h] (parts bornées à 0-1, tailles ≥ 0,005),
    2 000 au plus ; les points illisibles sont ignorés."""
    import math
    out = []
    for p in (points or [])[:2000]:
        if not isinstance(p, (list, tuple)) or len(p) < 3:
            continue
        try:
            v = [float(x) for x in p[:5]]
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) for x in v):
            continue
        row = [v[0], _clamp(v[1], 0.0, 1.0), _clamp(v[2], 0.0, 1.0)]
        if len(v) == 5:
            row += [_clamp(v[3], 0.005, 1.0), _clamp(v[4], 0.005, 1.0)]
        out.append(row)
    return out


def layer_extras(layer: dict) -> dict:
    """Champs ajoutés d'un calque, vérifiés : {"shape", "zoom", "follow_size"} et "path" pour une forme libre valable
    (forme libre sans contour valable → « round »)."""
    out = {"shape": shape_of(layer), "zoom": round(zoom_of(layer), 3), "follow_size": bool(layer.get("follow_size"))}
    if out["shape"] == "free":
        out["path"] = [[round(x, 4), round(y, 4)] for x, y in free_path(layer)]
    return out


def _free_masks(w: int, h: int, path: list[tuple[float, float]]):
    """(masque, bord) d'une forme libre, en niveaux de gris, lissés : tracés 4× plus grands puis réduits. Le bord est
    la moitié intérieure d'un trait de 2 × BORDER_PX posé sur le contour (il reste dans le masque)."""
    from PIL import Image, ImageChops, ImageDraw
    ss = max(2, min(4, int(4000 / max(w, h))))
    W, H = w * ss, h * ss
    poly = [(x * (W - 1), y * (H - 1)) for x, y in path]
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    line = Image.new("L", (W, H), 0)
    ImageDraw.Draw(line).line(poly + poly[:1], fill=255, width=2 * BORDER_PX * ss, joint="curve")
    small = mask.resize((w, h), Image.LANCZOS)
    ring = ImageChops.multiply(line, mask).resize((w, h), Image.LANCZOS)
    return small, ImageChops.darker(ring, small)


def _mask_png(path: Path, w: int, h: int, shape: str, free: Optional[list] = None) -> None:
    from PIL import Image, ImageDraw
    if shape == "free" and free:
        _free_masks(w, h, free)[0].save(path)
        return
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    if shape == "circle":
        d.ellipse([0, 0, w - 1, h - 1], fill=255)
    else:
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=max(2, int(min(w, h) * 0.08)), fill=255)
    img.save(path)


def _ring_png(path: Path, w: int, h: int, shape: str, color: str, free: Optional[list] = None) -> None:
    from PIL import Image, ImageDraw
    rgb = _rgb(color)
    if shape == "free" and free:
        ring = _free_masks(w, h, free)[1]
        img = Image.new("RGBA", (w, h), rgb + (0,))
        img.putalpha(ring)
        img.save(path)
        return
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    box = [0, 0, w - 1, h - 1]   # Pillow trace le trait vers l'intérieur : il couvre le bord du masque
    if shape == "circle":
        d.ellipse(box, outline=rgb + (255,), width=BORDER_PX)
    elif shape == "round":
        d.rounded_rectangle(box, radius=max(2, int(min(w, h) * 0.08)), outline=rgb + (255,), width=BORDER_PX)
    else:
        d.rectangle(box, outline=rgb + (255,), width=BORDER_PX)
    img.save(path)


def _simplify(pts: list[tuple], tol: float) -> list[tuple]:
    """Points (t, a, b) dont l'interpolation linéaire en t reste à moins de `tol` (sur a et b) de tous les points."""
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        t0, t1 = pts[i][0], pts[j][0]
        worst, wk = -1.0, -1
        for k in range(i + 1, j):
            f = (pts[k][0] - t0) / (t1 - t0) if t1 > t0 else 0.0
            e = max(abs(pts[i][c] + (pts[j][c] - pts[i][c]) * f - pts[k][c]) for c in range(1, len(pts[k])))
            if e > worst:
                worst, wk = e, k
        if worst > tol:
            keep.add(wk)
            stack += [(i, wk), (wk, j)]
    return [pts[k] for k in sorted(keep)]


def _limit(pts: list[tuple], max_n: int = MAX_TRACK_POINTS) -> list[tuple]:
    """Trajectoire simplifiée (tolérance 0,5 px doublée jusqu'à tenir en `max_n` points)."""
    pts = sorted(pts)
    tol = 0.5
    while len(pts) > max_n:
        pts = _simplify(pts, tol)
        tol *= 2
    return pts


def _piecewise(points: list[tuple[float, float]], var: str = "t") -> str:
    """Expression ffmpeg (variable `var`, t par défaut) qui interpole linéairement des (t, valeur) ; constante avant et
    après."""
    pts = sorted(points)
    if len(pts) > MAX_TRACK_POINTS:
        pts = _limit(pts)
    if len(pts) == 1:
        return f"{pts[0][1]:.1f}"
    expr = f"{pts[-1][1]:.1f}"
    for (t0, v0), (t1, v1) in reversed(list(zip(pts, pts[1:]))):
        if t1 - t0 <= 1e-6:
            continue
        seg = f"{v0:.1f}+({v1 - v0:.1f})*({var}-{t0:.3f})/{t1 - t0:.3f}"
        expr = f"if(lt({var}\\,{t1:.3f})\\,{seg}\\,{expr})"
    return f"if(lt({var}\\,{pts[0][0]:.3f})\\,{pts[0][1]:.1f}\\,{expr})"


def _interp(pts: list, t: float, c: int) -> float:
    """Valeur c d'une liste de points [t, …] triés, interpolée linéairement en t (constante hors des bornes)."""
    if t <= pts[0][0]:
        return float(pts[0][c])
    for p, q in zip(pts, pts[1:]):
        if t <= q[0]:
            f = (t - p[0]) / (q[0] - p[0]) if q[0] > p[0] else 1.0
            return float(p[c]) + (float(q[c]) - float(p[c])) * f
    return float(pts[-1][c])


def zoom_of(layer: dict) -> float:
    try:
        z = float(layer.get("zoom") or 1.0)
    except (TypeError, ValueError):
        return 1.0
    return _clamp(z, ZOOM_MIN, ZOOM_MAX) if z == z else 1.0


def _points(layer: dict) -> list[list[float]]:
    """Points de suivi valables, triés : [t, cx, cy] ou [t, cx, cy, w, h]."""
    track = layer.get("track") or {}
    out = []
    for p in track.get("points") or []:
        try:
            out.append([float(v) for v in p[:5]])
        except (TypeError, ValueError):
            continue
    return sorted((p for p in out if len(p) >= 3), key=lambda p: p[0])


def follow_scale(layer: dict, t_abs: float) -> float:
    """Facteur de taille suivie à l'instant absolu t : √(w·h(t) / w·h(t_ref)), t_ref = track.t (l'image où la zone src a
    été tracée), w et h des points interpolés linéairement ; 1 sans `follow_size` ou sans tailles dans les points."""
    if not layer.get("follow_size"):
        return 1.0
    pts = [p for p in _points(layer) if len(p) >= 5 and p[3] > 0 and p[4] > 0]
    if not pts:
        return 1.0
    tref = (layer.get("track") or {}).get("t")
    tref = pts[0][0] if tref is None else float(tref)
    ref = _interp(pts, tref, 3) * _interp(pts, tref, 4)
    cur = _interp(pts, t_abs, 3) * _interp(pts, t_abs, 4)
    return _clamp((cur / ref) ** 0.5, FOLLOW_MIN, FOLLOW_MAX) if ref > 0 else 1.0


def taken_area(layer: dict, src_w: int, src_h: int, dst_aspect: float, t_abs: Optional[float] = None) -> tuple:
    """Zone prise dans la source (pixels : x, y, w, h) pour un calque à l'instant absolu `t_abs`. C'est le calcul que
    l'aperçu du navigateur refait :
      1. zone src (parts × taille de la source), réduite au rapport largeur/hauteur de la place dst (« cover » : on
         garde la plus grande zone centrée de ce rapport) ;
      2. divisée par le zoom (> 1 : plus petite, on grossit ; < 1 : plus grande) et multipliée par le facteur de taille
         suivie (follow_size) ;
      3. ramenée dans l'image si elle déborde (réduite d'un bloc, rapport gardé) ;
      4. centrée sur le point suivi à t (interpolé) ou sur le centre de src, puis poussée dans l'image."""
    s = layer["src"]
    cw, ch = max(1.0, s["w"] * src_w), max(1.0, s["h"] * src_h)
    if cw / ch > dst_aspect:
        cw = ch * dst_aspect
    else:
        ch = cw / dst_aspect
    k = (follow_scale(layer, t_abs) if t_abs is not None else 1.0) / zoom_of(layer)
    aw, ah = cw * k, ch * k
    if aw > src_w:
        aw, ah = src_w, ah * src_w / aw
    if ah > src_h:
        aw, ah = aw * src_h / ah, src_h
    pts = _points(layer)
    if pts and t_abs is not None:
        cx, cy = _interp(pts, t_abs, 1) * src_w, _interp(pts, t_abs, 2) * src_h
    elif pts:
        cx, cy = pts[0][1] * src_w, pts[0][2] * src_h
    else:
        cx, cy = (s["x"] + s["w"] / 2) * src_w, (s["y"] + s["h"] / 2) * src_h
    return _clamp(cx - aw / 2, 0, src_w - aw), _clamp(cy - ah / 2, 0, src_h - ah), aw, ah


def _even_in(v: float, full: int) -> int:
    return min(_even(v), full - full % 2)


def _crop(layer: dict, src_w: int, src_h: int, clip_start: float, dur: float, dst_aspect: float,
          dw: int, dh: int) -> str:
    """Filtres ffmpeg qui prennent la zone du calque et la mettent à la taille de sa place (dw × dh).
    - Taille fixe (cas général, zoom compris) : crop dont x et y suivent le centre (expressions par morceaux de t), puis
      mise à l'échelle.
    - Taille suivie (follow_size + points avec w, h) : le crop d'ffmpeg a une taille fixe ; on prend donc une fenêtre
      fixe (la plus grande zone du moment) centrée sur l'élément, puis zoompan y prend à chaque image la zone du moment
      (zoom = fenêtre / zone, position de la zone dans la fenêtre) et la met à dw × dh. zoompan numérote ses images à
      sa propre cadence : la source passe d'abord à 30 images/s (fps=30), même horloge que le reste du graphe."""
    pts = _points(layer)
    sized = bool(layer.get("follow_size")) and any(len(p) >= 5 for p in pts)
    fit = f"scale={dw}:{dh}:force_original_aspect_ratio=increase,crop={dw}:{dh}"
    if not pts:
        x, y, w, h = taken_area(layer, src_w, src_h, dst_aspect)
        cw, ch = _even_in(w, src_w), _even_in(h, src_h)
        return f"crop={cw}:{ch}:{int(_clamp(round(x), 0, src_w - cw))}:{int(_clamp(round(y), 0, src_h - ch))},{fit}"
    if not sized:
        rel = [(p[0] - clip_start, p[1] * src_w, p[2] * src_h) for p in pts]
        if len(rel) > MAX_TRACK_POINTS:
            rel = _limit(rel)
        cx = _piecewise([(t, v) for t, v, _ in rel])
        cy = _piecewise([(t, v) for t, _, v in rel])
        _, _, w, h = taken_area(layer, src_w, src_h, dst_aspect)
        return (f"crop={_even_in(w, src_w)}:{_even_in(h, src_h)}:clip({cx}-ow/2\\,0\\,iw-ow):"
                f"clip({cy}-oh/2\\,0\\,ih-oh),{fit}")
    # Taille suivie. Zones du moment aux instants des points (et aux bornes du clip).
    times = sorted({0.0, dur, *(min(max(p[0] - clip_start, 0.0), dur) for p in pts)})
    areas = [(t, *taken_area(layer, src_w, src_h, dst_aspect, clip_start + t)) for t in times]
    wm = _even_in(max(a[3] for a in areas), src_w)
    hm = _even_in(max(a[4] for a in areas), src_h)
    rows = []
    for t, x, y, w, h in areas:
        cx, cy = x + w / 2, y + h / 2
        bx, by = _clamp(cx - wm / 2, 0, src_w - wm), _clamp(cy - hm / 2, 0, src_h - hm)
        rows.append((t, bx, by, w, x - bx, y - by))
    rows = _limit(rows, max(2, MAX_TRACK_POINTS // 2))
    bxe = _piecewise([(r[0], r[1]) for r in rows])
    bye = _piecewise([(r[0], r[2]) for r in rows])
    zoom = f"{wm}/max(1\\,{_piecewise([(r[0], r[3]) for r in rows], 'it')})"
    axe = _piecewise([(r[0], r[4]) for r in rows], "it")
    aye = _piecewise([(r[0], r[5]) for r in rows], "it")
    return (f"fps={FOLLOW_FPS},crop={wm}:{hm}:{bxe}:{bye},format=rgba,"
            f"zoompan=z={zoom}:x={axe}:y={aye}:d=1:s={dw}x{dh}:fps={FOLLOW_FPS}")


def _window(layer: dict, dur: float) -> tuple[float, float]:
    a = layer.get("start")
    b = layer.get("end")
    a = 0.0 if a is None else _clamp(float(a), 0.0, dur)
    b = dur if b is None else _clamp(float(b), 0.0, dur)
    return (a, b) if b > a else (0.0, dur)


def build(composition: dict, src_w: int, src_h: int, clip_start: float, dur: float, out_dir: Path,
          first_input: int = 1) -> tuple[list[str], str]:
    """(entrées ffmpeg en plus, graphe [0:v] → [v0]) d'une composition. Les PNG des masques et des bords sont écrits
    dans out_dir et nommés en relatif : ffmpeg doit tourner avec cwd=out_dir. `first_input` = numéro de la première
    entrée en plus (1 : la source est l'entrée 0)."""
    W, H = config.OUT_W, config.OUT_H
    out_dir.mkdir(parents=True, exist_ok=True)
    layers = [l for l in (composition.get("layers") or []) if l.get("src") and l.get("dst")][:8]
    bg = composition.get("background") or {}
    inputs: list[str] = []
    chains: list[str] = []
    n_in = first_input
    split_n = len(layers) + 1
    labels = [f"s{i}" for i in range(split_n)]
    chains.append(f"[0:v]split={split_n}" + "".join(f"[{l}]" for l in labels))
    kind = bg.get("type") or "blur"
    if kind == "color":
        chains.append(f"[{labels[0]}]scale={W}:{H},setsar=1,drawbox=x=0:y=0:w=iw:h=ih:color={_color(bg.get('color'))}@1:t=fill[bg]")
    elif kind == "fill":
        chains.append(f"[{labels[0]}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[bg]")
    else:
        chains.append(f"[{labels[0]}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                      f"boxblur=28:2,eq=brightness=-0.07,setsar=1[bg]")
    cur = "bg"
    for i, layer in enumerate(layers, start=1):
        d = layer["dst"]
        dw = min(_even(d["w"] * W), W)
        dh = min(_even(d["h"] * H), H)
        dx = int(round(_clamp(d["x"], 0, 1) * W))
        dy = int(round(_clamp(d["y"], 0, 1) * H))
        a, b = _window(layer, dur)
        shape = shape_of(layer)
        free = free_path(layer) if shape == "free" else None
        tag = f"L{i}"
        chain = f"[{labels[i]}]{_crop(layer, src_w, src_h, clip_start, dur, dw / dh, dw, dh)},setsar=1,format=rgba"
        if shape in ("round", "circle", "free"):
            mask = f"mask-{i}.png"
            _mask_png(out_dir / mask, dw, dh, shape, free)
            inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", mask]
            chains.append(f"[{n_in}:v]format=gray,setsar=1[{tag}m]")
            chain += f"[{tag}c];[{tag}c][{tag}m]alphamerge"
            n_in += 1
        if layer.get("border"):
            ring = f"ring-{i}.png"
            _ring_png(out_dir / ring, dw, dh, shape, layer.get("border_color") or "#ffffff", free)
            inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", ring]
            chains.append(f"[{n_in}:v]format=rgba,setsar=1[{tag}r]")
            chain += f"[{tag}b];[{tag}b][{tag}r]overlay=0:0:format=auto"
            n_in += 1
        enter, exit_ = layer.get("enter") or "cut", layer.get("exit") or "cut"
        e = EFFECT_S
        fades = []
        if enter == "fade":
            fades.append(f"fade=t=in:st={a:.3f}:d={e}:alpha=1")
        if exit_ == "fade":
            fades.append(f"fade=t=out:st={max(a, b - e):.3f}:d={e}:alpha=1")
        if fades:
            chain += "," + ",".join(fades)
        pop_in, pop_out = enter == "pop", exit_ == "pop"
        if pop_in or pop_out:
            # Échelle : 0,6 → 1,08 → 1 sur 0,3 s à l'entrée ; 1 → 0,6 sur 0,2 s à la sortie.
            k_in = (f"if(lt(t-{a:.3f}\\,{e * 0.65:.3f})\\,0.6+0.48*(t-{a:.3f})/{e * 0.65:.3f}\\,"
                    f"if(lt(t-{a:.3f}\\,{e:.3f})\\,1.08-0.08*(t-{a:.3f}-{e * 0.65:.3f})/{e * 0.35:.3f}\\,1))") if pop_in else "1"
            k_out = f"if(gt(t\\,{b - 0.2:.3f})\\,max(0.6\\,1-0.4*(t-{b - 0.2:.3f})/0.2)\\,1)" if pop_out else "1"
            k = f"({k_in})*({k_out})"
            chain += (f",scale=w='max(2\\,trunc({dw}*{k}/2)*2)':h='max(2\\,trunc({dh}*{k}/2)*2)':eval=frame")
            xexpr = f"{dx + dw / 2:.1f}-overlay_w/2"
            yexpr = f"{dy + dh / 2:.1f}-overlay_h/2"
        else:
            xexpr, yexpr = f"{dx}", f"{dy}"
        slide = []
        if enter == "slide":
            slide.append(f"{SLIDE_FRAC * H:.0f}*(1-min(1\\,max(0\\,(t-{a:.3f})/{e})))")
        if exit_ == "slide":
            slide.append(f"{SLIDE_FRAC * H:.0f}*min(1\\,max(0\\,(t-{b - e:.3f})/{e}))")
        if slide:
            yexpr = f"{yexpr}+" + "+".join(slide)
        chains.append(chain + f"[{tag}]")
        out = f"o{i}"
        chains.append(f"[{cur}][{tag}]overlay=x='{xexpr}':y='{yexpr}':eval=frame:format=auto:"
                      f"enable='between(t\\,{a:.3f}\\,{b:.3f})'[{out}]")
        cur = out
    chains.append(f"[{cur}]format=yuv420p,setsar=1[v0]")
    return inputs, ";".join(chains)
