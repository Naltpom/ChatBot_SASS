"""Montage proposé par l'IA pour un moment : Claude regarde quelques images du moment (avec les visages repérés par OpenCV et
la transcription) et rend une mise en page par calques (modèle, zones prises dans la vidéo, placement sur l'image verticale,
ordre, éléments à suivre et quand les montrer, effets). Ses boîtes sont recalées ensuite : la zone du calque qui
montre une personne (visage d'au moins reframe.NOSE_MIN_SHARE de la zone, un seul calque par visage) centrée sur son
nez, un élément suivi par le traqueur (reframe.track_object, calé sur le nez s'il suit cette personne).

Le format rendu est celui de compose.py (champ `composition` d'un clip, `layout` = « compose »), plus l'auto-critique
de Claude : `score` (0-100 ou None) et `advice` (conseils en français), lus par kpis.montage_score.
"""
from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path
from typing import Optional

from . import kpis, reframe
from .analyze import AnalyzeError

SHAPES = ["rect", "round", "circle"]
EFFECTS = ["cut", "fade", "slide", "pop"]
BACKGROUNDS = ["blur", "fill", "color"]

BOX = {"type": "object", "properties": {k: {"type": "number"} for k in ("x", "y", "w", "h")},
       "required": ["x", "y", "w", "h"], "additionalProperties": False}

SCHEMA = {
    "type": "object",
    "properties": {
        "template": {"type": "string", "description": "Id du modèle le plus proche, ou « custom »."},
        "reason": {"type": "string", "description": "Pourquoi ce montage, en une phrase."},
        "background": {"type": "string", "enum": BACKGROUNDS},
        "layers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "src": BOX, "dst": BOX,
                    "shape": {"type": "string", "enum": SHAPES},
                    "border": {"type": "boolean"},
                    "track": {"type": "boolean", "description": "Vrai si l'élément bouge et doit être suivi."},
                    "track_t": {"type": "number", "description": "Instant (s, depuis le début du moment) de l'image où la zone src est juste."},
                    "start": {"type": "number", "description": "Apparition (s depuis le début du moment) ; -1 = dès le début."},
                    "end": {"type": "number", "description": "Disparition (s) ; -1 = jusqu'à la fin."},
                    "enter": {"type": "string", "enum": EFFECTS},
                    "exit": {"type": "string", "enum": EFFECTS},
                },
                "required": ["name", "src", "dst", "shape", "border", "track", "track_t", "start", "end", "enter", "exit"],
                "additionalProperties": False,
            },
        },
        "score": {"type": "integer", "description": "Auto-critique 0-100 de ce montage (lisibilité, zones sûres, visage, rythme)."},
        "advice": {"type": "array", "items": {"type": "string"},
                   "description": "1 à 3 conseils concrets en français pour améliorer ce montage (vide s'il est bon)."},
    },
    "required": ["template", "reason", "background", "layers", "score", "advice"],
    "additionalProperties": False,
}

