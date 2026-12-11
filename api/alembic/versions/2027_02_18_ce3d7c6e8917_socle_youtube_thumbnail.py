"""socle : miniature personnalisée d'une vidéo YouTube longue de cm (youtube_posts.thumbnail_status, thumbnail_set_at)

Revision ID: ce3d7c6e8917
Revises: 746e907f72a7
Create Date: 2027-02-18 10:00:00.000000

thumbnail_status : set (posée) ou refused (refusée par YouTube) ; thumbnail_set_at : heure de la pose ou du refus,
comparée à celle du fichier de couverture pour reposer une couverture remplacée. NULL : aucune miniature tentée.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'ce3d7c6e8917'
down_revision: Union[str, None] = '746e907f72a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('youtube_posts', sa.Column('thumbnail_status', sa.String(length=20), nullable=True))
    op.add_column('youtube_posts', sa.Column('thumbnail_set_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('youtube_posts', 'thumbnail_set_at')
    op.drop_column('youtube_posts', 'thumbnail_status')
