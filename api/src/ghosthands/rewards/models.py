"""Récompenses de l'app : points gagnés en jouant (jamais achetés) et gels de série ; l'anneau d'avatar choisi est sur
`gh_profiles.ring`."""
from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint

from src.core.database import Base
from src.core.time import utcnow


class GhPoints(Base):
    """Journal des points : le solde est la somme des lignes. Une ligne par (compte, raison, référence), si bien qu'un
    même gain n'est jamais compté deux fois ; `seen_at` marque les moments forts déjà montrés."""
    __tablename__ = "gh_points"
    __table_args__ = (UniqueConstraint("user_id", "reason", "ref", name="uq_gh_points"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = Column(Integer, nullable=False)
    reason = Column(String(16), nullable=False)
    ref = Column(String(40), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    seen_at = Column(DateTime, nullable=True)


class GhFreeze(Base):
    """Gel de série : gardé tant que `used_day` est vide, puis posé sur le jour manqué qu'il couvre."""
    __tablename__ = "gh_freezes"
    __table_args__ = (UniqueConstraint("user_id", "source", "ref", name="uq_gh_freezes"),
                      Index("ix_gh_freezes_user_used", "user_id", "used_day"))

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    source = Column(String(8), nullable=False)
    ref = Column(String(40), nullable=False)
    earned_at = Column(DateTime, nullable=False, default=utcnow)
    used_day = Column(Date, nullable=True)

