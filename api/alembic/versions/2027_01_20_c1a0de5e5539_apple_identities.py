"""« Se connecter avec Apple » : comptes reliés à un identifiant Apple (apple_identities)

Revision ID: c1a0de5e5539
Revises: c1a0de5e5538
Create Date: 2027-01-19 10:00:00.000000

Une ligne par `sub` Apple (seule clé stable : l'adresse peut être un relais privé et changer), liée à un compte
Chapote. Voir src/models/apple_identity.py et POST /api/auth/apple.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5539'
down_revision: Union[str, None] = 'c1a0de5e5538'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'apple_identities',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('sub', sa.String(255), nullable=False),
        sa.Column('email', sa.String(320), nullable=True),
        sa.Column('is_private_email', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('last_login_at', sa.DateTime(), nullable=True),
    )
    op.create_index('uq_apple_identities_sub', 'apple_identities', ['sub'], unique=True)
    op.create_index('ix_apple_identities_user_id', 'apple_identities', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_apple_identities_user_id', table_name='apple_identities')
    op.drop_index('uq_apple_identities_sub', table_name='apple_identities')
    op.drop_table('apple_identities')
