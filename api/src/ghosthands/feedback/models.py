"""Avis envoyés depuis l'app (bug, idée, autre) et notes demandées une fois après une heure d'utilisation."""
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text

from src.core.database import Base
from src.core.time import utcnow


class GhFeedback(Base):
    __tablename__ = "gh_feedback"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(8), nullable=False)      # bug, idea, other, rating
    status = Column(String(8), nullable=False, default="new", index=True)      # new, doing, done
    body = Column(Text, nullable=False, default="")
    ratings = Column(JSON, nullable=True)         # {question: 1 à 5}, kind = rating
    screen = Column(String(48), nullable=True)
    song = Column(String(16), nullable=True)      # s<id> catalogue, p<id> publication
    platform = Column(String(8), nullable=False)
    app_version = Column(String(32), nullable=False)
    device = Column(String(80), nullable=False, default="")
    reply = Column(Text, nullable=True)
    replied_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class GhFeedbackImage(Base):
    """Capture d'un avis, gardée en base : elle peut montrer des données privées et disparaît avec le compte."""
    __tablename__ = "gh_feedback_images"

    feedback_id = Column(Integer, ForeignKey("gh_feedback.id", ondelete="CASCADE"), primary_key=True)
    jpeg = Column(LargeBinary, nullable=False)


class GhFeedbackAsk(Base):
    """La demande de notes s'est affichée : elle ne revient jamais pour ce compte."""
    __tablename__ = "gh_feedback_asks"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    at = Column(DateTime, nullable=False, default=utcnow)
