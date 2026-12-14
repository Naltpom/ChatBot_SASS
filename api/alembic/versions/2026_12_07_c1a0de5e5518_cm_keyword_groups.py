"""cm : mot-clé ciblé par groupes de comptes (cm_keyword_rules.groups) ; plus de « tous les comptes » implicite

Revision ID: c1a0de5e5518
Revises: c1a0de5e5517
Create Date: 2026-12-31 10:00:00.000000

Une règle vise des comptes et/ou des groupes, toujours choisis. Les règles qui visaient « tous les comptes »
(accounts NULL) reçoivent la liste de leurs comptes Instagram actuels : elles ne s'étendent plus aux comptes futurs.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5518'
down_revision: Union[str, None] = 'c1a0de5e5517'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_keyword_rules', sa.Column('groups', sa.JSON(), nullable=True))
    op.execute("""
        UPDATE cm_keyword_rules r SET accounts = COALESCE((
            SELECT json_agg('instagram:' || a.id ORDER BY a.id) FROM instagram_accounts a
            WHERE a.revoked_at IS NULL AND (
                (r.organization_id IS NOT NULL AND a.organization_id = r.organization_id)
                OR (r.owner_user_id IS NOT NULL AND a.owner_user_id = r.owner_user_id))), '[]'::json)
        WHERE r.accounts IS NULL OR r.accounts::text = 'null'
    """)


def downgrade() -> None:
    op.drop_column('cm_keyword_rules', 'groups')
