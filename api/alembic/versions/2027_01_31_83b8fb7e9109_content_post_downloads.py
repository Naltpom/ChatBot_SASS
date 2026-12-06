"""content : état des téléchargements des publications créées depuis l'URL d'un fichier

Revision ID: 83b8fb7e9109
Revises: 7038a5268d4b
Create Date: 2027-01-31 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '83b8fb7e9109'
down_revision: Union[str, None] = '7038a5268d4b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_post_downloads',
        sa.Column('post_id', sa.Integer(), sa.ForeignKey('cm_posts.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('run_id', sa.BigInteger(), sa.ForeignKey('cm_chain_runs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('state', sa.String(length=10), nullable=False, server_default='running'),
        sa.Column('reason_code', sa.String(length=80), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('heartbeat_at', sa.DateTime(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='1'),
        sa.CheckConstraint("state IN ('running','done','failed')", name='ck_cm_post_downloads_state'),
    )
    op.create_index('ix_cm_post_downloads_run_id', 'cm_post_downloads', ['run_id'])


def downgrade() -> None:
    op.drop_index('ix_cm_post_downloads_run_id', table_name='cm_post_downloads')
    op.drop_table('cm_post_downloads')
