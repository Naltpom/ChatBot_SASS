"""Parcours d'inscription cachés de cm.chapote.fr (services/cm_journeys.py, cm_provisional.py, cm_temp_storage.py).

`CmProvisional` : un compte provisoire (parcours « planifier » et « discussion »). Il existe tant que l'inscription
n'est pas finalisée (e-mail ou Google, identité, Google Drive) ; la ligne disparaît à la finalisation, et le compte
entier (vidéo, comptes connectés, publication) est supprimé par le ménage à `expires_at`. Le compte lui-même est
une ligne `users` ordinaire, sans e-mail réel tant qu'il n'est pas réclamé (adresse en `.invalid`).

`CmJourneyMilestone` : étapes horodatées d'un parcours (départ, compte créé, compte connecté, publication
programmée, Drive connecté, première publication partie, temps écoulé), une fois chacune par visiteur. Le
visiteur est un identifiant tiré au départ du parcours : les étapes restent comptées après la suppression d'un
compte provisoire expiré (`user_id` passe à NULL). Aucun outil tiers.
"""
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
