"""Favoris d'un compte de l'app : morceaux du catalogue et publications de la communauté."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from src.core.database import Base
from src.core.time import utcnow


class GhFavorite(Base):
    __tablename__ = "gh_favorites"
    __table_args__ = (UniqueConstraint("user_id", "kind", "target_id", name="uq_gh_favorite"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(8), nullable=False)
    target_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