SYSTEM = """Tu es monteur de vidéos verticales (TikTok, Reels, Shorts, 1080×1920) à partir de vidéos horizontales.
Pour le moment donné, compose l'image verticale en calques : un fond, puis des zones prises dans la vidéo source et posées
sur l'image verticale. Les coordonnées sont des parts (0 à 1) : `src` dans l'image source (coin haut-gauche x, y, largeur w,
hauteur h), `dst` dans l'image verticale. L'ordre de la liste est l'ordre d'empilement (le premier est dessous).

Règles :
- Garde ce qui compte : la personne qui parle (souvent une facecam dans un coin pour un stream), l'action principale (jeu,
  écran, objet montré), un élément qui traverse l'image s'il est important (le suivre : track = true, avec l'instant où sa
  zone src est juste, et le montrer seulement pendant son passage avec un effet d'entrée et de sortie).
- Une zone src a le même rapport largeur / hauteur (en pixels) que sa zone dst : rien n'est déformé ni rogné par surprise.
- Les sous-titres occupent la bande {sub_band} de la hauteur de l'image verticale : n'y mets rien d'important, surtout pas
  un visage.
- 1 à 4 calques. Une personne seule face caméra sans rien d'autre : le modèle « plein » (une zone 9:16 sur elle) suffit.
- Utilise de préférence un modèle donné ; « custom » seulement si aucun ne convient.
- Zones des applis : à droite (au-delà de 87 % de la largeur, entre 35 % et 90 % de la hauteur) les boutons de TikTok,
  Reels et Shorts ; en bas (au-delà de 80 % de la hauteur) la légende et le pseudo. Un visage n'y va jamais.
- Un visage doit rester lisible sur un téléphone : une tête en incrustation occupe au moins un quart de la largeur.

Auto-critique : `score` (0-100, honnête : 50 = correct, 80 = soigné) juge ton montage (l'essentiel visible dès la
1re seconde, visage lisible, rien d'important sous les sous-titres ni sous les boutons, pas de calque inutile) ;
`advice` : 1 à 3 conseils concrets en français pour le rendre meilleur (liste vide si rien à reprendre)."""


def _pct(v: float) -> str:
    return f"{round(v * 100)} %"


def system_prompt(sub_bottom: float) -> str:
    """Consigne de Claude avec la bande des sous-titres du moment (sub_bottom − kpis.SUB_BAND à sub_bottom)."""
    return SYSTEM.replace("{sub_band}", f"entre {_pct(sub_bottom - kpis.SUB_BAND)} et {_pct(sub_bottom)}")


def frames(video: Path, start: float, end: float, n: int = 5) -> list[tuple[float, bytes]]:
    """n images JPEG (640 px de large) réparties dans le moment : [(instant absolu, octets)]."""
    out = []
    dur = max(end - start, 0.5)
    for i in range(n):
        t = start + dur * (i + 0.5) / n
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=640:-2", "-q:v", "5", "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True)
        if r.returncode == 0 and r.stdout:
            out.append((round(t, 2), r.stdout))
    return out


