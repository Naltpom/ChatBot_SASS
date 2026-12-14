"""cm : portée, temps moyen regardé et interactions des Reels Instagram (cm_videos.reach, avg_watch_ms, interactions)

Revision ID: c1a0de5e5534
Revises: c1a0de5e5533
Create Date: 2027-01-15 10:00:00.000000

Les bilans des routines (claude-cloud : instagram.py insights / bilan, analyse_compte.py) lisent leurs chiffres dans
cm au lieu du jeton Instagram direct : il leur manquait la portée (`reach`, déjà lue par le relevé mais jamais
gardée), le temps moyen regardé d'un Reel (`ig_reels_avg_watch_time`, en millisecondes) et le total des
interactions (`total_interactions`). NULL : pas encore relevé (ou chiffre refusé par Instagram pour ce média).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5534'
down_revision: Union[str, None] = 'c1a0de5e5533'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_videos', sa.Column('reach', sa.BigInteger(), nullable=True))
    op.add_column('cm_videos', sa.Column('avg_watch_ms', sa.BigInteger(), nullable=True))
    op.add_column('cm_videos', sa.Column('interactions', sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_videos', 'interactions')
    op.drop_column('cm_videos', 'avg_watch_ms')
    op.drop_column('cm_videos', 'reach')
