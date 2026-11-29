"""Parcours d'inscription cachés : parcours du compte, comptes provisoires, étapes mesurées

Revision ID: c1a0de5e5509
Revises: c1a0de5e5508
Create Date: 2026-12-22 10:00:00.000000

- users.cm_signup_journey : parcours par lequel le compte a été créé (classique, planifier, discussion). NULL pour
  tous les comptes existants (inscription ordinaire).
- cm_provisional_users : comptes provisoires des parcours « planifier » et « discussion » (une ligne tant que
  l'inscription n'est pas finalisée ; fin de vie, publication de test du parcours « discussion »).
- cm_journey_milestones : étapes horodatées de chaque parcours, une fois par visiteur.
Services : cm_journeys.py, cm_provisional.py, cm_temp_storage.py (docs/CM.md « Parcours d'inscription »).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5509'
down_revision: Union[str, None] = 'c1a0de5e5508'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector():
    return sa.inspect(op.get_bind())


def _columns(table: str) -> set[str]:
    return {c['name'] for c in _inspector().get_columns(table)}


def _tables() -> set[str]:
    return set(_inspector().get_table_names())


def upgrade() -> None:
    # Idempotente : une base déjà posée par create_all (tests, dev) ne casse pas la montée.
    if 'cm_signup_journey' not in _columns('users'):
        op.add_column('users', sa.Column('cm_signup_journey', sa.String(20), nullable=True))
    if 'cm_provisional_users' not in _tables():
        op.create_table(
            'cm_provisional_users',
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('journey', sa.String(20), nullable=False),
            sa.Column('visitor', sa.String(32), nullable=False),
            sa.Column('ip_hash', sa.String(64), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('window_started_at', sa.DateTime(), nullable=True),
            sa.Column('planned_at', sa.DateTime(), nullable=True),
            sa.Column('test_post_id', sa.Integer(), sa.ForeignKey('cm_posts.id', ondelete='SET NULL'), nullable=True),
        )
        op.create_index('ix_cm_provisional_users_expires_at', 'cm_provisional_users', ['expires_at'])
    if 'cm_journey_milestones' not in _tables():
        op.create_table(
            'cm_journey_milestones',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('journey', sa.String(20), nullable=False),
            sa.Column('step', sa.String(30), nullable=False),
            sa.Column('visitor', sa.String(32), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.UniqueConstraint('journey', 'visitor', 'step', name='uq_cm_journey_milestones_step'),
        )
        op.create_index('ix_cm_journey_milestones_journey_step', 'cm_journey_milestones', ['journey', 'step'])
        op.create_index('ix_cm_journey_milestones_user_id', 'cm_journey_milestones', ['user_id'])


def downgrade() -> None:
    if 'cm_journey_milestones' in _tables():
        op.drop_table('cm_journey_milestones')
    if 'cm_provisional_users' in _tables():
        op.drop_table('cm_provisional_users')
    if 'cm_signup_journey' in _columns('users'):
        op.drop_column('users', 'cm_signup_journey')
