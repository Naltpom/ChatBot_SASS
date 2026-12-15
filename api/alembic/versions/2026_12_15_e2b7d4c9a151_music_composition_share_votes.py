"""music : partage et remix des compositions de l'app Ghost Hands, votes de la communauté

Revision ID: e2b7d4c9a151
Revises: c4f9a2d81e67
Create Date: 2026-12-15 04:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e2b7d4c9a151'
down_revision: Union[str, None] = 'c4f9a2d81e67'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("music_compositions", sa.Column("share_token", sa.String(32), nullable=True))
    op.create_unique_constraint("uq_music_compositions_share_token", "music_compositions", ["share_token"])
    op.add_column("music_compositions", sa.Column(
        "remix_of_id", sa.Integer(), sa.ForeignKey("music_compositions.id", ondelete="SET NULL"), nullable=True))
    op.create_table(
        "music_composition_votes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("music_composition_submissions.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("submission_id", "user_id", name="uq_music_composition_vote"),
    )


def downgrade() -> None:
    op.drop_table("music_composition_votes")
    op.drop_column("music_compositions", "remix_of_id")
    op.drop_constraint("uq_music_compositions_share_token", "music_compositions", type_="unique")
    op.drop_column("music_compositions", "share_token")
