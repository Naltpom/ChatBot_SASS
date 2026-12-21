"""music_beta_signups : moved_at (e-mail du passage au test fermé), email_failed_at

Revision ID: 4498d19e2f84
Revises: b7d3e91a4c20
"""
import sqlalchemy as sa
from alembic import op

revision = "4498d19e2f84"
down_revision = "b7d3e91a4c20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("music_beta_signups", sa.Column("moved_at", sa.DateTime(), nullable=True))
    op.add_column("music_beta_signups", sa.Column("email_failed_at", sa.DateTime(), nullable=True))
    # E-mails envoyés depuis la bascule sur le test fermé : déjà la version qui l'explique.
    op.execute("UPDATE music_beta_signups SET moved_at = notified_at WHERE notified_at >= '2026-12-21 23:31:00'")


def downgrade() -> None:
    op.drop_column("music_beta_signups", "email_failed_at")
    op.drop_column("music_beta_signups", "moved_at")
