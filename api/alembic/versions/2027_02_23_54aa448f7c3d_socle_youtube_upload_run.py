"""socle : essai en cours de l'envoi d'une vidéo YouTube

Revision ID: 54aa448f7c3d
Revises: e9329f58bc20
Create Date: 2027-02-23 10:00:00.000000

youtube_posts : numéro de la tâche d'envoi qui a la ligne, augmenté à chaque relance d'un envoi sans nouvelles. Une
tâche qui n'a plus la ligne n'y écrit plus et supprime la vidéo qu'elle a créée chez YouTube.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '54aa448f7c3d'
down_revision: Union[str, None] = 'e9329f58bc20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('youtube_posts', sa.Column('upload_run', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('youtube_posts', 'upload_run')
