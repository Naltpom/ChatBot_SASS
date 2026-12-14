from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String

from src.core.database import Base
from src.core.time import utcnow


class TreeEvent(Base):
    __tablename__ = "tree_events"

    id = Column(Integer, primary_key=True)
    bot_id = Column(Integer, ForeignKey("bots.id", ondelete="CASCADE"), nullable=False, index=True)
    # conversations.id est un String (uuid hex) -> FK String. SET NULL a la
    # purge d'une conversation : l'evenement reste compte dans le funnel mais
    # sort du calcul des abandons (on ne sait plus le rattacher).
    conversation_id = Column(String, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True)
    node_key = Column(String(80), nullable=False)
    variant = Column(String, nullable=True)   # 'a' | 'b' | NULL (pas d'A/B)
    created_at = Column(DateTime, default=utcnow, nullable=False, index=True)


class InsightsReport(Base):
    __tablename__ = "insights_reports"

    id = Column(Integer, primary_key=True)
    bot_id = Column(Integer, ForeignKey("bots.id", ondelete="CASCADE"), nullable=False, index=True)
    report_json = Column(JSON, nullable=False)
    message_count = Column(Integer, default=0, server_default="0", nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


# --- Schemas Pydantic ---

class InsightsReportOut(BaseModel):
    id: int
    bot_id: int
    message_count: int
    created_at: datetime
    report_json: dict[str, Any]

    model_config = ConfigDict(from_attributes=True)
