from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Integer, String

from src.core.database import Base
from src.core.time import utcnow

ORIGIN_CHAIN, ORIGIN_DIRECT = "chain", "direct"


class CmPostDownload(Base):
    __tablename__ = "cm_post_downloads"
    __table_args__ = (CheckConstraint("state IN ('running','done','failed')", name="ck_cm_post_downloads_state"),
                      CheckConstraint("origin IN ('chain','direct')", name="ck_cm_post_downloads_origin"))

    post_id = Column(Integer, ForeignKey("cm_posts.id", ondelete="CASCADE"), primary_key=True)
    run_id = Column(BigInteger, ForeignKey("cm_chain_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    state = Column(String(10), nullable=False, default="running", server_default="running")
    reason_code = Column(String(80), nullable=True)
    started_at = Column(DateTime, nullable=False, default=utcnow)
    heartbeat_at = Column(DateTime, nullable=False, default=utcnow)
    attempts = Column(Integer, nullable=False, default=1, server_default="1")
    origin = Column(String(10), nullable=False, default="chain", server_default="chain")
