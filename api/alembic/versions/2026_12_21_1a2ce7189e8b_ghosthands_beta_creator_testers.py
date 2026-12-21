"""ghosthands : Créateur offert sans fin aux inscrits de la bêta, ajout au groupe des testeurs Android

Revision ID: 1a2ce7189e8b
Revises: e4a6c8f0b2d4
Create Date: 2026-12-21 02:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '1a2ce7189e8b'
down_revision: Union[str, None] = 'e4a6c8f0b2d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_beta_signups", sa.Column("tester_added_at", sa.DateTime(), nullable=True))
    op.execute("""
        INSERT INTO music_pro_gifts (user_id, plan, ends_at, created_at)
        SELECT user_id, 'creator', NULL, now() AT TIME ZONE 'utc' FROM music_beta_signups
        ON CONFLICT (user_id) DO UPDATE SET plan = 'creator', ends_at = NULL
    """)


def downgrade() -> None:
    op.drop_column("music_beta_signups", "tester_added_at")
