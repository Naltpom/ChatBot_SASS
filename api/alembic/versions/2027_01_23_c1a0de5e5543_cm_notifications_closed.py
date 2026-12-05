"""cm : groupe et fermeture des notifications de la cloche (cm_notifications.group_key, closed_at, closed_state)

Revision ID: c1a0de5e5543
Revises: c1a0de5e5542
Create Date: 2027-01-23 10:00:00.000000

- group_key : une clé par vidéo et par cause ; NULL pour une notification seule.
- closed_at / closed_state (resolved | expired) : fermeture du groupe pour toutes les personnes qui l'ont reçu.
- index partiel sur group_key des notifications encore ouvertes.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5543'
down_revision: Union[str, None] = 'c1a0de5e5542'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_notifications', sa.Column('group_key', sa.String(length=120), nullable=True))
    op.add_column('cm_notifications', sa.Column('closed_at', sa.DateTime(), nullable=True))
    op.add_column('cm_notifications', sa.Column('closed_state', sa.String(length=10), nullable=True))
    op.create_index('ix_cm_notifications_group_open', 'cm_notifications', ['group_key'],
                    postgresql_where=sa.text('closed_at IS NULL'))


def downgrade() -> None:
    op.drop_index('ix_cm_notifications_group_open', table_name='cm_notifications')
    op.drop_column('cm_notifications', 'closed_state')
    op.drop_column('cm_notifications', 'closed_at')
    op.drop_column('cm_notifications', 'group_key')
