"""Compositions de l'éditeur de l'app Ghost Hands : validation de la grille, sorties de l'API et export au format
notes.json de la production (pour faire une vidéo d'une proposition retenue)."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from src.models.music import MusicComposition, MusicCompositionSubmission

MAX_COMPOSITIONS = 200
MAX_BARS = 128
MAX_NOTES = 8000
CONSENT_TERMS = "2026-12-15"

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


class CompositionIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=80)
    instrument: Literal["batterie"] = "batterie"
    bpm: int = Field(..., ge=30, le=300)
    beats_per_bar: int = Field(4, ge=1, le=12)
    steps_per_beat: Literal[3, 4] = 4
    bars: int = Field(..., ge=1, le=MAX_BARS)
    notes: list[list[int]] = Field(default_factory=list, max_length=MAX_NOTES)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("title required")
        return v

    def clean_notes(self) -> list[list[int]]:
        """Cases valides de la grille, une par (pas, piste), triées."""
        steps = self.bars * self.beats_per_bar * self.steps_per_beat
        cells: dict[tuple[int, int], int] = {}
        for n in self.notes:
            if len(n) != 3:
                continue
            step, lane, vel = n
            if 0 <= step < steps and 0 <= lane < len(LANES) and 1 <= vel <= 127:
                cells[(step, lane)] = vel
        return [[s, lane, v] for (s, lane), v in sorted(cells.items())]


class CompositionUpdate(CompositionIn):
    version: int = Field(..., ge=1)


class SubmissionIn(BaseModel):
    credit_name: str = Field(..., min_length=1, max_length=80)
    consent: Literal[True]
    terms: str = Field(..., max_length=20)


def apply(c: MusicComposition, body: CompositionIn) -> None:
    c.title = body.title
    c.instrument = body.instrument
    c.bpm = body.bpm
    c.beats_per_bar = body.beats_per_bar
    c.steps_per_beat = body.steps_per_beat
    c.bars = body.bars
    c.notes = body.clean_notes()


def _iso(d) -> Optional[str]:
    return d.isoformat() + "Z" if d else None


def snapshot(c: MusicComposition) -> dict:
    return {"title": c.title, "instrument": c.instrument, "bpm": c.bpm, "beats_per_bar": c.beats_per_bar,
            "steps_per_beat": c.steps_per_beat, "bars": c.bars, "notes": c.notes, "version": c.version}


def submission_out(s: Optional[MusicCompositionSubmission]) -> Optional[dict]:
    if s is None:
        return None
    return {"status": s.status, "credit_name": s.credit_name, "version": s.snapshot.get("version"),
            "created_at": _iso(s.created_at), "reviewed_at": _iso(s.reviewed_at)}


def summary_out(c: MusicComposition, s: Optional[MusicCompositionSubmission] = None) -> dict:
    return {"id": c.id, "title": c.title, "instrument": c.instrument, "bpm": c.bpm, "beats_per_bar": c.beats_per_bar,
            "steps_per_beat": c.steps_per_beat, "bars": c.bars, "note_count": len(c.notes or []),
            "version": c.version, "updated_at": _iso(c.updated_at), "submission": submission_out(s)}


def composition_out(c: MusicComposition, s: Optional[MusicCompositionSubmission] = None) -> dict:
    return {**summary_out(c, s), "notes": c.notes, "created_at": _iso(c.created_at)}


def production_notes(snap: dict) -> dict:
    """Format notes.json de la production (mêmes clés que `music_service.compact_notes` lit)."""
    step = 60.0 / snap["bpm"] / snap["steps_per_beat"]
    notes = []
    for s, lane, vel in snap["notes"]:
        element, pitch, membre = LANES[lane]
        notes.append({"t": round(s * step, 4), "d": 0.1, "p": pitch, "v": vel,
                      "main": "D" if membre in ("D", "pied_D") else "G", "element": element, "membre": membre})
    return {"instrument": snap["instrument"], "titre": snap["title"], "bpm": snap["bpm"],
            "mesure": f"{snap['beats_per_bar']}/4",
            "duree": round(snap["bars"] * snap["beats_per_bar"] * snap["steps_per_beat"] * step, 3), "notes": notes}
