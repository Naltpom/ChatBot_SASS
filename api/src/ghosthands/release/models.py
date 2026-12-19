"""Dernier build de l'app publié sur chaque store, saisi par un admin de music quand il publie : l'app installée
propose la mise à jour quand le sien est plus ancien."""
from sqlalchemy import Column, DateTime, Integer, String

from src.core.database import Base
from src.core.time import utcnow


class GhRelease(Base):
    __tablename__ = "gh_releases"

    platform = Column(String(8), primary_key=True)
    build = Column(Integer, nullable=False)
    version = Column(String(20), nullable=False, default="")
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
