from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)

from src.core.database import Base
from src.core.time import utcnow


class OAuthAuthorizationCode(Base):
    __tablename__ = "oauth_authorization_codes"

    id = Column(Integer, primary_key=True)
    code_hash = Column(String, unique=True, nullable=False, index=True)  # sha256 du code clair
    client_id = Column(String, nullable=False)                          # ex. 'chapote_wp'
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    redirect_uri = Column(String, nullable=False)                       # page admin du plugin (lié au code)
    code_challenge = Column(String, nullable=False)                     # PKCE : base64url-no-pad(sha256(verifier))
    code_challenge_method = Column(String, nullable=False, default="S256", server_default=text("'S256'"))
    scope = Column(String, nullable=False, default="plugin", server_default=text("'plugin'"))
    created_at = Column(DateTime, default=utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)  # NULL tant que non échangé (usage unique)


class OAuthToken(Base):
    __tablename__ = "oauth_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    client_id = Column(String, nullable=False)
    refresh_token_hash = Column(String, unique=True, nullable=False, index=True)  # sha256
    # `jti` de l'access JWT (scope='plugin') émis avec CE refresh (même pair).
    # Révocation stateful : require_oauth_token charge la ligne par ce
    # jti et rejette l'access si is_revoked -> déconnexion/rotation coupent l'access
    # immédiatement (sans attendre l'expiration du JWT). Nullable (lignes héritées).
    access_jti = Column(String, nullable=True, index=True)
    scope = Column(String, nullable=False, default="plugin", server_default=text("'plugin'"))
    created_at = Column(DateTime, default=utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    is_revoked = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    revoked_at = Column(DateTime, nullable=True)
    replaced_by_id = Column(Integer, ForeignKey("oauth_tokens.id", ondelete="SET NULL"), nullable=True)
    last_used_at = Column(DateTime, nullable=True)


class OAuthRedirectDomain(Base):
    __tablename__ = "oauth_redirect_domains"
    __table_args__ = (UniqueConstraint("user_id", "domain", name="uq_oauth_redirect_user_domain"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    domain = Column(String, nullable=False)  # hôte exact du redirect_uri, minuscule
    created_at = Column(DateTime, default=utcnow, nullable=False)
