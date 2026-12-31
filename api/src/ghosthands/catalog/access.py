"""Quelles partitions l'app montre et lesquelles y sont ouvertes en entier à tous. La case « publié » de l'admin de
music décide seule de la présence d'un morceau dans l'app ; un morceau qui a sa vidéo parcours (`ride_decor`) y est
ouvert à tous."""
from sqlalchemy import ColumnElement, and_

from src.models.music import MusicSheet


def listed() -> ColumnElement[bool]:
    return and_(MusicSheet.has_notes.is_(True), MusicSheet.published.is_(True))


def is_listed(s: MusicSheet) -> bool:
    return bool(s.has_notes and s.published)


def is_free(s: MusicSheet) -> bool:
    return bool(s.public_domain or s.ride_decor)
