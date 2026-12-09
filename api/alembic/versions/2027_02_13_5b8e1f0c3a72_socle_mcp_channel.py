"""socle : canal mcp des fonctionnalités (cm_feature_defaults_mcp, cm_user_features_mcp) et « MCP disponible »
(cm_mcp_access)

Revision ID: 5b8e1f0c3a72
Revises: 74d26f8dcf28
Create Date: 2027-02-13 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '5b8e1f0c3a72'
down_revision: Union[str, None] = '74d26f8dcf28'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_feature_defaults_mcp',
        sa.Column('key', sa.String(length=40), primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'cm_user_features_mcp',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('key', sa.String(length=40), primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'cm_mcp_access',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    # Publication TikTok par une IA fermée tant que les règles de partage de contenu de TikTok (choix faits par la
    # personne dans l'interface) ne sont pas vérifiées pour ce cas ; un admin peut la rouvrir.
    op.execute("INSERT INTO cm_feature_defaults_mcp (key, enabled, set_by_id, updated_at) "
               "VALUES ('platform_tiktok', false, NULL, now() AT TIME ZONE 'utc')")


def downgrade() -> None:
    op.drop_table('cm_mcp_access')
    op.drop_table('cm_user_features_mcp')
    op.drop_table('cm_feature_defaults_mcp')
