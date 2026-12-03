"""Comptes Chapote reliés à un identifiant Apple (« Se connecter avec Apple », routers/auth.py → POST /apple).

Google se rapproche d'un compte par l'adresse e-mail, toujours donnée et vérifiée. Apple ne le permet pas :
l'adresse peut être un relais privé (…@privaterelay.appleid.com), la personne peut la changer ou la masquer
plus tard, et le nom n'est donné qu'à la toute première connexion. La seule clé stable est le `sub` du jeton
(identifiant de la personne pour notre équipe de développeur Apple) : une ligne par `sub`, liée à un compte.
`email` garde la dernière adresse donnée par Apple (pour l'aide et l'administration), jamais une clé.
`refresh_token` (chiffré, services/crypto.py) et `client_id` (l'app ou le site qui l'a obtenu) servent seulement à
révoquer l'accès chez Apple quand la personne supprime son compte (DELETE /api/auth/me), comme Apple l'exige.

AppleUsedToken : jetons d'identité déjà acceptés (empreinte SHA-256), gardés jusqu'à leur expiration ; un même
jeton n'ouvre donc qu'une seule session, même rejoué avec son nonce.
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
    client_id = Column(String(255), nullable=True)       # audience du jeton : bundle de l'app ou Services ID du site
    refresh_token = Column(Text, nullable=True)          # chiffré ; None tant que la clé de l'équipe n'est pas posée


class AppleUsedToken(Base):
    __tablename__ = "apple_used_tokens"

    digest = Column(String(64), primary_key=True)        # apple_oauth.token_digest(jeton d'identité)
    expires_at = Column(DateTime, nullable=False, index=True)
