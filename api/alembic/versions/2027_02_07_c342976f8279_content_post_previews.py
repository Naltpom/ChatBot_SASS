"""content : miniature des publications gardée en base

Revision ID: c342976f8279
Revises: 400b96532476
Create Date: 2027-02-07 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c342976f8279'
down_revision: Union[str, None] = '400b96532476'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_post_previews',
        sa.Column('post_id', sa.Integer(), sa.ForeignKey('cm_posts.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('mime', sa.String(length=20), nullable=False, server_default='image/webp'),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
        sa.Column('source', sa.String(length=12), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('width > 0 AND height > 0', name='ck_cm_post_previews_size'),
    )


def downgrade() -> None:
    op.drop_table('cm_post_previews')
