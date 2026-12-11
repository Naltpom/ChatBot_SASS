"""socle : changement fait dans cm à reporter sur une vidéo YouTube déjà sortie

Revision ID: e9329f58bc20
Revises: ed7150e3be77
Create Date: 2027-02-22 10:00:00.000000

youtube_posts : heure du dernier changement de la cible ou de la couverture dans cm pas encore reporté chez YouTube
(une vidéo sortie depuis plus de 30 jours n'est relue que si elle en a un).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e9329f58bc20'
down_revision: Union[str, None] = 'ed7150e3be77'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('youtube_posts', sa.Column('push_due_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('youtube_posts', 'push_due_at')
