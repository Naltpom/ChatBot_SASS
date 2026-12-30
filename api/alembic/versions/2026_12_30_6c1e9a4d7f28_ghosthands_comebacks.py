"""ghosthands : relances des comptes inactifs

Revision ID: 6c1e9a4d7f28
Revises: 3f7b0c94d6e1
Create Date: 2026-12-30 03:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '6c1e9a4d7f28'
down_revision: Union[str, None] = '3f7b0c94d6e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_comebacks",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("sent_at", sa.DateTime(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("gh_comebacks")
