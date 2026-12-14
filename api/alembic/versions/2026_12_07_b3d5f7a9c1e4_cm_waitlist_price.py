"""cm : liste d'attente, prix que la personne serait prête à payer par mois (cm_waitlist.price)

Revision ID: b3d5f7a9c1e4
Revises: a2c4e6f8b1d3
Create Date: 2026-12-13 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b3d5f7a9c1e4'
down_revision: Union[str, None] = 'a2c4e6f8b1d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_waitlist', sa.Column('price', sa.String(10), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_waitlist', 'price')
