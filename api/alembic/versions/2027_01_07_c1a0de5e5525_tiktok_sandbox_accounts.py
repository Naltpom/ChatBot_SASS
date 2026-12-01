"""TikTok : comptes connectés par l'app Sandbox (démonstration des autorisations pas encore validées)

Revision ID: c1a0de5e5525
Revises: c1a0de5e5524
Create Date: 2027-01-07 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5525'
down_revision: Union[str, None] = 'c1a0de5e5524'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('tiktok_accounts', sa.Column('sandbox', sa.Boolean(), nullable=False, server_default=sa.text('false')))


def downgrade() -> None:
    op.drop_column('tiktok_accounts', 'sandbox')
