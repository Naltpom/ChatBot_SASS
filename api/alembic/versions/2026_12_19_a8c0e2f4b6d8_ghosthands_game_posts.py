"""ghosthands : jeu sur les publications de la communauté (scores et défis par publication)

Revision ID: a8c0e2f4b6d8
Revises: f6b8d0e2a4c5
Create Date: 2026-12-19 08:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a8c0e2f4b6d8'
down_revision: Union[str, None] = 'f6b8d0e2a4c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

POSTS = "music_composition_submissions.id"


def upgrade() -> None:
    for table, check in (("gh_game_scores", "ck_gh_game_score_song"), ("gh_challenges", "ck_gh_challenge_song")):
        op.add_column(table, sa.Column("post_id", sa.Integer(), sa.ForeignKey(POSTS, ondelete="CASCADE"), nullable=True))
        op.alter_column(table, "sheet_id", existing_type=sa.Integer(), nullable=True)
        op.create_check_constraint(check, table, "(sheet_id IS NULL) <> (post_id IS NULL)")
    op.create_unique_constraint("uq_gh_game_score_post", "gh_game_scores", ["post_id", "level", "user_id"])


def downgrade() -> None:
    op.drop_constraint("uq_gh_game_score_post", "gh_game_scores", type_="unique")
    for table, check in (("gh_game_scores", "ck_gh_game_score_song"), ("gh_challenges", "ck_gh_challenge_song")):
        op.execute(f"DELETE FROM {table} WHERE post_id IS NOT NULL")
        op.drop_constraint(check, table, type_="check")
        op.alter_column(table, "sheet_id", existing_type=sa.Integer(), nullable=False)
        op.drop_column(table, "post_id")
