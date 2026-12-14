"""socle : relecture de YouTube Studio des vidéos envoyées par cm (youtube_posts.remote, remote_read_at)

Revision ID: 4027eea15a9a
Revises: ce3d7c6e8917
Create Date: 2027-02-19 10:00:00.000000

remote : champs lus chez YouTube à la dernière relecture (titre, description, mots-clés, catégorie, langue, public
enfant, visibilité) ; remote_read_at : heure de cette relecture. NULL : jamais relue.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '4027eea15a9a'
down_revision: Union[str, None] = 'ce3d7c6e8917'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('youtube_posts', sa.Column('remote', sa.JSON(), nullable=True))
    op.add_column('youtube_posts', sa.Column('remote_read_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('youtube_posts', 'remote_read_at')
    op.drop_column('youtube_posts', 'remote')
