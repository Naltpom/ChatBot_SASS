"""socle : lignes du magasin des médias de cm sans tiroir (compte supprimé, anonymisé)

Revision ID: 3f7b2c8e1a95
Revises: 9d4a6e2b7c31
Create Date: 2027-02-11 10:00:00.000000
"""
from typing import Sequence, Union

from alembic import op


revision: str = '3f7b2c8e1a95'
down_revision: Union[str, None] = '9d4a6e2b7c31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ('cm_media_objects', 'cm_media_events', 'cm_media_daily')


def upgrade() -> None:
    for table in TABLES:
        op.drop_constraint(f'ck_{table}_owner_xor_org', table, type_='check')
        op.create_check_constraint(f'ck_{table}_one_drawer_max', table,
                                   'owner_user_id IS NULL OR organization_id IS NULL')


def downgrade() -> None:
    # Le report des totaux de plus de 5 ans n'est pas une nature du journal : il redevient un versement (`migrate`),
    # ce qui garde la somme de chaque tiroir si les totaux repassent au journal.
    op.execute("UPDATE cm_media_daily SET kind = 'migrate' WHERE kind = 'carry_over'")
    # Un tiroir est de nouveau obligatoire : les lignes anonymes (comptes supprimés) disparaissent ; les objets du
    # bucket sans ligne sont effacés par le contrôle quotidien du bucket.
    for table in TABLES:
        op.execute(f'DELETE FROM {table} WHERE owner_user_id IS NULL AND organization_id IS NULL')
        op.drop_constraint(f'ck_{table}_one_drawer_max', table, type_='check')
        op.create_check_constraint(f'ck_{table}_owner_xor_org', table,
                                   '(owner_user_id IS NULL) <> (organization_id IS NULL)')
