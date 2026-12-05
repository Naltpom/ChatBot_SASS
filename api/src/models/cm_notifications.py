"""Notifications du site cm.chapote.fr : la cloche (centre de notifications) et le Web Push du navigateur.

- `CmNotification` : une notification pour une personne (types : services/cm_notif_catalog.py ; `kind` garde les
  valeurs lues par les apps déjà installées, `data.pref` donne le type exact). Même texte que la notification du
  téléphone. Lue ou non. Effacée après 30 jours (services/cm_push.py). Regroupée par `group_key`, fermée
  `resolved` | `expired` (`closed_at`, `closed_state`).
- `CmWebPushSubscription` : un navigateur qui accepte les notifications (même onglet fermé), avec « Recevoir
  ici » (`enabled`) ; les réglages par type sont ceux de la personne (services/cm_notif_prefs.py).
"""
from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text, text, true

from src.core.database import Base
from src.core.time import utcnow


class CmNotification(Base):
    __tablename__ = "cm_notifications"
    __table_args__ = (
        Index("ix_cm_notifications_user_created", "user_id", "created_at"),
        Index("ix_cm_notifications_group_open", "group_key", postgresql_where=text("closed_at IS NULL")),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(20), nullable=False)      # cm_notif_catalog.BELL_KINDS : published | failed | draft | reconnect …
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=True)
    data = Column(JSON, nullable=True)             # liens : post_id, comment_id, account_id, platform, type, link
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    # Une clé par vidéo et par cause : la fermeture vaut pour toutes les personnes qui ont reçu le groupe.
    group_key = Column(String(120), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    closed_state = Column(String(10), nullable=True)   # resolved | expired


class CmWebPushSubscription(Base):
    __tablename__ = "cm_web_push_subscriptions"
    __table_args__ = (
        Index("uq_cm_web_push_subscriptions_endpoint", "endpoint", unique=True),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # Session du navigateur qui s'est abonné : la déconnecter supprime l'abonnement (NULL : abonnement ancien).
    session_id = Column(Integer, ForeignKey("user_sessions.id", ondelete="CASCADE"), nullable=True, index=True)
    endpoint = Column(String(1000), nullable=False)
    p256dh = Column(String(200), nullable=False)
    auth = Column(String(100), nullable=False)
    # Ancien réglage par navigateur : migré vers les réglages de la personne (cm_profiles.notif_prefs), plus lu ;
    # gardé pour un retour arrière de la migration.
    prefs = Column(JSON, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default=true())   # « Recevoir ici »
    locale = Column(String(10), nullable=True)     # langue du navigateur : fr | en
    user_agent = Column(String(120), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    last_used_at = Column(DateTime, nullable=True)
