"""Réunion des deux têtes : podcast comme plateforme et webhooks de Chain Maker

Revision ID: d5e8b2f0a917
Revises: c1a0de5e5544, 11cae74d1990
Create Date: 2027-01-28 10:00:00.000000

Les deux révisions partent de a4f9d2e6b813. Celle-ci les réunit sans DDL pour qu'`alembic upgrade head` ait une
seule tête, que la base soit neuve ou déjà à l'une des deux.
"""
from typing import Sequence, Union


revision: str = 'd5e8b2f0a917'
down_revision: Union[str, Sequence[str], None] = ('c1a0de5e5544', '11cae74d1990')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
