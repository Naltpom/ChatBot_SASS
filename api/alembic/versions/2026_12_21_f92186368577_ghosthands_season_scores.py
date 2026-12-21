"""ghosthands : saison du mois du jeu, morceau offert du jour

Revision ID: f92186368577
Revises: 61afc0dfa4e6
Create Date: 2026-12-21 00:15:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'f92186368577'
down_revision: Union[str, None] = '61afc0dfa4e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_season_scores",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("song", sa.String(16), primary_key=True),
        sa.Column("level", sa.String(12), primary_key=True),
        sa.Column("stars", sa.SmallInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_gh_season_scores_month", "gh_season_scores", ["month"])
    op.create_table(
        "gh_daily_songs",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("gh_daily_songs")
    op.drop_index("ix_gh_season_scores_month", table_name="gh_season_scores")
    op.drop_table("gh_season_scores")
