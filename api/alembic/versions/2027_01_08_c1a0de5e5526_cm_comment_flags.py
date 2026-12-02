"""cm : étiquettes des commentaires (cm_flags, cm_comment_flags, cm_flag_settings, cm_comments.classified_at/by)

Revision ID: c1a0de5e5526
Revises: c1a0de5e5525
Create Date: 2027-01-08 10:00:00.000000

docs/CM_FLAGS.md, lot 1. Les étiquettes système ne sont pas posées ici : le code les pose et les tient à jour
(services/cm_flags.ensure_system_flags, idempotent), y compris dans une base créée par create_all (tests).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5526'
down_revision: Union[str, None] = 'c1a0de5e5525'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def user_fk(name: str) -> sa.Column:
    """Colonne vers users.id, vidée si la personne disparaît."""
    return sa.Column(name, sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)


# Tables des comptes des plateformes à boîte de réception (cm_comments.platform → table ; services/platforms, inbox_rank).
INBOX_ACCOUNT_TABLES = {
    'instagram': 'instagram_accounts',
    'youtube': 'youtube_accounts',
    'threads': 'threads_accounts',
    'facebook': 'facebook_pages',
}


def upgrade() -> None:
    # Comptes déplacés avant ce lot (cm_access.move_account ne déplaçait pas leurs commentaires) : chaque commentaire
    # rejoint le tiroir ACTUEL de son compte. SQL standard (sous-requêtes corrélées) ; un commentaire dont le compte a
    # disparu ne bouge pas. La ligne du compte respecte déjà « un seul des deux » (ck_*_owner_xor_org).
    for platform, table in INBOX_ACCOUNT_TABLES.items():
        op.execute(sa.text(
            f"UPDATE cm_comments SET "
            f"owner_user_id = (SELECT a.owner_user_id FROM {table} a WHERE a.id = cm_comments.account_id), "
            f"organization_id = (SELECT a.organization_id FROM {table} a WHERE a.id = cm_comments.account_id) "
            f"WHERE cm_comments.platform = '{platform}' AND EXISTS (SELECT 1 FROM {table} a "
            f"WHERE a.id = cm_comments.account_id AND NOT ("
            f"COALESCE(a.owner_user_id, -1) = COALESCE(cm_comments.owner_user_id, -1) AND "
            f"COALESCE(a.organization_id, -1) = COALESCE(cm_comments.organization_id, -1)))"
        ))

    op.add_column('cm_comments', sa.Column('classified_at', sa.DateTime(), nullable=True))
    op.add_column('cm_comments', sa.Column('classified_by', sa.String(length=48), nullable=True))
    op.create_index('ix_cm_comments_unclassified', 'cm_comments', ['platform', 'account_id', 'published_at'],
                    postgresql_where=sa.text('classified_at IS NULL'))

    op.create_table(
        'cm_flags',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('key', sa.String(length=40), nullable=False),
        sa.Column('label', sa.String(length=60), nullable=False),
        sa.Column('color', sa.String(length=20), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('value_label', sa.String(length=40), nullable=True),
        sa.Column('reply_mode', sa.String(length=10), nullable=False),
        sa.Column('moderation_weight', sa.SmallInteger(), nullable=False, server_default=sa.text('0')),
        sa.Column('accounts', sa.JSON(), nullable=True),
        sa.Column('groups', sa.JSON(), nullable=True),
        sa.Column('position', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('created_by', sa.String(length=10), nullable=False),
        sa.Column('client', sa.String(length=40), nullable=True),
        user_fk('created_by_user_id'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("(created_by = 'system' AND owner_user_id IS NULL AND organization_id IS NULL) OR "
                           "(created_by <> 'system' AND (owner_user_id IS NULL) <> (organization_id IS NULL))",
                           name='ck_cm_flags_owner'),
    )
    op.create_index('ix_cm_flags_organization_id', 'cm_flags', ['organization_id'])
    op.create_index('ix_cm_flags_owner_user_id', 'cm_flags', ['owner_user_id'])
    op.create_index('uq_cm_flags_system_key', 'cm_flags', ['key'], unique=True,
                    postgresql_where=sa.text('owner_user_id IS NULL AND organization_id IS NULL'))
    op.create_index('uq_cm_flags_owner_key', 'cm_flags', ['owner_user_id', 'key'], unique=True,
                    postgresql_where=sa.text('owner_user_id IS NOT NULL'))
    op.create_index('uq_cm_flags_org_key', 'cm_flags', ['organization_id', 'key'], unique=True,
                    postgresql_where=sa.text('organization_id IS NOT NULL'))

    op.create_table(
        'cm_comment_flags',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('comment_id', sa.Integer(), sa.ForeignKey('cm_comments.id', ondelete='CASCADE'), nullable=False),
        sa.Column('flag_id', sa.Integer(), sa.ForeignKey('cm_flags.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('client', sa.String(length=40), nullable=True),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('value', sa.String(length=200), nullable=True),
        sa.Column('value_norm', sa.String(length=200), nullable=True),
        user_fk('by_user_id'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('confirmed_at', sa.DateTime(), nullable=True),
        user_fk('confirmed_by_user_id'),
        sa.Column('removed_at', sa.DateTime(), nullable=True),
        user_fk('removed_by_user_id'),
        sa.Column('removed_source', sa.String(length=10), nullable=True),
    )
    op.create_index('uq_cm_comment_flags_pair', 'cm_comment_flags', ['comment_id', 'flag_id'], unique=True)
    op.create_index('ix_cm_comment_flags_flag', 'cm_comment_flags', ['flag_id', 'comment_id'])

    op.create_table(
        'cm_flag_settings',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('platform', sa.String(length=20), nullable=True),
        sa.Column('account_id', sa.Integer(), nullable=True),
        sa.Column('classify_since', sa.DateTime(), nullable=True),
        user_fk('updated_by_user_id'),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)", name='ck_cm_flag_settings_owner_xor_org'),
        sa.CheckConstraint("(platform IS NULL) = (account_id IS NULL)", name='ck_cm_flag_settings_target'),
    )
    op.create_index('ix_cm_flag_settings_organization_id', 'cm_flag_settings', ['organization_id'])
    op.create_index('ix_cm_flag_settings_owner_user_id', 'cm_flag_settings', ['owner_user_id'])
    op.create_index('uq_cm_flag_settings_owner_default', 'cm_flag_settings', ['owner_user_id'], unique=True,
                    postgresql_where=sa.text('owner_user_id IS NOT NULL AND platform IS NULL'))
    op.create_index('uq_cm_flag_settings_org_default', 'cm_flag_settings', ['organization_id'], unique=True,
                    postgresql_where=sa.text('organization_id IS NOT NULL AND platform IS NULL'))
    op.create_index('uq_cm_flag_settings_owner_account', 'cm_flag_settings', ['owner_user_id', 'platform', 'account_id'],
                    unique=True, postgresql_where=sa.text('owner_user_id IS NOT NULL AND platform IS NOT NULL'))
    op.create_index('uq_cm_flag_settings_org_account', 'cm_flag_settings', ['organization_id', 'platform', 'account_id'],
                    unique=True, postgresql_where=sa.text('organization_id IS NOT NULL AND platform IS NOT NULL'))


def downgrade() -> None:
    op.drop_index('uq_cm_flag_settings_org_account', table_name='cm_flag_settings')
    op.drop_index('uq_cm_flag_settings_owner_account', table_name='cm_flag_settings')
    op.drop_index('uq_cm_flag_settings_org_default', table_name='cm_flag_settings')
    op.drop_index('uq_cm_flag_settings_owner_default', table_name='cm_flag_settings')
    op.drop_index('ix_cm_flag_settings_owner_user_id', table_name='cm_flag_settings')
    op.drop_index('ix_cm_flag_settings_organization_id', table_name='cm_flag_settings')
    op.drop_table('cm_flag_settings')
    op.drop_index('ix_cm_comment_flags_flag', table_name='cm_comment_flags')
    op.drop_index('uq_cm_comment_flags_pair', table_name='cm_comment_flags')
    op.drop_table('cm_comment_flags')
    op.drop_index('uq_cm_flags_org_key', table_name='cm_flags')
    op.drop_index('uq_cm_flags_owner_key', table_name='cm_flags')
    op.drop_index('uq_cm_flags_system_key', table_name='cm_flags')
    op.drop_index('ix_cm_flags_owner_user_id', table_name='cm_flags')
    op.drop_index('ix_cm_flags_organization_id', table_name='cm_flags')
    op.drop_table('cm_flags')
    op.drop_index('ix_cm_comments_unclassified', table_name='cm_comments')
    op.drop_column('cm_comments', 'classified_by')
    op.drop_column('cm_comments', 'classified_at')
