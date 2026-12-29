"""music_compositions.backdrop : fond du morceau dans le feed choisi par un créateur

Revision ID: a8d2f5c1e7b3
Revises: c4a7e2f8d195
"""
import sqlalchemy as sa
from alembic import op

revision = "a8d2f5c1e7b3"
down_revision = "c4a7e2f8d195"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("music_compositions", sa.Column("backdrop", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("music_compositions", "backdrop")
