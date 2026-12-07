"""chain : exécutions gardées à la suppression de leur règle

Revision ID: 400b96532476
Revises: 3f2cda39e8f7
Create Date: 2027-02-06 10:00:00.000000

`cm_chain_runs.rule_id` devient facultatif, vidé (ON DELETE SET NULL) quand la règle est supprimée : ses exécutions
restent comptées dans le plafond mensuel du plan. La descente supprime d'abord les exécutions sans règle (leurs
étapes et objets produits avec elles), puis remet la colonne obligatoire et la suppression en cascade.
"""
from typing import Sequence, Union

from alembic import op


revision: str = '400b96532476'
down_revision: Union[str, None] = '3f2cda39e8f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK = 'cm_chain_runs_rule_id_fkey'


def _foreign_key(ondelete: str) -> None:
    # Créée NOT VALID puis validée à part : la validation ne bloque pas les écritures sur les deux tables.
    op.create_foreign_key(FK, 'cm_chain_runs', 'cm_chain_rules', ['rule_id'], ['id'], ondelete=ondelete,
                          postgresql_not_valid=True)
    op.execute(f'ALTER TABLE cm_chain_runs VALIDATE CONSTRAINT {FK}')


def upgrade() -> None:
    op.drop_constraint(FK, 'cm_chain_runs', type_='foreignkey')
    op.alter_column('cm_chain_runs', 'rule_id', nullable=True)
    _foreign_key('SET NULL')


def downgrade() -> None:
    op.execute('DELETE FROM cm_chain_runs WHERE rule_id IS NULL')
    op.drop_constraint(FK, 'cm_chain_runs', type_='foreignkey')
    op.alter_column('cm_chain_runs', 'rule_id', nullable=False)
    _foreign_key('CASCADE')
