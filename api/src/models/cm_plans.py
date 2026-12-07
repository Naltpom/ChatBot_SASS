"""Plans de cm (services/cm_plans.py) : un plan est un ensemble de briques permises et de limites, attribué à la main
à une personne (un plan au plus par personne).

- `CmPlan` : `code` unique et stable, `label` affiché, `price_cents` indicatif (aucune devise, aucun paiement),
  `features` = liste de clés `brick.<clé>`, `limits` = {clé de `cm_plans.LIMITS`: entier ≥ 0 ou null = sans limite}.
- `CmUserPlan` : le plan d'une personne. Un plan attribué ne se supprime pas (RESTRICT) ; la ligne part avec la
  personne (CASCADE).
"""
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String

from src.core.database import Base
from src.core.time import utcnow


class CmPlan(Base):
    __tablename__ = "cm_plans"

    id = Column(Integer, primary_key=True)
    code = Column(String(40), nullable=False, unique=True)
    label = Column(String(120), nullable=False)
    price_cents = Column(Integer, nullable=True)
    features = Column(JSON, nullable=False, default=list)
    limits = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmUserPlan(Base):
    __tablename__ = "cm_user_plans"
    __table_args__ = (Index("ix_cm_user_plans_plan_id", "plan_id"),)

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    plan_id = Column(Integer, ForeignKey("cm_plans.id", ondelete="RESTRICT"), nullable=False)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
