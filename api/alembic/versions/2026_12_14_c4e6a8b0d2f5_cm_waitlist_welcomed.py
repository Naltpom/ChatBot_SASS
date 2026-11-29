"""cm : liste d'attente, e-mail de confirmation d'inscription envoyé une fois (cm_waitlist.welcomed_at)

Revision ID: c4e6a8b0d2f5
Revises: b3d5f7a9c1e4
Create Date: 2026-12-14 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c4e6a8b0d2f5'
down_revision: Union[str, None] = 'b3d5f7a9c1e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_waitlist', sa.Column('welcomed_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_waitlist', 'welcomed_at')
