"""auth : sessions de connexion révocables (user_sessions) et appareils de confiance (trusted_devices)

Revision ID: c1a0de5e5501
Revises: f1b3d5e7a9c2
Create Date: 2026-12-20 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5501'
down_revision: Union[str, None] = 'f1b3d5e7a9c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    # Idempotente : une base déjà posée par create_all (tests, dev) ne casse pas la montée.
    existing = _tables()
    if 'trusted_devices' not in existing:
        op.create_table(
            'trusted_devices',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('token_hash', sa.String(64), nullable=False),
            sa.Column('user_agent', sa.String(300), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('last_used_at', sa.DateTime(), nullable=True),
            sa.Column('revoked_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_trusted_devices_user_id', 'trusted_devices', ['user_id'])
        op.create_index('uq_trusted_devices_token', 'trusted_devices', ['token_hash'], unique=True)
    if 'user_sessions' not in existing:
        op.create_table(
            'user_sessions',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('sid', sa.String(64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('last_seen_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('user_agent', sa.String(300), nullable=True),
            sa.Column('ip_hash', sa.String(64), nullable=True),
            sa.Column('app', sa.String(30), nullable=True),
            sa.Column('method', sa.String(20), nullable=True),
            sa.Column('mfa', sa.Boolean(), nullable=False, server_default=sa.text('false')),
            sa.Column('trusted', sa.Boolean(), nullable=False, server_default=sa.text('false')),
            sa.Column('trusted_device_id', sa.Integer(),
                      sa.ForeignKey('trusted_devices.id', ondelete='SET NULL'), nullable=True),
            sa.Column('revoked_at', sa.DateTime(), nullable=True),
        )
        op.create_index('uq_user_sessions_sid', 'user_sessions', ['sid'], unique=True)
        op.create_index('ix_user_sessions_user_created', 'user_sessions', ['user_id', 'created_at'])


def downgrade() -> None:
    existing = _tables()
    if 'user_sessions' in existing:
        op.drop_index('ix_user_sessions_user_created', table_name='user_sessions')
        op.drop_index('uq_user_sessions_sid', table_name='user_sessions')
        op.drop_table('user_sessions')
    if 'trusted_devices' in existing:
        op.drop_index('uq_trusted_devices_token', table_name='trusted_devices')
        op.drop_index('ix_trusted_devices_user_id', table_name='trusted_devices')
        op.drop_table('trusted_devices')
