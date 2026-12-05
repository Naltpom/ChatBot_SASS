"""Relecture d'un clip rendu par l'IA (réglages choisis par l'IA) : Claude regarde des images du clip.mp4, sous-titres et
accroche compris, et dit ce qui ne va pas : visage coupé, sous-titre sur un visage ou sur du texte affiché, élément
important dans les zones des applis, bande ou zone vide, sujet perdu. Il propose une correction (réglages du clip).

Un calque dont le suivi a été perdu (`track_lost`, posé par montage.fill_tracks) est toujours un problème, même si
Claude ne le voit pas sur les images : la zone fixe peut ne plus montrer l'élément. La correction le retire s'il reste
d'autres calques, sinon le clip repasse en recadrage sur le visage.

Résultat gardé sur le clip (`clip.ai_review`) : `ok`, `problems` ([{kind, detail}]), `fixed` (une correction a été
rendue), `reviews` (1 ou 2), `changes` (réglages changés par la correction) ; « à revoir » = `ok` faux.
"""
from __future__ import annotations

import base64
from typing import Optional

from . import cuts, kpis
from .analyze import FRAMINGS, HOOK_TOP_RANGE, STYLES, SUB_BOTTOM_RANGE, claude_json

KINDS = ("face_cut", "sub_on_face", "sub_on_text", "app_zone", "empty_band", "subject_lost", "other")

SCHEMA = {
    "type": "object",
    "properties": {
        "ok": {"type": "boolean", "description": "Vrai si le clip peut être publié tel quel."},
        "problems": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"kind": {"type": "string", "enum": list(KINDS)},
                               "detail": {"type": "string", "description": "Ce qui ne va pas et où, en une phrase."}},
                "required": ["kind", "detail"],
                "additionalProperties": False,
            },
        },
        "fix": {
            "type": "object",
            "description": "Correction : seulement les réglages à changer ; « keep » ou -1 pour garder.",
            "properties": {
                "style": {"type": "string", "enum": [*STYLES, "keep"]},
                "sub_bottom": {"type": "number"},
                "hook_top": {"type": "number"},
                "framing": {"type": "string", "enum": [*FRAMINGS, "keep"]},
                "remove_layers": {"type": "array", "items": {"type": "string"}, "description": "Ids des calques à retirer."},
            },
            "required": ["style", "sub_bottom", "hook_top", "framing", "remove_layers"],
            "additionalProperties": False,
        },
    },
    "required": ["ok", "problems", "fix"],
    "additionalProperties": False,
}

SYSTEM = f"""Tu relis un clip vertical (1080×1920) avant sa publication sur TikTok, Reels et Shorts. Tu reçois des images du
clip tel qu'il sera publié (sous-titres et accroche compris) et ses réglages. Signale seulement les vrais problèmes, visibles
sur les images :
- face_cut : visage coupé par un bord de l'image ou d'un calque ;
- sub_on_face : sous-titre ou accroche sur un visage ;
- sub_on_text : sous-titre ou accroche sur du texte affiché dans la vidéo (texte incrusté, sous-titres d'origine, score, chat) ;
- app_zone : visage ou élément important dans les zones des applis (boutons à droite au-delà de 87 % de la largeur entre
  35 % et 90 % de la hauteur, légende sous 80 %) ;
- empty_band : bande noire, zone vide ou calque qui ne montre rien d'utile ;
- subject_lost : la personne qui parle ou l'élément suivi n'est plus dans le cadre.
ok = vrai s'il n'y a aucun de ces problèmes. Sinon, fix donne les réglages qui les corrigent : sub_bottom (bas des
sous-titres, entre {SUB_BOTTOM_RANGE[0]} et {SUB_BOTTOM_RANGE[1]} de la hauteur depuis le haut, bande de
{round(kpis.SUB_BAND * 100)} % au-dessus), hook_top (haut de l'accroche, entre {HOOK_TOP_RANGE[0]} et {HOOK_TOP_RANGE[1]}),
style des sous-titres, framing (« auto » suit le visage, « center »/« left »/« right » recadrage fixe, « blur » vidéo
entière sur fond flou, « compose » montage par calques s'il existe), remove_layers (calques à retirer). Garde (« keep »,
-1, liste vide) ce qui ne pose pas de problème. Écris en français."""


