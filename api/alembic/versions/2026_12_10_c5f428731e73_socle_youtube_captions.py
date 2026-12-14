"""socle : options de YouTube Studio et sous-titres des vidéos YouTube de cm

Revision ID: c5f428731e73
Revises: 4027eea15a9a
Create Date: 2027-02-20 10:00:00.000000

youtube_posts : réglages de YouTube Studio envoyés à YouTube (langue de l'audio, licence, intégration, statistiques
publiques, date d'enregistrement AAAA-MM-JJ, placement de produit payant) ; les lignes existantes prennent les
réglages par défaut de YouTube.
youtube_captions : un fichier de sous-titres par cible et par langue (chemin du fichier gardé par cm, id de la piste
chez YouTube, vidéo qui l'a reçue, état pending | sent | failed, message d'erreur).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c5f428731e73'
down_revision: Union[str, None] = '4027eea15a9a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('youtube_posts', sa.Column('default_audio_language', sa.String(), nullable=True))
    op.add_column('youtube_posts', sa.Column('license', sa.String(length=20), nullable=True))
    op.add_column('youtube_posts', sa.Column('embeddable', sa.Boolean(), nullable=False,
                                             server_default=sa.text('true')))
    op.add_column('youtube_posts', sa.Column('public_stats_viewable', sa.Boolean(), nullable=False,
                                             server_default=sa.text('true')))
    op.add_column('youtube_posts', sa.Column('recording_date', sa.String(length=10), nullable=True))
    op.add_column('youtube_posts', sa.Column('paid_product_placement', sa.Boolean(), nullable=False,
                                             server_default=sa.text('false')))
    op.create_table(
        'youtube_captions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('target_id', sa.Integer(), nullable=False),
        sa.Column('language', sa.String(length=20), nullable=False),
        sa.Column('name', sa.String(length=150), nullable=True),
        sa.Column('path', sa.String(), nullable=True),
        sa.Column('caption_id', sa.String(), nullable=True),
        sa.Column('video_id', sa.String(), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['target_id'], ['cm_targets.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('target_id', 'language', name='uq_youtube_captions_target_language'),
    )
    op.create_index('ix_youtube_captions_status', 'youtube_captions', ['status'])


def downgrade() -> None:
    op.drop_index('ix_youtube_captions_status', table_name='youtube_captions')
    op.drop_table('youtube_captions')
    op.drop_column('youtube_posts', 'paid_product_placement')
    op.drop_column('youtube_posts', 'recording_date')
    op.drop_column('youtube_posts', 'public_stats_viewable')
    op.drop_column('youtube_posts', 'embeddable')
    op.drop_column('youtube_posts', 'license')
    op.drop_column('youtube_posts', 'default_audio_language')
