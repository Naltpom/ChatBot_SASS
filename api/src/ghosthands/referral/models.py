"""Parrainage : un compte invité par un autre, une fois. Les deux reçoivent un mois de Joueur quand l'invité a
vraiment joué (`rewarded_at`), pas à la saisie du code : un compte vide ne rapporte rien."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer

from src.core.database import Base
from src.core.time import utcnow


class GhReferral(Base):
    __tablename__ = "gh_referrals"

    invitee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    referrer_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    rewarded_at = Column(DateTime, nullable=True)
