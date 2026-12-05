"""Dérush d'un clip : silences, hésitations, faux départs et répétitions, passages hors sujet → coupes (`cuts.py`).

- Silence : trou d'au moins `silence_min` entre deux mots de la transcription (ou entre un bord du clip et le mot le
  plus proche), réduit à `breath` (moitié après le dernier mot, moitié avant le suivant). Avec `keep_reactions`, un
  trou où le son reste fort (rire, réaction, applaudissements ; niveau mesuré par ffmpeg sur la plage du clip) est
  gardé.
- Hésitation (`fillers`) : mot de `FILLER_RE` (fr et en) ; « bah », « ben » seulement isolés (pause avant et après)
  ou signalés par Claude.
- Faux départs et répétitions (`false_starts`), hors sujet (`off_topic`) : un appel à Claude (modèle du réglage
  « montage ») sur les mots numérotés du clip, réponse gardée pour la plage (`derush_ai.json` du projet) : changer le
  rythme, le seuil ou les bornes à l'intérieur de la plage ne rappelle pas Claude. Sans clé : répétitions immédiates
  de 1 à 3 mots (la première occurrence est coupée), hors sujet indisponible. Une coupe hors sujet est proposée
  inactive : seule la personne l'active.
- Bords d'une coupe de mots : marge `MARGIN` au moins autour des mots gardés (jamais un mot gardé entamé), et au plus
  la moitié de `breath` de la pause d'origine de chaque côté.
"""
from __future__ import annotations

import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Optional

import numpy as np

from . import cuts, store
from .analyze import AnalyzeError, claude_json
from .transcribe import words_between

FILLER_RE = re.compile(r"^(?:e+u+h+|h+e+u+h*|h+u+m+|h+m+|m{2,}h*|m+h+|u+h+|u+m+|e+r+m+)$")
ISOLATED = ("bah", "ben")
ISOLATED_GAP = 0.25     # pause avant et après qui isole « bah » ou « ben »
REPEAT_MAX = 3          # répétition immédiate de 1 à 3 mots (sans clé)
REPEAT_SKIP = ("nous", "vous", "non", "oui", "très", "si", "bye")   # doublés par la grammaire ou pour insister
MARGIN = 0.04           # s gardées au moins autour d'un mot gardé
LEVEL_STEP = 0.05       # s par mesure du niveau sonore
QUIET_FLOOR, QUIET_CEIL = -55.0, -35.0   # bornes du seuil « son faible », en dB
BELOW_SPEECH = 20.0     # son faible = 20 dB sous le niveau médian des mots
LOUD_SHARE = 0.2        # part de mesures fortes qui fait d'un trou un rire ou une réaction
AI_FILE = "derush_ai.json"
AI_KEEP = 200           # réponses gardées par projet
AI_SLACK = 0.05         # s de tolérance pour réutiliser une réponse sur une plage voisine

SYSTEM = """Tu fais le dérush d'un extrait de podcast ou d'interview qui deviendra un clip vertical. Tu reçois le sujet du
clip et les mots de la transcription, numérotés [n]. Rends les plages de mots à couper (from et to : numéros inclus) :
- false_start : faux départ (phrase commencée, abandonnée puis reprise) ou répétition (« je je », « on va on va » : coupe
  la première occurrence, garde la dernière) ;
- filler : hésitation (euh, hum, bah, ben…) employée pour hésiter, sans rôle dans la phrase ;
- off_topic : passage qui sort du sujet du clip (aparté, digression) et peut être retiré sans casser le sens.
Ne coupe jamais un mot utile au sens. reason : courte, en français (ex. « Faux départ : « on a » repris »). Rien à
couper : liste vide."""

