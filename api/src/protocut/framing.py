"""Cadrage d'un clip tiré d'un écran filmé avec une facecam (jeu, logiciel) : repérage de la facecam sans IA, garde-fou
des réglages choisis par l'IA et cadrage sûr quand le montage par calques n'a pas pu se faire.

Un recadrage (auto, center, left, right) garde une bande verticale de la source : « auto » suit le plus grand visage,
donc la facecam, et ce dont on parle à l'écran sort du cadre. Un clip facecam passe donc en montage par calques.

La relecture qui signale `topic_offscreen` (ce dont on parle n'est sur aucune image) sur un recadrage le corrige sans
autre appel à Claude : montage par calques du clip s'il en a un et n'y est pas déjà, sinon cadrage sûr.

Signal facecam d'un clip (`clip.ai_settings.facecam`) : {"value": bool, "reason": str, "boxes": [[x, y, w, h], …]}
(boîtes du visage repéré, en parts de l'image, seulement quand le repérage l'a vu).
"""
from __future__ import annotations

import math
from typing import Optional

from . import compose

FACECAM_MAX_AREA = 0.06      # visage d'une facecam : boîte de 6 % de l'image au plus ; au-delà, « grand visage »
CORNER_X = 0.22              # centre du visage à 22 % au plus du bord gauche ou droit : en deçà des tiers (0,25-0,33),
                             # où se place le visage d'une personne filmée seule ; des personnes en plan large près
                             # des bords ont chacune un visage stable, ce que detect écarte
CORNER_Y = 0.30              # et à 30 % au plus du bord haut ou bas : le visage d'une grande facecam (plus du tiers de
                             # la hauteur) est centré plus loin du bord que 22 %
SAME_PLACE = 0.05            # deux visages au même endroit : centres à moins de 5 % de l'image
SEEN_SHARE = 2 / 3           # vu au même endroit sur au moins 2 images sur 3
SEEN_MIN = 2                 # et sur 2 images au moins
OTHER_FACE_GAP = 0.2         # autre personne : visage stable centré à plus de 20 % de la facecam en x ou en y ; plus
                             # près, il est dans la facecam (deux personnes, poster ou figurine derrière le streamer)
GUARDED_FRAMINGS = ("auto", "center", "left", "right")
SAFE_TEMPLATE = "facecam_haut"
AUTO_REASON = "Facecam sur un écran : le recadrage suivrait la facecam et l'écran sortirait du cadre."
FIXED_REASON = "Facecam sur un écran : un recadrage fixe couperait l'écran ou la facecam."


def _area(box: list[float]) -> float:
    return box[2] * box[3]


def _center(box: list[float]) -> tuple[float, float]:
    return box[0] + box[2] / 2, box[1] + box[3] / 2


def _in_corner(box: list[float]) -> bool:
    cx, cy = _center(box)
    near_side = cx <= CORNER_X or cx >= 1 - CORNER_X
    near_edge = cy <= CORNER_Y or cy >= 1 - CORNER_Y
    return near_side and near_edge


def _same_place(a: list[float], b: list[float]) -> bool:
    (ax, ay), (bx, by) = _center(a), _center(b)
    return abs(ax - bx) <= SAME_PLACE and abs(ay - by) <= SAME_PLACE


def _hits(ref: list[float], images: list) -> list:
    return [next(b for b in boxes if _same_place(b, ref)) for boxes in images
            if any(_same_place(b, ref) for b in boxes)]


def detect(face_list: list) -> Optional[dict]:
    """Facecam repérée sur les visages des images d'un clip (`montage.faces` : [(instant, [[x, y, w, h, …], …])]) :
    petit visage dans un coin, au même endroit sur au moins 2 images sur 3, aucun autre visage stable loin de lui (les
    personnages d'un jeu bougent, les personnes d'un plan large non), et aucun grand visage. Rend
    {"boxes": [[x, y, w, h], …], "seen": n, "images": m}, ou None ; `boxes` ne garde que le visage repéré, pas les
    autres visages de la facecam : apply_template place la tête sur la plus grande boîte, qui pourrait être un poster."""
    images = [[list(b[:4]) for b in boxes] for _, boxes in face_list or []]
    if not images or any(_area(b) > FACECAM_MAX_AREA for boxes in images for b in boxes):
        return None
    need = max(SEEN_MIN, math.ceil(len(images) * SEEN_SHARE))
    for ref in (b for boxes in images for b in boxes if _in_corner(b)):
        hits = _hits(ref, images)
        if len(hits) < need:
            continue
        rx, ry = _center(ref)
        others = (b for boxes in images for b in boxes if not any(_same_place(b, h) for h in hits)
                  and (abs(_center(b)[0] - rx) > OTHER_FACE_GAP or abs(_center(b)[1] - ry) > OTHER_FACE_GAP))
        if any(len(_hits(b, images)) >= need for b in others):
            continue
        return {"boxes": [[round(v, 3) for v in b] for b in hits], "seen": len(hits), "images": len(images)}
    return None


