"""cm : brouillons (cm_posts.draft_at)

Revision ID: c1a0de5e5536
Revises: c1a0de5e5535
Create Date: 2027-01-17 10:00:00.000000

Page Brouillons (ancienne page « À valider ») : une publication peut être mise de côté sans être programmée, pour la
programmer plus tard ou la supprimer. Ses cibles restent DRAFT (le répartiteur ne prend que les SCHEDULED) ; draft_at
note quand elle a été mise en brouillon. NULL : publication ordinaire.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5536'
down_revision: Union[str, None] = 'c1a0de5e5535'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_posts', sa.Column('draft_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_posts', 'draft_at')
