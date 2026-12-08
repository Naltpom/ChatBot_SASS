"""socle : passages de la copie de la base

Revision ID: e2b4824cc7a0
Revises: c342976f8279
Create Date: 2027-02-08 10:00:00.000000

La ligne `installed` sert de point de départ à la surveillance : sans copie réussie dans le délai qui suit, l'alerte
part.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e2b4824cc7a0'
down_revision: Union[str, None] = 'c342976f8279'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'db_backup_runs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('object_key', sa.String(length=255), nullable=True),
        sa.Column('size_bytes', sa.BigInteger(), nullable=True),
        sa.Column('sha256', sa.String(length=64), nullable=True),
        sa.Column('server_version', sa.String(length=32), nullable=True),
        sa.Column('restore_ok', sa.Boolean(), nullable=True),
        sa.Column('error_code', sa.String(length=40), nullable=True),
        sa.Column('error', sa.String(length=500), nullable=True),
        sa.Column('alerted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_db_backup_runs_status_started', 'db_backup_runs', ['status', 'started_at'])
    # Instant UTC naïf, comme utcnow() côté Python.
    op.execute("INSERT INTO db_backup_runs (status, started_at, finished_at) "
               "VALUES ('installed', timezone('utc', now()), timezone('utc', now()))")


def downgrade() -> None:
    op.drop_index('ix_db_backup_runs_status_started', table_name='db_backup_runs')
    op.drop_table('db_backup_runs')
