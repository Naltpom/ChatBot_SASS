"""Pubs récompensées vues jusqu'au bout, confirmées par Google (vérification côté serveur d'AdMob)."""
from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String

from src.core.database import Base
from src.core.time import utcnow


class GhAdReward(Base):
    """Une ligne par rappel de Google (`transaction_id` unique) : un morceau entier 24 h (`song`, `sheet_id`) ou une
    partie d'un mode abonné (`run`), prise une fois (`used_at`)."""
    __tablename__ = "gh_ad_rewards"
    __table_args__ = (Index("ix_gh_ad_rewards_user_day", "user_id", "day"),)

    id = Column(Integer, primary_key=True)
    transaction_id = Column(String(64), nullable=False, unique=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(8), nullable=False)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=True)
    day = Column(Date, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    used_at = Column(DateTime, nullable=True)
