"""cm : réponses automatiques par mot-clé (cm_keyword_rules) et envois (cm_keyword_sends)

Revision ID: c1a0de5e5516
Revises: c1a0de5e5515
Create Date: 2026-12-29 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5516'
down_revision: Union[str, None] = 'c1a0de5e5515'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    op.create_table(
        'cm_keyword_rules',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('words', sa.JSON(), nullable=False),
        sa.Column('messages', sa.JSON(), nullable=False),
        sa.Column('public_replies', sa.JSON(), nullable=True),
        sa.Column('accounts', sa.JSON(), nullable=True),
        sa.Column('auto', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)", name='ck_cm_keyword_rules_owner_xor_org'),
    )
    op.create_index('ix_cm_keyword_rules_organization_id', 'cm_keyword_rules', ['organization_id'])
    op.create_index('ix_cm_keyword_rules_owner_user_id', 'cm_keyword_rules', ['owner_user_id'])
    op.create_table(
        'cm_keyword_sends',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('rule_id', sa.Integer(), sa.ForeignKey('cm_keyword_rules.id', ondelete='CASCADE'), nullable=False),
        sa.Column('comment_id', sa.Integer(), sa.ForeignKey('cm_comments.id', ondelete='SET NULL'), nullable=True),
        sa.Column('platform', sa.String(length=20), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('author_key', sa.String(length=150), nullable=False),
        sa.Column('author', sa.String(length=150), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('sent_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_keyword_sends_rule_id', 'cm_keyword_sends', ['rule_id'])
    op.create_index('uq_cm_keyword_sends_person', 'cm_keyword_sends', ['rule_id', 'platform', 'account_id', 'author_key'], unique=True)


def downgrade() -> None:
    op.drop_table('cm_keyword_sends')
    op.drop_table('cm_keyword_rules')
