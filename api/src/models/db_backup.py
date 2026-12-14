from sqlalchemy import BigInteger, Boolean, Column, DateTime, Index, Integer, String

from src.core.database import Base

STATUS_INSTALLED = "installed"
STATUS_RUNNING = "running"
STATUS_OK = "ok"
STATUS_FAILED = "failed"
STATUS_MISSING = "missing"


class DbBackupRun(Base):
    __tablename__ = "db_backup_runs"
    __table_args__ = (Index("ix_db_backup_runs_status_started", "status", "started_at"),)

    id = Column(Integer, primary_key=True)
    status = Column(String(10), nullable=False)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    object_key = Column(String(255), nullable=True)
    size_bytes = Column(BigInteger, nullable=True)
    sha256 = Column(String(64), nullable=True)
    server_version = Column(String(32), nullable=True)
    restore_ok = Column(Boolean, nullable=True)
    error_code = Column(String(40), nullable=True)
    error = Column(String(500), nullable=True)
    alerted_at = Column(DateTime, nullable=True)
