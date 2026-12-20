"""music : origine des partitions (vidéo des routines ou import de morceaux libres) et page source

Revision ID: 83b982c14348
Revises: b3d5f7a9c1e2
Create Date: 2026-12-20 05:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '83b982c14348'
down_revision: Union[str, None] = 'b3d5f7a9c1e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_sheets", sa.Column("origin", sa.String(10), nullable=False, server_default="video"))
    op.add_column("music_sheets", sa.Column("source_url", sa.Text(), nullable=True))
    op.create_index("ix_music_sheets_origin", "music_sheets", ["origin"])


def downgrade() -> None:
    op.drop_index("ix_music_sheets_origin", table_name="music_sheets")
    op.drop_column("music_sheets", "source_url")
    op.drop_column("music_sheets", "origin")
