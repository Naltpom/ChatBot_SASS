"""Coupes du dérush d'un clip (en temps de la source) et ligne de temps du clip final qui en découle.

Champs d'un clip (docs/PROTO_CUT.md, « Dérush ») :
- `derush` : réglages {"rhythm", "silence_min", "breath", "fillers", "false_starts", "off_topic", "keep_reactions"} ;
  `rhythm` ∈ « none » (aucune coupe appliquée) | « light » | « normal » | « nervous » | « custom » (un réglage diffère
  de la table `RHYTHMS`).
- `cuts` : [{"start", "end", "kind", "reason", "active"}] en secondes de la source, triées, dans les bornes du clip ;
  `kind` ∈ `KINDS`. Seules les coupes actives d'un clip dont le dérush n'est pas « none » sont appliquées.

Au rendu, les bords des coupes sont calés sur les images de la source (`kept_ranges` avec `fps`) : début de coupe
arrondi à l'image suivante, fin à l'image précédente (le passage gardé s'allonge, aucun mot n'est entamé), le même
instant pour l'image et le son.
"""
from __future__ import annotations

import math
from typing import Iterable, Optional

# Table des rythmes, recopiée telle quelle dans shared/cm-core (mêmes clés, mêmes valeurs).
RHYTHMS: dict[str, dict] = {
    "light": {"silence_min": 1.0, "breath": 0.30, "fillers": True, "false_starts": False, "off_topic": False,
              "keep_reactions": True},
    "normal": {"silence_min": 0.6, "breath": 0.20, "fillers": True, "false_starts": True, "off_topic": False,
               "keep_reactions": True},
    "nervous": {"silence_min": 0.35, "breath": 0.10, "fillers": True, "false_starts": True, "off_topic": True,
                "keep_reactions": False},
}
RHYTHM_NAMES = ("none", "light", "normal", "nervous", "custom")
SETTING_KEYS = ("silence_min", "breath", "fillers", "false_starts", "off_topic", "keep_reactions")
SILENCE_RANGE = (0.3, 2.0)
BREATH_RANGE = (0.0, 0.5)
KINDS = ("silence", "filler", "false_start", "off_topic")
MIN_FINAL = 3.0       # durée minimale du clip après les coupes (comme un clip sans dérush)
MIN_CUT = 0.02        # coupe plus courte : ignorée
MAX_CUTS = 400
FADE = 0.01           # fondu du son de chaque côté d'un raccord (20 ms au total)


class CutsError(ValueError):
    pass


def settings(raw: Optional[dict]) -> dict:
    """Réglages du dérush bornés ; les valeurs données priment sur celles du rythme, `rhythm` recalculé (« custom »
    si elles ne correspondent à aucune ligne de la table)."""
    raw = raw or {}
    rhythm = raw.get("rhythm")
    if rhythm not in RHYTHM_NAMES or rhythm == "none":
        return {"rhythm": "none"}
    out = dict(RHYTHMS.get(rhythm) or RHYTHMS["normal"])
    for k in SETTING_KEYS:
        v = raw.get(k)
        if v is None:
            continue
        if k == "silence_min":
            out[k] = round(min(max(float(v), SILENCE_RANGE[0]), SILENCE_RANGE[1]), 3)
        elif k == "breath":
            out[k] = round(min(max(float(v), BREATH_RANGE[0]), BREATH_RANGE[1]), 3)
        else:
            out[k] = bool(v)
    name = next((n for n, row in RHYTHMS.items() if row == out), "custom")
    return {"rhythm": name, **out}


def preset(rhythm: str) -> dict:
    return settings({"rhythm": rhythm})


def is_on(clip: dict) -> bool:
    return isinstance(clip.get("derush"), dict) and clip["derush"].get("rhythm", "none") != "none"


def clean(items: Optional[Iterable[dict]], start: float, end: float) -> list[dict]:
    """Coupes reçues vérifiées : sorte connue, ramenées dans les bornes (hors des bornes : ignorées), triées."""
    out = []
    for c in items or []:
        if not isinstance(c, dict) or c.get("kind") not in KINDS:
            continue
        try:
            a, b = max(float(c["start"]), start), min(float(c["end"]), end)
        except (KeyError, TypeError, ValueError):
            continue
        if b - a < MIN_CUT:
            continue
        out.append({"start": round(a, 3), "end": round(b, 3), "kind": c["kind"],
                    "reason": str(c.get("reason") or "")[:300], "active": bool(c.get("active", True))})
    out.sort(key=lambda c: (c["start"], c["end"]))
    return out[:MAX_CUTS]


