"""ghosthands : favoris des comptes (morceaux du catalogue et publications)

Revision ID: e8f1a3c5b7d9
Revises: c4e6a8b0d2f1
Create Date: 2026-12-18 03:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e8f1a3c5b7d9'
down_revision: Union[str, None] = 'c4e6a8b0d2f1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_favorites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "kind", "target_id", name="uq_gh_favorite"),
    )
    op.create_index("ix_gh_favorites_user_id", "gh_favorites", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_gh_favorites_user_id", table_name="gh_favorites")
    op.drop_table("gh_favorites")
