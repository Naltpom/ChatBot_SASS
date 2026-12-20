"""music : dates de l'e-mail de bêta et de sa relance

Revision ID: 25849d774b42
Revises: e1c3a5b7d9f2
Create Date: 2026-12-20 03:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '25849d774b42'
down_revision: Union[str, None] = 'e1c3a5b7d9f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_beta_signups", sa.Column("notified_at", sa.DateTime(), nullable=True))
    op.add_column("music_beta_signups", sa.Column("reminded_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("music_beta_signups", "reminded_at")
    op.drop_column("music_beta_signups", "notified_at")
