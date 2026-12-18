"""ghosthands : son choisi par l'auteur d'une composition

Revision ID: e2b7c9d1a4f3
Revises: e8f1a3c5b7d9
Create Date: 2026-12-18 03:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e2b7c9d1a4f3'
down_revision: Union[str, None] = 'e8f1a3c5b7d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_compositions", sa.Column("sound", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("music_compositions", "sound")
