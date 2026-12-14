"""Parcours d'inscription « discussion » : conversation reprise, « Me prévenir » de l'offre au Go

Revision ID: c1a0de5e5510
Revises: c1a0de5e5509
Create Date: 2026-12-23 10:00:00.000000

- cm_provisional_users.chat : étape et réponses de la conversation (reprise après une connexion chez la plateforme
  ou un rechargement de la page).
- users.cm_plan_notify_at : la personne veut être prévenue de la future offre de stockage au Go (pas de paiement).
Service : cm_discussion.py (docs/CM.md « Parcours d'inscription »).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5510'
down_revision: Union[str, None] = 'c1a0de5e5509'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    return {c['name'] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # Idempotente : une base déjà posée par create_all (tests, dev) ne casse pas la montée.
    if 'chat' not in _columns('cm_provisional_users'):
        op.add_column('cm_provisional_users', sa.Column('chat', sa.JSON(), nullable=True))
    if 'cm_plan_notify_at' not in _columns('users'):
        op.add_column('users', sa.Column('cm_plan_notify_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    if 'cm_plan_notify_at' in _columns('users'):
        op.drop_column('users', 'cm_plan_notify_at')
    if 'chat' in _columns('cm_provisional_users'):
        op.drop_column('cm_provisional_users', 'chat')
