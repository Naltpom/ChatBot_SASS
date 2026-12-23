from sqlalchemy import BigInteger, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, String, text

from src.core.database import Base
from src.core.time import utcnow

KIND_UPLOAD = "upload"
KIND_DELETE = "delete"
KIND_ROTATE = "rotate"
KIND_ORPHAN_CLEANUP = "orphan_cleanup"
KIND_MIGRATE = "migrate"
KIND_MOVE = "move"
KIND_CARRY_OVER = "carry_over"                          # report des totaux de plus de 5 ans (cm_media_daily)
EVENT_KINDS = (KIND_UPLOAD, KIND_DELETE, KIND_ROTATE, KIND_ORPHAN_CLEANUP, KIND_MIGRATE, KIND_MOVE)

UPLOAD_PENDING = "pending"
UPLOAD_COMPLETED = "completed"
UPLOAD_ABORTED = "aborted"

STATE_OK = "ok"
STATE_ALMOST_FULL = "almost_full"
STATE_FULL = "full"

SETTINGS_ROW_ID = 1


def _at_most_one_tenant(table: str) -> CheckConstraint:
    return CheckConstraint("owner_user_id IS NULL OR organization_id IS NULL", name=f"ck_{table}_one_drawer_max")


def _tenant_check(table: str) -> CheckConstraint:
    return CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)",
                           name=f"ck_{table}_owner_xor_org")


class CmMediaObject(Base):
    __tablename__ = "cm_media_objects"
    __table_args__ = (
        _at_most_one_tenant("cm_media_objects"),
        Index("ix_cm_media_objects_org_live", "organization_id", "deleted_at"),
        Index("ix_cm_media_objects_owner_live", "owner_user_id", "deleted_at"),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, nullable=True)
    owner_user_id = Column(Integer, nullable=True)
    post_id = Column(Integer, ForeignKey("cm_posts.id", ondelete="SET NULL"), nullable=True, index=True)
    role = Column(String(16), nullable=False)            # main | item<n> | cover
    key = Column(String(300), nullable=False, unique=True)
    bytes = Column(BigInteger, nullable=False)
    mime = Column(String(100), nullable=True)
    source = Column(String(30), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    deleted_at = Column(DateTime, nullable=True)
    deleted_reason = Column(String(30), nullable=True)


class CmMediaEvent(Base):
    __tablename__ = "cm_media_events"
    __table_args__ = (
        _at_most_one_tenant("cm_media_events"),
        CheckConstraint("kind IN ('upload', 'delete', 'rotate', 'orphan_cleanup', 'migrate', 'move')",
                        name="ck_cm_media_events_kind"),
        Index("ix_cm_media_events_user_created", "user_id", "created_at"),
        Index("ix_cm_media_events_org_created", "organization_id", "created_at"),
        Index("ix_cm_media_events_owner_created", "owner_user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=True)             # personne à l'origine du mouvement ; nul : tâche de fond
    organization_id = Column(Integer, nullable=True)
    owner_user_id = Column(Integer, nullable=True)
    object_id = Column(Integer, ForeignKey("cm_media_objects.id", ondelete="SET NULL"), nullable=True)
    kind = Column(String(20), nullable=False)
    bytes = Column(BigInteger, nullable=False)
    media_type = Column(String(10), nullable=False)      # video | image | audio | other
    mime = Column(String(100), nullable=True)
    source = Column(String(30), nullable=True)           # publication, bibliothèque, brouillon…
    created_at = Column(DateTime, nullable=False)


class CmMediaDaily(Base):
    __tablename__ = "cm_media_daily"
    __table_args__ = (
        _at_most_one_tenant("cm_media_daily"),
        Index("ix_cm_media_daily_day", "day"),
        Index("ix_cm_media_daily_owner_day", "owner_user_id", "day"),
        Index("ix_cm_media_daily_org_day", "organization_id", "day"),
    )

    id = Column(Integer, primary_key=True)
    day = Column(Date, nullable=False)                    # jour de Paris
    organization_id = Column(Integer, nullable=True)
    owner_user_id = Column(Integer, nullable=True)
    user_id = Column(Integer, nullable=True)
    media_type = Column(String(10), nullable=False)
    kind = Column(String(20), nullable=False)
    bytes = Column(BigInteger, nullable=False)
    events_count = Column(Integer, nullable=False)


class CmMediaStorage(Base):
    __tablename__ = "cm_media_storage"
    __table_args__ = (
        _tenant_check("cm_media_storage"),
        CheckConstraint("retention_days IS NULL OR retention_days >= 0", name="ck_cm_media_storage_retention"),
        Index("uq_cm_media_storage_org", "organization_id", unique=True,
              postgresql_where=text("organization_id IS NOT NULL")),
        Index("uq_cm_media_storage_owner", "owner_user_id", unique=True,
              postgresql_where=text("owner_user_id IS NOT NULL")),
    )

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, nullable=True)
    owner_user_id = Column(Integer, nullable=True)
    state = Column(String(12), nullable=False, default=STATE_OK, server_default=STATE_OK)
    state_changed_at = Column(DateTime, nullable=True)
    alerted_state = Column(String(12), nullable=True)
    alerted_at = Column(DateTime, nullable=True)
    retention_days = Column(Integer, nullable=True)


class CmMediaSettings(Base):
    __tablename__ = "cm_media_settings"
    __table_args__ = (CheckConstraint(f"id = {SETTINGS_ROW_ID}", name="ck_cm_media_settings_single"),)

    id = Column(Integer, primary_key=True)
    default_quota_bytes = Column(BigInteger, nullable=True)
    ceiling_alerted_state = Column(String(12), nullable=True)
    ceiling_alerted_at = Column(DateTime, nullable=True)
    bucket_checked_at = Column(DateTime, nullable=True)
    journal_compacted_at = Column(DateTime, nullable=True)
    updated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmMediaUserQuota(Base):
    __tablename__ = "cm_media_user_quotas"
    __table_args__ = (CheckConstraint("quota_bytes >= 0", name="ck_cm_media_user_quotas_positive"),)

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    quota_bytes = Column(BigInteger, nullable=False)
    note = Column(String(300), nullable=True)
    set_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CmMediaUpload(Base):
    __tablename__ = "cm_media_uploads"
    __table_args__ = (
        _at_most_one_tenant("cm_media_uploads"),
        CheckConstraint("state IN ('pending', 'completed', 'aborted')", name="ck_cm_media_uploads_state"),
        CheckConstraint("bytes > 0 AND part_size > 0 AND part_count > 0", name="ck_cm_media_uploads_sizes"),
        Index("ix_cm_media_uploads_state_active", "state", "active_at"),
    )

    id = Column(Integer, primary_key=True)
    upload_id = Column(String(1024), nullable=False)
    key = Column(String(300), nullable=False, unique=True)
    organization_id = Column(Integer, nullable=True)
    owner_user_id = Column(Integer, nullable=True)
    post_id = Column(Integer, ForeignKey("cm_posts.id", ondelete="SET NULL"), nullable=True, index=True)
    role = Column(String(16), nullable=False)
    mime = Column(String(100), nullable=True)
    bytes = Column(BigInteger, nullable=False)
    part_size = Column(BigInteger, nullable=False)
    part_count = Column(Integer, nullable=False)
    state = Column(String(12), nullable=False, default=UPLOAD_PENDING, server_default=UPLOAD_PENDING)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    active_at = Column(DateTime, default=utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
