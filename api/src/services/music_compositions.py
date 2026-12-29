"""Compositions de l'éditeur de l'app Ghost Hands : validation de la grille, sorties de l'API et export au format
notes.json de la production (pour faire une vidéo d'une proposition retenue)."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from src.core.config import settings
from src.models.music import MusicComposition, MusicCompositionSubmission

MAX_COMPOSITIONS = 200
MAX_BARS = 128
MAX_NOTES = 8000
CONSENT_TERMS = "2026-12-15.2"

# Pistes de la grille, dans l'ordre des pistes de l'app : élément, note General MIDI, membre.
LANES = (
    ("charleston_pied", 44, "pied_G"),
    ("charleston", 42, "D"),
    ("crash", 49, "D"),
    ("caisse_claire", 38, "G"),
    ("tom_aigu", 48, "D"),
    ("tom_medium", 47, "D"),
    ("tom_basse", 43, "D"),
    ("ride", 51, "D"),
    ("grosse_caisse", 36, "pied_D"),
)
# Piano, guitare, violon : la case porte la note MIDI au lieu de la piste, dans la tessiture de l'instrument.
PITCH_RANGES = {"piano": (21, 108), "guitare": (40, 88), "violon": (55, 103)}
# Note sous laquelle la case va à la main gauche (piano) ou à la basse (guitare) ; le violon n'a qu'une partie.
SPLITS = {"piano": 60, "guitare": 52, "violon": 0}
HANDS = {1: "G", 2: "D"}
# Sons proposés par instrument, le premier par défaut ; le joueur peut en changer dans le lecteur.
SOUNDS = {
    "batterie": ("standard", "power", "brush"),
    "piano": ("grand", "electric", "harpsichord"),
    "guitare": ("nylon", "steel", "electric"),
    "violon": ("violin", "pizzicato", "strings"),
}
Instrument = Literal["batterie", "piano", "guitare", "violon"]
# Pistes en plus de la principale (mode orchestre) : la composition joue jusqu'à 4 instruments ensemble.
MAX_EXTRA_TRACKS = 3


def lane_range(instrument: str) -> tuple[int, int]:
    return PITCH_RANGES.get(instrument, (0, len(LANES) - 1))


def clean_cells(notes: list[list[int]], instrument: str, steps: int) -> list[list[int]]:
    """Cases valides de la grille, une par (pas, piste ou note), triées. Aux instruments à hauteur, une 4e valeur
    impose la main (1 gauche, 2 droite, 0 selon la note de partage ; piano et guitare) et une 5e la durée en pas."""
    lo, hi = lane_range(instrument)
    pitched = instrument in PITCH_RANGES
    handed = SPLITS.get(instrument, 0) > 0
    cells: dict[tuple[int, int], list[int]] = {}
    for n in notes:
        if len(n) not in (3, 4, 5):
            continue
        step, lane, vel = n[:3]
        if not (0 <= step < steps and lo <= lane <= hi and 1 <= vel <= 127):
            continue
        hand = n[3] if len(n) >= 4 and handed and n[3] in HANDS else 0
        length = min(n[4], steps - step) if len(n) == 5 and pitched and n[4] > 0 else 0
        cells[(step, lane)] = [vel, hand, length] if length else [vel, hand] if hand else [vel]
    return [[s, lane, *rest] for (s, lane), rest in sorted(cells.items())]


def sound_of(instrument: str, sound: Optional[str]) -> Optional[str]:
    return sound if sound in SOUNDS[instrument][1:] else None


class TrackIn(BaseModel):
    instrument: Instrument
    sound: Optional[str] = Field(None, max_length=20)
    notes: list[list[int]] = Field(default_factory=list, max_length=MAX_NOTES)


class CompositionIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=80)
    instrument: Instrument = "batterie"
    sound: Optional[str] = Field(None, max_length=20)
    bpm: int = Field(..., ge=30, le=300)
    beats_per_bar: int = Field(4, ge=1, le=12)
    steps_per_beat: Literal[3, 4] = 4
    bars: int = Field(..., ge=1, le=MAX_BARS)
    notes: list[list[int]] = Field(default_factory=list, max_length=MAX_NOTES)
    # Absent (app d'avant les pistes) : les pistes en plus restent telles quelles.
    tracks: Optional[list[TrackIn]] = Field(None, max_length=MAX_EXTRA_TRACKS)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("title required")
        return v

    @property
    def steps(self) -> int:
        return self.bars * self.beats_per_bar * self.steps_per_beat

    def clean_notes(self) -> list[list[int]]:
        return clean_cells(self.notes, self.instrument, self.steps)

    def clean_tracks(self) -> Optional[list[dict]]:
        """Pistes en plus, chacune avec son instrument, son son et ses cases ; `None` quand il n'y en a pas."""
        out = [{"instrument": t.instrument, "sound": sound_of(t.instrument, t.sound),
                "notes": clean_cells(t.notes, t.instrument, self.steps)} for t in self.tracks or []]
        return out or None


class CompositionUpdate(CompositionIn):
    version: int = Field(..., ge=1)


class SubmissionIn(BaseModel):
    credit_name: str = Field(..., min_length=1, max_length=80)
    level: Optional[int] = Field(None, ge=1, le=5)
    consent: Literal[True]
    terms: str = Field(..., max_length=20)
    friends_only: bool = False


def apply(c: MusicComposition, body: CompositionIn) -> None:
    c.title = body.title
    c.instrument = body.instrument
    c.sound = sound_of(body.instrument, body.sound)
    c.bpm = body.bpm
    c.beats_per_bar = body.beats_per_bar
    c.steps_per_beat = body.steps_per_beat
    c.bars = body.bars
    c.notes = body.clean_notes()
    if body.tracks is None and c.tracks:
        body = body.model_copy(update={"tracks": [TrackIn(**t) for t in c.tracks]})
    c.tracks = body.clean_tracks()


