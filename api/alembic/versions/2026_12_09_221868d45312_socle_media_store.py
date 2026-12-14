"""socle : magasin des médias de cm (registre, journal, états, quotas)

Revision ID: 221868d45312
Revises: e2b4824cc7a0
Create Date: 2027-02-09 10:00:00.000000

Quota par défaut posé à 20 Go (21474836480 octets) ; il se règle ensuite dans l'administration.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '221868d45312'
down_revision: Union[str, None] = 'e2b4824cc7a0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_QUOTA_BYTES = 20 * 1024 ** 3
XOR = "(owner_user_id IS NULL) <> (organization_id IS NULL)"


def upgrade() -> None:
    op.add_column('cm_posts', sa.Column('media_removed_at', sa.DateTime(), nullable=True))
    op.add_column('cm_posts', sa.Column('media_removed_reason', sa.String(length=20), nullable=True))

    op.create_table(
        'cm_media_objects',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), nullable=True),
        sa.Column('post_id', sa.Integer(), sa.ForeignKey('cm_posts.id', ondelete='SET NULL'), nullable=True),
        sa.Column('role', sa.String(length=16), nullable=False),
        sa.Column('key', sa.String(length=300), nullable=False, unique=True),
        sa.Column('bytes', sa.BigInteger(), nullable=False),
        sa.Column('mime', sa.String(length=100), nullable=True),
        sa.Column('source', sa.String(length=30), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.Column('deleted_reason', sa.String(length=30), nullable=True),
        sa.CheckConstraint(XOR, name='ck_cm_media_objects_owner_xor_org'),
    )
    op.create_index('ix_cm_media_objects_post_id', 'cm_media_objects', ['post_id'])
    op.create_index('ix_cm_media_objects_org_live', 'cm_media_objects', ['organization_id', 'deleted_at'])
    op.create_index('ix_cm_media_objects_owner_live', 'cm_media_objects', ['owner_user_id', 'deleted_at'])

    op.create_table(
        'cm_media_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('organization_id', sa.Integer(), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), nullable=True),
        sa.Column('object_id', sa.Integer(), sa.ForeignKey('cm_media_objects.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('bytes', sa.BigInteger(), nullable=False),
        sa.Column('media_type', sa.String(length=10), nullable=False),
        sa.Column('mime', sa.String(length=100), nullable=True),
        sa.Column('source', sa.String(length=30), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint(XOR, name='ck_cm_media_events_owner_xor_org'),
        sa.CheckConstraint("kind IN ('upload', 'delete', 'rotate', 'orphan_cleanup', 'migrate')",
                           name='ck_cm_media_events_kind'),
    )
    op.create_index('ix_cm_media_events_user_created', 'cm_media_events', ['user_id', 'created_at'])
    op.create_index('ix_cm_media_events_org_created', 'cm_media_events', ['organization_id', 'created_at'])
    op.create_index('ix_cm_media_events_owner_created', 'cm_media_events', ['owner_user_id', 'created_at'])

    op.create_table(
        'cm_media_storage',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), nullable=True),
        sa.Column('state', sa.String(length=12), nullable=False, server_default='ok'),
        sa.Column('state_changed_at', sa.DateTime(), nullable=True),
        sa.Column('alerted_state', sa.String(length=12), nullable=True),
        sa.Column('alerted_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint(XOR, name='ck_cm_media_storage_owner_xor_org'),
    )
    op.create_index('uq_cm_media_storage_org', 'cm_media_storage', ['organization_id'], unique=True,
                    postgresql_where=sa.text('organization_id IS NOT NULL'))
    op.create_index('uq_cm_media_storage_owner', 'cm_media_storage', ['owner_user_id'], unique=True,
                    postgresql_where=sa.text('owner_user_id IS NOT NULL'))

    op.create_table(
        'cm_media_settings',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('default_quota_bytes', sa.BigInteger(), nullable=True),
        sa.Column('updated_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('id = 1', name='ck_cm_media_settings_single'),
    )
    # Instant UTC naïf, comme utcnow() côté Python.
    op.execute("INSERT INTO cm_media_settings (id, default_quota_bytes, updated_at) "
               f"VALUES (1, {DEFAULT_QUOTA_BYTES}, timezone('utc', now()))")

    op.create_table(
        'cm_media_user_quotas',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('quota_bytes', sa.BigInteger(), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('quota_bytes >= 0', name='ck_cm_media_user_quotas_positive'),
    )


def downgrade() -> None:
    op.drop_table('cm_media_user_quotas')
    op.drop_table('cm_media_settings')
    op.drop_index('uq_cm_media_storage_owner', table_name='cm_media_storage')
    op.drop_index('uq_cm_media_storage_org', table_name='cm_media_storage')
    op.drop_table('cm_media_storage')
    op.drop_index('ix_cm_media_events_owner_created', table_name='cm_media_events')
    op.drop_index('ix_cm_media_events_org_created', table_name='cm_media_events')
    op.drop_index('ix_cm_media_events_user_created', table_name='cm_media_events')
    op.drop_table('cm_media_events')
    op.drop_index('ix_cm_media_objects_owner_live', table_name='cm_media_objects')
    op.drop_index('ix_cm_media_objects_org_live', table_name='cm_media_objects')
    op.drop_index('ix_cm_media_objects_post_id', table_name='cm_media_objects')
    op.drop_table('cm_media_objects')
    op.drop_column('cm_posts', 'media_removed_reason')
    op.drop_column('cm_posts', 'media_removed_at')
