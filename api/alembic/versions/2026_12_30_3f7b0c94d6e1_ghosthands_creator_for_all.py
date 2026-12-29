"""ghosthands : Créateur offert sans fin aux comptes déjà connectés à l'app, inscrits de la bêta déjà prévenus invités

Revision ID: 3f7b0c94d6e1
Revises: a8d2f5c1e7b3
Create Date: 2026-12-30 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op


revision: str = '3f7b0c94d6e1'
down_revision: Union[str, None] = 'a8d2f5c1e7b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO music_pro_gifts (user_id, plan, ends_at, created_at)
        SELECT DISTINCT d.user_id, 'creator', NULL::timestamp, now() AT TIME ZONE 'utc'
        FROM music_app_devices d JOIN users u ON u.id = d.user_id
        WHERE lower(coalesce(u.email, '')) <> 'contact+review@chapote.fr'
        ON CONFLICT (user_id) DO UPDATE SET plan = 'creator', ends_at = NULL
    """)
    op.execute("UPDATE music_beta_signups SET status = 'invited' WHERE status = 'pending' AND notified_at IS NOT NULL")


def downgrade() -> None:
    pass