def union(spans: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def active_spans(clip: dict) -> list[tuple[float, float]]:
    """Plages coupées (réunion des coupes actives, dans les bornes), vide si le dérush est éteint."""
    if not is_on(clip):
        return []
    start, end = float(clip["start"]), float(clip["end"])
    return union((c["start"], c["end"]) for c in clean(clip.get("cuts"), start, end) if c["active"])


def kept_ranges(clip: dict, fps: Optional[float] = None) -> list[tuple[float, float]]:
    """Passages gardés (s de la source). Avec `fps`, bords des coupes calés sur les images de la source."""
    start, end = float(clip["start"]), float(clip["end"])
    spans = active_spans(clip)
    if fps:
        snapped = []
        for a, b in spans:
            a = a if a <= start else math.ceil(a * fps - 1e-6) / fps
            b = b if b >= end else math.floor(b * fps + 1e-6) / fps
            if b - a > 1e-6:
                snapped.append((a, b))
        spans = snapped
    out, t = [], start
    for a, b in spans:
        if a > t + 1e-6:
            out.append((t, a))
        t = max(t, b)
    if end > t + 1e-6:
        out.append((t, end))
    return out


def final_duration(clip: dict) -> float:
    try:
        start, end = float(clip.get("start") or 0), float(clip.get("end") or 0)
    except (TypeError, ValueError):
        return 0.0
    if end <= start:
        return 0.0
    if not is_on(clip):
        return end - start
    return sum(b - a for a, b in kept_ranges(clip))


def normalize_clip(clip: dict) -> None:
    """Réglages et coupes d'un clip de l'éditeur vérifiés sur place ; refus si le clip coupé dure moins de MIN_FINAL."""
    if "derush" in clip:
        clip["derush"] = settings(clip["derush"])
    if "cuts" in clip:
        clip["cuts"] = clean(clip["cuts"], float(clip["start"]), float(clip["end"]))
    if final_duration(clip) < MIN_FINAL - 1e-6:
        raise CutsError("Après les coupes, le clip durerait moins de 3 secondes : désactivez des coupes ou élargissez "
                        "le moment.")


def merge_decisions(found: list[dict], current: list[dict]) -> list[dict]:
    """Coupes recalculées qui reprennent l'état (active ou non) choisi par la personne sur la coupe de même sorte
    qui recouvre au moins la moitié de la plus courte des deux."""
    out = []
    for c in found:
        same = next((o for o in current if o["kind"] == c["kind"]
                     and min(c["end"], o["end"]) - max(c["start"], o["start"])
                     >= 0.5 * min(c["end"] - c["start"], o["end"] - o["start"])), None)
        out.append({**c, "active": same["active"]} if same else c)
    return out


def to_source(t: float, kept: list[tuple[float, float]]) -> float:
    """Instant du clip final (s depuis son début) → instant de la source."""
    for n, (a, b) in enumerate(kept):
        if t < b - a - 1e-9 or n == len(kept) - 1:
            return a + min(max(t, 0.0), b - a)
        t -= b - a
    return 0.0


def remap_words(words: list[dict], kept: list[tuple[float, float]]) -> list[dict]:
    """Mots en temps du clip final (s depuis son début) ; un mot dont le milieu tombe dans une coupe disparaît."""
    out, offset, bounds = [], 0.0, []
    for a, b in kept:
        bounds.append((a, b, offset))
        offset += b - a
    for w in words:
        mid = (w["s"] + w["e"]) / 2
        hit = next(((a, b, off) for a, b, off in bounds if a <= mid < b), None)
        if not hit:
            continue
        a, b, off = hit
        s, e = off + max(w["s"], a) - a, off + min(w["e"], b) - a
        out.append({**w, "s": round(s, 3), "e": round(max(e, s + 0.02), 3)})
    return out


def concat_graph(kept_rel: list[tuple[float, float]], dur: float, fps: float, has_audio: bool,
                 video: str = "v0") -> tuple[str, list[str]]:
    """Graphe ffmpeg qui garde les passages `kept_rel` (s depuis le début du clip) de [video] et de [0:a:0] et les met
    bout à bout : rend (graphe, sorties [vc] et [ac] si son). Chaque passage d'image est pris d'une demi-image avant
    ses bornes (bornes calées sur les images), le son à ses bornes exactes, avec un fondu de FADE à chaque raccord."""
    n, half = len(kept_rel), 0.5 / fps
    parts = [f"[{video}]split={n}" + "".join(f"[s{i}]" for i in range(n))]
    if has_audio:
        parts.append(f"[0:a:0]asplit={n}" + "".join(f"[r{i}]" for i in range(n)))
    pairs = []
    for i, (a, b) in enumerate(kept_rel):
        first, last = a <= 1e-6, b >= dur - 1e-6
        vt = ([] if first else [f"start={a - half:.6f}"]) + ([] if last else [f"end={b - half:.6f}"])
        parts.append(f"[s{i}]trim={':'.join(vt) or 'start=0'},setpts=PTS-STARTPTS[k{i}]")
        pairs.append(f"[k{i}]")
        if has_audio:
            at = ([] if first else [f"start={a:.6f}"]) + ([] if last else [f"end={b:.6f}"])
            fades = ("" if first else f",afade=t=in:st=0:d={FADE}") + \
                    ("" if last else f",afade=t=out:st={max(b - a - FADE, 0):.6f}:d={FADE}")
            parts.append(f"[r{i}]atrim={':'.join(at) or 'start=0'},asetpts=PTS-STARTPTS{fades}[q{i}]")
            pairs[-1] += f"[q{i}]"
    outs = ["[vc]", "[ac]"] if has_audio else ["[vc]"]
    parts.append(f"{''.join(pairs)}concat=n={n}:v=1:a={1 if has_audio else 0}{''.join(outs)}")
    return ";".join(parts), outs
