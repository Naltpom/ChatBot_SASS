"""Niveau d'un morceau, de 1 (débutant) à 5 (expert), lu dans ses notes : densité de jeu au plus fort du morceau,
accords, sauts de la main. Le même calcul sert au catalogue et aux morceaux de la communauté."""
from typing import Iterable

from src.services.music_compositions import production_notes

LEVELS = (1, 2, 3, 4, 5)
WINDOW = 2.0
HOP = 0.5
SAME_ONSET = 0.03
PEAK = 0.85
# Seuils des niveaux 2 à 5 par instrument, calés sur le catalogue (comptines au niveau 1, virtuosité au 5) : deux mains au
# piano et les grooves de batterie font plus de notes par seconde qu'une mélodie à la même difficulté.
THRESHOLDS = {"piano": (4.5, 7.0, 13.0, 17.5), "batterie": (5.0, 7.5, 9.5, 12.0), "guitare": (3.0, 4.5, 6.0, 8.0)}
MELODY_THRESHOLDS = (3.0, 5.0, 7.5, 10.5)

Event = tuple[float, int, int]


def _peak_density(times: list[float]) -> float:
    """Notes par seconde dans une fenêtre glissante de WINDOW s, au 85e centile : un passage isolé ne fait pas le
    niveau, un morceau dense partout si."""
    if not times:
        return 0.0
    end = times[-1]
    counts, lo, hi, start = [], 0, 0, 0.0
    while start <= end:
        while lo < len(times) and times[lo] < start:
            lo += 1
        while hi < len(times) and times[hi] < start + WINDOW:
            hi += 1
        counts.append((hi - lo) / WINDOW)
        start += HOP
    counts.sort()
    return counts[min(len(counts) - 1, int(PEAK * len(counts)))]


def _chord_share(times: list[float]) -> float:
    onsets: list[int] = []
    last = None
    for t in times:
        if last is not None and t - last <= SAME_ONSET:
            onsets[-1] += 1
        else:
            onsets.append(1)
            last = t
    return sum(1 for n in onsets if n >= 3) / len(onsets) if onsets else 0.0


def _jump_bonus(events: list[Event]) -> float:
    """Grands écarts d'une note à la suivante dans la même main (instruments à hauteur)."""
    last: dict[int, int] = {}
    jumps: list[int] = []
    for _, pitch, hand in events:
        if hand in last:
            jumps.append(abs(pitch - last[hand]))
        last[hand] = pitch
    if not jumps:
        return 0.0
    mean = sum(jumps) / len(jumps)
    return 1.5 if mean > 12 else 0.75 if mean > 7 else 0.0


def score(events: Iterable[Event], pitched: bool) -> float:
    ordered = sorted(events)
    times = [e[0] for e in ordered]
    s = _peak_density(times) + 2.5 * _chord_share(times)
    return s + (_jump_bonus(ordered) if pitched else 0.0)


def level(events: Iterable[Event], instrument: str) -> int:
    s = score(events, instrument != "batterie")
    return 1 + sum(1 for t in THRESHOLDS.get(instrument, MELODY_THRESHOLDS) if s >= t)


def sheet_level(data: dict, instrument: str) -> int:
    """Notes compactées du catalogue `[t, d, p, v, main, rôle, …]` : seule la partie de l'élève (rôle 1) compte."""
    rows = [n for n in data.get("notes") or [] if len(n) >= 3]
    own = [n for n in rows if len(n) >= 6 and n[5] == 1] or rows
    return level(((float(n[0]), int(n[2]), int(n[4]) if len(n) >= 5 else 0) for n in own), instrument)


def adjusted(auto: int, wanted: int | None) -> int:
    """Le créateur ajuste le niveau calculé d'un cran au plus."""
    if wanted is None:
        return auto
    return max(LEVELS[0], min(LEVELS[-1], max(auto - 1, min(auto + 1, wanted))))


def composition_level(snap: dict) -> int:
    """Copie d'une composition de l'app : ses notes telles que la production les lirait."""
    notes = production_notes(snap)["notes"]
    return level(((n["t"], n["p"], 0 if n["main"].startswith("G") else 1) for n in notes), snap["instrument"])
