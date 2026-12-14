from sqlalchemy import JSON, Column, DateTime, Integer, String, Text, text

from src.core.database import Base
from src.core.time import utcnow


class DemoGeneration(Base):
    __tablename__ = "demo_generations"

    id = Column(Integer, primary_key=True)
    # Empreinte de l'URL normalisee = cle de cache (unique -> deduplication).
    url_hash = Column(String, unique=True, index=True, nullable=False)
    # URL normalisee, conservee lisible (host minuscule, sans fragment ni / final).
    url = Column(String, nullable=False)
    # Arbre genere (tree_json valide), reservi tel quel sur un cache hit.
    tree_json = Column(JSON, nullable=False)
    # Texte scrape de la page (borne), CONTEXTE du chat IA de la demo (V2). NULL
    # pour les lignes creees avant la V2 -> backfill paresseux au 1er chat.
    source_text = Column(Text, nullable=True)
    # Nombre de fois ou cette entree a ete RE-servie depuis le cache (sans IA).
    hits = Column(Integer, nullable=False, default=0, server_default=text("'0'"))
    # created_at = horloge de fraicheur (TTL). updated_at bouge a chaque hit.
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
