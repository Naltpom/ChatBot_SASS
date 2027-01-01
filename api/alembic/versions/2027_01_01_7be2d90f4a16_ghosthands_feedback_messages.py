"""gh_feedback_messages : la réponse unique de gh_feedback devient une suite de messages.

`reply` et `replied_at` restent en base : la migration passe pendant que le code précédent, qui les lit, sert encore.

Revision ID: 7be2d90f4a16
Revises: d1c7a25c000e
"""
import sqlalchemy as sa
from alembic import op

revision = "7be2d90f4a16"
down_revision = "d1c7a25c000e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gh_feedback_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("feedback_id", sa.Integer(), sa.ForeignKey("gh_feedback.id", ondelete="CASCADE"), nullable=False),
        sa.Column("team", sa.Boolean(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_gh_feedback_messages_feedback_id", "gh_feedback_messages", ["feedback_id"])
    op.execute("INSERT INTO gh_feedback_messages (feedback_id, team, body, created_at) "
               "SELECT id, true, reply, COALESCE(replied_at, created_at) FROM gh_feedback WHERE reply IS NOT NULL ORDER BY id")


def downgrade() -> None:
    op.execute("UPDATE gh_feedback f SET reply = m.body, replied_at = m.created_at FROM (SELECT DISTINCT ON (feedback_id) * "
               "FROM gh_feedback_messages WHERE team ORDER BY feedback_id, id DESC) m WHERE m.feedback_id = f.id")
    op.drop_table("gh_feedback_messages")
