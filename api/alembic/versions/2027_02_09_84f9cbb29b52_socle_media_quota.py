"""socle : magasin des médias de cm (déplacement de compte au journal, alerte du plafond global, contrôle du bucket)

Revision ID: 84f9cbb29b52
Revises: 221868d45312
Create Date: 2027-02-09 14:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '84f9cbb29b52'
down_revision: Union[str, None] = '221868d45312'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KINDS = "kind IN ('upload', 'delete', 'rotate', 'orphan_cleanup', 'migrate', 'move')"
KINDS_WITHOUT_MOVE = "kind IN ('upload', 'delete', 'rotate', 'orphan_cleanup', 'migrate')"


def upgrade() -> None:
    op.drop_constraint('ck_cm_media_events_kind', 'cm_media_events', type_='check')
    op.create_check_constraint('ck_cm_media_events_kind', 'cm_media_events', KINDS)
    op.add_column('cm_media_settings', sa.Column('ceiling_alerted_state', sa.String(length=12), nullable=True))
    op.add_column('cm_media_settings', sa.Column('ceiling_alerted_at', sa.DateTime(), nullable=True))
    op.add_column('cm_media_settings', sa.Column('bucket_checked_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_media_settings', 'bucket_checked_at')
    op.drop_column('cm_media_settings', 'ceiling_alerted_at')
    op.drop_column('cm_media_settings', 'ceiling_alerted_state')
    op.execute("DELETE FROM cm_media_events WHERE kind = 'move'")
    op.drop_constraint('ck_cm_media_events_kind', 'cm_media_events', type_='check')
    op.create_check_constraint('ck_cm_media_events_kind', 'cm_media_events', KINDS_WITHOUT_MOVE)
