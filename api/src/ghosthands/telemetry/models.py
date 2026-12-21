"""Plantages et événements d'usage envoyés par l'app Ghost Hands, lus dans l'admin de music."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from src.core.database import Base
from src.core.time import utcnow


class GhCrash(Base):
    """Un plantage regroupé par empreinte (message et haut de la pile) et version de l'app."""
    __tablename__ = "gh_crashes"
    __table_args__ = (UniqueConstraint("fingerprint", "app_version", name="uq_gh_crash"),)

    id = Column(Integer, primary_key=True)
    fingerprint = Column(String(40), nullable=False)
    app_version = Column(String(32), nullable=False)
    platform = Column(String(8), nullable=False)
    fatal = Column(Integer, nullable=False, default=0)
    message = Column(String(300), nullable=False)
    stack = Column(Text, nullable=False, default="")
    count = Column(Integer, nullable=False, default=1)
    first_at = Column(DateTime, nullable=False, default=utcnow)
    last_at = Column(DateTime, nullable=False, default=utcnow, index=True)


class GhEvent(Base):
    __tablename__ = "gh_events"

    id = Column(Integer, primary_key=True)
    install_id = Column(String(40), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    name = Column(String(32), nullable=False)
    song = Column(String(16), nullable=True)      # s<id> catalogue, p<id> publication
    detail = Column(String(48), nullable=True)    # mode de jeu, écran, tempo…
    value = Column(Integer, nullable=True)        # score, secondes…
    platform = Column(String(8), nullable=False)
    app_version = Column(String(32), nullable=False)
    at = Column(DateTime, nullable=False, default=utcnow, index=True)
