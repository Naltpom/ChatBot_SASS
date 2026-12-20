"""ghosthands : second facteur franchi par appareil (mode admin de l'app)

Revision ID: b3d5f7a9c1e2
Revises: a2c4e6f8b0d1
Create Date: 2026-12-20 03:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b3d5f7a9c1e2'
down_revision: Union[str, None] = 'a2c4e6f8b0d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_app_devices", sa.Column("mfa_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("music_app_devices", "mfa_at")
