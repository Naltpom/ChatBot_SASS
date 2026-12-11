"""socle : envois directs des médias de cm dans le bucket

Revision ID: 872c7fbc5cab
Revises: 54aa448f7c3d
Create Date: 2027-02-24 10:00:00.000000

cm_media_uploads : un envoi multipart S3 fait par le client avec des liens présignés (identifiant de l'envoi chez S3,
clé imposée, taille annoncée, taille et nombre des parts, tiroir, publication, état pending | completed | aborted,
dernière demande de liens, fin).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '872c7fbc5cab'
down_revision: Union[str, None] = '54aa448f7c3d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_media_uploads',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('upload_id', sa.String(length=1024), nullable=False),
        sa.Column('key', sa.String(length=300), nullable=False, unique=True),
        sa.Column('organization_id', sa.Integer(), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), nullable=True),
        sa.Column('post_id', sa.Integer(), sa.ForeignKey('cm_posts.id', ondelete='SET NULL'), nullable=True),
        sa.Column('role', sa.String(length=16), nullable=False),
        sa.Column('mime', sa.String(length=100), nullable=True),
        sa.Column('bytes', sa.BigInteger(), nullable=False),
        sa.Column('part_size', sa.BigInteger(), nullable=False),
        sa.Column('part_count', sa.Integer(), nullable=False),
        sa.Column('state', sa.String(length=12), nullable=False, server_default='pending'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('active_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint('owner_user_id IS NULL OR organization_id IS NULL',
                           name='ck_cm_media_uploads_one_drawer_max'),
        sa.CheckConstraint("state IN ('pending', 'completed', 'aborted')", name='ck_cm_media_uploads_state'),
        sa.CheckConstraint('bytes > 0 AND part_size > 0 AND part_count > 0', name='ck_cm_media_uploads_sizes'),
    )
    op.create_index('ix_cm_media_uploads_post_id', 'cm_media_uploads', ['post_id'])
    op.create_index('ix_cm_media_uploads_state_active', 'cm_media_uploads', ['state', 'active_at'])


def downgrade() -> None:
    op.drop_index('ix_cm_media_uploads_state_active', table_name='cm_media_uploads')
    op.drop_index('ix_cm_media_uploads_post_id', table_name='cm_media_uploads')
    op.drop_table('cm_media_uploads')
