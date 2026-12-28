"""music_sheets.ride_decor : décor de la vidéo parcours du morceau

Revision ID: 3f8c1d6a2e94
Revises: b7e4d2a91c60
"""
import sqlalchemy as sa
from alembic import op

revision = "3f8c1d6a2e94"
down_revision = "b7e4d2a91c60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("music_sheets", sa.Column("ride_decor", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("music_sheets", "ride_decor")
