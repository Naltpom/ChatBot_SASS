"""cm : administration de la plateforme (niveaux des notifications, textes légaux versionnés, « Quoi de neuf »)

Revision ID: c1a0de5e5506
Revises: c1a0de5e5503
Create Date: 2026-12-20 10:00:00.000000

Tables neuves seulement (models/cm_admin.py) : rien d'existant ne change. Sans ligne dans
cm_admin_notif_levels, les niveaux du catalogue s'appliquent ; sans version publiée, les pages légales gardent
leur texte actuel.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5506'
down_revision: Union[str, None] = 'c1a0de5e5503'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ('cm_changelog_seen', 'cm_changelog_entries', 'cm_legal_emails', 'cm_legal_acceptances',
          'cm_legal_versions', 'cm_admin_notif_levels')


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def user_fk(name: str, ondelete: str) -> sa.Column:
    """Colonne vers users.id : obligatoire si la ligne disparaît avec la personne, sinon vidée."""
    return sa.Column(name, sa.Integer(), sa.ForeignKey('users.id', ondelete=ondelete), nullable=ondelete == 'SET NULL')


def upgrade() -> None:
    # Idempotente : une base déjà posée par create_all (tests, dev) ne casse pas la montée.
    existing = _tables()
    if 'cm_admin_notif_levels' not in existing:
        op.create_table(
            'cm_admin_notif_levels',
            sa.Column('key', sa.String(40), primary_key=True),
            sa.Column('level', sa.String(12), nullable=False),
            user_fk('updated_by', 'SET NULL'),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
        )
    if 'cm_legal_versions' not in existing:
        op.create_table(
            'cm_legal_versions',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('kind', sa.String(20), nullable=False),
            sa.Column('version', sa.Integer(), nullable=True),
            sa.Column('content', sa.Text(), nullable=False),
            sa.Column('content_en', sa.Text(), nullable=True),
            sa.Column('summary', sa.Text(), nullable=True),
            sa.Column('summary_en', sa.Text(), nullable=True),
            sa.Column('effective_at', sa.DateTime(), nullable=True),
            sa.Column('requires_acceptance', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('notify', sa.Boolean(), nullable=False, server_default=sa.true()),
            user_fk('created_by', 'SET NULL'),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('published_at', sa.DateTime(), nullable=True),
            user_fk('published_by', 'SET NULL'),
            sa.Column('emails_total', sa.Integer(), nullable=False, server_default=sa.text('0')),
            sa.Column('emails_done_at', sa.DateTime(), nullable=True),
            sa.UniqueConstraint('kind', 'version', name='uq_cm_legal_versions_kind_version'),
        )
        op.create_index('uq_cm_legal_versions_draft', 'cm_legal_versions', ['kind'], unique=True,
                        postgresql_where=sa.text('version IS NULL'))
    if 'cm_legal_acceptances' not in existing:
        op.create_table(
            'cm_legal_acceptances',
            sa.Column('id', sa.Integer(), primary_key=True),
            user_fk('user_id', 'CASCADE'),
            sa.Column('version_id', sa.Integer(), sa.ForeignKey('cm_legal_versions.id', ondelete='CASCADE'), nullable=False),
            sa.Column('accepted_at', sa.DateTime(), nullable=False),
            sa.Column('via', sa.String(12), nullable=True),
            sa.UniqueConstraint('user_id', 'version_id', name='uq_cm_legal_acceptances_user_version'),
        )
        op.create_index('ix_cm_legal_acceptances_user_id', 'cm_legal_acceptances', ['user_id'])
        op.create_index('ix_cm_legal_acceptances_version_id', 'cm_legal_acceptances', ['version_id'])
    if 'cm_legal_emails' not in existing:
        op.create_table(
            'cm_legal_emails',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('version_id', sa.Integer(), sa.ForeignKey('cm_legal_versions.id', ondelete='CASCADE'), nullable=False),
            user_fk('user_id', 'CASCADE'),
            sa.Column('status', sa.String(10), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('sent_at', sa.DateTime(), nullable=True),
            sa.UniqueConstraint('version_id', 'user_id', name='uq_cm_legal_emails_version_user'),
        )
    if 'cm_changelog_entries' not in existing:
        op.create_table(
            'cm_changelog_entries',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('title', sa.String(160), nullable=False),
            sa.Column('title_en', sa.String(160), nullable=True),
            sa.Column('body', sa.Text(), nullable=False),
            sa.Column('body_en', sa.Text(), nullable=True),
            sa.Column('platform', sa.String(8), nullable=False),
            sa.Column('published', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('published_at', sa.DateTime(), nullable=False),
            user_fk('created_by', 'SET NULL'),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
        )
        op.create_index('ix_cm_changelog_entries_published', 'cm_changelog_entries', ['published', 'published_at'])
    if 'cm_changelog_seen' not in existing:
        op.create_table(
            'cm_changelog_seen',
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('seen_at', sa.DateTime(), nullable=False),
        )


def downgrade() -> None:
    existing = _tables()
    for name in TABLES:
        if name in existing:
            op.drop_table(name)
