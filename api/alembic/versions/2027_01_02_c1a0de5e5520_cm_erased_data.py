"""cm : données masquées des comptes dont on a supprimé les données (gardées la durée légale, cm_erased_data)

Revision ID: c1a0de5e5520
Revises: c1a0de5e5519
Create Date: 2027-01-02 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5520'
down_revision: Union[str, None] = 'c1a0de5e5519'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_erased_data',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('platform', sa.String(length=20), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('account_name', sa.String(length=200), nullable=True),
        sa.Column('external_id', sa.String(length=200), nullable=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('erased_by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('purge_after', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_erased_data_external_id', 'cm_erased_data', ['external_id'])
    op.create_index('ix_cm_erased_data_organization_id', 'cm_erased_data', ['organization_id'])
    op.create_index('ix_cm_erased_data_owner_user_id', 'cm_erased_data', ['owner_user_id'])
    op.create_index('ix_cm_erased_data_purge_after', 'cm_erased_data', ['purge_after'])


def downgrade() -> None:
    op.drop_index('ix_cm_erased_data_purge_after', table_name='cm_erased_data')
    op.drop_index('ix_cm_erased_data_owner_user_id', table_name='cm_erased_data')
    op.drop_index('ix_cm_erased_data_organization_id', table_name='cm_erased_data')
    op.drop_index('ix_cm_erased_data_external_id', table_name='cm_erased_data')
    op.drop_table('cm_erased_data')