def faces(images: list[tuple[float, bytes]]) -> list[tuple[float, list[list[float]]]]:
    """Visages de chaque image : [(instant, [[x, y, w, h, x du nez, y du nez], …])] en parts de l'image ; détecteur de
    reframe (YuNet, sinon Haar)."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return []
    detector = reframe.Faces()
    out = []
    for t, jpg in images:
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        h, w = img.shape[:2]
        out.append((t, [[round(x / w, 3), round(y / h, 3), round(fw / w, 3), round(fh / h, 3), round(nx / w, 3), round(ny / h, 3)]
                        for x, y, fw, fh, _, nx, ny in detector.detect(img, min_size=24)]))
    return out


def _clamp_box(b: dict) -> dict:
    x, y = min(max(float(b["x"]), 0.0), 0.98), min(max(float(b["y"]), 0.0), 0.98)
    w, h = min(max(float(b["w"]), 0.02), 1 - x), min(max(float(b["h"]), 0.02), 1 - y)
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


HEAD_NAMES = ("tête", "tete", "visage", "face", "cam", "personne", "streamer")


def _is_head(name: str) -> bool:
    return any(k in name.lower() for k in HEAD_NAMES)


def _taken(src: dict, dst: dict, ratio: float) -> dict:
    """Zone src réduite au rapport de dst autour de son centre (compose.taken_area, en parts de la source)."""
    aspect = (dst["w"] * 1080) / max(dst["h"] * 1920, 1) / ratio   # largeur / hauteur en parts de la source
    w, h = src["w"], src["h"]
    if w / h > aspect:
        w = h * aspect
    else:
        h = w / aspect
    return {"x": src["x"] + (src["w"] - w) / 2, "y": src["y"] + (src["h"] - h) / 2, "w": w, "h": h}


def _boxes(face_boxes: list[list[float]]) -> list[tuple]:
    """Visages (x, y, w, h, x du nez, y du nez) ; une boîte sans nez prend la place moyenne de celui de Haar."""
    hx, hy = reframe.Faces.HAAR_NOSE
    return [tuple(b[:6]) if len(b) >= 6 else (*b[:4], b[0] + b[2] * hx, b[1] + b[3] * hy) for b in face_boxes]


def _person(src: dict, dst: dict, face_boxes: list[list[float]], ratio: float, head: bool
            ) -> Optional[tuple[tuple[float, float, float, float, float, float], float]]:
    """Visage de la personne que montre le calque et sa part de la zone prise : ((x, y, w, h, x du nez, y du nez) en
    parts, médiane des images où on la voit, part). Visage d'au moins reframe.NOSE_MIN_SHARE de la zone prise et nez
    dans cette zone ; pour un calque de tête seulement, à 0,1 près si aucun nez n'y est (zone de Claude approximative) :
    un jeu ou un objet à côté d'une facecam ne la montre pas. Parmi ces visages, celui dont le nez est le plus proche
    du centre de la zone, pour qu'en duo chacun garde sa personne. None sinon."""
    boxes = _boxes(face_boxes)
    zone = _taken(src, dst, ratio)
    area = zone["w"] * zone["h"]
    big = [b for b in boxes if b[2] * b[3] >= reframe.NOSE_MIN_SHARE * area]

    def within(b: tuple, m: float) -> bool:
        return zone["x"] - m < b[4] < zone["x"] + zone["w"] + m and zone["y"] - m < b[5] < zone["y"] + zone["h"] + m

    inside = [b for b in big if within(b, 0.0)] or ([b for b in big if within(b, 0.1)] if head else [])
    if not inside:
        return None
    cx, cy = zone["x"] + zone["w"] / 2, zone["y"] + zone["h"] / 2
    main = min(inside, key=lambda b: (b[4] - cx) ** 2 + (b[5] - cy) ** 2)
    same = [b for b in inside if _same_face(b, main)]
    face = tuple(sorted(b[k] for b in same)[len(same) // 2] for k in range(6))
    return face, face[2] * face[3] / area


def _same_face(a: tuple, b: tuple) -> bool:
    return abs(a[4] - b[4]) <= 0.6 * max(a[2], b[2]) and abs(a[5] - b[5]) <= 0.6 * max(a[3], b[3])


def _seen_noses(face: tuple, face_list: list, t0: float) -> list[float]:
    """x du nez de la personne de `face`, vue sur l'image la plus proche de l'instant t0, sur chaque image du moment où
    on la retrouve : de proche en proche, le visage de taille voisine dont le nez est le plus près du précédent."""
    seed_t = min(face_list, key=lambda e: abs(e[0] - t0))[0]
    out = [face[4]]
    for side in (sorted((e for e in face_list if e[0] > seed_t), key=lambda e: e[0]),
                 sorted((e for e in face_list if e[0] < seed_t), key=lambda e: -e[0])):
        prev = face
        for _, bs in side:
            near = [b for b in _boxes(bs) if 0.6 < b[3] / max(prev[3], 1e-6) < 1.65]
            if near:
                prev = min(near, key=lambda b: (b[4] - prev[4]) ** 2 + (b[5] - prev[5]) ** 2)
                out.append(prev[4])
    return out


def _frame_on(face: tuple, src: dict, dst: dict, ratio: float, noses: Optional[list[float]] = None) -> dict:
    """Zone src au rapport de dst, centrée horizontalement sur le nez, visage aux deux cinquièmes de la hauteur avec une
    marge au-dessus de la tête. Taille de la zone prise (_taken), agrandie à la tête et aux épaules si elle ne tient pas
    le visage ; tête en incrustation (place dst de moins de 0,6 de large) : 4 hauteurs de visage au plus, pour qu'il
    reste lisible. Si le bord de la source décentrerait le nez de plus de 5 % de la zone (facecam dans un coin) : zone
    réduite autour du nez jusqu'à le centrer, 1,8 hauteur de visage au moins. `noses` : x du nez sur les images où la
    personne d'un calque suivi apparaît ; la réduction se mesure sur le plus éloigné du bord, pour qu'une personne qui
    quitte le bord ne garde pas une zone réduite."""
    fx, fy, fw, fh, nx, _ = face
    aspect = (dst["w"] * 1080) / max(dst["h"] * 1920, 1) / ratio
    zone = _taken(src, dst, ratio)
    w, h = zone["w"], zone["h"]
    if h < fh * 1.8:
        h = min(fh * 2.6, 1.0)
        w = h * aspect
    if dst["w"] < 0.6 and h > 4 * fh:
        h = 4 * fh
        w = h * aspect
    if w > 1:
        w, h = 1.0, 1.0 / aspect
    if h > 1:
        w, h = aspect, 1.0
    fit = max(2 * min(x, 1 - x) for x in (noses or [nx]))
    if (w - fit) / 2 > 0.05 * w:
        h = min(h, max(fit / aspect, 1.8 * fh))
        w = h * aspect
    x = min(max(nx - w / 2, 0.0), 1 - w)
    y = min(max(min(fy + fh / 2 - 0.4 * h, fy - 0.3 * fh), 0.0), 1 - h)
    return _clamp_box({"x": x, "y": y, "w": w, "h": h})


def propose(api_key: str, model: str, effort: str, source: dict, clip: dict, transcript: str,
            images: list[tuple[float, bytes]], face_list: list, ratio: float, templates: list[dict],
            instructions: str = "", sub_bottom: float = kpis.DEFAULT_PLACE["sub_bottom"], context: str = ""
            ) -> tuple[dict, dict]:
    """Appelle Claude ; rend (montage brut validé, usage). `instructions` : souhait de l'utilisateur, prioritaire ;
    `context` : contenu affiché repéré dans la vidéo et suivi décidé pour ce moment (réglages choisis par l'IA)."""
    import anthropic
    from .costs import usage_of

    content: list = []
    for (t, jpg), (_, fb) in zip(images, face_list or [(None, [])] * len(images)):
        content.append({"type": "text", "text": f"Image à {t - clip['start']:.1f} s du début du moment. Visages détectés "
                                                "([x, y, w, h, x du nez, y du nez] en parts) : " + (json.dumps(fb) if fb else "aucun")})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(jpg).decode()}})
    content.append({"type": "text", "text": "\n".join([
        f"Vidéo : {source.get('title') or '?'} ({source.get('channel') or '?'}). Rapport de la source (largeur/hauteur) : {ratio:.3f}.",
        f"Moment : {clip['end'] - clip['start']:.1f} s. Titre : {clip.get('title') or ''}.",
        "Modèles : " + "; ".join(f"{t['id']} = {t['label']}" for t in templates) + ".",
        "Ce qui est dit : " + (transcript[:2500] or "(rien)"),
        *([context] if context else []),
        *([f"Consigne de l'utilisateur (prioritaire, à suivre si l'image le permet) : {instructions.strip()[:800]}"]
          if instructions and instructions.strip() else []),
        "Compose le montage vertical de ce moment."])})
    client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=300)
    kwargs: dict = dict(model=model, max_tokens=8000, system=system_prompt(sub_bottom), messages=[{"role": "user", "content": content}],
                        output_config={"effort": effort, "format": {"type": "json_schema", "schema": SCHEMA}})
    if model != "claude-haiku-5-5":
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    try:
        resp = client.beta.messages.create(**kwargs)
    except anthropic.AuthenticationError as e:
        raise AnalyzeError("Clé Anthropic refusée : vérifiez-la dans les réglages.") from e
    except anthropic.RateLimitError as e:
        raise AnalyzeError("Limite de l'API Anthropic atteinte : réessayez dans une minute.") from e
    except anthropic.APIStatusError as e:
        raise AnalyzeError(f"API Anthropic : erreur {e.status_code}.") from e
    except anthropic.APIConnectionError as e:
        raise AnalyzeError("API Anthropic injoignable depuis le serveur.") from e
    if resp.stop_reason == "refusal":
        raise AnalyzeError("Claude a refusé de proposer un montage pour ce moment.")
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as e:
        raise AnalyzeError("Montage de Claude illisible : réessayez.") from e
    return raw, usage_of(resp)


