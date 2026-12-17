"""ghosthands : meilleurs scores du jeu de rythme, par morceau et niveau

Revision ID: a7c3e9b1f4d2
Revises: d3a8f1c6b2e9
Create Date: 2026-12-17 23:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a7c3e9b1f4d2'
down_revision: Union[str, None] = 'd3a8f1c6b2e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_game_scores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("level", sa.String(8), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("stars", sa.SmallInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("sheet_id", "level", "user_id", name="uq_gh_game_score"),
    )
    op.create_index("ix_gh_game_scores_user_id", "gh_game_scores", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_gh_game_scores_user_id", table_name="gh_game_scores")
    op.drop_table("gh_game_scores")
