"""espace : chaînes Twitch connectées (Clip Maker)

Revision ID: 0a69895d379b
Revises: 83b8fb7e9109
Create Date: 2027-02-03 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '0a69895d379b'
down_revision: Union[str, None] = '83b8fb7e9109'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'twitch_accounts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('twitch_user_id', sa.String(length=32), nullable=False),
        sa.Column('login', sa.String(length=64), nullable=False),
        sa.Column('display_name', sa.String(length=128), nullable=True),
        sa.Column('profile_image_url', sa.Text(), nullable=True),
        sa.Column('broadcaster_type', sa.String(length=16), nullable=False, server_default=''),
        sa.Column('scopes', sa.Text(), nullable=True),
        sa.Column('access_token_enc', sa.Text(), nullable=True),
        sa.Column('refresh_token_enc', sa.Text(), nullable=True),
        sa.Column('access_token_expires_at', sa.DateTime(), nullable=True),
        sa.Column('needs_reconnect', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('checked_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('owner_user_id', 'twitch_user_id', name='uq_twitch_accounts_owner_channel'),
    )
    op.create_index('ix_twitch_accounts_owner_user_id', 'twitch_accounts', ['owner_user_id'])


def downgrade() -> None:
    op.drop_index('ix_twitch_accounts_owner_user_id', table_name='twitch_accounts')
    op.drop_table('twitch_accounts')
