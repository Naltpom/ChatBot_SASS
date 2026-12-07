"""Miniature d'une publication gardée en base (WebP inscrit dans 480×854, 60 Ko au plus), avec sa largeur et sa
hauteur : l'aperçu s'affiche à son ratio dès l'ouverture, même quand les fichiers ne sont plus sur le serveur.

Table à part : les listes de publications lisent largeur, hauteur et date sans jamais charger les octets.
"""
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
    # cover | image | item | frame | episode | platform : d'où vient l'image (services/cm_post_preview.py).
    source = Column(String(12), nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utcnow)
