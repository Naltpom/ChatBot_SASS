"""cm : photo et description des groupes de comptes (fusion « une personne = un seul tiroir »)

Revision ID: c1a0de5e5522
Revises: c1a0de5e5521
Create Date: 2027-01-04 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5522'
down_revision: Union[str, None] = 'c1a0de5e5521'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_groups', sa.Column('avatar_url', sa.Text(), nullable=True))
    op.add_column('cm_groups', sa.Column('description', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_groups', 'description')
    op.drop_column('cm_groups', 'avatar_url')
