"""music : demandes d'accès à la bêta de l'app Ghost Hands

Revision ID: 5d1e0b7a9c42
Revises: b7e3a91c4d20
Create Date: 2026-12-15 01:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '5d1e0b7a9c42'
down_revision: Union[str, None] = 'b7e3a91c4d20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "music_beta_signups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("platform", sa.String(10), nullable=False),
        sa.Column("play_email", sa.String(255), nullable=True),
        sa.Column("lang", sa.String(5), nullable=False, server_default="en"),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("music_beta_signups")
