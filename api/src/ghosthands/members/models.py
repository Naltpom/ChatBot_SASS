"""Numéro d'inscrit de chaque compte de l'app, dans l'ordre des premières connexions."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer

from src.core.database import Base
from src.core.time import utcnow


class GhMember(Base):
    """`user_id` devient NULL quand le compte est effacé : son numéro n'est pas redonné et le total ne descend pas
    sous le numéro des autres. `android` et `ios` : rang du compte parmi ceux connectés depuis cette plateforme."""
    __tablename__ = "gh_members"

    number = Column(Integer, primary_key=True, autoincrement=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True)
    android = Column(Integer, nullable=True, unique=True)
    ios = Column(Integer, nullable=True, unique=True)
    joined_at = Column(DateTime, nullable=False, default=utcnow)
    seen_at = Column(DateTime, nullable=True)
