"""ghosthands : décalage horaire du téléphone pour les rappels

Revision ID: c3e5a7b9d1f2
Revises: b2d4f6a8c0e1
Create Date: 2026-12-19 03:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c3e5a7b9d1f2'
down_revision: Union[str, None] = 'b2d4f6a8c0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("gh_push_tokens", sa.Column("utc_offset", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("gh_push_tokens", "utc_offset")
