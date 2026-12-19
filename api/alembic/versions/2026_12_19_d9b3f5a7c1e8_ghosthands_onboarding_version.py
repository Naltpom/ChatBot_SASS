"""ghosthands : version de l'accueil guidé vue par compte

Revision ID: d9b3f5a7c1e8
Revises: f6b8d0e2a4c5
Create Date: 2026-12-19 08:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'd9b3f5a7c1e8'
down_revision: Union[str, None] = 'f6b8d0e2a4c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("gh_profiles", sa.Column("onboarding_version", sa.SmallInteger(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("gh_profiles", "onboarding_version")
