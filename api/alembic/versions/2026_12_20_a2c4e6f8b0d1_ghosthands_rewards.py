"""ghosthands : points, gels de série, anneaux d'avatar

Revision ID: a2c4e6f8b0d1
Revises: e1c3a5b7d9f2
Create Date: 2026-12-20 03:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a2c4e6f8b0d1'
down_revision: Union[str, None] = 'e1c3a5b7d9f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_points",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(16), nullable=False),
        sa.Column("ref", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("seen_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("user_id", "reason", "ref", name="uq_gh_points"),
    )
    op.create_index("ix_gh_points_user_id", "gh_points", ["user_id"])
    op.create_table(
        "gh_freezes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("ref", sa.String(40), nullable=False),
        sa.Column("earned_at", sa.DateTime(), nullable=False),
        sa.Column("used_day", sa.Date(), nullable=True),
        sa.UniqueConstraint("user_id", "source", "ref", name="uq_gh_freezes"),
    )
    op.create_index("ix_gh_freezes_user_used", "gh_freezes", ["user_id", "used_day"])
    op.add_column("gh_profiles", sa.Column("ring", sa.String(12), nullable=True))


def downgrade() -> None:
    op.drop_column("gh_profiles", "ring")
    op.drop_index("ix_gh_freezes_user_used", table_name="gh_freezes")
    op.drop_table("gh_freezes")
    op.drop_index("ix_gh_points_user_id", table_name="gh_points")
    op.drop_table("gh_points")
