"""cm : l'émission de podcast est un compte de la plateforme « podcast », l'épisode se lie à sa cible

Revision ID: c1a0de5e5544
Revises: c1a0de5e5542
Create Date: 2027-01-24 10:00:00.000000

- cm_podcast_shows.revoked_at, needs_reconnect : colonnes lues par le code commun des comptes (déconnexion, état).
- cm_podcast_episodes.target_id : cible de publication (cm_targets) qui a créé l'épisode ; un épisode au plus par
  cible (index unique partiel), NULL pour un épisode sans publication.
- cm_mobile_devices.platforms : plateformes annoncées par l'app (X-Chapote-Platforms) ; NULL pour les téléphones déjà
  enregistrés, qui ne reçoivent alors aucune notification d'une plateforme qu'ils ne connaissent pas (podcast).
Aucune donnée existante n'est modifiée : adresses des flux et des fichiers, guid et écoutes restent les mêmes.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5544'
down_revision: Union[str, None] = 'c1a0de5e5542'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_podcast_shows', sa.Column('revoked_at', sa.DateTime(), nullable=True))
    op.add_column('cm_podcast_shows', sa.Column('needs_reconnect', sa.Boolean(), nullable=False,
                                                server_default=sa.text('false')))
    op.add_column('cm_podcast_episodes', sa.Column('target_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_cm_podcast_episodes_target_id', 'cm_podcast_episodes', 'cm_targets',
                          ['target_id'], ['id'], ondelete='SET NULL')
    op.create_index('uq_cm_podcast_episodes_target', 'cm_podcast_episodes', ['target_id'], unique=True,
                    postgresql_where=sa.text('target_id IS NOT NULL'))
    op.add_column('cm_mobile_devices', sa.Column('platforms', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('cm_mobile_devices', 'platforms')
    op.drop_index('uq_cm_podcast_episodes_target', table_name='cm_podcast_episodes')
    op.drop_constraint('fk_cm_podcast_episodes_target_id', 'cm_podcast_episodes', type_='foreignkey')
    op.drop_column('cm_podcast_episodes', 'target_id')
    op.drop_column('cm_podcast_shows', 'needs_reconnect')
    op.drop_column('cm_podcast_shows', 'revoked_at')
