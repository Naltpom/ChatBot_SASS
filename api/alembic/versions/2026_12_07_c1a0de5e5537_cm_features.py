"""cm : fonctionnalités par utilisateur (cm_feature_defaults, cm_user_features)

Revision ID: c1a0de5e5537
Revises: c1a0de5e5536
Create Date: 2027-01-18 10:00:00.000000

Administration → Utilisateurs : chaque fonctionnalité du registre (services/cm_features.py) a un réglage global
facultatif (activée ou désactivée pour tous ; sans ligne : règle automatique) et des exceptions par personne.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5537'
down_revision: Union[str, None] = 'c1a0de5e5536'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_feature_defaults',
        sa.Column('key', sa.String(40), primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'cm_user_features',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('key', sa.String(40), primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('note', sa.String(300), nullable=True),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_user_features_key', 'cm_user_features', ['key'])


def downgrade() -> None:
    op.drop_index('ix_cm_user_features_key', table_name='cm_user_features')
    op.drop_table('cm_user_features')
    op.drop_table('cm_feature_defaults')
