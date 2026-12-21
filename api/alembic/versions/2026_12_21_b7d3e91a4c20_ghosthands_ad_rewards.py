"""ghosthands : pubs récompensées confirmées par Google

Revision ID: b7d3e91a4c20
Revises: 841b2a9df603
Create Date: 2026-12-21 22:20:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b7d3e91a4c20'
down_revision: Union[str, None] = '841b2a9df603'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_ad_rewards",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transaction_id", sa.String(64), nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_gh_ad_rewards_user_day", "gh_ad_rewards", ["user_id", "day"])


def downgrade() -> None:
    op.drop_index("ix_gh_ad_rewards_user_day", table_name="gh_ad_rewards")
    op.drop_table("gh_ad_rewards")
