"""Réunion des deux têtes : fermeture des notifications de la cloche et table cm_events

Revision ID: a4f9d2e6b813
Revises: c1a0de5e5543, e7b2c9d41a35
Create Date: 2027-01-25 10:00:00.000000

Les deux révisions partent de c1a0de5e5542. Celle-ci les réunit sans DDL pour qu'`alembic upgrade head` ait une
seule tête, que la base soit neuve ou déjà à l'une des deux.
"""
from typing import Sequence, Union


revision: str = 'a4f9d2e6b813'
down_revision: Union[str, Sequence[str], None] = ('c1a0de5e5543', 'e7b2c9d41a35')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