SCHEMA = {
    "type": "object",
    "properties": {
        "cuts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "from": {"type": "integer"},
                    "to": {"type": "integer"},
                    "kind": {"type": "string", "enum": ["false_start", "filler", "off_topic"]},
                    "reason": {"type": "string"},
                },
                "required": ["from", "to", "kind", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["cuts"],
    "additionalProperties": False,
}


def norm(word: str) -> str:
    text = unicodedata.normalize("NFC", word or "").lower()
    return "".join(ch for ch in text if ch.isalnum() or ch in "'’")


def _fr(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")



def levels(src: Optional[Path], start: float, end: float) -> Optional[list[float]]:
    """Niveau (dB) par tranche de LEVEL_STEP s depuis `start` ; None sans son lisible."""
    if not src:
        return None
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
                            "-i", str(src), "-vn", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True)
    except OSError:
        return None
    if r.returncode != 0 or not r.stdout:
        return None
    pcm = np.frombuffer(r.stdout, dtype=np.float32)
    step = int(8000 * LEVEL_STEP)
    n = len(pcm) // step
    if not n:
        return None
    rms = np.sqrt(np.mean(np.square(pcm[:n * step].reshape(n, step), dtype=np.float64), axis=1))
    return [round(float(v), 1) for v in 20 * np.log10(np.maximum(rms, 1e-6))]


def quiet_threshold(lv: list[float], words: list[dict], start: float) -> float:
    inside = [lv[i] for w in words for i in range(int((w["s"] - start) / LEVEL_STEP), int((w["e"] - start) / LEVEL_STEP))
              if 0 <= i < len(lv)]
    speech = float(np.median(inside)) if inside else -120.0
    return min(QUIET_CEIL, max(QUIET_FLOOR, speech - BELOW_SPEECH))


def _loud(lv: Optional[list[float]], threshold: float, a: float, b: float, start: float) -> bool:
    if not lv:
        return False
    i0, i1 = int(round((a - start) / LEVEL_STEP)), int(round((b - start) / LEVEL_STEP))
    part = lv[max(i0, 0):max(min(i1, len(lv)), 0)]
    return bool(part) and sum(v > threshold for v in part) >= LOUD_SHARE * len(part)



def _cut(a: float, b: float, kind: str, reason: str, active: bool = True) -> dict:
    return {"start": round(a, 3), "end": round(b, 3), "kind": kind, "reason": reason, "active": active}


def silence_cuts(words: list[dict], start: float, end: float, s: dict, lv: Optional[list[float]]) -> list[dict]:
    if not words:
        return []
    half = max(MARGIN, s["breath"] / 2)
    threshold = quiet_threshold(lv, words, start) if lv else 0.0
    gaps = [(start, words[0]["s"], True, False)] + \
           [(p["e"], n["s"], False, False) for p, n in zip(words, words[1:])] + [(words[-1]["e"], end, False, True)]
    out = []
    for p, n, at_start, at_end in gaps:
        if n - p < s["silence_min"] - 1e-9:
            continue
        a, b = (p if at_start else p + half), (n if at_end else n - half)
        if b - a < cuts.MIN_CUT:
            continue
        loud = _loud(lv, threshold, a, b, start)
        if loud and s["keep_reactions"]:
            continue
        what = "Passage sans parole" if loud else "Silence"
        out.append(_cut(a, b, "silence", f"{what} de {_fr(n - p)} s"))
    return out


def local_repeats(words: list[dict]) -> list[tuple[int, int, str]]:
    """Répétitions immédiates de 1 à REPEAT_MAX mots : (premier, dernier mot de la première occurrence, raison)."""
    keys = [norm(w["w"]) for w in words]
    out, i = [], 0
    while i < len(keys):
        for n in range(REPEAT_MAX, 0, -1):
            first, again = keys[i:i + n], keys[i + n:i + 2 * n]
            if len(again) == n and first == again and all(first) and not (n == 1 and first[0] in REPEAT_SKIP):
                out.append((i, i + n - 1, f"Répétition : « {' '.join(w['w'] for w in words[i:i + n])} »"))
                i += n
                break
        else:
            i += 1
    return out


def _fillers(words: list[dict], start: float, end: float) -> list[tuple[int, int, str]]:
    out = []
    for i, w in enumerate(words):
        key = norm(w["w"])
        before = w["s"] - (words[i - 1]["e"] if i else start)
        after = (words[i + 1]["s"] if i + 1 < len(words) else end) - w["e"]
        if FILLER_RE.match(key) or (key in ISOLATED and before >= ISOLATED_GAP and after >= ISOLATED_GAP):
            out.append((i, i, f"Hésitation : « {w['w'].strip()} »"))
    return out


def _span_to_words(words: list[dict], span: dict) -> Optional[tuple[int, int]]:
    idx = [i for i, w in enumerate(words) if span["start"] - 0.01 <= (w["s"] + w["e"]) / 2 <= span["end"] + 0.01]
    return (idx[0], idx[-1]) if idx else None


def word_cuts(words: list[dict], start: float, end: float, s: dict, spans: Optional[list[dict]]) -> list[dict]:
    """Coupes de mots (hésitations, faux départs, hors sujet) ; `spans` = plages de Claude, None sans réponse."""
    groups: list[tuple[int, int, str, str]] = []
    if s["fillers"]:
        groups += [(i, j, "filler", r) for i, j, r in _fillers(words, start, end)]
    if spans is None:
        if s["false_starts"]:
            groups += [(i, j, "false_start", r) for i, j, r in local_repeats(words)]
    else:
        for sp in spans:
            if sp["kind"] not in ("false_start", "filler", "off_topic") or not s[{"false_start": "false_starts",
                                                                                 "filler": "fillers",
                                                                                 "off_topic": "off_topic"}[sp["kind"]]]:
                continue
            ij = _span_to_words(words, sp)
            if ij:
                groups.append((*ij, sp["kind"], sp.get("reason") or ""))
    groups.sort()
    merged: list[list] = []
    for g in groups:
        if merged and merged[-1][2] == g[2] and g[0] <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], g[1])
            if g[3] not in merged[-1][3]:
                merged[-1][3] = f"{merged[-1][3]} ; {g[3]}"[:300]
        else:
            merged.append(list(g))
    half = s["breath"] / 2
    out = []
    for i, j, kind, reason in merged:
        if i == 0:
            a = start
        else:
            p = words[i - 1]["e"]
            a = p + max(MARGIN, min(words[i]["s"] - p, half))
        if j == len(words) - 1:
            b = end
        else:
            n = words[j + 1]["s"]
            b = n - max(MARGIN, min(n - words[j]["e"], half))
        if b - a >= cuts.MIN_CUT:
            out.append(_cut(a, b, kind, reason, active=kind != "off_topic"))
    return out


