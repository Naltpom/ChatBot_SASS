"""Administration : user stories en tickets (historique, commentaires, médias)

Revision ID: c1a0de5e5531
Revises: c1a0de5e5529
Create Date: 2027-01-12 10:00:00.000000

/admin/user-stories devient un tableau de tickets que la routine Claude fait avancer avec le jeton de service
(docs/CM_ROUTINES.md « User stories (routine) ») :
- cm_user_story_events : historique de chaque changement (création, état, priorité, champ, commentaire, média,
  suppression), personne ou jeton de service. `story_id` passe à NULL quand la story est supprimée, `story_ref`
  garde son numéro (l'historique d'une story supprimée reste lisible, dernier événement « deleted »).
- cm_user_story_comments : commentaires Markdown.
- cm_user_story_media : fichiers joints (sous CM_MEDIA_DIR/user_stories/, privés).
Aucune donnée existante n'est modifiée.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5531'
down_revision: Union[str, None] = 'c1a0de5e5529'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def user_fk(name: str) -> sa.Column:
    """Colonne vers users.id, vidée si la personne disparaît."""
    return sa.Column(name, sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)


def upgrade() -> None:
    op.create_table(
        'cm_user_story_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('story_id', sa.Integer(), sa.ForeignKey('cm_user_stories.id', ondelete='SET NULL'), nullable=True),
        sa.Column('story_ref', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('field', sa.String(length=40), nullable=True),
        sa.Column('old_value', sa.Text(), nullable=True),
        sa.Column('new_value', sa.Text(), nullable=True),
        user_fk('actor_user_id'),
        sa.Column('actor_kind', sa.String(length=10), nullable=False),
        sa.Column('actor_client', sa.String(length=48), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_user_story_events_created_at', 'cm_user_story_events', ['created_at'])
    op.create_index('ix_cm_user_story_events_story', 'cm_user_story_events', ['story_id', 'created_at'])
    op.create_index('ix_cm_user_story_events_ref', 'cm_user_story_events', ['story_ref', 'created_at'])

    op.create_table(
        'cm_user_story_comments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('story_id', sa.Integer(), sa.ForeignKey('cm_user_stories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        user_fk('author_user_id'),
        sa.Column('author_kind', sa.String(length=10), nullable=False),
        sa.Column('author_client', sa.String(length=48), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('edited_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_cm_user_story_comments_story', 'cm_user_story_comments', ['story_id', 'created_at'])

    op.create_table(
        'cm_user_story_media',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('story_id', sa.Integer(), sa.ForeignKey('cm_user_stories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('comment_id', sa.Integer(), sa.ForeignKey('cm_user_story_comments.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('content_type', sa.String(length=100), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('storage_key', sa.String(length=255), nullable=False),
        sa.Column('caption', sa.String(length=500), nullable=True),
        user_fk('uploaded_by_user_id'),
        sa.Column('uploaded_kind', sa.String(length=10), nullable=False),
        sa.Column('uploaded_client', sa.String(length=48), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_user_story_media_story', 'cm_user_story_media', ['story_id', 'created_at'])


def downgrade() -> None:
    op.drop_index('ix_cm_user_story_media_story', table_name='cm_user_story_media')
    op.drop_table('cm_user_story_media')
    op.drop_index('ix_cm_user_story_comments_story', table_name='cm_user_story_comments')
    op.drop_table('cm_user_story_comments')
    op.drop_index('ix_cm_user_story_events_ref', table_name='cm_user_story_events')
    op.drop_index('ix_cm_user_story_events_story', table_name='cm_user_story_events')
    op.drop_index('ix_cm_user_story_events_created_at', table_name='cm_user_story_events')
    op.drop_table('cm_user_story_events')
