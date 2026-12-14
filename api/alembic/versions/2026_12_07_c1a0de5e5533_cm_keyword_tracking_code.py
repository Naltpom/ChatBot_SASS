"""cm : code de suivi par personne des liens music.chapote.fr envoyés par les mots-clés (cm_keyword_sends.tracking_code)

Revision ID: c1a0de5e5533
Revises: c1a0de5e5532
Create Date: 2027-01-14 10:00:00.000000

Un message privé de règle qui cite un lien de music.chapote.fr part avec un ?b=<code> propre à la personne, déclaré
dans music_track_links (source « cm_rule ») ; le code est gardé sur la ligne d'envoi pour qu'un envoi repris ne
déclare jamais un second code.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5533'
down_revision: Union[str, None] = 'c1a0de5e5532'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_keyword_sends', sa.Column('tracking_code', sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_keyword_sends', 'tracking_code')
