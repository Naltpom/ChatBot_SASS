"""cm : confirmation de l'adresse des inscrits à la liste d'attente

Revision ID: 5f3a9c2e7d14
Revises: bb7c986cbf4c
Create Date: 2027-02-01 10:00:00.000000

- cm_waitlist.confirm_deadline : date passé laquelle un compte e-mail non confirmé est purgé.
- cm_waitlist.confirm_reminded_at : rappel avant purge envoyé.
Les inscrits par e-mail pas encore confirmés reçoivent un délai de 7 jours à partir du déploiement, plutôt qu'un délai
compté depuis leur inscription qui les purgerait sans prévenir. Un compte Google ou Apple n'a pas d'adresse à confirmer.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '5f3a9c2e7d14'
down_revision: Union[str, None] = 'bb7c986cbf4c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_waitlist', sa.Column('confirm_deadline', sa.DateTime(), nullable=True))
    op.add_column('cm_waitlist', sa.Column('confirm_reminded_at', sa.DateTime(), nullable=True))
    op.execute(sa.text(
        "UPDATE cm_waitlist SET confirm_deadline = (now() AT TIME ZONE 'utc') + interval '7 days' "
        "FROM users WHERE users.id = cm_waitlist.user_id "
        "AND users.auth_source = 'local' AND users.email_verified = false"
    ))


def downgrade() -> None:
    op.drop_column('cm_waitlist', 'confirm_reminded_at')
    op.drop_column('cm_waitlist', 'confirm_deadline')
