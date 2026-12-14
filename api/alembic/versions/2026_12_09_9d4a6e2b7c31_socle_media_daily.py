"""socle : totaux par jour du journal des médias de cm (journal détaillé gardé 24 mois)

Revision ID: 9d4a6e2b7c31
Revises: 84f9cbb29b52
Create Date: 2027-02-10 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '9d4a6e2b7c31'
down_revision: Union[str, None] = '84f9cbb29b52'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_media_daily',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('media_type', sa.String(length=10), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('bytes', sa.BigInteger(), nullable=False),
        sa.Column('events_count', sa.Integer(), nullable=False),
        sa.CheckConstraint('(owner_user_id IS NULL) <> (organization_id IS NULL)',
                           name='ck_cm_media_daily_owner_xor_org'),
    )
    op.create_index('ix_cm_media_daily_day', 'cm_media_daily', ['day'])
    op.create_index('ix_cm_media_daily_owner_day', 'cm_media_daily', ['owner_user_id', 'day'])
    op.create_index('ix_cm_media_daily_org_day', 'cm_media_daily', ['organization_id', 'day'])
    op.add_column('cm_media_settings', sa.Column('journal_compacted_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    # Les totaux redeviennent des lignes du journal (une par total, à midi de Paris) : la somme de chaque tiroir
    # reste celle de son registre.
    op.execute("""
        INSERT INTO cm_media_events (user_id, organization_id, owner_user_id, object_id, kind, bytes, media_type,
                                     mime, source, created_at)
        SELECT user_id, organization_id, owner_user_id, NULL, kind, bytes, media_type, NULL, 'daily',
               (day + time '12:00') AT TIME ZONE 'Europe/Paris' AT TIME ZONE 'UTC'
        FROM cm_media_daily
    """)
    op.drop_column('cm_media_settings', 'journal_compacted_at')
    op.drop_index('ix_cm_media_daily_org_day', table_name='cm_media_daily')
    op.drop_index('ix_cm_media_daily_owner_day', table_name='cm_media_daily')
    op.drop_index('ix_cm_media_daily_day', table_name='cm_media_daily')
    op.drop_table('cm_media_daily')
