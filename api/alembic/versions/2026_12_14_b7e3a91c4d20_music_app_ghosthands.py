"""music : appareils et abonnements Google Play de l'app Ghost Hands

Revision ID: b7e3a91c4d20
Revises: 4dad37ce133f
Create Date: 2026-12-14 22:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b7e3a91c4d20'
down_revision: Union[str, None] = '4dad37ce133f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "music_app_devices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("platform", sa.String(10), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_music_app_devices_user_id", "music_app_devices", ["user_id"])
    op.create_table(
        "music_app_purchases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("store", sa.String(10), nullable=False, server_default="google"),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("purchase_token", sa.Text(), nullable=False),
        sa.Column("product_id", sa.String(120), nullable=True),
        sa.Column("order_id", sa.String(120), nullable=True),
        sa.Column("state", sa.String(60), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("acknowledged", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_music_app_purchases_user_id", "music_app_purchases", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_music_app_purchases_user_id", table_name="music_app_purchases")
    op.drop_table("music_app_purchases")
    op.drop_index("ix_music_app_devices_user_id", table_name="music_app_devices")
    op.drop_table("music_app_devices")
