"""Gestes du feed, likes et traits des morceaux du catalogue. Une carte du feed se nomme par une clé courte :
`s<id>` pour un morceau du catalogue, `p<id>` pour une publication de la communauté."""
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String

from src.core.database import Base
from src.core.time import utcnow

USERS = "users.id"


class GhFeedEvent(Base):
    __tablename__ = "gh_feed_events"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), nullable=True, index=True)
    install_id = Column(String(40), nullable=False, index=True)
    item = Column(String(12), nullable=False, index=True)
    action = Column(String(12), nullable=False)
    ms = Column(Integer, nullable=False, default=0)
    at = Column(DateTime, nullable=False, default=utcnow, index=True)


class GhSheetLike(Base):
    __tablename__ = "gh_sheet_likes"

    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey(USERS, ondelete="CASCADE"), primary_key=True, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)


STYLES = ("classical", "baroque", "romantic", "opera", "film", "game", "anime", "musical", "pop", "rock", "metal", "punk",
          "indie", "electro", "house", "techno", "lofi", "ambient", "hiphop", "rnb", "soul", "funk", "disco", "jazz", "blues",
          "ragtime", "gospel", "hymn", "country", "folk", "celtic", "latin", "reggae", "kpop", "jpop", "chanson", "world",
          "christmas", "kids")


class GhSheetTraits(Base):
    """Tempo et densité lus une fois dans les notes d'un morceau du catalogue (recalculés si elles changent), style
    posé par l'admin."""
    __tablename__ = "gh_sheet_traits"

    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), primary_key=True)
    bpm = Column(Integer, nullable=True)
    density = Column(Float, nullable=True)
    style = Column(String(24), nullable=True)
    computed_at = Column(DateTime, nullable=False, default=utcnow)
