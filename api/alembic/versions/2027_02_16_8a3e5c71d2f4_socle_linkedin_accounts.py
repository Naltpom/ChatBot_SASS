"""socle : comptes LinkedIn (auteur personne ou organisation, jetons chiffrés)

Revision ID: 8a3e5c71d2f4
Revises: 04299ed8924a
Create Date: 2027-02-16 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '8a3e5c71d2f4'
down_revision: Union[str, None] = '04299ed8924a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'linkedin_accounts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('connected_by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('author_type', sa.String(length=16), nullable=False, server_default='person'),
        sa.Column('author_urn', sa.String(), nullable=False),
        sa.Column('member_sub', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('profile_picture_url', sa.Text(), nullable=True),
        sa.Column('scopes', sa.Text(), nullable=True),
        sa.Column('access_token_enc', sa.Text(), nullable=True),
        sa.Column('access_token_expires_at', sa.DateTime(), nullable=True),
        sa.Column('refresh_token_enc', sa.Text(), nullable=True),
        sa.Column('refresh_token_expires_at', sa.DateTime(), nullable=True),
        sa.Column('needs_reconnect', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('(owner_user_id IS NULL) <> (organization_id IS NULL)',
                           name='ck_linkedin_accounts_owner_xor_org'),
        sa.CheckConstraint("author_type IN ('person', 'organization')", name='ck_linkedin_accounts_author_type'),
    )
    op.create_index('ix_linkedin_accounts_organization_id', 'linkedin_accounts', ['organization_id'])
    op.create_index('ix_linkedin_accounts_owner_user_id', 'linkedin_accounts', ['owner_user_id'])
    op.create_index('ix_linkedin_accounts_author_urn', 'linkedin_accounts', ['author_urn'])
    op.create_index('ix_linkedin_accounts_member_sub', 'linkedin_accounts', ['member_sub'])


def downgrade() -> None:
    op.drop_table('linkedin_accounts')
