"""ghost hands : notifications push de l'app (jetons Expo, types coupés)

Revision ID: 9b6e1f3a7c25
Revises: 0d95ed56d6e4
Create Date: 2026-12-15 22:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9b6e1f3a7c25'
down_revision: Union[str, None] = '0d95ed56d6e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('gh_push_tokens',
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('token', sa.String(length=200), nullable=False),
    sa.Column('lang', sa.String(length=5), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['music_app_devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('device_id'),
    sa.UniqueConstraint('token')
    )
    op.create_index(op.f('ix_gh_push_tokens_user_id'), 'gh_push_tokens', ['user_id'], unique=False)
    op.create_table('gh_notify_prefs',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('off', sa.JSON(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )


def downgrade() -> None:
    op.drop_table('gh_notify_prefs')
    op.drop_index(op.f('ix_gh_push_tokens_user_id'), table_name='gh_push_tokens')
    op.drop_table('gh_push_tokens')
