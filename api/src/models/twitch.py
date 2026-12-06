"""Chaînes Twitch connectées à cm pour Clip Maker (lecture des clips et des streams, aucune publication).

Une chaîne appartient à la personne qui l'a connectée (une ligne par personne et par chaîne). Jetons chiffrés
(services/crypto), jamais renvoyés ni journalisés. `needs_reconnect` : jeton refusé par Twitch, la personne doit
reconnecter la chaîne. `checked_at` : dernière validation horaire tentée (services/twitch_service.validate_due).
"""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, text

from src.core.database import Base
from src.core.time import utcnow


class TwitchAccount(Base):
    __tablename__ = "twitch_accounts"
    __table_args__ = (UniqueConstraint("owner_user_id", "twitch_user_id", name="uq_twitch_accounts_owner_channel"),)

    id = Column(Integer, primary_key=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    twitch_user_id = Column(String(32), nullable=False)
    login = Column(String(64), nullable=False)
    display_name = Column(String(128), nullable=True)
    profile_image_url = Column(Text, nullable=True)
    # Valeur de Twitch : "" (ni affiliée ni partenaire), "affiliate" ou "partner".
    broadcaster_type = Column(String(16), nullable=False, default="", server_default="")
    scopes = Column(Text, nullable=True)
    access_token_enc = Column(Text, nullable=True)
    refresh_token_enc = Column(Text, nullable=True)
    access_token_expires_at = Column(DateTime, nullable=True)
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    checked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
