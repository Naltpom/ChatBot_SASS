"""chain : règles, versions, exécutions, étapes, objets produits et curseurs

Revision ID: 4c94025a7661
Revises: a4f9d2e6b813
Create Date: 2027-01-25 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '4c94025a7661'
down_revision: Union[str, None] = 'a4f9d2e6b813'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_chain_rules',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('blocked_reason', sa.String(length=200), nullable=True),
        sa.Column('blocked_notified_at', sa.DateTime(), nullable=True),
        sa.Column('definition', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('failures_in_row', sa.Integer(), nullable=False),
        sa.Column('muted_count', sa.Integer(), nullable=False),
        sa.Column('muted_at', sa.DateTime(), nullable=True),
        sa.Column('last_trial', sa.JSON(), nullable=True),
        sa.Column('created_via', sa.String(length=10), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('(owner_user_id IS NULL) <> (organization_id IS NULL)', name='ck_cm_chain_rules_owner_xor_org'),
    )
    op.create_index('ix_cm_chain_rules_organization_id', 'cm_chain_rules', ['organization_id'])
    op.create_index('ix_cm_chain_rules_owner_user_id', 'cm_chain_rules', ['owner_user_id'])

    op.create_table(
        'cm_chain_rule_versions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('rule_id', sa.Integer(), sa.ForeignKey('cm_chain_rules.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('definition', sa.JSON(), nullable=False),
        sa.Column('by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('rule_id', 'version', name='uq_cm_chain_rule_versions_rule_version'),
    )

    op.create_table(
        'cm_chain_runs',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('rule_id', sa.Integer(), sa.ForeignKey('cm_chain_rules.id', ondelete='CASCADE'), nullable=False),
        sa.Column('rule_version', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), nullable=True),
        sa.Column('trigger_key', sa.String(length=80), nullable=False),
        sa.Column('event_id', sa.BigInteger(), nullable=True),
        sa.Column('source_key', sa.String(length=200), nullable=False),
        sa.Column('parent_run_id', sa.BigInteger(), sa.ForeignKey('cm_chain_runs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('depth', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('resume_at', sa.DateTime(), nullable=True),
        sa.Column('resume_on', sa.JSON(), nullable=True),
        sa.Column('vars', sa.JSON(), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('rule_id', 'source_key', name='uq_cm_chain_runs_rule_source'),
    )
    op.create_index('ix_cm_chain_runs_owner_started_at', 'cm_chain_runs', ['owner_user_id', 'started_at'])
    op.create_index('ix_cm_chain_runs_status_resume_at', 'cm_chain_runs', ['status', 'resume_at'])

    op.create_table(
        'cm_chain_steps',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('run_id', sa.BigInteger(), sa.ForeignKey('cm_chain_runs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('idx', sa.Integer(), nullable=False),
        sa.Column('brick_key', sa.String(length=80), nullable=False),
        sa.Column('brick_version', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('reason_code', sa.String(length=80), nullable=True),
        sa.Column('input', sa.JSON(), nullable=True),
        sa.Column('output', sa.JSON(), nullable=True),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_cm_chain_steps_run_idx', 'cm_chain_steps', ['run_id', 'idx'])

    op.create_table(
        'cm_chain_produced',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('object_kind', sa.String(length=20), nullable=False),
        sa.Column('object_id', sa.BigInteger(), nullable=False),
        sa.Column('run_id', sa.BigInteger(), sa.ForeignKey('cm_chain_runs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('rule_id', sa.Integer(), sa.ForeignKey('cm_chain_rules.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_chain_produced_object', 'cm_chain_produced', ['object_kind', 'object_id'])
    op.create_index('ix_cm_chain_produced_run_id', 'cm_chain_produced', ['run_id'])
    op.create_index('ix_cm_chain_produced_rule_id', 'cm_chain_produced', ['rule_id'])

    op.create_table(
        'cm_chain_cursors',
        sa.Column('source', sa.String(length=120), primary_key=True),
        sa.Column('cursor', sa.String(length=200), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('cm_chain_cursors')
    op.drop_index('ix_cm_chain_produced_rule_id', table_name='cm_chain_produced')
    op.drop_index('ix_cm_chain_produced_run_id', table_name='cm_chain_produced')
    op.drop_index('ix_cm_chain_produced_object', table_name='cm_chain_produced')
    op.drop_table('cm_chain_produced')
    op.drop_index('ix_cm_chain_steps_run_idx', table_name='cm_chain_steps')
    op.drop_table('cm_chain_steps')
    op.drop_index('ix_cm_chain_runs_status_resume_at', table_name='cm_chain_runs')
    op.drop_index('ix_cm_chain_runs_owner_started_at', table_name='cm_chain_runs')
    op.drop_table('cm_chain_runs')
    op.drop_table('cm_chain_rule_versions')
    op.drop_index('ix_cm_chain_rules_owner_user_id', table_name='cm_chain_rules')
    op.drop_index('ix_cm_chain_rules_organization_id', table_name='cm_chain_rules')
    op.drop_table('cm_chain_rules')
