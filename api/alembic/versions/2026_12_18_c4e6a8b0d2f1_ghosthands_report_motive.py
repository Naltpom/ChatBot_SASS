"""ghosthands : motif d'un signalement, choisi dans une liste

Revision ID: c4e6a8b0d2f1
Revises: b5d2f8a3c1e7
Create Date: 2026-12-18 01:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c4e6a8b0d2f1'
down_revision: Union[str, None] = 'b5d2f8a3c1e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("gh_reports", sa.Column("motive", sa.String(16), nullable=False, server_default="other"))


def downgrade() -> None:
    op.drop_column("gh_reports", "motive")
