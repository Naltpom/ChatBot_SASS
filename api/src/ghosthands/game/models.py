"""Meilleur score de chaque compte au jeu de rythme de l'app, par morceau, piste et mode (chrono en ms au speedrun). Un
morceau est une partition du catalogue (`sheet_id`) ou une publication de la communauté (`post_id`), jamais les deux ;
`track` est la piste jouée d'une publication à plusieurs instruments (0 = la principale)."""
from sqlalchemy import CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, SmallInteger, String, UniqueConstraint

from src.core.database import Base
from src.core.time import utcnow


class GhGameScore(Base):
    __tablename__ = "gh_game_scores"
    __table_args__ = (UniqueConstraint("sheet_id", "track", "level", "user_id", name="uq_gh_game_score"),
                      UniqueConstraint("post_id", "track", "level", "user_id", name="uq_gh_game_score_post"),
                      CheckConstraint("(sheet_id IS NULL) <> (post_id IS NULL)", name="ck_gh_game_score_song"))

    id = Column(Integer, primary_key=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=True)
    post_id = Column(Integer, ForeignKey("music_composition_submissions.id", ondelete="CASCADE"), nullable=True)
    track = Column(SmallInteger, nullable=False, default=0, server_default="0")
    level = Column(String(12), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    score = Column(Integer, nullable=False)
    stars = Column(SmallInteger, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class GhGameTrial(Base):
    """Partie Difficile gratuite d'un compte sans abonnement : une par jour (heure de Paris) et par jeu, Tuiles (`hard`)
    ou Glisse (`slide4`), comptée par l'API."""
    __tablename__ = "gh_game_trials"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day = Column(Date, primary_key=True)
    level = Column(String(12), primary_key=True, server_default="hard")


class GhChallenge(Base):
    """Défi envoyé à un ami : battre `score` sur un morceau et un mode. `beaten_at` est posé quand il y arrive."""
    __tablename__ = "gh_challenges"
    __table_args__ = (CheckConstraint("(sheet_id IS NULL) <> (post_id IS NULL)", name="ck_gh_challenge_song"),)

    id = Column(Integer, primary_key=True)
    from_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    to_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=True)
    post_id = Column(Integer, ForeignKey("music_composition_submissions.id", ondelete="CASCADE"), nullable=True)
    level = Column(String(12), nullable=False)
    score = Column(Integer, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)
    beaten_at = Column(DateTime, nullable=True)


class GhSeasonScore(Base):
    """Étoiles d'un compte sur un morceau et un mode pendant un mois (heure de Paris) : la meilleure partie du mois, pas
    le record de toujours, pour que chaque saison reparte de zéro. `song` vaut `s<id>` (catalogue) ou `p<id>`."""
    __tablename__ = "gh_season_scores"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    month = Column(Date, primary_key=True, index=True)
    song = Column(String(16), primary_key=True)
    level = Column(String(12), primary_key=True)
    stars = Column(SmallInteger, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utcnow)
