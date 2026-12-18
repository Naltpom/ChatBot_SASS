"""ghosthands : modes deathmatch et speedrun du jeu de rythme (nom de mode plus long)

Revision ID: b5d2f8a3c1e7
Revises: a7c3e9b1f4d2
Create Date: 2026-12-18 01:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b5d2f8a3c1e7'
down_revision: Union[str, None] = 'a7c3e9b1f4d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("gh_game_scores", "level", type_=sa.String(12), existing_type=sa.String(8), existing_nullable=False)


def downgrade() -> None:
    op.execute("DELETE FROM gh_game_scores WHERE length(level) > 8")
    op.alter_column("gh_game_scores", "level", type_=sa.String(8), existing_type=sa.String(12), existing_nullable=False)
