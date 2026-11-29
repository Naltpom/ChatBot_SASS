"""Sessions de connexion (navigateurs) et appareils de confiance, communs à tous les services Chapote
(chapote.fr, cm.chapote.fr, music…) : un seul compte, une seule table.

- `UserSession` : une connexion ouverte dans un navigateur. Le cookie `chapote_session` porte son `sid`
  (tiré au sort, jamais exposé dans l'API) : la session se révoque (déconnexion, « Déconnecter cet appareil »,
  changement de mot de passe) et se liste dans Réglages → Sécurité. On garde de quoi mesurer l'usage
  simultané plus tard (`created_at`, `last_seen_at`, `user_agent`, `ip_hash`) ; jamais l'adresse IP en clair.
- `TrustedDevice` : « C'est mon appareil » après une double authentification réussie sur cm.chapote.fr. Le
  navigateur garde un jeton dans un cookie (seule son empreinte SHA-256 est ici) ; pendant 14 jours, la
  connexion sur ce navigateur ne redemande pas le second facteur.
"""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, text

from src.core.database import Base
from src.core.time import utcnow


class TrustedDevice(Base):
    __tablename__ = "trusted_devices"
    __table_args__ = (Index("uq_trusted_devices_token", "token_hash", unique=True),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False)
    user_agent = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("uq_user_sessions_sid", "sid", unique=True),
        Index("ix_user_sessions_user_created", "user_id", "created_at"),
        Index("ix_user_sessions_user_device", "user_id", "device_hash"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    sid = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    last_seen_at = Column(DateTime, default=utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)           # plafond absolu (90 jours)
    user_agent = Column(String(300), nullable=True)
    ip_hash = Column(String(64), nullable=True)             # HMAC de l'adresse IP, jamais l'adresse
    # SHA-256 du cookie `chapote_device` (identifiant long du navigateur) : reconnaît un appareil déjà vu.
    device_hash = Column(String(64), nullable=True)
    app = Column(String(30), nullable=True)                 # service de connexion : chapote | cm | music | cm-mobile…
    # password | google | passkey | totp | recovery | biometric | signup | dev | mobile_link
    method = Column(String(20), nullable=True)
    mfa = Column(Boolean, nullable=False, default=False, server_default=text("false"))      # second facteur franchi
    trusted = Column(Boolean, nullable=False, default=False, server_default=text("false"))  # ouverte grâce à un appareil de confiance
    trusted_device_id = Column(Integer, ForeignKey("trusted_devices.id", ondelete="SET NULL"), nullable=True)
    revoked_at = Column(DateTime, nullable=True)
