"""admin : relevés anti-fraude des inscriptions

Revision ID: ce2217c6b365
Revises: 0a69895d379b
Create Date: 2027-02-04 10:00:00.000000

Une ligne par compte, supprimée avec lui (ON DELETE CASCADE). Aucun relevé rétroactif : les comptes existants n'en
ont un (`join`) que s'ils rejoignent la liste d'attente de cm, seulement à la création de leur ligne de liste
d'attente de cm.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'ce2217c6b365'
down_revision: Union[str, None] = '0a69895d379b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'signup_signals',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('method', sa.String(length=8), nullable=False),
        sa.Column('app', sa.String(length=40), nullable=True),
        sa.Column('ip_hash', sa.String(length=64), nullable=True),
        sa.Column('subnet_hash', sa.String(length=64), nullable=True),
        sa.Column('ip_prefix', sa.String(length=48), nullable=True),
        sa.Column('country', sa.String(length=2), nullable=True),
        sa.Column('city', sa.String(length=120), nullable=True),
        sa.Column('user_agent', sa.String(length=300), nullable=True),
        sa.Column('langs', sa.JSON(), nullable=True),
        sa.Column('accept_language', sa.String(length=200), nullable=True),
        sa.Column('tz', sa.String(length=64), nullable=True),
        sa.Column('origin', sa.String(length=16), nullable=True),
        sa.Column('select_by', sa.String(length=32), nullable=True),
        sa.Column('azp', sa.String(length=255), nullable=True),
        sa.Column('captcha', sa.String(length=16), nullable=True),
        sa.Column('guard', sa.String(length=32), nullable=True),
        sa.Column('elapsed_ms', sa.Integer(), nullable=True),
        sa.Column('score', sa.Integer(), nullable=False),
        sa.Column('reasons', sa.JSON(), nullable=False),
        sa.Column('suspect_admin', sa.Boolean(), nullable=True),
        sa.Column('suspect_admin_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('uq_signup_signals_user_id', 'signup_signals', ['user_id'], unique=True)
    op.create_index('ix_signup_signals_subnet_created', 'signup_signals', ['subnet_hash', 'created_at'])
    op.create_index('ix_signup_signals_created_at', 'signup_signals', ['created_at'])


def downgrade() -> None:
    op.drop_index('ix_signup_signals_created_at', table_name='signup_signals')
    op.drop_index('ix_signup_signals_subnet_created', table_name='signup_signals')
    op.drop_index('uq_signup_signals_user_id', table_name='signup_signals')
    op.drop_table('signup_signals')
