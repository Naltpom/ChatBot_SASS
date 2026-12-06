"""Téléchargement en tâche de fond de la vidéo d'une publication créée depuis l'URL d'un fichier.

Une ligne par publication, créée et relue par l'étape Chain qui lance le téléchargement : elle y lit l'état et
`reason_code`, et relance une fois si `heartbeat_at` ne bouge plus. L'URL n'est jamais gardée.
"""
from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Integer, String

from src.core.database import Base
from src.core.time import utcnow


class CmPostDownload(Base):
    __tablename__ = "cm_post_downloads"
    __table_args__ = (CheckConstraint("state IN ('running','done','failed')", name="ck_cm_post_downloads_state"),)

    post_id = Column(Integer, ForeignKey("cm_posts.id", ondelete="CASCADE"), primary_key=True)
    run_id = Column(BigInteger, ForeignKey("cm_chain_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    state = Column(String(10), nullable=False, default="running", server_default="running")
    reason_code = Column(String(80), nullable=True)
    started_at = Column(DateTime, nullable=False, default=utcnow)
    heartbeat_at = Column(DateTime, nullable=False, default=utcnow)
    attempts = Column(Integer, nullable=False, default=1, server_default="1")
