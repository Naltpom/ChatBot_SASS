"""ghosthands : défis entre amis au jeu de rythme

Revision ID: d4f6b8c0e2a3
Revises: c3e5a7b9d1f2
Create Date: 2026-12-19 04:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'd4f6b8c0e2a3'
down_revision: Union[str, None] = 'c3e5a7b9d1f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_challenges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("from_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("to_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("level", sa.String(12), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("beaten_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_gh_challenges_to_id", "gh_challenges", ["to_id"])
    op.create_index("ix_gh_challenges_created_at", "gh_challenges", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_gh_challenges_created_at", table_name="gh_challenges")
    op.drop_index("ix_gh_challenges_to_id", table_name="gh_challenges")
    op.drop_table("gh_challenges")
