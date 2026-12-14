"""cm : équipes migrées vers le tiroir de leur propriétaire (fusion « une personne = un seul tiroir »)

Revision ID: c1a0de5e5523
Revises: c1a0de5e5522
Create Date: 2027-01-05 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5523'
down_revision: Union[str, None] = 'c1a0de5e5522'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_migrated_teams',
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'),
                  primary_key=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('migrated_at', sa.DateTime(), nullable=False),
    )
    # Photo d'un groupe : seulement une image envoyée (/api/cm/groups/{id}/avatar). Les adresses recopiées depuis la
    # photo d'un compte (premières versions de la colonne) expirent et sont effacées : les interfaces montrent la
    # photo actuelle du premier compte.
    op.execute("UPDATE cm_groups SET avatar_url = NULL "
               "WHERE avatar_url IS NOT NULL AND avatar_url NOT LIKE '/api/cm/groups/%'")


def downgrade() -> None:
    op.drop_table('cm_migrated_teams')
