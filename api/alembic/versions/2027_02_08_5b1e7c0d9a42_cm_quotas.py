"""socle : quotas de publication par compte (cm_quotas)

Revision ID: 5b1e7c0d9a42
Revises: c342976f8279
Create Date: 2027-02-08 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '5b1e7c0d9a42'
down_revision: Union[str, None] = 'c342976f8279'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_quotas',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('platform', sa.String(length=20), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('max_posts', sa.Integer(), nullable=False),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('max_posts >= 0', name='ck_cm_quotas_max_posts'),
    )
    op.create_index('uq_cm_quotas_user', 'cm_quotas', ['user_id', 'platform', 'kind'], unique=True,
                    postgresql_where=sa.text('user_id IS NOT NULL'))
    op.create_index('uq_cm_quotas_global', 'cm_quotas', ['platform', 'kind'], unique=True,
                    postgresql_where=sa.text('user_id IS NULL'))
    op.create_index('ix_cm_targets_account_created', 'cm_targets', ['platform', 'account_id', 'created_at'])


def downgrade() -> None:
    op.drop_index('ix_cm_targets_account_created', table_name='cm_targets')
    op.drop_index('uq_cm_quotas_global', table_name='cm_quotas')
    op.drop_index('uq_cm_quotas_user', table_name='cm_quotas')
    op.drop_table('cm_quotas')
