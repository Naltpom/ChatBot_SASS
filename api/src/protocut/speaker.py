"""Cadrage « Qui parle » : quand plusieurs personnes sont à l'image, le cadre montre celle qui parle, et parfois une
autre pour ses réactions, en plans fixes coupés comme au montage (docs/PROTO_CUT.md, « Cadrage Qui parle »).

- `observe` : visages (YuNet, avec le nez et les coins de la bouche) sur des images de 360 px, SCAN_FPS par seconde,
  et vignettes de la bouche et du haut du visage de chacun ;
- `persons` : visages reliés d'une image à l'autre, gardés s'ils sont vus sur au moins MIN_PRESENCE des images ;
- `mouth_activity` : différence de la bouche d'une image à l'autre, moins celle du haut du visage (mouvement de la
  tête, lumière) ;
- `sentences` et `turns` : phrases (mots d'un même segment Whisper, coupés aux silences de SENTENCE_GAP ou plus),
  chacune donnée à la personne dont la bouche bouge le plus ; sans écart net (× LEAD_RATIO), la personne d'avant garde
  la parole ;
- `cut_plan` : plan de coupe, fonction pure et déterministe (règles R1 à R4 de la doc), durées mesurées sur le temps
  du clip final, coupes placées sur le temps de la source ;
- `layout` : le tout, et les plans [(t, x du nez)] pour reframe.crop_filter.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Iterable, Optional

import numpy as np

from . import reframe

SCAN_FPS = 6.0
MIN_PRESENCE = 0.30
SENTENCE_GAP = 0.5
LEAD_RATIO = 1.3
MIN_SHOT = 2.0
REACTION_AFTER = 8.0
REACTION_SPAN = (2.0, 3.0)
REACTION_AIM = 2.5
EPS = 1e-6

Turn = tuple[float, float, int]   # (début, fin, personne) en secondes de la source


@dataclass
class Face:
    box: tuple[float, float, float, float]   # x, y, w, h en parts de l'image
    nose_x: float                            # parts de la largeur
    mouth: np.ndarray
    upper: np.ndarray


@dataclass
class Person:
    faces: dict[int, Face]                   # image échantillonnée → visage
    x: float                                 # nez, médiane, parts de la largeur


def _patch(gray, box) -> np.ndarray:
    p = reframe._gray_patch(gray, box, (24, 16))
    return p - float(p.mean())


def _face(gray, f: tuple, width: int, height: int) -> Face:
    x, y, w, h, _, nx, ny, lx, ly, rx, ry = f[:11]
    mw = max(abs(rx - lx), 0.25 * w)
    mx, my = (lx + rx) / 2, (ly + ry) / 2
    dy = max(my - ny, 0.08 * h)
    top = ny + 0.3 * dy
    mouth = _patch(gray, (mx - 0.75 * mw, top, 1.5 * mw, my + dy - top))
    upper = _patch(gray, (x + 0.2 * w, y + 0.2 * h, 0.6 * w, 0.3 * h))
    return Face((x / width, y / height, w / width, h / height), nx / width, mouth, upper)


def observe(frames: Iterable[tuple[float, object]], detector) -> tuple[list[float], list[list[Face]]]:
    """(instants des images, visages de chaque image). `detector.landmarks(img)` rend les visages en pixels avec le
    nez et les coins de la bouche (reframe.Faces)."""
    import cv2
    times: list[float] = []
    seen: list[list[Face]] = []
    for t, img in frames:
        height, width = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        times.append(float(t))
        seen.append([_face(gray, f, width, height) for f in detector.landmarks(img, min_size=28)])
    return times, seen


def _center(faces: dict[int, Face]) -> tuple[float, float, float]:
    boxes = [f.box for f in faces.values()]
    return (sum(b[0] + b[2] / 2 for b in boxes) / len(boxes), sum(b[1] + b[3] / 2 for b in boxes) / len(boxes),
            sum(max(b[2], b[3]) for b in boxes) / len(boxes))


def _same_place(a: dict[int, Face], b: dict[int, Face]) -> bool:
    ax, ay, asz = _center(a)
    bx, by, bsz = _center(b)
    size = max(asz, bsz)
    return abs(ax - bx) < 0.75 * size and abs(ay - by) < 0.75 * size


def persons(seen: list[list[Face]]) -> list[Person]:
    """Personnes de gauche à droite : visages reliés d'une image à l'autre ; deux pistes jamais vues ensemble et au même
    endroit sont la même personne (visage perdu un moment) ; vue sur moins de MIN_PRESENCE des images : écartée."""
    per = [(k, [((*f.box, i), f.box[2] * f.box[3]) for i, f in enumerate(row)]) for k, row in enumerate(seen)]
    tracks = reframe._link(per, gate=1.0, max_gap=int(SCAN_FPS), min_size=0.05)
    groups: list[dict[int, Face]] = []
    for tr in sorted(tracks, key=lambda tr: (-len(tr), tr[0][0])):
        faces = {k: seen[k][box[4]] for k, box, _ in tr}
        home = next((g for g in groups if not g.keys() & faces.keys() and _same_place(g, faces)), None)
        if home is None:
            groups.append(faces)
        else:
            home.update(faces)
    kept = [g for g in groups if len(g) >= MIN_PRESENCE * len(seen) - EPS]
    return sorted((Person(g, median(f.nose_x for f in g.values())) for g in kept), key=lambda p: p.x)


def mouth_activity(person: Person) -> dict[int, float]:
    """Activité de la bouche sur chaque image où la personne est vue aussi sur l'image d'avant."""
    out: dict[int, float] = {}
    for k, f in person.faces.items():
        prev = person.faces.get(k - 1)
        if prev is None:
            continue
        moved = float(np.abs(f.mouth - prev.mouth).mean())
        head = float(np.abs(f.upper - prev.upper).mean())
        out[k] = max(0.0, moved - head)
    return out


def sentences(words: list[dict], gap: float = SENTENCE_GAP) -> list[tuple[float, float]]:
    """Phrases (début, fin) : mots qui se suivent dans un même segment Whisper, coupés aux silences de `gap` ou plus."""
    out: list[list[float]] = []
    prev: Optional[dict] = None
    for w in sorted(words, key=lambda w: w["s"]):
        if prev is not None and w.get("seg") == prev.get("seg") and w["s"] - prev["e"] < gap - EPS:
            out[-1][1] = max(out[-1][1], w["e"])
        else:
            out.append([w["s"], w["e"]])
        prev = w
    return [(a, b) for a, b in out]


def turns(spans: list[tuple[float, float]], times: list[float], activity: list[dict[int, float]]) -> list[Turn]:
    """Chaque phrase donnée à la personne dont la bouche bouge le plus (moyenne sur la phrase) si elle dépasse la
    suivante de LEAD_RATIO, sinon à la personne d'avant. Avant la première personne désignée : celle-là. Aucune
    mesure : []."""
    half = 0.5 / SCAN_FPS
    said: list[tuple[float, float, Optional[int]]] = []
    prev: Optional[int] = None
    for s, e in spans:
        ks = [k for k, t in enumerate(times) if s - half <= t <= e + half]
        means = []
        for p, act in enumerate(activity):
            vals = [act[k] for k in ks if k in act]
            if vals:
                means.append((sum(vals) / len(vals), p))
        means.sort(key=lambda m: (-m[0], m[1]))
        best = means[0] if means and means[0][0] > 0 else None
        clear = best is not None and (len(means) < 2 or best[0] > LEAD_RATIO * means[1][0])
        who = best[1] if best is not None and (clear or prev is None) else prev
        said.append((s, e, who))
        prev = who
    first = next((w for _, _, w in said if w is not None), None)
    if first is None:
        return []
    return [(s, e, first if w is None else w) for s, e, w in said]


def cut_plan(said: list[Turn], word_starts: list[float], kept: list[tuple[float, float]], people: int) -> list[dict]:
    """Plan de coupe [{start, end, person, role: "speaker"|"reaction"}] en secondes de la source, du début à la fin du
    clip. `kept` : passages gardés du clip (cuts.kept_ranges, le clip entier sans coupe). Durées comptées sur le temps
    du clip final ; une coupe tombe au début d'un mot gardé.
    R1 chaque plan dure au moins MIN_SHOT ; R2 coupes aux débuts de mots ; R3 la parole change → coupe vers la
    nouvelle personne au premier début de mot où le plan en cours a MIN_SHOT ; R4 après REACTION_AFTER sur la même
    personne qui parle, réaction de REACTION_SPAN sur une autre, puis retour ; jamais de réaction en premier ni en
    dernier plan."""
    if not kept or not said:
        return []
    ranges, total = [], 0.0
    for a, b in kept:
        ranges.append((a, b, total))
        total += b - a

    def final(t: float) -> float:
        for a, b, off in ranges:
            if t < a:
                return off
            if t < b:
                return off + t - a
        return total

    cands = sorted((final(s), s) for s in set(word_starts) if any(a <= s < b for a, b, _ in ranges))
    cands = [(ft, s) for ft, s in cands if EPS < ft <= total - MIN_SHOT + EPS]
    spoken = sorted((final(s), p) for s, e, p in said if final(e) - final(s) > EPS)
    if not spoken:
        return []

    def speaker_at(ft: float) -> int:
        return next((p for s, p in reversed(spoken) if s <= ft + EPS), spoken[0][1])

    def changes(a: float, b: float, shown: int) -> bool:
        return any(a + EPS < s < b and p != shown for s, p in spoken)

    def reaction_target(ft: float, shown: int) -> int:
        last = next((p for s, p in reversed(spoken) if s <= ft + EPS and p != shown), None)
        return last if last is not None else min(p for p in range(people) if p != shown)

    def reaction_end(i: int, ft: float) -> Optional[tuple[float, float]]:
        lo, hi = ft + REACTION_SPAN[0] - EPS, ft + REACTION_SPAN[1] + EPS
        fits = [c for c in cands[i + 1:] if lo <= c[0] <= hi]
        return min(fits, key=lambda c: (abs(c[0] - ft - REACTION_AIM), c[0])) if fits else None

    shots = [[0.0, kept[0][0], spoken[0][1], "speaker"]]
    run_from = 0.0
    for i, (ft, src) in enumerate(cands):
        begin, _, shown, _ = shots[-1]
        if ft - begin < MIN_SHOT - EPS:
            continue
        spk = speaker_at(ft)
        if spk != shown:
            shots.append([ft, src, spk, "speaker"])
            run_from = ft
            continue
        if people < 2 or ft - run_from < REACTION_AFTER - EPS:
            continue
        back = reaction_end(i, ft)
        if back is None or changes(ft, back[0] + MIN_SHOT, shown):
            continue
        shots += [[ft, src, reaction_target(ft, shown), "reaction"], [back[0], back[1], shown, "speaker"]]
        run_from = back[0]
    ends = [s[1] for s in shots[1:]] + [kept[-1][1]]
    return [{"start": round(float(s[1]), 3), "end": round(float(e), 3), "person": s[2], "role": s[3]}
            for s, e in zip(shots, ends)]


def crop_shots(shots: list[dict], people: list[Person], times: list[float], clip_start: float,
               crop_frac: float) -> list[tuple[float, float]]:
    """[(t relatif au début du clip, x du centre du cadre)] pour reframe.crop_filter : nez de la personne du plan
    (médiane sur le plan, sinon sur tout le clip), gardé dans l'image."""
    half = crop_frac / 2
    out = []
    for sh in shots:
        p = people[sh["person"]]
        xs = [f.nose_x for k, f in p.faces.items() if sh["start"] - EPS <= times[k] < sh["end"]]
        x = median(xs) if xs else p.x
        out.append((round(sh["start"] - clip_start, 2), min(max(x, half), 1 - half)))
    return out


