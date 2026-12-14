"""socle : droit aux vidéos longues d'une chaîne YouTube (youtube_accounts.long_uploads)

Revision ID: 746e907f72a7
Revises: 8a3e5c71d2f4
Create Date: 2027-02-17 10:00:00.000000

status.longUploadsStatus de la chaîne (allowed, eligible ou disallowed), relu à chaque relevé. NULL : pas encore relevé.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '746e907f72a7'
down_revision: Union[str, None] = '8a3e5c71d2f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('youtube_accounts', sa.Column('long_uploads', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('youtube_accounts', 'long_uploads')
