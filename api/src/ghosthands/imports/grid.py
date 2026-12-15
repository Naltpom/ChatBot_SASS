"""Notes lues sur une partition -> grille de l'éditeur (cases `[pas, note, vélocité, main, durée]`)."""
import math
import re
from typing import Optional

from src.services import music_compositions as mc

VELOCITY = 90
DEFAULT_BPM = 90


def _steps_per_beat(onsets: list[float]) -> int:
    """Doubles croches (4 pas par noire) ou triolets (3), selon la grille où tombent le mieux les débuts de notes."""
    def error(spb: int) -> float:
        return sum(abs(o * spb - round(o * spb)) for o in onsets)
    return 3 if onsets and error(3) < error(4) * 0.5 else 4


def _in_range(pitch: int, lo: int, hi: int) -> int:
    while pitch < lo:
        pitch += 12
    while pitch > hi:
        pitch -= 12
    return pitch


def clean_title(name: Optional[str]) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", name or "")
    stem = " ".join(re.sub(r"[_\-]+", " ", stem).split())[:80]
    return stem or "Imported score"


def to_composition(reading: dict, instrument: str, title: str) -> mc.CompositionIn:
    """Portée du haut = main droite, les autres = main gauche (piano) ; notes ramenées par octaves dans la tessiture ;
    chaque note garde sa durée écrite."""
    parts: list[list[list[float]]] = reading.get("parts") or []
    onsets = [n[0] for part in parts for n in part]
    spb = _steps_per_beat(onsets)
    bar_quarters = reading.get("beats", 4) * 4 / reading.get("beat_type", 4)
    beats = min(12, max(1, round(bar_quarters)))
    per_bar = beats * spb
    lo, hi = mc.lane_range(instrument)
    split = mc.SPLITS.get(instrument, 0)
    two_hands = split > 0 and len(parts) > 1
    cells = []
    for i, part in enumerate(parts):
        for start, length, pitch in part:
            step = round(start * spb)
            if step >= mc.MAX_BARS * per_bar:
                continue
            p = _in_range(int(pitch), lo, hi)
            hand = (2 if i == 0 else 1) if two_hands else 0
            if hand and (hand == 2) == (p >= split):
                hand = 0
            cells.append([step, p, VELOCITY, hand, max(1, round(length * spb))])
    end = max((c[0] + 1 for c in cells), default=1)
    bars = min(mc.MAX_BARS, max(1, math.ceil(end / per_bar)))
    tempo = reading.get("tempo") or DEFAULT_BPM
    return mc.CompositionIn(title=title, instrument=instrument, bpm=min(300, max(30, tempo)), beats_per_bar=beats,
                            steps_per_beat=spb, bars=bars, notes=cells[:mc.MAX_NOTES])
