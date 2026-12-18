"""music : adhésion des comptes connectés seulement par l'app Ghost Hands (Google, Apple)

Revision ID: f2b4d6e8a0c3
Revises: e7a9c1d3f5b8
Create Date: 2026-12-18 04:00:00.000000
"""
from typing import Sequence, Union

from alembic import op


revision: str = 'f2b4d6e8a0c3'
down_revision: Union[str, None] = 'e7a9c1d3f5b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO user_apps (user_id, app, first_seen_at, last_seen_at, status, role, joined_at)
        SELECT d.user_id, 'music', MIN(d.created_at), MAX(COALESCE(d.last_used_at, d.created_at)), 'active', 'member',
               MIN(d.created_at)
        FROM music_app_devices d
        WHERE NOT EXISTS (SELECT 1 FROM user_apps a WHERE a.user_id = d.user_id AND a.app = 'music')
        GROUP BY d.user_id
    """)
    op.execute("""
        UPDATE users u SET signup_app = 'music'
        WHERE u.signup_app IS NULL
          AND EXISTS (SELECT 1 FROM music_app_devices d WHERE d.user_id = u.id AND d.created_at <= u.created_at + interval '1 hour')
    """)


def downgrade() -> None:
    pass
