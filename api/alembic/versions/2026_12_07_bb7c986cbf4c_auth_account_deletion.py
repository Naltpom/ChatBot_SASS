"""auth : suppression de son compte (demande, purge, alerte de repli)

Revision ID: bb7c986cbf4c
Revises: 7038a5268d4b
Create Date: 2027-01-30 10:00:00.000000

- users.deletion_requested_at : compte fermé à la demande de la personne, en attente de purge (index partiel : le
  ménage horaire ne lit que ces comptes).
- users.deletion_alerted_at : dernier e-mail de repli envoyé à rgpd@chapote.fr pour ce compte (un par 24 h au plus).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'bb7c986cbf4c'
down_revision: Union[str, None] = '7038a5268d4b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('deletion_requested_at', sa.DateTime(), nullable=True))
    op.add_column('users', sa.Column('deletion_alerted_at', sa.DateTime(), nullable=True))
    op.create_index('ix_users_deletion_requested_at', 'users', ['deletion_requested_at'],
                    postgresql_where=sa.text('deletion_requested_at IS NOT NULL'))


def downgrade() -> None:
    op.drop_index('ix_users_deletion_requested_at', table_name='users')
    op.drop_column('users', 'deletion_alerted_at')
    op.drop_column('users', 'deletion_requested_at')
