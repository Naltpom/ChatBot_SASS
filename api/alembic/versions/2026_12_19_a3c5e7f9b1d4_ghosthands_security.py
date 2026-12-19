"""ghosthands : essai Difficile du jour compté par compte, jeton d'appareil renouvelé à chaque usage

Revision ID: a3c5e7f9b1d4
Revises: e5a7c9d1f3b4
Create Date: 2026-12-19 00:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a3c5e7f9b1d4'
down_revision: Union[str, None] = 'e5a7c9d1f3b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_game_trials",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
    )
    op.add_column("music_app_devices", sa.Column("prev_token_hash", sa.String(64), nullable=True))
    op.add_column("music_app_devices", sa.Column("rotated_at", sa.DateTime(), nullable=True))
    op.create_index("ix_music_app_devices_prev_token_hash", "music_app_devices", ["prev_token_hash"])


def downgrade() -> None:
    op.drop_index("ix_music_app_devices_prev_token_hash", table_name="music_app_devices")
    op.drop_column("music_app_devices", "rotated_at")
    op.drop_column("music_app_devices", "prev_token_hash")
    op.drop_table("gh_game_trials")
