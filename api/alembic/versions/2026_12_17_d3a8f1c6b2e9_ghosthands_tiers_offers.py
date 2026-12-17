"""ghosthands : niveau et fin des abonnements offerts, offres personnelles de l'app

Revision ID: d3a8f1c6b2e9
Revises: 9b6e1f3a7c25
Create Date: 2026-12-17 09:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'd3a8f1c6b2e9'
down_revision: Union[str, None] = '9b6e1f3a7c25'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_pro_gifts", sa.Column("plan", sa.String(10), nullable=False, server_default="creator"))
    op.add_column("music_pro_gifts", sa.Column("ends_at", sa.DateTime(), nullable=True))
    op.create_table(
        "music_app_offers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("tier", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("ends_at", sa.DateTime(), nullable=False),
        sa.Column("dismissed_at", sa.DateTime(), nullable=True),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("discount_ends_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_music_app_offers_user_id", "music_app_offers", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_music_app_offers_user_id", table_name="music_app_offers")
    op.drop_table("music_app_offers")
    op.drop_column("music_pro_gifts", "ends_at")
    op.drop_column("music_pro_gifts", "plan")
