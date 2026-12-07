"""Bus d'événements de cm (services/cm_events.py) : une ligne par changement d'état, écrite dans la transaction du
changement. Tiroir recopié (personne XOR organisation), sujet `(subject_kind, subject_id)`, `dedup` unique quand il est
donné. Sans clé étrangère : la table est un journal purgé selon la durée de garde de chaque clé (cm_events.purge)."""
from sqlalchemy import BigInteger, Column, DateTime, Index, Integer, JSON, String

from src.core.database import Base
from src.core.time import utcnow


class CmEvent(Base):
    __tablename__ = "cm_events"
    __table_args__ = (
        Index("ix_cm_events_key_occurred_at", "key", "occurred_at"),
        Index("ix_cm_events_occurred_at", "occurred_at"),
    )

    id = Column(BigInteger, primary_key=True)
    key = Column(String(80), nullable=False)
    version = Column(Integer, nullable=False, default=1)
    occurred_at = Column(DateTime, nullable=False, default=utcnow)
    organization_id = Column(Integer, nullable=True)
    owner_user_id = Column(Integer, nullable=True)
    subject_kind = Column(String(20), nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    data = Column(JSON, nullable=False, default=dict)
    dedup = Column(String(160), nullable=True, unique=True)
