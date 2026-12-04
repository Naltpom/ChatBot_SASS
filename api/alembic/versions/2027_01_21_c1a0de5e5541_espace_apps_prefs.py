"""cm : choix de l'app à l'ouverture, partagé par le site et l'app (cm_profiles.apps_prefs)

Revision ID: c1a0de5e5541
Revises: c1a0de5e5540
Create Date: 2027-01-21 10:00:00.000000

apps_prefs : {open: "last" | "portal" | <id d'app>, last: <id d'app>, seen: [<id d'app>…], portal_new: bool}.
NULL : {open: "last", last: null, seen: [], portal_new: true} (portail à la première ouverture, puis dernière app).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5541'
down_revision: Union[str, None] = 'c1a0de5e5540'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_profiles', sa.Column('apps_prefs', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_profiles', 'apps_prefs')
