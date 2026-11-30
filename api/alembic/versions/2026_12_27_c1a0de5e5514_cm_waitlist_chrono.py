"""cm : chrono du questionnaire de la liste d'attente (temps par écran, hésitations, retours en arrière)

Revision ID: c1a0de5e5514
Revises: c1a0de5e5513
Create Date: 2026-12-27 10:00:00.000000

- cm_waitlist.timing : temps actif en tout et par écran, temps avant le premier choix, retours en arrière, pauses.
- cm_waitlist.active_ms : temps total à la finalisation (« plus rapide que X % des inscrits »).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5514'
down_revision: Union[str, None] = 'c1a0de5e5513'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_waitlist', sa.Column('timing', sa.JSON(), nullable=True))
    op.add_column('cm_waitlist', sa.Column('active_ms', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_waitlist', 'active_ms')
    op.drop_column('cm_waitlist', 'timing')
