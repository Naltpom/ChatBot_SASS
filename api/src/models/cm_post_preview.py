from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, LargeBinary, String

from src.core.database import Base
from src.core.time import utcnow


class CmPostPreview(Base):
    __tablename__ = "cm_post_previews"
    __table_args__ = (CheckConstraint("width > 0 AND height > 0", name="ck_cm_post_previews_size"),)

    post_id = Column(Integer, ForeignKey("cm_posts.id", ondelete="CASCADE"), primary_key=True)
    mime = Column(String(20), nullable=False, default="image/webp", server_default="image/webp")
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    data = Column(LargeBinary, nullable=False)
    # cover | image | item | frame | episode | platform : d'où vient l'image (cm/apps/content/posts/preview.py).
    source = Column(String(12), nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utcnow)
