"""Morceau jouable au jeu : une partition du catalogue ou une publication de la communauté. Le jeu, le classement et les
défis ne voient que ce qui suit : où ranger les scores, les instants des notes jouées et qui peut s'y classer."""
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import and_
from sqlalchemy.ext.asyncio import AsyncSession

from src.ghosthands.ads import service as ads
from src.ghosthands.catalog import today
from src.ghosthands.social.posts import service as posts
from src.models.music import MusicSheet
from src.models.user import User
from src.services import music_compositions as mc
from src.services import music_service as ms


@dataclass
class Song:
    kind: str
    id: int
    title: str
    onsets: list[float]
    # Le compte peut-il jouer le morceau entier sans abonnement (pas un aperçu) ?
    free: bool
    # Piste jouée d'une publication à plusieurs instruments ; les défis ne portent que sur la principale.
    track: int = 0

    def col(self, model):
        return model.sheet_id if self.kind == "sheet" else model.post_id

    def scores(self, model):
        """Lignes de ce morceau et de cette piste dans la table des scores."""
        return and_(self.col(model) == self.id, model.track == self.track)

    def keys(self) -> dict:
        return {"sheet_id": self.id} if self.kind == "sheet" else {"post_id": self.id}

    def claim(self) -> dict:
        return {"sid" if self.kind == "sheet" else "pid": self.id, **({"trk": self.track} if self.track else {})}

    def link(self, level: str) -> str:
        return f"/game/{self.id}?level={level}" if self.kind == "sheet" else f"/game/{self.id}?source=community&level={level}"


async def sheet(db: AsyncSession, sheet_id: int, viewer: Optional[User] = None) -> Song:
    s = await db.get(MusicSheet, sheet_id)
    data = ms.load_notes(s.id) if s is not None and s.has_notes and s.published else None
    if data is None:
        raise HTTPException(404, "not_found")
    free = await today.is_open(db, s) or await ads.song_until(db, viewer, s.id) is not None
    return Song("sheet", s.id, s.piece_title or "", [n[0] for n in data["notes"] if n[5] == 1], free)


async def post(db: AsyncSession, post_id: int, viewer: Optional[User], track: int = 0) -> Song:
    s = await posts.find(db, post_id, viewer)
    snap = s.snapshot
    cells = mc.track_cells(snap, track)
    if cells is None:
        raise HTTPException(404, "not_found")
    step = 60.0 / snap["bpm"] / snap["steps_per_beat"]
    return Song("post", s.id, snap.get("title") or "", sorted(cell[0] * step for cell in cells), True, track)