def facts(clip: dict, job: dict) -> tuple[list[str], list[dict]]:
    """Réglages du clip à donner à Claude, et problèmes sûrs sans regarder les images (suivi perdu d'un calque)."""
    place = kpis._placement(clip, job)
    layout = clip.get("layout") or "auto"
    lines = [f"Durée : {cuts.final_duration(clip):.1f} s. Style des sous-titres : {clip.get('style') or 'karaoke'}.",
             f"Sous-titres entre {place['sub_bottom'] - kpis.SUB_BAND:.2f} et {place['sub_bottom']:.2f} de la hauteur ; "
             f"accroche « {clip.get('hook') or ''} » à {place['hook_top']:.2f} du haut.",
             f"Cadrage : {layout}."]
    problems = []
    layers = ((clip.get("composition") or {}).get("layers") or []) if layout == "compose" else []
    for l in layers:
        lines.append(f"Calque {l.get('id')} « {l.get('name') or ''} » : place {l.get('dst')}"
                     + (", suivi" if l.get("track") else "") + ".")
        if l.get("track_lost") is not None:
            problems.append({"kind": "subject_lost", "layer": l.get("id"),
                             "detail": f"Calque « {l.get('name') or l.get('id')} » : suivi perdu (qualité "
                                       f"{float(l['track_lost']):.2f}), la zone fixe peut être vide."})
    return lines, problems


def ask(api_key: str, model: str, clip: dict, job: dict, images: list[tuple[float, bytes]]) -> tuple[dict, dict]:
    """Relecture par Claude des images du clip rendu ; rend ({ok, problems, fix}, usage), problèmes sûrs compris."""
    lines, sure = facts(clip, job)
    content: list = []
    for t, jpg in images:
        content.append({"type": "text", "text": f"Image du clip à {t:.1f} s :"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(jpg).decode()}})
    content.append({"type": "text", "text": "\n".join([*lines, *(p["detail"] for p in sure), "Relis ce clip."])})
    raw, usage = claude_json(api_key, model, "medium", SYSTEM, content, SCHEMA, 4000, "relecture du clip")
    return merge(raw, sure), usage


def merge(raw: dict, sure: list[dict]) -> dict:
    """Avis de Claude borné (types connus, textes courts) et problèmes sûrs ajoutés : `ok` faux s'il en reste un."""
    problems = [{"kind": p.get("kind") if p.get("kind") in KINDS else "other", "detail": str(p.get("detail") or "")[:300]}
                for p in (raw or {}).get("problems") or [] if isinstance(p, dict)][:8]
    problems += sure
    ok = bool((raw or {}).get("ok")) and not sure
    return {"ok": ok, "problems": [] if ok else problems, "fix": (raw or {}).get("fix") or {}}


def _num(v, lo: float, hi: float) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 3) if lo <= f <= hi else None


def fix_patch(clip: dict, fix: dict, problems: list[dict]) -> dict:
    """Champs du clip à changer pour la correction ({} si rien ne change). Un calque au suivi perdu est retiré même si
    Claude ne l'a pas demandé ; un montage sans calque restant repasse en recadrage « auto »."""
    patch: dict = {}
    fix = fix or {}
    if fix.get("style") in STYLES and fix["style"] != (clip.get("style") or "karaoke"):
        patch["style"] = fix["style"]
    place = kpis._placement(clip, {})
    for key, rng in (("sub_bottom", SUB_BOTTOM_RANGE), ("hook_top", HOOK_TOP_RANGE)):
        v = _num(fix.get(key), *rng)
        if v is not None and abs(v - place[key]) > 0.01:
            patch[key] = v
    layout = clip.get("layout") or "auto"
    comp = clip.get("composition") or {}
    framing = fix.get("framing")
    if framing in FRAMINGS and framing != layout and (framing != "compose" or comp.get("layers")):
        patch["layout"] = framing
        layout = framing
    if layout == "compose":
        lost = {p["layer"] for p in problems if p.get("layer")}
        drop = lost | {str(i) for i in fix.get("remove_layers") or []}
        layers = comp.get("layers") or []
        keep = [l for l in layers if l.get("id") not in drop]
        if len(keep) != len(layers):
            if keep:
                patch["composition"] = {**comp, "layers": keep}
            else:
                patch["layout"] = "auto"
    return patch


def changes(clip: dict, patch: dict) -> dict:
    """Résumé lisible de la correction : réglages changés et calques retirés."""
    out = {k: v for k, v in patch.items() if k != "composition"}
    if "composition" in patch:
        kept = {l.get("id") for l in patch["composition"].get("layers") or []}
        out["removed_layers"] = [l.get("id") for l in (clip.get("composition") or {}).get("layers") or []
                                 if l.get("id") not in kept]
    return out
