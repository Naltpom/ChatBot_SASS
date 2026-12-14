"""Relecture d'un clip rendu par l'IA (réglages choisis par l'IA) : Claude regarde des images du clip.mp4, sous-titres et
accroche compris, avec ce qui y est dit (mots gardés par les coupes, en temps du clip), ce qui est affiché dans la
source (`analysis.screen`) et le signal facecam du clip, et dit ce qui ne va pas : visage coupé, sous-titre sur un visage
ou sur du texte affiché, élément important dans les zones des applis, bande ou zone vide, sujet perdu, sujet hors de
l'image (`topic_offscreen` : ce dont on parle n'est sur aucune image alors que la source le montre). Il propose une
correction (réglages du clip).

Un calque dont le suivi a été perdu (`track_lost`, posé par montage.fill_tracks) est toujours un problème, même si
Claude ne le voit pas sur les images : la zone fixe peut ne plus montrer l'élément. La correction le retire s'il reste
d'autres calques, sinon le clip repasse en recadrage sur le visage, ou en cadrage sûr (framing.safe_framing) s'il a une
facecam : un clip facecam n'est jamais corrigé vers un recadrage (auto, center, left, right).

Résultat gardé sur le clip (`clip.ai_review`) : `ok`, `problems` ([{kind, detail}]), `fixed` (une correction a été
rendue), `reviews` (1 ou 2), `changes` (réglages changés par la correction) ; « à revoir » = `ok` faux.
"""
from __future__ import annotations

import base64
from typing import Optional

from . import cuts, framing, kpis
from .analyze import FRAMINGS, HOOK_TOP_RANGE, STYLES, SUB_BOTTOM_RANGE, claude_json

