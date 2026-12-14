"""cm : permission « Peut modifier les mots-clés » sur un partage de groupe (cm_group_shares.keywords)

Revision ID: c1a0de5e5519
Revises: c1a0de5e5518
Create Date: 2027-01-01 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5519'
down_revision: Union[str, None] = 'c1a0de5e5518'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_group_shares', sa.Column('keywords', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('cm_group_shares', 'keywords')
