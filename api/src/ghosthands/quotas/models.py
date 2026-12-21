"""Morceaux partagés par mois : une ligne par compte, composition et mois, pour compter les partages des forfaits."""
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer

from src.core.database import Base
from src.core.time import utcnow


class GhShareUse(Base):
    __tablename__ = "gh_share_uses"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    month = Column(Date, primary_key=True)
    composition_id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
