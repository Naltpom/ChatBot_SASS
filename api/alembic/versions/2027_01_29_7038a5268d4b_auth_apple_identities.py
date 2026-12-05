"""auth : identités Apple et jetons d'identité Apple déjà utilisés

Revision ID: 7038a5268d4b
Revises: d5e8b2f0a917
Create Date: 2027-01-29 10:00:00.000000

- apple_identities : une ligne par `sub` Apple, liée à un compte ; dernière adresse donnée, jeton de
  rafraîchissement chiffré et application qui l'a obtenu (révocation chez Apple).
- apple_used_tokens : empreintes des jetons d'identité acceptés, gardées jusqu'à leur expiration (rejeu refusé).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '7038a5268d4b'
down_revision: Union[str, None] = 'd5e8b2f0a917'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'apple_identities',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('sub', sa.String(length=255), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=True),
        sa.Column('is_private_email', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('last_login_at', sa.DateTime(), nullable=True),
        sa.Column('client_id', sa.String(length=255), nullable=True),
        sa.Column('refresh_token', sa.Text(), nullable=True),
    )
    op.create_index('uq_apple_identities_sub', 'apple_identities', ['sub'], unique=True)
    op.create_index('ix_apple_identities_user_id', 'apple_identities', ['user_id'])

    op.create_table(
        'apple_used_tokens',
        sa.Column('digest', sa.String(length=64), primary_key=True),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_apple_used_tokens_expires_at', 'apple_used_tokens', ['expires_at'])


def downgrade() -> None:
    op.drop_index('ix_apple_used_tokens_expires_at', table_name='apple_used_tokens')
    op.drop_table('apple_used_tokens')
    op.drop_index('ix_apple_identities_user_id', table_name='apple_identities')
    op.drop_index('uq_apple_identities_sub', table_name='apple_identities')
    op.drop_table('apple_identities')