def to_composition(raw: dict, clip: dict, face_list: list, ratio: float) -> dict:
    """Montage de Claude → composition (format de compose.py) : bornes, suivis à calculer (`track.t`), zone du calque
    qui montre une personne recalée sur son nez (calque suivi : d'après l'image la plus proche de `track_t`). Un visage
    n'est recalé que sur un calque : un calque de tête qui le montre, sinon celui où il tient la plus grande part de la
    zone ; les autres gardent la zone de Claude. Un calque recalé est cadré comme une tête quel que soit son nom
    (_frame_on). Le suivi d'un calque recalé est calé sur le nez (`track.nose`, lu par fill_tracks). Modèle « plein »
    et une seule personne dans le moment : le calque recalé prend toute la largeur."""
    dur = clip["end"] - clip["start"]
    face_list = face_list or []
    all_faces = [b for _, boxes in face_list for b in boxes]
    solo = bool(all_faces) and max(len(boxes) for _, boxes in face_list) == 1
    template = str(raw.get("template") or "custom")[:30]
    items = []
    for i, l in enumerate((raw.get("layers") or [])[:5]):
        src, dst = _clamp_box(l["src"]), _clamp_box(l["dst"])
        name = (l.get("name") or f"Calque {i + 1}")[:40]
        track_t = round(clip["start"] + min(max(float(l.get("track_t") or 0), 0), dur), 2) if l.get("track") else None
        if track_t is not None and face_list:
            boxes = min(face_list, key=lambda e: abs(e[0] - track_t))[1]
        else:
            boxes = all_faces
        head = _is_head(name)
        items.append((l, src, dst, name, track_t, head, _person(src, dst, boxes, ratio, head)))
    shown = [(i, head, *person) for i, (*_, head, person) in enumerate(items) if person is not None]
    snapped = set()
    for i, _, face, _ in shown:
        rivals = [s for s in shown if _same_face(s[2], face)]
        if max(rivals, key=lambda s: (s[1], s[3]))[0] == i:
            snapped.add(i)
    layers, seen = [], {}
    for i, (l, src, dst, name, track_t, _, person) in enumerate(items):
        if i in snapped:
            if template == "plein" and solo:
                dst = {**dst, "x": 0.0, "w": 1.0}
            noses = _seen_noses(person[0], face_list, track_t) if track_t is not None and face_list else None
            src = _frame_on(person[0], src, dst, ratio, noses)
            seen[f"l{i + 1}"] = list(person[0][:4])
        start = None if l.get("start", -1) is None or float(l.get("start", -1)) < 0 else round(min(float(l["start"]), dur), 2)
        end = None if l.get("end", -1) is None or float(l.get("end", -1)) < 0 else round(min(float(l["end"]), dur), 2)
        if start is not None and end is not None and end - start < 0.4:
            start = end = None
        layer = {"id": f"l{i + 1}", "name": name, "src": src, "dst": dst,
                 "shape": l.get("shape") if l.get("shape") in SHAPES else "rect", "border": bool(l.get("border")),
                 "border_color": "#ffffff", "track": None, "start": start, "end": end,
                 "enter": l.get("enter") if l.get("enter") in EFFECTS else "cut",
                 "exit": l.get("exit") if l.get("exit") in EFFECTS else "cut"}
        if track_t is not None:
            layer["track"] = {"t": track_t, "points": [], "nose": i in snapped}
        layers.append(layer)
    return {"template": template,
            "background": {"type": raw.get("background") if raw.get("background") in BACKGROUNDS else "blur", "color": "#000000"},
            "layers": layers, "reason": (raw.get("reason") or "")[:300], "by": "claude", "_faces": seen,
            "score": _score100(raw.get("score")),
            "advice": [str(a)[:240] for a in (raw.get("advice") or []) if str(a).strip()][:3]}


