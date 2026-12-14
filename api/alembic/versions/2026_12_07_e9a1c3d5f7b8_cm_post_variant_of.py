"""cm : versions d'essai Instagram d'une publication (cm_posts.variant_of)

Revision ID: e9a1c3d5f7b8
Revises: d8f0b2c4e6a7
Create Date: 2026-12-10 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e9a1c3d5f7b8'
down_revision: Union[str, None] = 'd8f0b2c4e6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_posts', sa.Column('variant_of', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_cm_posts_variant_of', 'cm_posts', 'cm_posts', ['variant_of'], ['id'], ondelete='SET NULL')
    op.create_index('ix_cm_posts_variant_of', 'cm_posts', ['variant_of'])


def downgrade() -> None:
    op.drop_index('ix_cm_posts_variant_of', table_name='cm_posts')
    op.drop_constraint('fk_cm_posts_variant_of', 'cm_posts', type_='foreignkey')
    op.drop_column('cm_posts', 'variant_of')
