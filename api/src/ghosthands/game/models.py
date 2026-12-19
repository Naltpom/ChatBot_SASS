"""Meilleur score de chaque compte au jeu de rythme de l'app, par morceau du catalogue et par mode (chrono en ms au
speedrun)."""
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, SmallInteger, String, UniqueConstraint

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


class GhGameTrial(Base):
    """Partie Difficile gratuite d'un compte sans abonnement : une par jour (heure de Paris), comptée par l'API."""
    __tablename__ = "gh_game_trials"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day = Column(Date, primary_key=True)


class GhChallenge(Base):
    """Défi envoyé à un ami : battre `score` sur un morceau et un mode. `beaten_at` est posé quand il y arrive."""
    __tablename__ = "gh_challenges"

    id = Column(Integer, primary_key=True)
    from_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    to_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=False)
    level = Column(String(12), nullable=False)
    score = Column(Integer, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)
    beaten_at = Column(DateTime, nullable=True)
