"""cm : comptes Threads et Pages Facebook (app Meta « Chapote Publisher »), plateforme des demandes de suppression,
nature des publications (vidéo, image, texte, carrousel)

Revision ID: c1a0de5e5521
Revises: c1a0de5e5520
Create Date: 2027-01-03 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5521'
down_revision: Union[str, None] = 'c1a0de5e5520'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _common() -> list:
    return [
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('connected_by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
    ]


def _tail() -> list:
    return [
        sa.Column('scopes', sa.Text(), nullable=True),
        sa.Column('access_token_enc', sa.Text(), nullable=True),
        sa.Column('access_token_expires_at', sa.DateTime(), nullable=True),
        sa.Column('needs_reconnect', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        'threads_accounts',
        *_common(),
        sa.Column('threads_user_id', sa.String(), nullable=False),
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=True),
        sa.Column('profile_picture_url', sa.Text(), nullable=True),
        *_tail(),
        sa.CheckConstraint('(owner_user_id IS NULL) <> (organization_id IS NULL)', name='ck_threads_accounts_owner_xor_org'),
    )
    op.create_index('ix_threads_accounts_organization_id', 'threads_accounts', ['organization_id'])
    op.create_index('ix_threads_accounts_owner_user_id', 'threads_accounts', ['owner_user_id'])
    op.create_index('ix_threads_accounts_threads_user_id', 'threads_accounts', ['threads_user_id'])

    op.create_table(
        'facebook_pages',
        *_common(),
        sa.Column('page_id', sa.String(), nullable=False),
        sa.Column('fb_user_id', sa.String(), nullable=True),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('username', sa.String(), nullable=True),
        sa.Column('category', sa.String(), nullable=True),
        sa.Column('picture_url', sa.Text(), nullable=True),
        sa.Column('tasks', sa.Text(), nullable=True),
        *_tail(),
        sa.CheckConstraint('(owner_user_id IS NULL) <> (organization_id IS NULL)', name='ck_facebook_pages_owner_xor_org'),
    )
    op.create_index('ix_facebook_pages_organization_id', 'facebook_pages', ['organization_id'])
    op.create_index('ix_facebook_pages_owner_user_id', 'facebook_pages', ['owner_user_id'])
    op.create_index('ix_facebook_pages_page_id', 'facebook_pages', ['page_id'])
    op.create_index('ix_facebook_pages_fb_user_id', 'facebook_pages', ['fb_user_id'])

    op.add_column('ig_deletion_requests',
                  sa.Column('platform', sa.String(length=20), nullable=False, server_default='instagram'))
    op.add_column('cm_posts', sa.Column('kind', sa.String(length=12), nullable=False, server_default='video'))
    op.add_column('cm_posts', sa.Column('items', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_posts', 'items')
    op.drop_column('cm_posts', 'kind')
    op.drop_column('ig_deletion_requests', 'platform')
    op.drop_table('facebook_pages')
    op.drop_table('threads_accounts')
