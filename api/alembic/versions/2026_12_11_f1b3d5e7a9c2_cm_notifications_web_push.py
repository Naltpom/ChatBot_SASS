"""cm : centre de notifications du site (cm_notifications) et Web Push (cm_web_push_subscriptions)

Revision ID: f1b3d5e7a9c2
Revises: e9a1c3d5f7b8
Create Date: 2026-12-11 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'f1b3d5e7a9c2'
down_revision: Union[str, None] = 'e9a1c3d5f7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_notifications',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('data', sa.JSON(), nullable=True),
        sa.Column('read_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_notifications_user_created', 'cm_notifications', ['user_id', 'created_at'])
    op.create_table(
        'cm_web_push_subscriptions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('endpoint', sa.String(1000), nullable=False),
        sa.Column('p256dh', sa.String(200), nullable=False),
        sa.Column('auth', sa.String(100), nullable=False),
        sa.Column('prefs', sa.JSON(), nullable=True),
        sa.Column('user_agent', sa.String(120), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_cm_web_push_subscriptions_user_id', 'cm_web_push_subscriptions', ['user_id'])
    op.create_index('uq_cm_web_push_subscriptions_endpoint', 'cm_web_push_subscriptions', ['endpoint'], unique=True)
    # Événements déjà notifiés : clés plus longues (« n_reconnect_instagram », « n_storage_almost_full »).
    op.alter_column('cm_push_events', 'kind', type_=sa.String(40), existing_type=sa.String(20), existing_nullable=False)


def downgrade() -> None:
    op.execute("DELETE FROM cm_push_events WHERE length(kind) > 20")
    op.alter_column('cm_push_events', 'kind', type_=sa.String(20), existing_type=sa.String(40), existing_nullable=False)
    op.drop_index('uq_cm_web_push_subscriptions_endpoint', table_name='cm_web_push_subscriptions')
    op.drop_index('ix_cm_web_push_subscriptions_user_id', table_name='cm_web_push_subscriptions')
    op.drop_table('cm_web_push_subscriptions')
    op.drop_index('ix_cm_notifications_user_created', table_name='cm_notifications')
    op.drop_table('cm_notifications')