def _iso(d) -> Optional[str]:
    return d.isoformat() + "Z" if d else None


def snapshot(c: MusicComposition) -> dict:
    return {"title": c.title, "instrument": c.instrument, "sound": c.sound, "bpm": c.bpm, "beats_per_bar": c.beats_per_bar,
            "steps_per_beat": c.steps_per_beat, "bars": c.bars, "notes": c.notes, "tracks": c.tracks or [], "version": c.version}


def submission_out(s: Optional[MusicCompositionSubmission]) -> Optional[dict]:
    if s is None:
        return None
    return {"status": s.status, "credit_name": s.credit_name, "version": s.snapshot.get("version"), "level": s.level,
            "created_at": _iso(s.created_at), "reviewed_at": _iso(s.reviewed_at)}


def summary_out(c: MusicComposition, s: Optional[MusicCompositionSubmission] = None) -> dict:
    return {"id": c.id, "title": c.title, "instrument": c.instrument, "sound": c.sound, "bpm": c.bpm, "beats_per_bar": c.beats_per_bar,
            "steps_per_beat": c.steps_per_beat, "bars": c.bars, "note_count": len(c.notes or []),
            "version": c.version, "updated_at": _iso(c.updated_at), "submission": submission_out(s),
            "image": f"/api/music/app/images/{c.image}" if c.image else None,
            "background": f"/api/music/app/images/{c.background}" if c.background else None, "backdrop": c.backdrop}


def share_url(token: Optional[str]) -> Optional[str]:
    return f"{settings.MUSIC_URL.rstrip('/')}/g/{token}" if token else None


def composition_out(c: MusicComposition, s: Optional[MusicCompositionSubmission] = None) -> dict:
    return {**summary_out(c, s), "notes": c.notes, "tracks": c.tracks or [], "created_at": _iso(c.created_at),
            "share_url": share_url(c.share_token), "remix_of_id": c.remix_of_id}


def grid_out(snap: dict) -> dict:
    """Grille seule, pour une page partagée ou la communauté (ni auteur, ni identifiant interne)."""
    return {**{k: snap[k] for k in ("title", "instrument", "bpm", "beats_per_bar", "steps_per_beat", "bars", "notes")},
            "sound": snap.get("sound"), "tracks": snap.get("tracks") or []}


def track_cells(snap: dict, track: int) -> Optional[list[list[int]]]:
    """Cases d'une piste (0 = la principale) ; `None` si la piste n'existe pas."""
    if track == 0:
        return snap["notes"]
    extra = snap.get("tracks") or []
    return extra[track - 1]["notes"] if track <= len(extra) else None


class RemixIn(BaseModel):
    token: Optional[str] = Field(None, max_length=32)
    submission_id: Optional[int] = None


def remix_title(title: str, suffix: str = " (remix)") -> str:
    return title[: 80 - len(suffix)] + suffix


def community_out(s: MusicCompositionSubmission, votes: int, voted: bool, with_notes: bool = False) -> dict:
    snap = s.snapshot
    out = {"id": s.id, "status": s.status, "credit_name": s.credit_name, "votes": votes, "voted": voted,
           "created_at": _iso(s.created_at), **grid_out(snap)}
    if not with_notes:
        out.pop("notes")
        out["note_count"] = len(snap["notes"])
        out.pop("tracks")
    return out


def _pitched_notes(snap: dict, step: float) -> list[dict]:
    """Une note tient sa durée si elle en a une, sinon jusqu'à la suivante de la même main (ou partie), une mesure au
    plus."""
    split = SPLITS[snap["instrument"]]
    bar = snap["beats_per_bar"] * snap["steps_per_beat"]
    end = snap["bars"] * bar
    cells = sorted(snap["notes"])

    def main_of(cell: list[int]) -> str:
        return HANDS[cell[3]] if len(cell) >= 4 and cell[3] in HANDS else ("D" if cell[1] >= split else "G")

    onsets: dict[str, list[int]] = {"D": [], "G": []}
    for cell in cells:
        onsets[main_of(cell)].append(cell[0])
    notes = []
    for cell in cells:
        s, p, vel = cell[:3]
        main = main_of(cell)
        nxt = next((o for o in onsets[main] if o > s), end)
        held = cell[4] if len(cell) == 5 else 0
        length = max(1, min(held, end - s) if held else min(nxt, end, s + bar) - s)
        notes.append({"t": round(s * step, 4), "d": round(length * step, 4), "p": p, "v": vel, "main": main,
                      "role": "instrument"})
    return notes


def production_notes(snap: dict) -> dict:
    """Format notes.json de la production (mêmes clés que `music_service.compact_notes` lit)."""
    step = 60.0 / snap["bpm"] / snap["steps_per_beat"]
    notes = []
    if snap["instrument"] in PITCH_RANGES:
        notes = _pitched_notes(snap, step)
    else:
        for s, lane, vel, *_ in snap["notes"]:
            element, pitch, membre = LANES[lane]
            notes.append({"t": round(s * step, 4), "d": 0.1, "p": pitch, "v": vel,
                          "main": "D" if membre in ("D", "pied_D") else "G", "element": element, "membre": membre})
    return {"instrument": snap["instrument"], "titre": snap["title"], "bpm": snap["bpm"],
            "mesure": f"{snap['beats_per_bar']}/4",
            "duree": round(snap["bars"] * snap["beats_per_bar"] * snap["steps_per_beat"] * step, 3), "notes": notes}
