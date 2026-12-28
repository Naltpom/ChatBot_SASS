"""Quelles partitions l'app montre et lesquelles y sont ouvertes en entier à tous. Un morceau qui a sa vidéo parcours
(`ride_decor`) est dans l'app et ouvert à tous, même sous droits et même s'il n'est pas en vente sur la boutique."""
from sqlalchemy import ColumnElement, and_, or_

from src.models.music import MusicSheet


def listed() -> ColumnElement[bool]:
    return and_(MusicSheet.has_notes.is_(True),
                or_(MusicSheet.published.is_(True), MusicSheet.ride_decor.is_not(None)))


def is_listed(s: MusicSheet) -> bool:
    return bool(s.has_notes and (s.published or s.ride_decor))


def is_free(s: MusicSheet) -> bool:
    return bool(s.public_domain or s.ride_decor)
