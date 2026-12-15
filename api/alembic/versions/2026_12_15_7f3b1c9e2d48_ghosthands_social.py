"""ghost hands : réseau social de l'app (profils, commentaires, signalements, blocages, amis, messages,
morceau du jour)

Revision ID: 7f3b1c9e2d48
Revises: e2b7d4c9a151
Create Date: 2026-12-15 12:56:07.446484

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '7f3b1c9e2d48'
down_revision: Union[str, None] = 'e2b7d4c9a151'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('gh_settings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('daily_auto', sa.Boolean(), nullable=False),
    sa.Column('daily_hour', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('gh_blocks',
    sa.Column('blocker_id', sa.Integer(), nullable=False),
    sa.Column('blocked_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['blocked_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['blocker_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('blocker_id', 'blocked_id')
    )
    op.create_index(op.f('ix_gh_blocks_blocked_id'), 'gh_blocks', ['blocked_id'], unique=False)
    op.create_table('gh_friendships',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('low_id', sa.Integer(), nullable=False),
    sa.Column('high_id', sa.Integer(), nullable=False),
    sa.Column('requester_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('accepted_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['high_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['low_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requester_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('low_id', 'high_id', name='uq_gh_friendship')
    )
    op.create_index(op.f('ix_gh_friendships_high_id'), 'gh_friendships', ['high_id'], unique=False)
    op.create_index(op.f('ix_gh_friendships_low_id'), 'gh_friendships', ['low_id'], unique=False)
    op.create_table('gh_reports',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('reporter_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('target_id', sa.Integer(), nullable=False),
    sa.Column('reason', sa.String(length=300), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('resolved_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['reporter_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('reporter_id', 'kind', 'target_id', name='uq_gh_report')
    )
    op.create_index(op.f('ix_gh_reports_status'), 'gh_reports', ['status'], unique=False)
    op.create_table('gh_threads',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('low_id', sa.Integer(), nullable=False),
    sa.Column('high_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('requested_by', sa.Integer(), nullable=True),
    sa.Column('low_read_at', sa.DateTime(), nullable=True),
    sa.Column('high_read_at', sa.DateTime(), nullable=True),
    sa.Column('last_message_at', sa.DateTime(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['high_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['low_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requested_by'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('low_id', 'high_id', name='uq_gh_thread')
    )
    op.create_index(op.f('ix_gh_threads_high_id'), 'gh_threads', ['high_id'], unique=False)
    op.create_index(op.f('ix_gh_threads_last_message_at'), 'gh_threads', ['last_message_at'], unique=False)
    op.create_index(op.f('ix_gh_threads_low_id'), 'gh_threads', ['low_id'], unique=False)
    op.create_table('gh_comments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('submission_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('body', sa.String(length=500), nullable=False),
    sa.Column('hidden_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['submission_id'], ['music_composition_submissions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_gh_comments_submission_id'), 'gh_comments', ['submission_id'], unique=False)
    op.create_index(op.f('ix_gh_comments_user_id'), 'gh_comments', ['user_id'], unique=False)
    op.create_table('gh_daily_picks',
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('submission_id', sa.Integer(), nullable=False),
    sa.Column('piece_slug', sa.String(length=160), nullable=True),
    sa.Column('auto', sa.Boolean(), nullable=False),
    sa.Column('videos', sa.JSON(), nullable=False),
    sa.Column('picked_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['submission_id'], ['music_composition_submissions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('day'),
    sa.UniqueConstraint('piece_slug'),
    sa.UniqueConstraint('submission_id')
    )
    op.create_table('gh_messages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('thread_id', sa.Integer(), nullable=False),
    sa.Column('sender_id', sa.Integer(), nullable=False),
    sa.Column('body', sa.String(length=1000), nullable=False),
    sa.Column('submission_id', sa.Integer(), nullable=True),
    sa.Column('hidden_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['sender_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['submission_id'], ['music_composition_submissions.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['thread_id'], ['gh_threads.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_gh_messages_thread_id'), 'gh_messages', ['thread_id'], unique=False)
    op.create_table('gh_post_pieces',
    sa.Column('submission_id', sa.Integer(), nullable=False),
    sa.Column('piece_slug', sa.String(length=160), nullable=False),
    sa.ForeignKeyConstraint(['submission_id'], ['music_composition_submissions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('submission_id')
    )
    op.create_index(op.f('ix_gh_post_pieces_piece_slug'), 'gh_post_pieces', ['piece_slug'], unique=False)
    op.create_table('gh_profiles',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('handle', sa.String(length=24), nullable=False),
    sa.Column('display_name', sa.String(length=40), nullable=False),
    sa.Column('bio', sa.String(length=160), nullable=False),
    sa.Column('allow_requests', sa.Boolean(), nullable=False),
    sa.Column('free_submission_id', sa.Integer(), nullable=True),
    sa.Column('hidden_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['free_submission_id'], ['music_composition_submissions.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id'),
    sa.UniqueConstraint('handle')
    )


def downgrade() -> None:
    for table in ("gh_profiles", "gh_post_pieces", "gh_messages", "gh_daily_picks", "gh_comments", "gh_threads",
                  "gh_reports", "gh_friendships", "gh_blocks", "gh_settings"):
        op.drop_table(table)
