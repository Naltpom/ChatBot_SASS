"""chain : webhooks entrants, journal de leurs appels et secrets du tiroir

Revision ID: 11cae74d1990
Revises: 4c94025a7661
Create Date: 2027-01-27 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '11cae74d1990'
down_revision: Union[str, None] = '4c94025a7661'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_chain_hooks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('rule_id', sa.Integer(), sa.ForeignKey('cm_chain_rules.id', ondelete='CASCADE'), nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('secret_enc', sa.Text(), nullable=False),
        sa.Column('mode', sa.String(length=10), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('rotated_at', sa.DateTime(), nullable=True),
        sa.Column('last_called_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('rule_id', name='cm_chain_hooks_rule_id_key'),
        sa.UniqueConstraint('public_id', name='cm_chain_hooks_public_id_key'),
    )

    op.create_table(
        'cm_chain_hook_calls',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('hook_id', sa.Integer(), sa.ForeignKey('cm_chain_hooks.id', ondelete='CASCADE'), nullable=False),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('ip_hash', sa.String(length=64), nullable=True),
        sa.Column('status', sa.Integer(), nullable=False),
        sa.Column('bytes', sa.Integer(), nullable=False),
        sa.Column('nonce', sa.String(length=100), nullable=True),
        sa.Column('run_id', sa.BigInteger(), sa.ForeignKey('cm_chain_runs.id', ondelete='SET NULL'), nullable=True),
        sa.UniqueConstraint('hook_id', 'nonce', name='uq_cm_chain_hook_calls_hook_nonce'),
    )
    op.create_index('ix_cm_chain_hook_calls_hook_at', 'cm_chain_hook_calls', ['hook_id', 'at'])
    op.create_index('ix_cm_chain_hook_calls_at', 'cm_chain_hook_calls', ['at'])

    op.create_table(
        'cm_chain_secrets',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('name', sa.String(length=40), nullable=False),
        sa.Column('value_enc', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('(owner_user_id IS NULL) <> (organization_id IS NULL)', name='ck_cm_chain_secrets_owner_xor_org'),
    )
    op.create_index('uq_cm_chain_secrets_org_name', 'cm_chain_secrets', ['organization_id', 'name'], unique=True,
                    postgresql_where=sa.text('organization_id IS NOT NULL'))
    op.create_index('uq_cm_chain_secrets_owner_name', 'cm_chain_secrets', ['owner_user_id', 'name'], unique=True,
                    postgresql_where=sa.text('organization_id IS NULL'))


def downgrade() -> None:
    op.drop_index('uq_cm_chain_secrets_owner_name', table_name='cm_chain_secrets')
    op.drop_index('uq_cm_chain_secrets_org_name', table_name='cm_chain_secrets')
    op.drop_table('cm_chain_secrets')
    op.drop_index('ix_cm_chain_hook_calls_at', table_name='cm_chain_hook_calls')
    op.drop_index('ix_cm_chain_hook_calls_hook_at', table_name='cm_chain_hook_calls')
    op.drop_table('cm_chain_hook_calls')
    op.drop_table('cm_chain_hooks')