def analyze(frames: Iterable[tuple[float, object]], detector, words: list[dict]) -> tuple[list[float], list[Person], list[Turn]]:
    """(instants des images, personnes, phrases avec la personne qui parle) ; phrases vides sous deux personnes."""
    times, seen = observe(frames, detector)
    people = persons(seen)
    if len(people) < 2:
        return times, people, []
    return times, people, turns(sentences(words), times, [mouth_activity(p) for p in people])


def layout(video: Path, start: float, end: float, words: list[dict], kept: list[tuple[float, float]],
           crop_frac: float) -> tuple[list[tuple[float, float]], dict]:
    """(plans pour reframe.crop_filter, plan gardé sur le clip {"persons": nombre, "shots": cut_plan}). Plans vides
    (moins de deux personnes, aucune phrase, vidéo illisible) : le rendu prend le cadrage « auto »."""
    began = time.monotonic()
    try:
        detector = reframe.Faces()
    except ImportError:
        return [], {"persons": 0, "shots": []}
    words = [w for w in words if start - EPS <= w["s"] < end]
    frames = reframe._iter_frames(video, start, end, SCAN_FPS)
    try:
        times, people, said = analyze(frames, detector, words)
    finally:
        frames.close()
    shots = cut_plan(said, [w["s"] for w in words], kept, len(people)) if said else []
    crop = crop_shots(shots, people, times, start, crop_frac) if shots else []
    print(f"[qui parle] {len(people)} personne(s), {len(shots)} plan(s), {time.monotonic() - began:.1f} s", flush=True)
    return crop, {"persons": len(people), "shots": shots}
