"""music : compositions de l'éditeur de l'app Ghost Hands et propositions pour les comptes Ghost Hands

Revision ID: c4f9a2d81e67
Revises: 8a4c2e6f1b30
Create Date: 2026-12-15 03:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c4f9a2d81e67'
down_revision: Union[str, None] = '8a4c2e6f1b30'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "music_compositions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("instrument", sa.String(40), nullable=False, server_default="batterie"),
        sa.Column("bpm", sa.Integer(), nullable=False),
        sa.Column("beats_per_bar", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("steps_per_beat", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("bars", sa.Integer(), nullable=False),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "music_composition_submissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("composition_id", sa.Integer(), sa.ForeignKey("music_compositions.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("credit_name", sa.String(80), nullable=False),
        sa.Column("consent_terms", sa.String(20), nullable=False),
        sa.Column("consent_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending", index=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("music_composition_submissions")
    op.drop_table("music_compositions")
