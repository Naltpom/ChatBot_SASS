"""ghosthands : pays de chaque appareil relié à l'app

Revision ID: 367006eb5014
Revises: 3f7b0c94d6e1
Create Date: 2026-12-30 02:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '367006eb5014'
down_revision: Union[str, None] = '3f7b0c94d6e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_app_devices", sa.Column("country", sa.String(2), nullable=True))


def downgrade() -> None:
    op.drop_column("music_app_devices", "country")
