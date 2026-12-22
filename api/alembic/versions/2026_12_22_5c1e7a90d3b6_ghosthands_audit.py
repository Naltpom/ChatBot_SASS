"""music_app_purchases.signed_at (transactions Apple), gh_beta_leavers

Revision ID: 5c1e7a90d3b6
Revises: 4498d19e2f84
"""
import sqlalchemy as sa
from alembic import op

revision = "5c1e7a90d3b6"
down_revision = "4498d19e2f84"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("music_app_purchases", sa.Column("signed_at", sa.DateTime(), nullable=True))
    op.execute("UPDATE music_app_purchases SET signed_at = updated_at WHERE store = 'apple'")
    op.create_table(
        "gh_beta_leavers",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("notified_at", sa.DateTime(), nullable=True),
        sa.Column("left_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("gh_beta_leavers")
    op.drop_column("music_app_purchases", "signed_at")