KINDS = ("face_cut", "sub_on_face", "sub_on_text", "app_zone", "empty_band", "subject_lost", "topic_offscreen", "other")
SAID_STEP = 5.0       # une ligne du texte du clip par tranche de 5 s, précédée de son instant
SAID_MAX = 4000       # texte du clip envoyé à Claude, en caractères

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
clip tel qu'il sera publié (sous-titres et accroche compris), ses réglages, ce qui y est dit (instants du clip), ce qui est
affiché dans la vidéo source et si la source est un écran filmé avec une facecam. Signale seulement les vrais problèmes,
visibles sur les images :
- face_cut : visage coupé par un bord de l'image ou d'un calque ;
- sub_on_face : sous-titre ou accroche sur un visage ;
- sub_on_text : sous-titre ou accroche sur du texte affiché dans la vidéo (texte incrusté, sous-titres d'origine, score, chat) ;
- app_zone : visage ou élément important dans les zones des applis (boutons à droite au-delà de 87 % de la largeur entre
  35 % et 90 % de la hauteur, légende sous 80 %) ;
- empty_band : bande noire, zone vide ou calque qui ne montre rien d'utile ;
- subject_lost : la personne qui parle ou l'élément suivi n'est plus dans le cadre ;
- topic_offscreen : ce dont on parle (d'après ce qui est dit) n'est visible sur aucune image alors que la source le montre
  (d'après ce qui y est affiché), par exemple la facecam à l'image pendant qu'on parle de ce qui se passe dans le jeu.
ok = vrai s'il n'y a aucun de ces problèmes. Sinon, fix donne les réglages qui les corrigent : sub_bottom (bas des
sous-titres, entre {SUB_BOTTOM_RANGE[0]} et {SUB_BOTTOM_RANGE[1]} de la hauteur depuis le haut, bande de
{round(kpis.SUB_BAND * 100)} % au-dessus), hook_top (haut de l'accroche, entre {HOOK_TOP_RANGE[0]} et {HOOK_TOP_RANGE[1]}),
style des sous-titres, framing (« auto » suit le visage, « center »/« left »/« right » recadrage fixe, « blur » vidéo
entière sur fond flou, « compose » montage par calques s'il existe ; jamais « auto », « center », « left » ni « right »
pour un écran avec facecam : ils gardent la facecam et coupent l'écran), remove_layers (calques à retirer). Garde
(« keep », -1, liste vide) ce qui ne pose pas de problème. Écris en français."""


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


def said(clip: dict, words: Optional[list[dict]]) -> list[str]:
    """Ce qui est dit dans le clip : mots de la transcription gardés par les coupes, en temps du clip, une ligne par
    tranche de SAID_STEP secondes (« [12.0 s] … »), coupé à SAID_MAX caractères."""
    lines: list[str] = []
    start, chunk = None, []
    for w in cuts.remap_words(words or [], cuts.kept_ranges(clip)):
        if start is None or w["s"] - start >= SAID_STEP:
            if chunk:
                lines.append(f"[{start:.1f} s] {' '.join(chunk)}")
            start, chunk = w["s"], []
        text = str(w.get("w") or "").strip()
        if text:
            chunk.append(text)
    if chunk:
        lines.append(f"[{start:.1f} s] {' '.join(chunk)}")
    out, size = [], 0
    for line in lines:
        size += len(line) + 1
        if size > SAID_MAX:
            break
        out.append(line)
    return out


def context(clip: dict, job: dict, words: Optional[list[dict]]) -> list[str]:
    """Ce qui est dit dans le clip, ce qui est affiché dans la source et le signal facecam, à donner à Claude."""
    lines = said(clip, words)
    out = ["Ce qui est dit dans le clip :", *lines] if lines else ["Ce qui est dit dans le clip : rien de transcrit."]
    screen = str((job.get("analysis") or {}).get("screen") or "").strip()
    out.append(f"Affiché dans la vidéo source : {screen or 'non relevé'}.")
    facecam = (clip.get("ai_settings") or {}).get("facecam") or {}
    if facecam.get("value"):
        out.append(f"Source : écran filmé avec une facecam ({facecam.get('reason') or 'repérée'}).")
    elif facecam:
        out.append("Source : pas de facecam repérée.")
    return out


def ask(api_key: str, model: str, clip: dict, job: dict, images: list[tuple[float, bytes]],
        words: Optional[list[dict]] = None) -> tuple[dict, dict]:
    """Relecture par Claude des images du clip rendu, avec ce qui y est dit (`words` : mots de la transcription, en
    temps de la source) ; rend ({ok, problems, fix}, usage), problèmes sûrs compris."""
    lines, sure = facts(clip, job)
    lines += context(clip, job, words)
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


def fix_patch(clip: dict, fix: dict, problems: list[dict], safe: Optional[dict] = None) -> dict:
    """Champs du clip à changer pour la correction ({} si rien ne change). Un calque au suivi perdu est retiré même si
    Claude ne l'a pas demandé ; un montage sans calque restant repasse en recadrage « auto ». Clip facecam
    (`ai_settings.facecam.value`) : un recadrage (framing.GUARDED_FRAMINGS) demandé est ignoré, et un montage sans calque
    restant prend `safe` (champs de framing.safe_framing), « blur » sans lui."""
    facecam = bool(((clip.get("ai_settings") or {}).get("facecam") or {}).get("value"))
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
    wanted = fix.get("framing")
    if facecam and wanted in framing.GUARDED_FRAMINGS:
        wanted = None
    if wanted in FRAMINGS and wanted != layout and (wanted != "compose" or comp.get("layers")):
        patch["layout"] = wanted
        layout = wanted
    if layout == "compose":
        lost = {p["layer"] for p in problems if p.get("layer")}
        drop = lost | {str(i) for i in fix.get("remove_layers") or []}
        layers = comp.get("layers") or []
        keep = [l for l in layers if l.get("id") not in drop]
        if len(keep) != len(layers):
            if keep:
                patch["composition"] = {**comp, "layers": keep}
            elif facecam:
                patch.update(safe or {"layout": "blur"})
                for key, now in (("layout", clip.get("layout") or "auto"), ("composition", comp)):
                    if patch.get(key) == now:
                        del patch[key]
            else:
                patch["layout"] = "auto"
    return patch


def changes(clip: dict, patch: dict) -> dict:
    """Résumé lisible de la correction : réglages changés, calques retirés (`removed_layers`), ou modèle (`template`)
    du montage posé par la correction quand ses calques ne sont pas ceux du montage du clip."""
    out = {k: v for k, v in patch.items() if k != "composition"}
    if "composition" in patch:
        layers = (clip.get("composition") or {}).get("layers") or []
        kept = patch["composition"].get("layers") or []
        if all(l in layers for l in kept):
            out["removed_layers"] = [l.get("id") for l in layers if l not in kept]
        else:
            out["template"] = patch["composition"].get("template")
    return out
