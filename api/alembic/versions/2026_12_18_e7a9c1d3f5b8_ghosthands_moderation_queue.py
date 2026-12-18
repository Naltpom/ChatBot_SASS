"""ghosthands : vérification des publications et sanctions contestables

Revision ID: e7a9c1d3f5b8
Revises: e8f1a3c5b7d9
Create Date: 2026-12-18 03:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e7a9c1d3f5b8'
down_revision: Union[str, None] = 'e8f1a3c5b7d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_post_checks",
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("music_composition_submissions.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("image", sa.String(200), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("checked_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("checked_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "gh_sanctions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("motive", sa.String(16), nullable=False, server_default="other"),
        sa.Column("preview", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("seen_at", sa.DateTime(), nullable=True),
        sa.Column("appeal", sa.String(500), nullable=True),
        sa.Column("appeal_at", sa.DateTime(), nullable=True),
        sa.Column("appeal_status", sa.String(10), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_gh_sanctions_user_id", "gh_sanctions", ["user_id"])
    op.create_index("ix_gh_sanctions_appeal_status", "gh_sanctions", ["appeal_status"])


def downgrade() -> None:
    op.drop_table("gh_sanctions")
    op.drop_table("gh_post_checks")
