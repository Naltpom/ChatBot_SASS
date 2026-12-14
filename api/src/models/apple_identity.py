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
