"""socle : table cm_events du bus d'événements

Revision ID: e7b2c9d41a35
Revises: c1a0de5e5542
Create Date: 2027-01-24 10:00:00.000000

- cm_events : une ligne par changement d'état (clé, version, tiroir, sujet, données), `dedup` unique facultatif,
  purgée au bout de 8 jours.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e7b2c9d41a35'
down_revision: Union[str, None] = 'c1a0de5e5542'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_events',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('key', sa.String(length=80), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('occurred_at', sa.DateTime(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), nullable=True),
        sa.Column('subject_kind', sa.String(length=20), nullable=True),
        sa.Column('subject_id', sa.BigInteger(), nullable=True),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('dedup', sa.String(length=160), nullable=True),
        sa.UniqueConstraint('dedup', name='cm_events_dedup_key'),
    )
    op.create_index('ix_cm_events_key_occurred_at', 'cm_events', ['key', 'occurred_at'])
    op.create_index('ix_cm_events_occurred_at', 'cm_events', ['occurred_at'])


def downgrade() -> None:
    op.drop_index('ix_cm_events_occurred_at', table_name='cm_events')
    op.drop_index('ix_cm_events_key_occurred_at', table_name='cm_events')
    op.drop_table('cm_events')
