"""cm : lancement (bêta privée, liste d'attente) : users.cm_access et cm_waitlist

Les comptes existants gardent l'accès à cm (cm_access = « actif ») : seules les personnes inscrites
après cette migration, pendant que CM_APP_AVAILABLE est faux, arrivent sur la liste d'attente.

Revision ID: a2c4e6f8b1d3
Revises: f1b3d5e7a9c2
Create Date: 2026-12-12 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a2c4e6f8b1d3'
down_revision: Union[str, None] = 'f1b3d5e7a9c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('cm_access', sa.String(20), nullable=True))
    op.execute("UPDATE users SET cm_access = 'actif'")
    op.create_table(
        'cm_waitlist',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('role', sa.String(20), nullable=True),
        sa.Column('accounts', sa.String(10), nullable=True),
        sa.Column('instagram', sa.String(60), nullable=True),
        sa.Column('tiktok', sa.String(60), nullable=True),
        sa.Column('youtube', sa.String(120), nullable=True),
        sa.Column('android', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('play_email', sa.String(254), nullable=True),
        sa.Column('notify', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('lang', sa.String(5), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('filled_at', sa.DateTime(), nullable=True),
        sa.Column('invited_at', sa.DateTime(), nullable=True),
        sa.Column('notified_at', sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('cm_waitlist')
    op.drop_column('users', 'cm_access')
