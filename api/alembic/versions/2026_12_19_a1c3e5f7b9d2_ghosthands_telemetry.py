"""ghosthands : plantages et événements d'usage de l'app

Revision ID: a1c3e5f7b9d2
Revises: e7f1a3c5b9d2
Create Date: 2026-12-19 01:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a1c3e5f7b9d2'
down_revision: Union[str, None] = 'e7f1a3c5b9d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_crashes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fingerprint", sa.String(40), nullable=False),
        sa.Column("app_version", sa.String(32), nullable=False),
        sa.Column("platform", sa.String(8), nullable=False),
        sa.Column("fatal", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("message", sa.String(300), nullable=False),
        sa.Column("stack", sa.Text(), nullable=False, server_default=""),
        sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("first_at", sa.DateTime(), nullable=False),
        sa.Column("last_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fingerprint", "app_version", name="uq_gh_crash"),
    )
    op.create_index("ix_gh_crashes_last_at", "gh_crashes", ["last_at"])
    op.create_table(
        "gh_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("install_id", sa.String(40), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("platform", sa.String(8), nullable=False),
        sa.Column("app_version", sa.String(32), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_gh_events_install_id", "gh_events", ["install_id"])
    op.create_index("ix_gh_events_at", "gh_events", ["at"])


def downgrade() -> None:
    op.drop_index("ix_gh_events_at", table_name="gh_events")
    op.drop_index("ix_gh_events_install_id", table_name="gh_events")
    op.drop_table("gh_events")
    op.drop_index("ix_gh_crashes_last_at", table_name="gh_crashes")
    op.drop_table("gh_crashes")
