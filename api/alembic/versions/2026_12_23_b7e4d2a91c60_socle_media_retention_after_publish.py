"""socle : conservation « juste après publication » (cm_media_storage.retention_days = 0)

Revision ID: b7e4d2a91c60
Revises: 39064ca3e4b9
Create Date: 2026-12-23 00:30:00.000000
"""
from typing import Sequence, Union

from alembic import op


revision: str = 'b7e4d2a91c60'
down_revision: Union[str, None] = '39064ca3e4b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint('ck_cm_media_storage_retention', 'cm_media_storage', type_='check')
    op.create_check_constraint('ck_cm_media_storage_retention', 'cm_media_storage',
                               'retention_days IS NULL OR retention_days >= 0')


def downgrade() -> None:
    op.execute("UPDATE cm_media_storage SET retention_days = 1 WHERE retention_days = 0")
    op.drop_constraint('ck_cm_media_storage_retention', 'cm_media_storage', type_='check')
    op.create_check_constraint('ck_cm_media_storage_retention', 'cm_media_storage',
                               'retention_days IS NULL OR retention_days > 0')
