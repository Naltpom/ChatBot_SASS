"""Sessions : identifiant d'appareil (alerte de nouvelle connexion) et lien abonnement web push → session

Revision ID: c1a0de5e5507
Revises: c1a0de5e5506
Create Date: 2026-12-20 11:00:00.000000

- user_sessions.device_hash : empreinte SHA-256 du cookie `chapote_device` (identifiant long d'un navigateur).
  L'alerte « Nouvelle connexion » reconnaît un appareil par ce cookie (ou, pour les lignes plus anciennes, par
  le libellé ET l'adresse), plus par le seul libellé « Chrome · Windows ». Lignes existantes : NULL.
- cm_web_push_subscriptions.session_id : session du navigateur qui s'est abonné. Déconnecter cette session
  (Sécurité, « tous les autres », changement de mot de passe) supprime l'abonnement. Lignes existantes : NULL.
Colonnes nullables seulement : rien d'existant ne change de sens.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5507'
down_revision: Union[str, None] = 'c1a0de5e5506'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    return {c['name'] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    return {i['name'] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    # Idempotente : une base déjà posée par create_all (tests, dev) ne casse pas la montée.
    if 'device_hash' not in _columns('user_sessions'):
        op.add_column('user_sessions', sa.Column('device_hash', sa.String(64), nullable=True))
    if 'ix_user_sessions_user_device' not in _indexes('user_sessions'):
        op.create_index('ix_user_sessions_user_device', 'user_sessions', ['user_id', 'device_hash'])
    if 'session_id' not in _columns('cm_web_push_subscriptions'):
        op.add_column('cm_web_push_subscriptions', sa.Column(
            'session_id', sa.Integer(), sa.ForeignKey('user_sessions.id', ondelete='CASCADE'), nullable=True))
    if 'ix_cm_web_push_subscriptions_session_id' not in _indexes('cm_web_push_subscriptions'):
        op.create_index('ix_cm_web_push_subscriptions_session_id', 'cm_web_push_subscriptions', ['session_id'])


def downgrade() -> None:
    if 'ix_cm_web_push_subscriptions_session_id' in _indexes('cm_web_push_subscriptions'):
        op.drop_index('ix_cm_web_push_subscriptions_session_id', table_name='cm_web_push_subscriptions')
    if 'session_id' in _columns('cm_web_push_subscriptions'):
        op.drop_column('cm_web_push_subscriptions', 'session_id')
    if 'ix_user_sessions_user_device' in _indexes('user_sessions'):
        op.drop_index('ix_user_sessions_user_device', table_name='user_sessions')
    if 'device_hash' in _columns('user_sessions'):
        op.drop_column('user_sessions', 'device_hash')
