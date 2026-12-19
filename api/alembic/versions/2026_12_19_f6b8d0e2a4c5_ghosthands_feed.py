"""ghosthands : feed (gestes, likes et commentaires du catalogue, traits, fond des morceaux)

Revision ID: f6b8d0e2a4c5
Revises: b4d6f8a0c2e5
Create Date: 2026-12-19 07:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'f6b8d0e2a4c5'
down_revision: Union[str, None] = 'b4d6f8a0c2e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_feed_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("install_id", sa.String(40), nullable=False),
        sa.Column("item", sa.String(12), nullable=False),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("at", sa.DateTime(), nullable=False),
    )
    for col in ("user_id", "install_id", "item", "at"):
        op.create_index(f"ix_gh_feed_events_{col}", "gh_feed_events", [col])
    op.create_table(
        "gh_sheet_likes",
        sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("music_sheets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_gh_sheet_likes_user_id", "gh_sheet_likes", ["user_id"])
    op.create_index("ix_gh_sheet_likes_created_at", "gh_sheet_likes", ["created_at"])
    op.create_table(
        "gh_sheet_traits",
        sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("music_sheets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("bpm", sa.Integer(), nullable=True),
        sa.Column("density", sa.Float(), nullable=True),
        sa.Column("style", sa.String(24), nullable=True),
        sa.Column("computed_at", sa.DateTime(), nullable=False),
    )
    op.alter_column("gh_comments", "submission_id", existing_type=sa.Integer(), nullable=True)
    op.add_column("gh_comments", sa.Column("sheet_id", sa.Integer(),
                                           sa.ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_gh_comments_sheet_id", "gh_comments", ["sheet_id"])
    op.add_column("music_compositions", sa.Column("background", sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column("music_compositions", "background")
    op.drop_index("ix_gh_comments_sheet_id", table_name="gh_comments")
    op.drop_column("gh_comments", "sheet_id")
    op.execute("DELETE FROM gh_comments WHERE submission_id IS NULL")
    op.alter_column("gh_comments", "submission_id", existing_type=sa.Integer(), nullable=False)
    op.drop_table("gh_sheet_traits")
    op.drop_index("ix_gh_sheet_likes_created_at", table_name="gh_sheet_likes")
    op.drop_index("ix_gh_sheet_likes_user_id", table_name="gh_sheet_likes")
    op.drop_table("gh_sheet_likes")
    for col in ("at", "item", "install_id", "user_id"):
        op.drop_index(f"ix_gh_feed_events_{col}", table_name="gh_feed_events")
    op.drop_table("gh_feed_events")
