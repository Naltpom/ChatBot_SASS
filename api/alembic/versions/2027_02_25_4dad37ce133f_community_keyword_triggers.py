"""community : déclencheurs des mots-clés (cm_keyword_rules.triggers, cm_keyword_sends.trigger)

Revision ID: 4dad37ce133f
Revises: 872c7fbc5cab
Create Date: 2027-02-25 10:00:00.000000

Une règle se déclenche sur un commentaire ("comment") et, si la plateforme le permet, sur un message privé reçu
("dm"). Les règles existantes valent ["comment"]. Un envoi est unique par personne, règle et déclencheur.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '4dad37ce133f'
down_revision: Union[str, None] = '872c7fbc5cab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_keyword_rules', sa.Column('triggers', sa.JSON(), nullable=False,
                                                server_default=sa.text("'[\"comment\"]'")))
    op.add_column('cm_keyword_sends', sa.Column('trigger', sa.String(length=16), nullable=False,
                                                server_default='comment'))
    op.drop_index('uq_cm_keyword_sends_person_scope', table_name='cm_keyword_sends')
    op.create_index('uq_cm_keyword_sends_person_scope_trigger', 'cm_keyword_sends',
                    ['rule_id', 'platform', 'account_id', 'author_key', 'scope_key', 'trigger'], unique=True)


def downgrade() -> None:
    # Les envois des messages privés reçus n'ont pas de place dans l'index sans déclencheur.
    op.execute(sa.text("DELETE FROM cm_keyword_sends WHERE \"trigger\" <> 'comment'"))
    op.drop_index('uq_cm_keyword_sends_person_scope_trigger', table_name='cm_keyword_sends')
    op.create_index('uq_cm_keyword_sends_person_scope', 'cm_keyword_sends',
                    ['rule_id', 'platform', 'account_id', 'author_key', 'scope_key'], unique=True)
    op.drop_column('cm_keyword_sends', 'trigger')
    op.drop_column('cm_keyword_rules', 'triggers')
