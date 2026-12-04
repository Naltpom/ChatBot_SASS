"""cm : podcasts par flux RSS (émissions, épisodes, écoutes, sels du jour ; user story 57)

Revision ID: c1a0de5e5541
Revises: c1a0de5e5540
Create Date: 2027-01-22 10:00:00.000000

- cm_podcast_shows : une émission par flux RSS (/podcast/<slug>.xml), rangée dans un tiroir (personne XOR organisation).
- cm_podcast_episodes : épisodes (audio gardé sur le serveur, guid unique jamais réutilisé, date de publication).
- cm_podcast_downloads : écoutes comptées (empreinte IP + navigateur salée, vidée au bout de 48 h).
- cm_podcast_salts : un sel aléatoire par jour, effacé au bout de 2 jours.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5541'
down_revision: Union[str, None] = 'c1a0de5e5540'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_podcast_shows',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('slug', sa.String(length=60), nullable=False),
        sa.Column('guid', sa.String(length=36), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('subtitle', sa.String(length=255), nullable=True),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('author', sa.String(length=255), nullable=False),
        sa.Column('owner_name', sa.String(length=255), nullable=True),
        sa.Column('owner_email', sa.String(length=255), nullable=False),
        sa.Column('language', sa.String(length=16), nullable=False),
        sa.Column('categories', sa.JSON(), nullable=False),
        sa.Column('explicit', sa.Boolean(), nullable=False),
        sa.Column('show_type', sa.String(length=10), nullable=False),
        sa.Column('website', sa.String(length=500), nullable=True),
        sa.Column('copyright', sa.String(length=255), nullable=True),
        sa.Column('locked', sa.Boolean(), nullable=False),
        sa.Column('image_path', sa.String(length=500), nullable=True),
        sa.Column('image_mime', sa.String(length=20), nullable=True),
        sa.Column('image_size', sa.Integer(), nullable=True),
        sa.Column('image_at', sa.DateTime(), nullable=True),
        sa.Column('listings', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('(owner_user_id IS NULL) <> (organization_id IS NULL)', name='ck_cm_podcast_shows_owner_xor_org'),
    )
    op.create_index('ix_cm_podcast_shows_organization_id', 'cm_podcast_shows', ['organization_id'])
    op.create_index('ix_cm_podcast_shows_owner_user_id', 'cm_podcast_shows', ['owner_user_id'])
    op.create_index('uq_cm_podcast_shows_slug', 'cm_podcast_shows', ['slug'], unique=True)

    op.create_table(
        'cm_podcast_episodes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('show_id', sa.Integer(), sa.ForeignKey('cm_podcast_shows.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('guid', sa.String(length=64), nullable=False),
        sa.Column('ref', sa.String(length=200), nullable=True),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('description_html', sa.Text(), nullable=True),
        sa.Column('publish_at', sa.DateTime(), nullable=True),
        sa.Column('episode_number', sa.Integer(), nullable=True),
        sa.Column('season_number', sa.Integer(), nullable=True),
        sa.Column('episode_type', sa.String(length=8), nullable=False),
        sa.Column('explicit', sa.Boolean(), nullable=True),
        sa.Column('audio_state', sa.String(length=12), nullable=False),
        sa.Column('audio_error', sa.Text(), nullable=True),
        sa.Column('audio_path', sa.String(length=500), nullable=True),
        sa.Column('audio_mime', sa.String(length=40), nullable=True),
        sa.Column('audio_size', sa.BigInteger(), nullable=True),
        sa.Column('duration_sec', sa.Float(), nullable=True),
        sa.Column('source', sa.JSON(), nullable=True),
        sa.Column('upload_path', sa.String(length=500), nullable=True),
        sa.Column('upload_size', sa.BigInteger(), nullable=True),
        sa.Column('received_bytes', sa.BigInteger(), nullable=False),
        sa.Column('image_path', sa.String(length=500), nullable=True),
        sa.Column('image_mime', sa.String(length=20), nullable=True),
        sa.Column('image_at', sa.DateTime(), nullable=True),
        sa.Column('transcript_path', sa.String(length=500), nullable=True),
        sa.Column('transcript_mime', sa.String(length=40), nullable=True),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_podcast_episodes_show_id', 'cm_podcast_episodes', ['show_id'])
    op.create_index('ix_cm_podcast_episodes_ref', 'cm_podcast_episodes', ['ref'])
    op.create_index('uq_cm_podcast_episodes_guid', 'cm_podcast_episodes', ['guid'], unique=True)
    op.create_index('ix_cm_podcast_episodes_show_publish', 'cm_podcast_episodes', ['show_id', 'publish_at'])

    op.create_table(
        'cm_podcast_downloads',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('episode_id', sa.Integer(), sa.ForeignKey('cm_podcast_episodes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('show_id', sa.Integer(), sa.ForeignKey('cm_podcast_shows.id', ondelete='CASCADE'), nullable=False),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('visitor', sa.String(length=64), nullable=True),
        sa.Column('client', sa.String(length=24), nullable=True),
    )
    op.create_index('ix_cm_podcast_downloads_seen', 'cm_podcast_downloads', ['episode_id', 'visitor', 'at'])
    op.create_index('ix_cm_podcast_downloads_show_day', 'cm_podcast_downloads', ['show_id', 'day'])

    op.create_table(
        'cm_podcast_salts',
        sa.Column('day', sa.Date(), primary_key=True),
        sa.Column('salt', sa.String(length=64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('cm_podcast_salts')
    op.drop_index('ix_cm_podcast_downloads_show_day', table_name='cm_podcast_downloads')
    op.drop_index('ix_cm_podcast_downloads_seen', table_name='cm_podcast_downloads')
    op.drop_table('cm_podcast_downloads')
    op.drop_index('ix_cm_podcast_episodes_show_publish', table_name='cm_podcast_episodes')
    op.drop_index('uq_cm_podcast_episodes_guid', table_name='cm_podcast_episodes')
    op.drop_index('ix_cm_podcast_episodes_ref', table_name='cm_podcast_episodes')
    op.drop_index('ix_cm_podcast_episodes_show_id', table_name='cm_podcast_episodes')
    op.drop_table('cm_podcast_episodes')
    op.drop_index('uq_cm_podcast_shows_slug', table_name='cm_podcast_shows')
    op.drop_index('ix_cm_podcast_shows_owner_user_id', table_name='cm_podcast_shows')
    op.drop_index('ix_cm_podcast_shows_organization_id', table_name='cm_podcast_shows')
    op.drop_table('cm_podcast_shows')