def signal(asked: Optional[dict], found: Optional[dict]) -> dict:
    """Signal facecam du clip : vrai si le repérage l'a vue ou si Claude l'a dit (`asked` : {value, reason} ou None)."""
    if found:
        return {"value": True, "reason": f"Petit visage au même coin sur {found['seen']} images sur {found['images']}.",
                "boxes": found["boxes"]}
    if asked and asked.get("value") is True:
        return {"value": True, "reason": asked.get("reason") or "Facecam vue par Claude."}
    return {"value": False, "reason": (asked or {}).get("reason") or "Aucune facecam repérée."}


def guard(decided: dict, facecam: dict) -> dict:
    """Réglages d'un clip facecam : un recadrage décidé passe en montage par calques, la valeur de Claude gardée dans
    `asked` ; « blur » et « compose » restent."""
    framing = decided.get("framing")
    if not facecam.get("value") or not framing or framing.get("value") not in GUARDED_FRAMINGS:
        return decided
    asked = framing["value"]
    reason = AUTO_REASON if asked == "auto" else FIXED_REASON
    return {**decided, "framing": {"value": "compose", "asked": asked, "reason": reason}}


def checked(decided: dict, face_list: list) -> dict:
    """Réglages décidés par Claude pour un clip, avec le signal facecam et le garde-fou du cadrage appliqués."""
    facecam = signal(decided.get("facecam"), detect(face_list))
    return {**guard(decided, facecam), "facecam": facecam}


def safe_framing(facecam: Optional[dict], ratio: float) -> dict:
    """Cadrage d'un clip décidé « compose » dont le montage n'a pas pu se faire : modèle tête en haut, jeu en bas, tête
    placée sur la facecam repérée, si le clip a une facecam ; sinon la vidéo entière sur fond flou. Rend les champs à
    poser sur le clip."""
    if facecam and facecam.get("value"):
        return {"layout": "compose", "composition": compose.apply_template(SAFE_TEMPLATE, ratio, facecam.get("boxes"))}
    return {"layout": "blur"}


def fallback(clip: dict, ratio: float, error: str) -> dict:
    """Champs à poser sur un clip décidé « compose » dont le montage a raté : cadrage sûr et trace `montage_fallback`
    ({layout, template, error}, template None pour « blur »)."""
    patch = safe_framing((clip.get("ai_settings") or {}).get("facecam"), ratio)
    template = (patch.get("composition") or {}).get("template")
    return {**patch, "montage_fallback": {"layout": patch["layout"], "template": template, "error": error[:300]}}


def topic_fix(clip: dict, patch: dict, problems: list[dict], safe: dict) -> dict:
    """Correction de la relecture (`patch`, review.fix_patch) complétée pour un problème `topic_offscreen` : si le clip
    reste en recadrage (GUARDED_FRAMINGS) après `patch`, il passe sur ses calques s'il en a et n'y est pas déjà, sinon
    sur `safe` (champs de safe_framing) : un clip déjà en calques qui les quitte n'y serait que remis, au même rendu.
    Rend le patch complété sans les `layout` et `composition` que le clip a déjà : vide s'il ne change rien, pour ne
    pas lancer un nouveau rendu identique."""
    if not any(p.get("kind") == "topic_offscreen" for p in problems):
        return _changed(clip, patch)
    if patch.get("layout", clip.get("layout") or "auto") not in GUARDED_FRAMINGS:
        return _changed(clip, patch)
    if clip.get("layout") != "compose" and (clip.get("composition") or {}).get("layers"):
        return _changed(clip, {**patch, "layout": "compose"})
    return _changed(clip, {**patch, **safe})


def _changed(clip: dict, patch: dict) -> dict:
    current = {"layout": clip.get("layout") or "auto", "composition": clip.get("composition")}
    return {k: v for k, v in patch.items() if k not in current or v != current[k]}
