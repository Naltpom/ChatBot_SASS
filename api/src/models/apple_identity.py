"""Comptes Chapote reliés à un identifiant Apple (« Se connecter avec Apple »).

L'adresse donnée par Apple ne peut pas servir de clé : elle peut être un relais privé
(…@privaterelay.appleid.com), la personne peut la changer ou la masquer, et le nom n'est donné qu'à la première
connexion. La seule clé stable est le `sub` du jeton (identifiant de la personne pour l'équipe de développeur
Apple) : une ligne par `sub`, liée à un compte. `email` garde la dernière adresse donnée par Apple, pour l'aide et
l'administration, jamais pour retrouver un compte. `refresh_token` (chiffré par `encrypt_secret`) et `client_id`
(l'app ou le site qui l'a obtenu) servent à révoquer l'accès chez Apple quand le compte est supprimé, comme
l'App Store l'exige.

`AppleUsedToken` : empreintes SHA-256 des jetons d'identité déjà acceptés, gardées jusqu'à leur expiration, pour
qu'un même jeton n'ouvre qu'une seule session.
"""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text

from src.core.database import Base
from src.core.time import utcnow


class AppleIdentity(Base):
    __tablename__ = "apple_identities"
    __table_args__ = (Index("uq_apple_identities_sub", "sub", unique=True),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    sub = Column(String(255), nullable=False)
    email = Column(String(320), nullable=True)
    is_private_email = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    last_login_at = Column(DateTime, nullable=True)
    client_id = Column(String(255), nullable=True)
    refresh_token = Column(Text, nullable=True)


class AppleUsedToken(Base):
    __tablename__ = "apple_used_tokens"

    digest = Column(String(64), primary_key=True)
    expires_at = Column(DateTime, nullable=False, index=True)
