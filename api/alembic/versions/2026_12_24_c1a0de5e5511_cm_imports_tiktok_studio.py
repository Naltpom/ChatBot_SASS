"""Statistiques : import des exports TikTok Studio

Revision ID: c1a0de5e5508
Revises: c1a0de5e5507
Create Date: 2026-11-29 17:00:00.000000

- cm_export_days : un jour d'un compte tel qu'un export TikTok Studio le donne (vues, visites du profil, j'aime,
  commentaires, partages, abonnés, spectateurs). Unique par (plateforme, compte, jour).
- cm_account_stats.source / cm_videos.stats_source : « export » quand les chiffres viennent d'un export ; un relevé
  de l'API les remplace. Colonnes nullables seulement : NULL = chiffres de l'API, comme avant.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5508'
down_revision: Union[str, None] = 'c1a0de5e5507'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c['name'] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # Idempotente : une base déjà posée par create_all (tests, dev) ne casse pas la montée.
    if 'cm_export_days' not in _tables():
        op.create_table(
            'cm_export_days',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('platform', sa.String(20), nullable=False),
            sa.Column('account_id', sa.Integer(), nullable=False),
            sa.Column('day', sa.Date(), nullable=False),
            *(sa.Column(c, sa.BigInteger(), nullable=True) for c in (
                'views', 'profile_views', 'likes', 'comments', 'shares', 'followers', 'followers_gained',
                'viewers', 'new_viewers', 'returning_viewers')),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
        )
        op.create_index('uq_cm_export_days_day', 'cm_export_days', ['platform', 'account_id', 'day'], unique=True)
    if 'source' not in _columns('cm_account_stats'):
        op.add_column('cm_account_stats', sa.Column('source', sa.String(10), nullable=True))
    if 'stats_source' not in _columns('cm_videos'):
        op.add_column('cm_videos', sa.Column('stats_source', sa.String(10), nullable=True))


def downgrade() -> None:
    if 'stats_source' in _columns('cm_videos'):
        op.drop_column('cm_videos', 'stats_source')
    if 'source' in _columns('cm_account_stats'):
        op.drop_column('cm_account_stats', 'source')
    if 'cm_export_days' in _tables():
        op.drop_index('uq_cm_export_days_day', table_name='cm_export_days')
        op.drop_table('cm_export_days')
