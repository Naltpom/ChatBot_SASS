"""Relevé anti-fraude d'un compte, pris à sa création (`signup`) ou, pour un compte créé ailleurs ou plus tôt, à son
arrivée sur la liste d'attente de cm (`join`) : une ligne par compte, supprimée avec lui (ON DELETE CASCADE) et au
bout de SIGNUP_SIGNALS_RETENTION_DAYS (services/signup_signals.py).

Jamais l'adresse IP en clair : `ip_hash` et `subnet_hash` sont des HMAC (même clé que `user_sessions.ip_hash`) de
l'adresse et de son sous-réseau (/24 en IPv4, /48 en IPv6), `ip_prefix` la forme tronquée affichable
(« 203.0.113.x », « 2001:db8:abcd::/48 »). Pays et ville sont lus dans la base de géolocalisation au moment du
relevé.

`captcha` : verified | failed | absent | unconfigured ; `guard` : code du refus que la garde d'inscription a fait ou
aurait fait (services/signup_guard.py), ou null ; `reasons` : [{code, points}] du score ; `suspect_admin` : marquage
manuel d'un superadmin, qui prime sur le score (null : pas de marquage).
"""
from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Index, Integer, String

from src.core.database import Base
from src.core.time import utcnow

KIND_SIGNUP = "signup"
KIND_JOIN = "join"
METHODS = ("email", "google", "apple")
CAPTCHA_STATES = ("verified", "failed", "absent", "unconfigured")


class SignupSignal(Base):
    __tablename__ = "signup_signals"
    __table_args__ = (
        Index("uq_signup_signals_user_id", "user_id", unique=True),
        Index("ix_signup_signals_subnet_created", "subnet_hash", "created_at"),
        Index("ix_signup_signals_created_at", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(8), nullable=False)
    method = Column(String(8), nullable=False)
    app = Column(String(40), nullable=True)
    ip_hash = Column(String(64), nullable=True)
    subnet_hash = Column(String(64), nullable=True)
    ip_prefix = Column(String(48), nullable=True)
    country = Column(String(2), nullable=True)
    city = Column(String(120), nullable=True)
    user_agent = Column(String(300), nullable=True)
    langs = Column(JSON, nullable=True)
    accept_language = Column(String(200), nullable=True)
    tz = Column(String(64), nullable=True)
    origin = Column(String(16), nullable=True)
    select_by = Column(String(32), nullable=True)
    azp = Column(String(255), nullable=True)
    captcha = Column(String(16), nullable=True)
    guard = Column(String(32), nullable=True)
    elapsed_ms = Column(Integer, nullable=True)
    score = Column(Integer, nullable=False, default=0)
    reasons = Column(JSON, nullable=False, default=list)
    suspect_admin = Column(Boolean, nullable=True)
    suspect_admin_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
