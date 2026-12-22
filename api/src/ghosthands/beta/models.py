"""Départs de la bêta."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer

from src.core.database import Base
from src.core.time import utcnow


class GhBetaLeaver(Base):
    """Compte qui a quitté la bêta : le forfait offert et l'e-mail d'accès (`notified_at`) ne se donnent qu'une fois."""
    __tablename__ = "gh_beta_leavers"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    notified_at = Column(DateTime, nullable=True)
    left_at = Column(DateTime, nullable=False, default=utcnow)
