"""cm_changelog_entries : article (chapeau, couleur, couverture, blocs) ; cm_changelog_media

Revision ID: 7b2d9e4f1a60
Revises: 39064ca3e4b9
"""
import sqlalchemy as sa
from alembic import op

revision = "7b2d9e4f1a60"
down_revision = "39064ca3e4b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cm_changelog_entries", sa.Column("lead", sa.String(300), nullable=True))
    op.add_column("cm_changelog_entries", sa.Column("lead_en", sa.String(300), nullable=True))
    op.add_column("cm_changelog_entries", sa.Column("accent", sa.String(12), nullable=True))
    op.add_column("cm_changelog_entries", sa.Column("cover", sa.JSON(), nullable=True))
    op.add_column("cm_changelog_entries", sa.Column("blocks", sa.JSON(), nullable=True))
    op.create_table(
        "cm_changelog_media",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(32), nullable=False, unique=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(8), nullable=True),
        sa.Column("ext", sa.String(5), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("uploaded_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("cm_changelog_media")
    for name in ("blocks", "cover", "accent", "lead_en", "lead"):
        op.drop_column("cm_changelog_entries", name)