def detect(words: list[dict], start: float, end: float, s: dict, lv: Optional[list[float]],
           spans: Optional[list[dict]]) -> list[dict]:
    """Coupes d'une plage (sans effet de bord) : `words` = mots de la transcription, `s` = cuts.settings(…)."""
    if s.get("rhythm", "none") == "none":
        return []
    cw = words_between(words, start, end)
    return cuts.clean(silence_cuts(cw, start, end, s, lv) + word_cuts(cw, start, end, s, spans), start, end)



def ask_claude(key: str, model: str, words: list[dict], context: dict) -> tuple[list[dict], dict]:
    """Plages à couper selon Claude, en secondes de la source ({start, end, kind, reason})."""
    subject = " — ".join(x for x in (context.get("title"), context.get("hook"), context.get("reason")) if x)
    text = " ".join(f"[{i}]{w['w'].strip()}" for i, w in enumerate(words))
    content = [{"type": "text", "text": f"Vidéo : « {context.get('video') or ''} ».\nSujet du clip : {subject or 'non précisé'}."
                                        f"\nMots :\n{text}"}]
    raw, usage = claude_json(key, model, "low", SYSTEM, content, SCHEMA, 4000, "dérush du clip")
    out = []
    for c in raw.get("cuts") or []:
        try:
            i, j = sorted((int(c["from"]), int(c["to"])))
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= i < len(words) and c.get("kind") in ("false_start", "filler", "off_topic"):
            j = min(j, len(words) - 1)
            out.append({"start": words[i]["s"], "end": words[j]["e"], "kind": c["kind"], "reason": str(c.get("reason") or "")[:300]})
    return out, usage


def cached_spans(job_id: str, start: float, end: float) -> Optional[list[dict]]:
    """Réponse de Claude gardée pour une plage qui contient [start, end], ramenée à cette plage."""
    data = store.read_json(job_id, AI_FILE, {}) or {}
    for item in reversed(data.get("items") or []):
        if item["start"] <= start + AI_SLACK and item["end"] >= end - AI_SLACK:
            return [sp for sp in item["spans"] if sp["end"] > start and sp["start"] < end]
    return None


def keep_spans(job_id: str, start: float, end: float, model: str, spans: list[dict]) -> None:
    path = store.job_dir(job_id) / AI_FILE
    with store.locked(path):
        data = store.read_json(job_id, AI_FILE, {}) or {}
        items = [*(data.get("items") or []), {"start": start, "end": end, "model": model, "at": store.now(), "spans": spans}]
        store.write_json(job_id, AI_FILE, {"items": items[-AI_KEEP:]})


def _ai(job_id: str, words: list[dict], start: float, end: float, s: dict, context: dict
        ) -> tuple[Optional[list[dict]], Optional[dict], str, Optional[str]]:
    """(plages de Claude ou None, usage, source « cache » | « claude » | « local » | « error », message)."""
    spans = cached_spans(job_id, start, end)
    if spans is not None:
        return spans, None, "cache", None
    key = store.secret("anthropic_key")
    if not key:
        notice = "Sans clé Anthropic : seulement les répétitions immédiates"
        notice += " ; hors sujet indisponible." if s["off_topic"] else "."
        return None, None, "local", notice
    model = store.raw_settings().get("model_montage") or "claude-sonnet-5-5"
    try:
        spans, usage = ask_claude(key, model, words_between(words, start, end), context)
    except AnalyzeError as e:
        return None, None, "error", f"IA indisponible ({e}) : seulement les répétitions immédiates."
    keep_spans(job_id, start, end, usage.get("model") or model, spans)
    return spans, usage, "claude", None


def compute(job_id: str, job: dict, words: list[dict], src: Optional[Path], start: float, end: float,
            raw: Optional[dict], current: Optional[list[dict]] = None, context: Optional[dict] = None) -> dict:
    """Dérush d'une plage : {derush, cuts, duration (durée finale), ai, notice, usage (appel à Claude ou None)}.
    `current` : coupes actuelles du clip, dont l'état choisi par la personne est repris dans les bornes."""
    s = cuts.settings(raw)
    res = {"derush": s, "cuts": [], "duration": round(end - start, 3), "ai": "off", "notice": None, "usage": None}
    if s["rhythm"] == "none":
        return res
    spans = None
    if s["false_starts"] or s["off_topic"]:
        ctx = {"video": (job.get("source") or {}).get("title"), **(context or {})}
        spans, res["usage"], res["ai"], res["notice"] = _ai(job_id, words, start, end, s, ctx)
    found = detect(words, start, end, s, levels(src, start, end), spans)
    res["cuts"] = cuts.merge_decisions(found, cuts.clean(current, start, end))
    res["duration"] = round(cuts.final_duration({"start": start, "end": end, "derush": s, "cuts": res["cuts"]}), 3)
    return res
