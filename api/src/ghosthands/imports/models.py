"""Imports de partitions (photo ou PDF) : une demande et ses pages, lues par le service OMR. Les pages sont effacées
dès la lecture finie : seule la composition qui en sort reste."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, LargeBinary, String

from src.core.database import Base
from src.core.time import utcnow

QUEUED, RUNNING, DONE, FAILED = "queued", "running", "done", "failed"


class GhImport(Base):
    __tablename__ = "gh_imports"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(80), nullable=False)
    instrument = Column(String(20), nullable=False)
    status = Column(String(10), nullable=False, default=QUEUED, index=True)
    error = Column(String(40), nullable=True)
    composition_id = Column(Integer, ForeignKey("music_compositions.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    finished_at = Column(DateTime, nullable=True)


class GhImportPage(Base):
    __tablename__ = "gh_import_pages"

    id = Column(Integer, primary_key=True)
    import_id = Column(Integer, ForeignKey("gh_imports.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, nullable=False)
    content_type = Column(String(40), nullable=False)
    data = Column(LargeBinary, nullable=False)
