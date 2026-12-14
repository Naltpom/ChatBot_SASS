"""content : origine du téléchargement d'une publication depuis une URL (chain : étape Chain ; direct : POST /posts)

Revision ID: 8293dac01428
Revises: 04299ed8924a
Create Date: 2027-02-16 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '8293dac01428'
down_revision: Union[str, None] = '04299ed8924a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_post_downloads',
                  sa.Column('origin', sa.String(length=10), nullable=False, server_default='chain'))
    op.create_check_constraint('ck_cm_post_downloads_origin', 'cm_post_downloads', "origin IN ('chain','direct')")


def downgrade() -> None:
    op.drop_constraint('ck_cm_post_downloads_origin', 'cm_post_downloads', type_='check')
    op.drop_column('cm_post_downloads', 'origin')
