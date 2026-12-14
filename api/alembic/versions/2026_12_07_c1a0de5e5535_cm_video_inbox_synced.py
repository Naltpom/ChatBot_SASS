"""cm : relecture complète des commentaires d'une vidéo (cm_videos.inbox_synced_count, inbox_synced_at,
inbox_sync_failures)

Revision ID: c1a0de5e5535
Revises: c1a0de5e5534
Create Date: 2027-01-16 10:00:00.000000

La boîte de réception ne relisait que les 15 vidéos des 30 derniers jours : sur un compte qui publie 4 à 6 Reels par
jour, les commentaires des vidéos plus anciennes n'arrivaient que par le webhook Instagram, qui en perd (mesuré le
02/12/2026 : 374 commentaires manquants sur 96 Reels de ghost-hands). La tâche planifiée relit maintenant aussi les
vidéos dont le nombre de commentaires (relevé des chiffres) dépasse ceux de cm, quel que soit leur âge ; ces deux
colonnes notent la dernière relecture complète et le nombre de commentaires d'alors (relue de nouveau seulement s'il
change). NULL : jamais relue entièrement (relecture complète POST /inbox/sync?full=1). inbox_sync_failures : passages
en échec de suite sur la vidéo (laissée après 3, jusqu'au prochain changement de son nombre de commentaires).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5535'
down_revision: Union[str, None] = 'c1a0de5e5534'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_videos', sa.Column('inbox_synced_count', sa.BigInteger(), nullable=True))
    op.add_column('cm_videos', sa.Column('inbox_synced_at', sa.DateTime(), nullable=True))
    op.add_column('cm_videos', sa.Column('inbox_sync_failures', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('cm_videos', 'inbox_sync_failures')
    op.drop_column('cm_videos', 'inbox_synced_at')
    op.drop_column('cm_videos', 'inbox_synced_count')
