"""Apple : jetons à révoquer, jetons déjà utilisés ; date de demande de suppression d'un compte

Revision ID: c1a0de5e5540
Revises: c1a0de5e5539
Create Date: 2027-01-20 10:00:00.000000

- apple_identities.client_id / refresh_token (chiffré) : révocation chez Apple quand la personne supprime son
  compte (règle de l'App Store pour « Se connecter avec Apple ») ;
- apple_used_tokens : un jeton d'identité Apple n'ouvre qu'une session (rejeu refusé jusqu'à son expiration) ;
- users.deletion_requested_at : « Supprimer mon compte » depuis le site ou l'app (DELETE /api/auth/me).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5540'
down_revision: Union[str, None] = 'c1a0de5e5539'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('apple_identities', sa.Column('client_id', sa.String(255), nullable=True))
    op.add_column('apple_identities', sa.Column('refresh_token', sa.Text(), nullable=True))
    op.create_table(
        'apple_used_tokens',
        sa.Column('digest', sa.String(64), primary_key=True),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_apple_used_tokens_expires_at', 'apple_used_tokens', ['expires_at'])
    op.add_column('users', sa.Column('deletion_requested_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'deletion_requested_at')
    op.drop_index('ix_apple_used_tokens_expires_at', table_name='apple_used_tokens')
    op.drop_table('apple_used_tokens')
    op.drop_column('apple_identities', 'refresh_token')
    op.drop_column('apple_identities', 'client_id')
