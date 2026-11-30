"""cm : notification « nouvel inscrit » aux superadmins, 5 minutes après la dernière action (cm_waitlist.admin_notice)

Revision ID: c1a0de5e5515
Revises: c1a0de5e5514
Create Date: 2026-12-28 10:00:00.000000

Les inscrits déjà présents sont marqués comme annoncés (« first », ou « done » s'ils ont fini) : pas de rafale de
notifications à la mise en ligne ; ceux qui reviennent finir déclencheront « est de retour… ».
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5515'
down_revision: Union[str, None] = 'c1a0de5e5514'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_waitlist', sa.Column('admin_notice', sa.String(length=10), nullable=True))
    op.execute("UPDATE cm_waitlist SET admin_notice = CASE WHEN filled_at IS NULL THEN 'first' ELSE 'done' END")


def downgrade() -> None:
    op.drop_column('cm_waitlist', 'admin_notice')