def _score100(v) -> Optional[int]:
    """Auto-critique de Claude bornée à 0-100 ; None si absente ou illisible."""
    try:
        return int(round(min(max(float(v), 0.0), 100.0)))
    except (TypeError, ValueError):
        return None


def fill_tracks(composition: dict, video: Path, clip: dict, min_quality: float = 0.3) -> dict:
    """Calcule le suivi des calques qui en demandent un (points vides : reframe.track_object, calé sur le nez si
    `track.nose`, retiré ensuite ; points [t, cx, cy, w, h]) et, sans fenêtre donnée, la règle sur le passage de
    l'élément. Suivi trop incertain (`quality` < min_quality) ou sans fenêtre : le calque reste fixe (track = None)."""
    for l in composition.get("layers") or []:
        tr = l.get("track")
        on_nose = bool(tr.pop("nose", False)) if tr else False
        if not tr or tr.get("points"):
            continue
        try:
            res = reframe.track_object(video, clip["start"], clip["end"], tr["t"], l["src"], on_nose=on_nose)
        except Exception:
            l["track"] = None
            continue
        win = res.get("window")
        if not res.get("points") or not win or float(res.get("quality") or 0.0) < min_quality:
            l["track"] = None
            l["track_lost"] = round(float(res.get("quality") or 0.0), 2)   # lu par la relecture : zone peut-être vide
            continue
        tr["points"] = res["points"]
        if l.get("start") is None and l.get("end") is None and (win[1] - win[0]) < (clip["end"] - clip["start"]) - 0.5:
            l["start"], l["end"] = round(win[0] - clip["start"], 2), round(win[1] - clip["start"], 2)
            l["enter"] = l["enter"] if l["enter"] != "cut" else "pop"
            l["exit"] = l["exit"] if l["exit"] != "cut" else "fade"
    return composition


