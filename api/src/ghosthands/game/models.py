"""Meilleur score de chaque compte au jeu de rythme de l'app, par morceau du catalogue et par mode (chrono en ms au
speedrun)."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, SmallInteger, String, UniqueConstraint

from src.core.database import Base
from src.core.time import utcnow


class GhGameScore(Base):
    __tablename__ = "gh_game_scores"
    __table_args__ = (UniqueConstraint("sheet_id", "level", "user_id", name="uq_gh_game_score"),)

    id = Column(Integer, primary_key=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=False)
    level = Column(String(12), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    score = Column(Integer, nullable=False)
    stars = Column(SmallInteger, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
