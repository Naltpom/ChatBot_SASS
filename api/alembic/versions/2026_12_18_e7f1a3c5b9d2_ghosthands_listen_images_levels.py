"""ghosthands : niveau des morceaux, liens des vidéos, image des compositions

Revision ID: e7f1a3c5b9d2
Revises: f2b4d6e8a0c3
Create Date: 2026-12-18 03:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e7f1a3c5b9d2'
down_revision: Union[str, None] = 'f2b4d6e8a0c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_sheets", sa.Column("level", sa.Integer(), nullable=True))
    op.add_column("music_sheets", sa.Column("videos", sa.JSON(), nullable=True))
    op.add_column("music_compositions", sa.Column("image", sa.String(40), nullable=True))
    op.add_column("music_composition_submissions", sa.Column("level", sa.Integer(), nullable=True))
    op.create_index("ix_music_composition_submissions_level", "music_composition_submissions", ["level"])


def downgrade() -> None:
    op.drop_index("ix_music_composition_submissions_level", table_name="music_composition_submissions")
    op.drop_column("music_composition_submissions", "level")
    op.drop_column("music_compositions", "image")
    op.drop_column("music_sheets", "videos")
    op.drop_column("music_sheets", "level")
