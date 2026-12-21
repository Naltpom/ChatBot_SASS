"""ghosthands : réunit les migrations de la bêta et des morceaux privés

Revision ID: 5629d605e8b5
Revises: 1a2ce7189e8b, 29036f085008
Create Date: 2026-12-21 02:30:00.000000
"""
from typing import Sequence, Union


revision: str = '5629d605e8b5'
down_revision: Union[str, Sequence[str], None] = ('1a2ce7189e8b', '29036f085008')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
