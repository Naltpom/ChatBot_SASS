"""Planning : « Supprimer » définitif (une cible ou une publication en ligne retirée par une personne ne revient pas)

Revision ID: c1a0de5e5526
Revises: c1a0de5e5525
Create Date: 2027-01-08 10:00:00.000000

- cm_targets.removed_at : cible retirée par une personne (session, pas le jeton de service). La routine ne la recrée
  plus (POST /posts/{id}/targets la saute) et la référence de la publication reste prise (409 duplicate_ref).
  Constat du 01/12/2026 : TikTok supprimé du post 280 à la main, recréé par la routine et publié.
- cm_removed_videos : publication en ligne supprimée du planning ; le relevé des plateformes ne la recrée plus.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5526'
down_revision: Union[str, None] = 'c1a0de5e5525'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if 'removed_at' not in {c['name'] for c in insp.get_columns('cm_targets')}:
        op.add_column('cm_targets', sa.Column('removed_at', sa.DateTime(), nullable=True))
    if 'cm_removed_videos' not in set(insp.get_table_names()):
        op.create_table(
            'cm_removed_videos',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('platform', sa.String(20), nullable=False),
            sa.Column('account_id', sa.Integer(), nullable=False),
            sa.Column('external_id', sa.String(), nullable=False),
            sa.Column('on_platform', sa.Boolean(), nullable=False, server_default=sa.text('false')),
            sa.Column('removed_by', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('removed_at', sa.DateTime(), nullable=False),
        )
        op.create_index('uq_cm_removed_videos', 'cm_removed_videos', ['platform', 'account_id', 'external_id'],
                        unique=True)


def downgrade() -> None:
    op.drop_index('uq_cm_removed_videos', table_name='cm_removed_videos')
    op.drop_table('cm_removed_videos')
    op.drop_column('cm_targets', 'removed_at')
