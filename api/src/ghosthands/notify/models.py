"""Jetons Expo des téléphones de l'app Ghost Hands et types de notifications coupés par compte."""
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, SmallInteger, String

from src.core.database import Base
from src.core.time import utcnow


class GhPushToken(Base):
    """Un jeton par appareil connecté ; il disparaît avec l'appareil (déconnexion, compte supprimé)."""
    __tablename__ = "gh_push_tokens"

    device_id = Column(Integer, ForeignKey("music_app_devices.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token = Column(String(200), nullable=False, unique=True)
    lang = Column(String(5), nullable=False, default="en")
    # Décalage horaire du téléphone en minutes : les rappels partent à l'heure locale de l'élève.
    utc_offset = Column(SmallInteger, nullable=True)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class GhNotifyPrefs(Base):
    __tablename__ = "gh_notify_prefs"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    off = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class GhComeback(Base):
    """Dernière relance d'un compte inactif et nombre de relances reçues, qui choisit le message suivant."""
    __tablename__ = "gh_comebacks"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    sent_at = Column(DateTime, nullable=False)
    total = Column(Integer, nullable=False, default=1)
