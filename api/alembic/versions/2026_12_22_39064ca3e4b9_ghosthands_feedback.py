"""gh_feedback, gh_feedback_images, gh_feedback_asks

Revision ID: 39064ca3e4b9
Revises: 5c1e7a90d3b6
"""
import sqlalchemy as sa
from alembic import op

revision = "39064ca3e4b9"
down_revision = "5c1e7a90d3b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gh_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("ratings", sa.JSON(), nullable=True),
        sa.Column("screen", sa.String(48), nullable=True),
        sa.Column("song", sa.String(16), nullable=True),
        sa.Column("platform", sa.String(8), nullable=False),
        sa.Column("app_version", sa.String(32), nullable=False),
        sa.Column("device", sa.String(80), nullable=False),
        sa.Column("reply", sa.Text(), nullable=True),
        sa.Column("replied_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_gh_feedback_user_id", "gh_feedback", ["user_id"])
    op.create_index("ix_gh_feedback_status", "gh_feedback", ["status"])
    op.create_table(
        "gh_feedback_images",
        sa.Column("feedback_id", sa.Integer(), sa.ForeignKey("gh_feedback.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("jpeg", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "gh_feedback_asks",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("gh_feedback_asks")
    op.drop_table("gh_feedback_images")
    op.drop_table("gh_feedback")
