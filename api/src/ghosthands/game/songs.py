"""Morceau jouable au jeu : une partition du catalogue ou une publication de la communauté. Le jeu, le classement et les
défis ne voient que ce qui suit : où ranger les scores, les instants des notes jouées et qui peut s'y classer."""
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.ghosthands.social.posts import service as posts
from src.ghosthands.social.posts.access import playable_ids
from src.models.music import MusicSheet
from src.models.user import User
from src.services import music_service as ms


@dataclass
class Song:
    kind: str
    id: int
    title: str
    onsets: list[float]
    # Le compte peut-il jouer le morceau entier sans abonnement (pas un aperçu) ?
    free: bool

    def col(self, model):
        return model.sheet_id if self.kind == "sheet" else model.post_id

    def keys(self) -> dict:
        return {"sheet_id": self.id} if self.kind == "sheet" else {"post_id": self.id}

    def claim(self) -> dict:
        return {"sid": self.id} if self.kind == "sheet" else {"pid": self.id}

    def link(self, level: str) -> str:
        return f"/game/{self.id}?level={level}" if self.kind == "sheet" else f"/game/{self.id}?source=community&level={level}"


async def sheet(db: AsyncSession, sheet_id: int) -> Song:
    s = await db.get(MusicSheet, sheet_id)
    data = ms.load_notes(s.id) if s is not None and s.has_notes and s.published else None
    if data is None:
        raise HTTPException(404, "not_found")
    return Song("sheet", s.id, s.piece_title or "", [n[0] for n in data["notes"] if n[5] == 1], bool(s.public_domain))


async def post(db: AsyncSession, post_id: int, viewer: Optional[User]) -> Song:
    s = await posts.find(db, post_id, viewer)
    snap = s.snapshot
    step = 60.0 / snap["bpm"] / snap["steps_per_beat"]
    return Song("post", s.id, snap.get("title") or "", sorted(cell[0] * step for cell in snap["notes"]),
                s.id in await playable_ids(db, viewer, [s]))

