"""ghosthands : numéro d'inscrit des comptes de l'app, dans l'ordre de leur première connexion

Revision ID: d1c7a25c000e
Revises: 6c1e9a4d7f28
Create Date: 2027-01-01 00:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'd1c7a25c000e'
down_revision: Union[str, None] = '6c1e9a4d7f28'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'gh_members',
        sa.Column('number', sa.Integer(), autoincrement=False, primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True, unique=True),
        sa.Column('joined_at', sa.DateTime(), nullable=False),
        sa.Column('seen_at', sa.DateTime(), nullable=True),
    )
    op.execute("""
        INSERT INTO gh_members (number, user_id, joined_at)
        SELECT row_number() OVER (ORDER BY min(created_at), user_id), user_id, min(created_at)
        FROM music_app_devices GROUP BY user_id
    """)


def downgrade() -> None:
    op.drop_table('gh_members')
