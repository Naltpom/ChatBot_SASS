"""socle : interrupteur global du MCP utilisateur de cm (cm_mcp_settings, une ligne ; sans ligne : éteint)

Revision ID: 04299ed8924a
Revises: c9d2a4e6f813
Create Date: 2027-02-15 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '04299ed8924a'
down_revision: Union[str, None] = 'c9d2a4e6f813'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_mcp_settings',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('id = 1', name='ck_cm_mcp_settings_single_row'),
    )


def downgrade() -> None:
    op.drop_table('cm_mcp_settings')
