"""socle : durée de conservation des médias choisie par tiroir (cm_media_storage.retention_days)

Revision ID: 74d26f8dcf28
Revises: 3f7b2c8e1a95
Create Date: 2027-02-12 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '74d26f8dcf28'
down_revision: Union[str, None] = '3f7b2c8e1a95'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_media_storage', sa.Column('retention_days', sa.Integer(), nullable=True))
    op.create_check_constraint('ck_cm_media_storage_retention', 'cm_media_storage',
                               'retention_days IS NULL OR retention_days > 0')


def downgrade() -> None:
    op.drop_constraint('ck_cm_media_storage_retention', 'cm_media_storage', type_='check')
    op.drop_column('cm_media_storage', 'retention_days')