def _face_span(layer: dict, face: list[float], ratio: float) -> tuple[float, float]:
    """Haut et bas du visage sur l'image verticale (parts de la hauteur), d'après la zone prise (compose.taken_area)."""
    from .compose import taken_area
    dst = layer["dst"]
    _, zy, _, zh = taken_area(layer, ratio * 1000, 1000, (dst["w"] * 1080) / max(dst["h"] * 1920, 1e-6))

    def at(y: float) -> float:
        return dst["y"] + min(max((y * 1000 - zy) / max(zh, 1e-6), 0.0), 1.0) * dst["h"]
    return at(face[1]), at(face[1] + face[3])


def _off_band(span: tuple[float, float], sub_bottom: float) -> bool:
    return span[1] <= sub_bottom - kpis.SUB_BAND or span[0] >= sub_bottom


def _clear(span: tuple[float, float], sub_bottom: float) -> bool:
    return span[1] <= kpis.CAPTION_Y and _off_band(span, sub_bottom)


def _overlap(a: dict, b: dict) -> bool:
    return min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]) > 1e-3 and \
        min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]) > 1e-3


def clear_faces(composition: dict, ratio: float, sub_bottom: float) -> Optional[float]:
    """Sort les visages des calques recalés (`_faces`, retiré) de la bande des sous-titres et de la légende des applis
    (sous kpis.CAPTION_Y) en remontant la place dst, même taille, si elle ne recouvre alors aucun autre calque. Sinon,
    rend un sub_bottom dont la bande ne touche aucun visage (le plus proche de l'actuel), None si rien ne convient ou
    s'il n'en faut pas."""
    faces = composition.pop("_faces", None) or {}
    spans = []
    layers = composition.get("layers") or []
    for layer in layers:
        if layer["id"] not in faces:
            continue
        span = _face_span(layer, faces[layer["id"]], ratio)
        if not _clear(span, sub_bottom):
            lift = span[1] - (sub_bottom - kpis.SUB_BAND)
            dst = {**layer["dst"], "y": round(max(layer["dst"]["y"] - lift - 0.005, 0.0), 4)}
            if 0 < lift <= layer["dst"]["y"] + 1e-6 and not any(_overlap(dst, o["dst"]) for o in layers if o is not layer):
                layer["dst"] = dst
                span = _face_span(layer, faces[layer["id"]], ratio)
        spans.append(span)
    if all(_clear(s, sub_bottom) for s in spans):
        return None
    options = [s[1] + kpis.SUB_BAND + 0.005 for s in spans] + [s[0] - 0.005 for s in spans]
    fits = [round(o, 3) for o in options if kpis.TOP_UI_Y + kpis.SUB_BAND <= o <= kpis.CAPTION_Y
            and all(_off_band(s, o) for s in spans)]
    return min(fits, key=lambda o: abs(o - sub_bottom)) if fits else None


