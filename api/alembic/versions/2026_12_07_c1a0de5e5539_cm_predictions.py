"""cm : KPI prédictifs des publications (cm_predictions) et relevés datés des vidéos (cm_video_snapshots)

Revision ID: c1a0de5e5539
Revises: c1a0de5e5538
Create Date: 2027-01-20 10:00:00.000000

- cm_video_snapshots : chiffres d'une vidéo à un instant (vrai chiffre à 24 h, 72 h, 7 jours).
- cm_predictions : prévisions (bas, médiane, haut) par horizon et mesure ; écrites par le jeton de service ou le MCP,
  jamais modifiées (une nouvelle s'ajoute).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5539'
down_revision: Union[str, None] = 'c1a0de5e5538'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_video_snapshots',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('video_id', sa.Integer(), sa.ForeignKey('cm_videos.id', ondelete='CASCADE'), nullable=False),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('views', sa.BigInteger(), nullable=True),
        sa.Column('likes', sa.BigInteger(), nullable=True),
        sa.Column('comments', sa.BigInteger(), nullable=True),
        sa.Column('shares', sa.BigInteger(), nullable=True),
        sa.Column('saves', sa.BigInteger(), nullable=True),
        sa.Column('reach', sa.BigInteger(), nullable=True),
    )
    op.create_index('ix_cm_video_snapshots_video_at', 'cm_video_snapshots', ['video_id', 'at'])
    op.create_index('ix_cm_video_snapshots_at', 'cm_video_snapshots', ['at'])

    op.create_table(
        'cm_predictions',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('target_id', sa.Integer(), sa.ForeignKey('cm_targets.id', ondelete='CASCADE'), nullable=True),
        sa.Column('video_id', sa.Integer(), sa.ForeignKey('cm_videos.id', ondelete='CASCADE'), nullable=True),
        sa.Column('platform', sa.String(length=20), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('stage', sa.String(length=10), nullable=False),
        sa.Column('horizon_h', sa.Integer(), nullable=False),
        sa.Column('metric', sa.String(length=12), nullable=False),
        sa.Column('low', sa.Float(), nullable=False),
        sa.Column('mid', sa.Float(), nullable=False),
        sa.Column('high', sa.Float(), nullable=False),
        sa.Column('as_of', sa.DateTime(), nullable=False),
        sa.Column('made_at', sa.DateTime(), nullable=False),
        sa.Column('source', sa.String(length=48), nullable=False),
        sa.Column('model', sa.String(length=48), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('basis', sa.JSON(), nullable=True),
        sa.Column('observed', sa.Float(), nullable=True),
        sa.Column('observed_age_h', sa.Float(), nullable=True),
        sa.Column('observed_source', sa.String(length=24), nullable=True),
        sa.CheckConstraint('(target_id IS NOT NULL) OR (video_id IS NOT NULL)', name='ck_cm_predictions_target'),
    )
    op.create_index('ix_cm_predictions_target', 'cm_predictions', ['target_id', 'made_at'])
    op.create_index('ix_cm_predictions_video', 'cm_predictions', ['video_id', 'made_at'])
    op.create_index('ix_cm_predictions_account', 'cm_predictions', ['platform', 'account_id', 'made_at'])


def downgrade() -> None:
    op.drop_index('ix_cm_predictions_account', table_name='cm_predictions')
    op.drop_index('ix_cm_predictions_video', table_name='cm_predictions')
    op.drop_index('ix_cm_predictions_target', table_name='cm_predictions')
    op.drop_table('cm_predictions')
    op.drop_index('ix_cm_video_snapshots_at', table_name='cm_video_snapshots')
    op.drop_index('ix_cm_video_snapshots_video_at', table_name='cm_video_snapshots')
    op.drop_table('cm_video_snapshots')
