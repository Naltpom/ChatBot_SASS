"""Montage proposé par l'IA pour un moment : Claude regarde quelques images du moment (avec les visages repérés par OpenCV et
la transcription) et rend une mise en page par calques (modèle, zones prises dans la vidéo, placement sur l'image verticale,
ordre, éléments à suivre et quand les montrer, effets). Ses boîtes sont recalées ensuite : la zone d'une tête sur le
visage détecté, un élément suivi par le traqueur (reframe.track_object).

Le format rendu est celui de compose.py (champ `composition` d'un clip, `layout` = « compose »), plus l'auto-critique
de Claude : `score` (0-100 ou None) et `advice` (conseils en français), lus par kpis.montage_score.
"""
from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path
from typing import Optional

from . import reframe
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
- Le bas de l'image verticale (au-dessous de 70 % de la hauteur) reçoit les sous-titres : n'y mets rien d'important.
- 1 à 4 calques. Une personne seule face caméra sans rien d'autre : le modèle « plein » (une zone 9:16 sur elle) suffit.
- Utilise de préférence un modèle donné ; « custom » seulement si aucun ne convient.
- Zones des applis : à droite (au-delà de 87 % de la largeur, entre 35 % et 90 % de la hauteur) les boutons de TikTok,
  Reels et Shorts ; en bas (au-delà de 80 % de la hauteur) la légende et le pseudo. Un visage n'y va jamais.
- Un visage doit rester lisible sur un téléphone : une tête en incrustation occupe au moins un quart de la largeur.

