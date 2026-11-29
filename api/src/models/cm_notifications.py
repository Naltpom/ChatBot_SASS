"""Notifications du site cm.chapote.fr : la cloche (centre de notifications) et le Web Push du navigateur.

- `CmNotification` : une notification pour une personne (vidéo publiée, échec, brouillon TikTok, commentaires,
  message privé, stockage, compte à reconnecter). Même texte que la notification du téléphone. Lue ou non.
  Effacée après 30 jours (services/cm_push.py).
- `CmWebPushSubscription` : un navigateur qui accepte les notifications (même onglet fermé). `prefs` a le même
  format que `CmMobileDevice.push_prefs` (types et comptes coupés).
"""
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String, Text

from src.core.database import Base
from src.core.time import utcnow


class CmNotification(Base):
    __tablename__ = "cm_notifications"
    __table_args__ = (
        Index("ix_cm_notifications_user_created", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(20), nullable=False)      # published | failed | draft | comments | messages | storage | reconnect
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=True)
    data = Column(JSON, nullable=True)             # liens : post_id, comment_id, account_id, platform, type, link
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class CmWebPushSubscription(Base):
    __tablename__ = "cm_web_push_subscriptions"
    __table_args__ = (
        Index("uq_cm_web_push_subscriptions_endpoint", "endpoint", unique=True),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint = Column(String(1000), nullable=False)
    p256dh = Column(String(200), nullable=False)
    auth = Column(String(100), nullable=False)
    prefs = Column(JSON, nullable=True)            # {published, failed, draft, comments, storage, messages} + comptes coupés
    user_agent = Column(String(120), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    last_used_at = Column(DateTime, nullable=True)
