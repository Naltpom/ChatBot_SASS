"""Temps d'entraînement d'un compte de l'app : par jour (série de jours) et par morceau du catalogue (tempo atteint,
morceau maîtrisé)."""
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, SmallInteger

from src.core.database import Base
from src.core.time import utcnow


class GhPracticeDay(Base):
    """`day` est la date du téléphone de l'élève : une série suit ses journées, pas celles du serveur."""
    __tablename__ = "gh_practice_days"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day = Column(Date, primary_key=True)
    seconds = Column(Integer, nullable=False, default=0)


class GhSongProgress(Base):
    __tablename__ = "gh_song_progress"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), primary_key=True)
    seconds = Column(Integer, nullable=False, default=0)
    best_tempo = Column(SmallInteger, nullable=False, default=0)
    mastered_at = Column(DateTime, nullable=True)
    last_at = Column(DateTime, nullable=False, default=utcnow, index=True)


class GhPracticeClock(Base):
    """Heure du dernier temps d'entraînement reçu d'un compte : le temps compté suivant ne dépasse pas le temps écoulé entre cette heure et son envoi."""
    __tablename__ = "gh_practice_clocks"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    at = Column(DateTime, nullable=False)
