"""music : Pro de l'app Ghost Hands offert par un admin

Revision ID: 8a4c2e6f1b30
Revises: 5d1e0b7a9c42
Create Date: 2026-12-15 03:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '8a4c2e6f1b30'
down_revision: Union[str, None] = '5d1e0b7a9c42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "music_pro_gifts",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("granted_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("music_pro_gifts")