Auto-critique : `score` (0-100, honnête : 50 = correct, 80 = soigné) juge ton montage (l'essentiel visible dès la
1re seconde, visage lisible, rien d'important sous les sous-titres ni sous les boutons, pas de calque inutile) ;
`advice` : 1 à 3 conseils concrets en français pour le rendre meilleur (liste vide si rien à reprendre)."""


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
    detector = reframe._Faces()
    out = []
    for t, jpg in images:
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        h, w = img.shape[:2]
        out.append((t, [[round(x / w, 3), round(y / h, 3), round(fw / w, 3), round(fh / h, 3), round(nx / w, 3), round(ny / h, 3)]
                        for x, y, fw, fh, _, nx, ny in detector.detect(img)]))
    return out


def _clamp_box(b: dict) -> dict:
    x, y = min(max(float(b["x"]), 0.0), 0.98), min(max(float(b["y"]), 0.0), 0.98)
    w, h = min(max(float(b["w"]), 0.02), 1 - x), min(max(float(b["h"]), 0.02), 1 - y)
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def snap_face(src: dict, dst: dict, face_boxes: list[list[float]], ratio: float) -> dict:
    """Zone d'une tête recalée sur le visage détecté le plus proche : visage agrandi (marges), au rapport de la zone dst."""
    if not face_boxes:
        return src
    cx, cy = src["x"] + src["w"] / 2, src["y"] + src["h"] / 2
    fx, fy, fw, fh = min(face_boxes, key=lambda f: (f[0] + f[2] / 2 - cx) ** 2 + (f[1] + f[3] / 2 - cy) ** 2)[:4]
    if not (src["x"] - 0.1 <= fx + fw / 2 <= src["x"] + src["w"] + 0.1 and src["y"] - 0.1 <= fy + fh / 2 <= src["y"] + src["h"] + 0.1):
        return src   # aucun visage dans la zone proposée : on garde celle de Claude
    target = (dst["w"] * 1080) / max(dst["h"] * 1920, 1)        # rapport largeur / hauteur en pixels de la zone dst
    h = min(fh * 2.6, 1.0)                                        # visage + épaules
    w = h * target / ratio                                        # même rapport en pixels dans la source
    if w > 1:
        w, h = 1.0, ratio / target
    x = min(max(fx + fw / 2 - w / 2, 0), 1 - w)
    y = min(max(fy + fh * 0.45 - h * 0.4, 0), 1 - h)
    return _clamp_box({"x": x, "y": y, "w": w, "h": h})


def propose(api_key: str, model: str, effort: str, source: dict, clip: dict, transcript: str,
            images: list[tuple[float, bytes]], face_list: list, ratio: float, templates: list[dict],
            instructions: str = "") -> tuple[dict, dict]:
    """Appelle Claude ; rend (montage brut validé, usage). `instructions` : souhait de l'utilisateur, prioritaire."""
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
        *([f"Consigne de l'utilisateur (prioritaire, à suivre si l'image le permet) : {instructions.strip()[:800]}"]
          if instructions and instructions.strip() else []),
        "Compose le montage vertical de ce moment."])})
    client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=300)
    kwargs: dict = dict(model=model, max_tokens=8000, system=SYSTEM, messages=[{"role": "user", "content": content}],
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
    """Montage de Claude → composition (format de compose.py) : bornes, visages recalés, suivis à calculer (`track.t`)."""
    dur = clip["end"] - clip["start"]
    all_faces = [b for _, boxes in face_list or [] for b in boxes]
    layers = []
    for i, l in enumerate((raw.get("layers") or [])[:5]):
        src, dst = _clamp_box(l["src"]), _clamp_box(l["dst"])
        name = (l.get("name") or f"Calque {i + 1}")[:40]
        if not l.get("track") and any(k in name.lower() for k in ("tête", "tete", "visage", "face", "cam", "personne", "streamer")):
            src = snap_face(src, dst, all_faces, ratio)
        start = None if l.get("start", -1) is None or float(l.get("start", -1)) < 0 else round(min(float(l["start"]), dur), 2)
        end = None if l.get("end", -1) is None or float(l.get("end", -1)) < 0 else round(min(float(l["end"]), dur), 2)
        if start is not None and end is not None and end - start < 0.4:
            start = end = None
        layer = {"id": f"l{i + 1}", "name": name, "src": src, "dst": dst,
                 "shape": l.get("shape") if l.get("shape") in SHAPES else "rect", "border": bool(l.get("border")),
                 "border_color": "#ffffff", "track": None, "start": start, "end": end,
                 "enter": l.get("enter") if l.get("enter") in EFFECTS else "cut",
                 "exit": l.get("exit") if l.get("exit") in EFFECTS else "cut"}
        if l.get("track"):
            layer["track"] = {"t": round(clip["start"] + min(max(float(l.get("track_t") or 0), 0), dur), 2), "points": []}
        layers.append(layer)
    return {"template": str(raw.get("template") or "custom")[:30],
            "background": {"type": raw.get("background") if raw.get("background") in BACKGROUNDS else "blur", "color": "#000000"},
            "layers": layers, "reason": (raw.get("reason") or "")[:300], "by": "claude",
            "score": _score100(raw.get("score")),
            "advice": [str(a)[:240] for a in (raw.get("advice") or []) if str(a).strip()][:3]}


def _score100(v) -> Optional[int]:
    """Auto-critique de Claude bornée à 0-100 ; None si absente ou illisible."""
    try:
        return int(round(min(max(float(v), 0.0), 100.0)))
    except (TypeError, ValueError):
        return None


def fill_tracks(composition: dict, video: Path, clip: dict, min_quality: float = 0.3) -> dict:
    """Calcule le suivi des calques qui en demandent un (points vides : reframe.track_object, points [t, cx, cy, w, h])
    et, sans fenêtre donnée, la règle sur le passage de l'élément. Suivi trop incertain (`quality` < min_quality) ou
    sans fenêtre : le calque reste fixe (track = None)."""
    for l in composition.get("layers") or []:
        tr = l.get("track")
        if not tr or tr.get("points"):
            continue
        try:
            res = reframe.track_object(video, clip["start"], clip["end"], tr["t"], l["src"])
        except Exception:
            l["track"] = None
            continue
        win = res.get("window")
        if not res.get("points") or not win or float(res.get("quality") or 0.0) < min_quality:
            l["track"] = None
            continue
        tr["points"] = res["points"]
        if l.get("start") is None and l.get("end") is None and (win[1] - win[0]) < (clip["end"] - clip["start"]) - 0.5:
            l["start"], l["end"] = round(win[0] - clip["start"], 2), round(win[1] - clip["start"], 2)
            l["enter"] = l["enter"] if l["enter"] != "cut" else "pop"
            l["exit"] = l["exit"] if l["exit"] != "cut" else "fade"
    return composition


def for_clip(api_key: str, model: str, effort: str, job: dict, clip: dict, video: Path, words: list[dict],
             templates: list[dict], instructions: str = "") -> tuple[dict, dict]:
    """Montage complet d'un moment : images, visages, Claude, recalage, suivis. Rend (composition, usage)."""
    ratio = (job.get("media") or {}).get("width", 16) / max((job.get("media") or {}).get("height", 9), 1)
    images = frames(video, clip["start"], clip["end"])
    if not images:
        raise AnalyzeError("Images du moment illisibles.")
    face_list = faces(images)
    text = " ".join(w["w"] for w in words if clip["start"] <= w["s"] <= clip["end"])
    raw, usage = propose(api_key, model, effort, job["source"], clip, text, images, face_list, ratio, templates, instructions)
    comp = to_composition(raw, clip, face_list, ratio)
    return fill_tracks(comp, video, clip), usage


def template_list() -> list[dict]:
    try:
        from .compose import TEMPLATES
        return [{"id": t["id"], "label": t["label"]} for t in TEMPLATES]
    except Exception:  # compose.py pas encore là : liste minimale
        return [{"id": "plein", "label": "plein cadre 9:16"}, {"id": "facecam_haut", "label": "tête en haut, jeu en bas"},
                {"id": "facecam_bas", "label": "jeu en haut, tête en bas"}, {"id": "incrustation", "label": "jeu plein cadre et tête en rond dans un coin"},
                {"id": "duo", "label": "deux personnes, haut et bas"}, {"id": "flou_centre", "label": "vidéo entière au centre sur fond flou"}]