def for_clip(api_key: str, model: str, effort: str, job: dict, clip: dict, video: Path, words: list[dict],
             templates: list[dict], instructions: str = "") -> tuple[dict, dict]:
    """Montage complet d'un moment : images, visages, Claude, recalage, suivis, visages sortis des sous-titres. Rend
    (composition, usage) ; `composition["sub_bottom"]` : bas des sous-titres à donner au moment quand aucun calque ne
    peut monter assez pour dégager son visage."""
    ratio = (job.get("media") or {}).get("width", 16) / max((job.get("media") or {}).get("height", 9), 1)
    images = frames(video, clip["start"], clip["end"])
    if not images:
        raise AnalyzeError("Images du moment illisibles.")
    face_list = faces(images)
    text = " ".join(w["w"] for w in words if clip["start"] <= w["s"] <= clip["end"])
    sub_bottom = kpis._placement(clip, job)["sub_bottom"]
    raw, usage = propose(api_key, model, effort, job["source"], clip, text, images, face_list, ratio, templates,
                         instructions, sub_bottom, ai_context(job, clip))
    comp = fill_tracks(to_composition(raw, clip, face_list, ratio), video, clip)
    moved = clear_faces(comp, ratio, sub_bottom)
    if moved is not None:
        comp["sub_bottom"] = moved
    return comp, usage


def ai_context(job: dict, clip: dict) -> str:
    """Ce que les réglages choisis par l'IA ont vu et décidé pour ce moment, à suivre par le montage ; vide sinon."""
    lines = []
    screen = ((job.get("analysis") or {}).get("screen") or "").strip()
    if screen:
        lines.append(f"Contenu affiché repéré dans la vidéo (à garder lisible, jamais sous les sous-titres) : {screen[:600]}")
    tracking = (clip.get("ai_settings") or {}).get("tracking")
    if tracking:
        lines.append(("Suivi décidé : suis l'élément qui bouge" if tracking["value"] else "Suivi décidé : aucun calque suivi")
                     + (f" ({tracking['reason']})" if tracking.get("reason") else "") + ".")
    return "\n".join(lines)


def template_list() -> list[dict]:
    try:
        from .compose import TEMPLATES
        return [{"id": t["id"], "label": t["label"]} for t in TEMPLATES]
    except Exception:  # compose.py pas encore là : liste minimale
        return [{"id": "plein", "label": "plein cadre 9:16"}, {"id": "facecam_haut", "label": "tête en haut, jeu en bas"},
                {"id": "facecam_bas", "label": "jeu en haut, tête en bas"}, {"id": "incrustation", "label": "jeu plein cadre et tête en rond dans un coin"},
                {"id": "duo", "label": "deux personnes, haut et bas"}, {"id": "flou_centre", "label": "vidéo entière au centre sur fond flou"}]

