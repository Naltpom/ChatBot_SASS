"""socle : tables OAuth MCP communes à plusieurs apps (app sur mcp_oauth_clients et mcp_audit_log, object_ref du
journal, scopes à 300 caractères)

Revision ID: c9d2a4e6f813
Revises: 5b8e1f0c3a72
Create Date: 2027-02-14 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c9d2a4e6f813'
down_revision: Union[str, None] = '5b8e1f0c3a72'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('mcp_oauth_clients',
                  sa.Column('app', sa.String(length=20), nullable=False, server_default='emails'))
    op.add_column('mcp_audit_log',
                  sa.Column('app', sa.String(length=20), nullable=False, server_default='emails'))
    op.add_column('mcp_audit_log', sa.Column('object_ref', sa.String(length=60), nullable=True))
    for table in ('mcp_oauth_codes', 'mcp_oauth_tokens'):
        op.alter_column(table, 'scope', existing_type=sa.String(length=100), type_=sa.String(length=300),
                        existing_nullable=False)


def downgrade() -> None:
    # Le schéma d'arrivée ne connaît qu'emails : les lignes des autres apps partent d'abord, jetons avant codes
    # (mcp_oauth_tokens.code_id référence les codes), puis les clients.
    others = "SELECT id FROM mcp_oauth_clients WHERE app <> 'emails'"
    op.execute(f"DELETE FROM mcp_audit_log WHERE app <> 'emails' OR client_pk IN ({others})")
    op.execute(f"DELETE FROM mcp_oauth_tokens WHERE client_pk IN ({others})")
    op.execute(f"DELETE FROM mcp_oauth_codes WHERE client_pk IN ({others})")
    op.execute("DELETE FROM mcp_oauth_clients WHERE app <> 'emails'")
    for table in ('mcp_oauth_tokens', 'mcp_oauth_codes'):
        op.alter_column(table, 'scope', existing_type=sa.String(length=300), type_=sa.String(length=100),
                        existing_nullable=False, postgresql_using='left(scope, 100)')
    op.drop_column('mcp_audit_log', 'object_ref')
    op.drop_column('mcp_audit_log', 'app')
    op.drop_column('mcp_oauth_clients', 'app')
