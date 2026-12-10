"""socle : playlists et premier commentaire des vidéos YouTube de cm

Revision ID: ed7150e3be77
Revises: c5f428731e73
Create Date: 2027-02-21 10:00:00.000000

youtube_posts : playlists où cm a ajouté la vidéo ({id de la playlist : id de l'élément}) et id du premier
commentaire posté à la sortie.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'ed7150e3be77'
down_revision: Union[str, None] = 'c5f428731e73'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('youtube_posts', sa.Column('playlist_items', sa.JSON(), nullable=True))
    op.add_column('youtube_posts', sa.Column('first_comment_id', sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column('youtube_posts', 'first_comment_id')
    op.drop_column('youtube_posts', 'playlist_items')
