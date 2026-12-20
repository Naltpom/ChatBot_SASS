"""music : niveaux du catalogue et des publications à recalculer avec les seuils par instrument

Revision ID: d7cab5ec6c5d
Revises: 83b982c14348
Create Date: 2026-12-20 09:00:00.000000
"""
from typing import Sequence, Union

from alembic import op


revision: str = 'd7cab5ec6c5d'
down_revision: Union[str, None] = '83b982c14348'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE music_sheets SET level = NULL")
    op.execute("UPDATE music_composition_submissions SET level = NULL")


def downgrade() -> None:
    upgrade()
