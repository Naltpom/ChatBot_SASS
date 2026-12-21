"""ghosthands : compositions à plusieurs pistes, classement du jeu par piste

Revision ID: e4a6c8f0b2d4
Revises: f92186368577
Create Date: 2026-12-21 01:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e4a6c8f0b2d4'
down_revision: Union[str, None] = 'f92186368577'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_compositions", sa.Column("tracks", sa.JSON(), nullable=True))
    op.add_column("gh_game_scores", sa.Column("track", sa.SmallInteger(), nullable=False, server_default="0"))
    op.drop_constraint("uq_gh_game_score", "gh_game_scores", type_="unique")
    op.drop_constraint("uq_gh_game_score_post", "gh_game_scores", type_="unique")
    op.create_unique_constraint("uq_gh_game_score", "gh_game_scores", ["sheet_id", "track", "level", "user_id"])
    op.create_unique_constraint("uq_gh_game_score_post", "gh_game_scores", ["post_id", "track", "level", "user_id"])


def downgrade() -> None:
    op.execute("DELETE FROM gh_game_scores WHERE track <> 0")
    op.drop_constraint("uq_gh_game_score", "gh_game_scores", type_="unique")
    op.drop_constraint("uq_gh_game_score_post", "gh_game_scores", type_="unique")
    op.create_unique_constraint("uq_gh_game_score", "gh_game_scores", ["sheet_id", "level", "user_id"])
    op.create_unique_constraint("uq_gh_game_score_post", "gh_game_scores", ["post_id", "level", "user_id"])
    op.drop_column("gh_game_scores", "track")
    op.drop_column("music_compositions", "tracks")
