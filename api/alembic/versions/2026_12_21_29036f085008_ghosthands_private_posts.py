"""ghosthands : publications réservées aux amis

Revision ID: 29036f085008
Revises: f92186368577
Create Date: 2026-12-21 01:10:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '29036f085008'
down_revision: Union[str, None] = 'f92186368577'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_private_posts",
        sa.Column("submission_id", sa.Integer(),
                  sa.ForeignKey("music_composition_submissions.id", ondelete="CASCADE"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("gh_private_posts")
