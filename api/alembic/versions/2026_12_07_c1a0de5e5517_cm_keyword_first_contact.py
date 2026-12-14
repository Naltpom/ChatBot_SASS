"""cm : réponse publique propre au premier contact (cm_keyword_rules.public_replies_new, cm_keyword_sends.first_contact)

Revision ID: c1a0de5e5517
Revises: c1a0de5e5516
Create Date: 2026-12-30 10:00:00.000000

Un message privé à quelqu'un à qui le compte n'a jamais écrit arrive dans ses « demandes de messages » : la réponse
publique peut le lui dire. L'envoi note s'il s'agissait d'un premier contact.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5517'
down_revision: Union[str, None] = 'c1a0de5e5516'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_keyword_rules', sa.Column('public_replies_new', sa.JSON(), nullable=True))
    op.add_column('cm_keyword_sends', sa.Column('first_contact', sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_keyword_sends', 'first_contact')
    op.drop_column('cm_keyword_rules', 'public_replies_new')
