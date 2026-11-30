"""cm : questionnaire de la liste d'attente (étape franchie, plusieurs comptes par réseau, test iPhone, relance)

Revision ID: c1a0de5e5513
Revises: c1a0de5e5512
Create Date: 2026-12-26 10:00:00.000000

- cm_waitlist.step : dernière étape franchie du questionnaire (0 à 7), pour reprendre où on en était et suivre
  la progression dans l'administration.
- cm_waitlist.networks : tous les comptes indiqués [{p, h}] ; instagram / tiktok / youtube gardent le premier.
- cm_waitlist.ios : volontaire pour tester l'app iPhone.
- cm_waitlist.reminded_at : relance envoyée une semaine après l'inscription si la demande n'est pas finalisée.
Les profils déjà remplis passent à l'étape 7 ; leurs pseudos forment la liste des comptes.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5513'
down_revision: Union[str, None] = 'c1a0de5e5512'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_waitlist', sa.Column('networks', sa.JSON(), nullable=True))
    op.add_column('cm_waitlist', sa.Column('ios', sa.Boolean(), nullable=False, server_default=sa.text('false')))
    op.add_column('cm_waitlist', sa.Column('step', sa.Integer(), nullable=False, server_default=sa.text('0')))
    op.add_column('cm_waitlist', sa.Column('reminded_at', sa.DateTime(), nullable=True))
    op.execute("UPDATE cm_waitlist SET step = 7 WHERE filled_at IS NOT NULL")
    op.execute("""
        UPDATE cm_waitlist SET networks = (
            SELECT json_agg(json_build_object('p', x.p, 'h', x.h) ORDER BY x.o)
            FROM (VALUES (1, 'instagram', instagram), (2, 'tiktok', tiktok), (3, 'youtube', youtube)) AS x(o, p, h)
            WHERE x.h IS NOT NULL)
        WHERE instagram IS NOT NULL OR tiktok IS NOT NULL OR youtube IS NOT NULL
    """)


def downgrade() -> None:
    op.drop_column('cm_waitlist', 'reminded_at')
    op.drop_column('cm_waitlist', 'step')
    op.drop_column('cm_waitlist', 'ios')
    op.drop_column('cm_waitlist', 'networks')
