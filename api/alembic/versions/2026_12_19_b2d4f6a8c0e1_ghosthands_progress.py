"""ghosthands : temps d'entraînement par jour et par morceau

Revision ID: b2d4f6a8c0e1
Revises: a1c3e5f7b9d2
Create Date: 2026-12-19 02:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b2d4f6a8c0e1'
down_revision: Union[str, None] = 'a1c3e5f7b9d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_practice_days",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("seconds", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "gh_song_progress",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("music_sheets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("best_tempo", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("mastered_at", sa.DateTime(), nullable=True),
        sa.Column("last_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_gh_song_progress_last_at", "gh_song_progress", ["last_at"])


def downgrade() -> None:
    op.drop_index("ix_gh_song_progress_last_at", table_name="gh_song_progress")
    op.drop_table("gh_song_progress")
    op.drop_table("gh_practice_days")
