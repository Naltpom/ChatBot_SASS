"""Mise en page par calques d'un clip vertical (« compose ») : un fond, puis des zones de la vidéo empilées.

Format (champ `composition` d'un clip dont `layout` vaut « compose ») :
    {"template": str,
     "background": {"type": "blur"|"fill"|"color", "color": "#000000"},
     "layers": [ {"id", "name",
                  "src": {x, y, w, h},   # zone de la source (coin haut-gauche + taille, parts 0-1) ; suivi : la boîte à track.t
                  "dst": {x, y, w, h},   # place sur l'image verticale 1080×1920 (parts 0-1)
                  "shape": "rect"|"round"|"circle", "border": bool, "border_color": "#ffffff",
                  "track": None | {"t": abs, "points": [[t_abs, cx, cy], …]},   # centres suivis (parts), taille src fixe
                  "start": rel|None, "end": rel|None,                           # fenêtre d'affichage (s depuis le début du clip)
                  "enter": "cut"|"fade"|"slide"|"pop", "exit": idem}, …]}
L'ordre des calques est l'ordre d'empilement (premier = dessous). Les sous-titres et l'accroche sont ajoutés au-dessus
par render.render_clip.

`build()` rend le graphe ffmpeg de [0:v] (la source, lue avec -ss/-t : t part de 0 au début du clip) jusqu'à [v0]
(1080×1920), les entrées ffmpeg en plus (masques et bords en PNG, écrits dans out_dir) et rien d'autre : l'audio et les
sous-titres restent à render_clip. `apply_template()` fabrique une composition à partir d'un modèle.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import config

EFFECT_S = 0.3        # durée des effets d'entrée et de sortie
SLIDE_FRAC = 0.15     # glissé : 15 % de la hauteur
BORDER_PX = 6
MAX_TRACK_POINTS = 60  # au-delà, points espacés (l'expression de crop reste courte)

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
    [(x, y, w, h) en parts], la plus grande sert à placer la tête."""
    ratio = ratio or 16 / 9
    face = max(faces, key=lambda f: f[2] * f[3]) if faces else None
    full = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}

    def head(dst: dict, default: tuple[float, float, float, float] = (0.72, 0.04, 0.26, 0.32)) -> dict:
        if face:
            return _around(tuple(face), _aspect(dst), ratio)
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


def _mask_png(path: Path, w: int, h: int, shape: str) -> None:
    from PIL import Image, ImageDraw
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    if shape == "circle":
        d.ellipse([0, 0, w - 1, h - 1], fill=255)
    else:
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=max(2, int(min(w, h) * 0.08)), fill=255)
    img.save(path)


def _ring_png(path: Path, w: int, h: int, shape: str, color: str) -> None:
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rgb = _rgb(color)
    box = [0, 0, w - 1, h - 1]   # Pillow trace le trait vers l'intérieur : il couvre le bord du masque
    if shape == "circle":
        d.ellipse(box, outline=rgb + (255,), width=BORDER_PX)
    elif shape == "round":
        d.rounded_rectangle(box, radius=max(2, int(min(w, h) * 0.08)), outline=rgb + (255,), width=BORDER_PX)
    else:
        d.rectangle(box, outline=rgb + (255,), width=BORDER_PX)
    img.save(path)


def _piecewise(points: list[tuple[float, float]]) -> str:
    """Expression ffmpeg (variable t) qui interpole linéairement des (t, valeur) ; constante avant et après."""
    pts = sorted(points)
    if len(pts) > MAX_TRACK_POINTS:
        step = len(pts) / MAX_TRACK_POINTS
        pts = [pts[int(i * step)] for i in range(MAX_TRACK_POINTS)] + [pts[-1]]
    if len(pts) == 1:
        return f"{pts[0][1]:.1f}"
    expr = f"{pts[-1][1]:.1f}"
    for (t0, v0), (t1, v1) in reversed(list(zip(pts, pts[1:]))):
        if t1 - t0 <= 1e-6:
            continue
        seg = f"{v0:.1f}+({v1 - v0:.1f})*(t-{t0:.3f})/{t1 - t0:.3f}"
        expr = f"if(lt(t\\,{t1:.3f})\\,{seg}\\,{expr})"
    return f"if(lt(t\\,{pts[0][0]:.3f})\\,{pts[0][1]:.1f}\\,{expr})"


def _crop(layer: dict, src_w: int, src_h: int, clip_start: float) -> str:
    s = layer["src"]
    cw = min(_even(s["w"] * src_w), src_w - src_w % 2)
    ch = min(_even(s["h"] * src_h), src_h - src_h % 2)
    track = layer.get("track") or {}
    pts = track.get("points") or []
    if len(pts) >= 1:
        def px(c: float, size: int, full: int) -> float:
            return _clamp(c * full - size / 2, 0, full - size)
        xs = [(p[0] - clip_start, px(p[1], cw, src_w)) for p in pts]
        ys = [(p[0] - clip_start, px(p[2], ch, src_h)) for p in pts]
        return f"crop={cw}:{ch}:{_piecewise(xs)}:{_piecewise(ys)}"
    x = int(_clamp(s["x"] * src_w, 0, src_w - cw))
    y = int(_clamp(s["y"] * src_h, 0, src_h - ch))
    return f"crop={cw}:{ch}:{x}:{y}"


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
        shape = layer.get("shape") or "rect"
        tag = f"L{i}"
        chain = (f"[{labels[i]}]{_crop(layer, src_w, src_h, clip_start)},"
                 f"scale={dw}:{dh}:force_original_aspect_ratio=increase,crop={dw}:{dh},setsar=1,format=rgba")
        if shape in ("round", "circle"):
            mask = f"mask-{i}.png"
            _mask_png(out_dir / mask, dw, dh, shape)
            inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", mask]
            chains.append(f"[{n_in}:v]format=gray,setsar=1[{tag}m]")
            chain += f"[{tag}c];[{tag}c][{tag}m]alphamerge"
            n_in += 1
        if layer.get("border"):
            ring = f"ring-{i}.png"
            _ring_png(out_dir / ring, dw, dh, shape, layer.get("border_color") or "#ffffff")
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
