"""ghosthands : dernier build publié sur chaque store

Revision ID: e1c3a5b7d9f2
Revises: a8c0e2f4b6d8
Create Date: 2026-12-19 14:30:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e1c3a5b7d9f2'
down_revision: Union[str, None] = 'a8c0e2f4b6d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gh_releases",
        sa.Column("platform", sa.String(8), primary_key=True),
        sa.Column("build", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(20), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.execute("INSERT INTO gh_releases (platform, build, version, updated_at) VALUES "
               "('android', 24, '0.1.0', now()), ('ios', 10, '0.1.0', now())")


def downgrade() -> None:
    op.drop_table("gh_releases")
