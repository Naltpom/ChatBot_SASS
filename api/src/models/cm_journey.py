from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint

from src.core.database import Base
from src.core.time import utcnow


class CmProvisional(Base):
    __tablename__ = "cm_provisional_users"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    journey = Column(String(20), nullable=False)                 # planifier | discussion
    visitor = Column(String(32), nullable=False)                 # clé des étapes (cm_journey_milestones)
    ip_hash = Column(String(64), nullable=True)                  # adresse du départ (empreinte, jamais en clair)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    # Fin de vie : 2 h après le départ, puis CM_JOURNEY_WINDOW_MINUTES après `window_started_at`.
    expires_at = Column(DateTime, nullable=False, index=True)
    window_started_at = Column(DateTime, nullable=True)          # « Il vous reste 15 minutes » : depuis quand
    planned_at = Column(DateTime, nullable=True)                 # heure de publication choisie avant les comptes
    # Parcours « discussion » : la seule publication de test autorisée avant la finalisation (une seule vidéo).
    # Lue à un seul endroit : services/cm_provisional.publish_refusal.
    test_post_id = Column(Integer, ForeignKey("cm_posts.id", ondelete="SET NULL"), nullable=True)
    # Parcours « discussion » : où en est la conversation (étape et réponses, services/cm_discussion.py), pour la
    # reprendre après une connexion chez la plateforme ou un rechargement de la page. Petit JSON borné.
    chat = Column(JSON, nullable=True)


class CmJourneyMilestone(Base):
    __tablename__ = "cm_journey_milestones"
    __table_args__ = (
        UniqueConstraint("journey", "visitor", "step", name="uq_cm_journey_milestones_step"),
        Index("ix_cm_journey_milestones_journey_step", "journey", "step"),
    )

    id = Column(Integer, primary_key=True)
    journey = Column(String(20), nullable=False)
    step = Column(String(30), nullable=False)
    visitor = Column(String(32), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
