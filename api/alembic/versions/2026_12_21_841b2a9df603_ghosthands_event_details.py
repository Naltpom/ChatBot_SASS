"""ghosthands : détail des événements de l'app (morceau, précision, valeur) et index par compte

Revision ID: 841b2a9df603
Revises: 5629d605e8b5
Create Date: 2026-12-21 04:20:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '841b2a9df603'
down_revision: Union[str, Sequence[str], None] = '5629d605e8b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("gh_events", sa.Column("song", sa.String(16), nullable=True))
    op.add_column("gh_events", sa.Column("detail", sa.String(48), nullable=True))
    op.add_column("gh_events", sa.Column("value", sa.Integer(), nullable=True))
    op.create_index("ix_gh_events_user_id", "gh_events", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_gh_events_user_id", table_name="gh_events")
    op.drop_column("gh_events", "value")
    op.drop_column("gh_events", "detail")
    op.drop_column("gh_events", "song")
