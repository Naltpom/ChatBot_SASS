"""cm : références des publications (cm_ref_keys, cm_ref_values), mots-clés (match, flags, per_post, scope_key),
« Traité MCP » des commentaires (cm_comments.agent_*)

Revision ID: c1a0de5e5532
Revises: c1a0de5e5531
Create Date: 2027-01-13 10:00:00.000000

- cm_comments : agent_processed_at / agent_processed_by / agent_action / agent_note (« Traité MCP », séparé du statut
  « Traité interface ») + index partiel des commentaires pas encore traités par un agent ; reprise : les commentaires
  déjà traités (statut autre que « new ») sont notés « Traité MCP » (by = migration, action déduite du statut).
- cm_keyword_rules : match (word | exact), flags (étiquettes qui déclenchent la règle), per_post.
- cm_keyword_sends : scope_key ('' = une fois par personne ; id du média pour une règle par publication) ; l'index
  unique « une fois par personne » devient « une fois par personne et par portée » (les lignes existantes gardent '').
- cm_ref_keys / cm_ref_values : références d'un tiroir et leurs valeurs par publication ou par média.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5532'
down_revision: Union[str, None] = 'c1a0de5e5531'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cm_comments', sa.Column('agent_processed_at', sa.DateTime(), nullable=True))
    op.add_column('cm_comments', sa.Column('agent_processed_by', sa.String(length=48), nullable=True))
    op.add_column('cm_comments', sa.Column('agent_action', sa.String(length=16), nullable=True))
    op.add_column('cm_comments', sa.Column('agent_note', sa.String(length=200), nullable=True))
    # Reprise : un commentaire déjà traité avant ce changement (statut autre que « new » : réponse, masquage, « Lu »,
    # contacté, par la routine avec le jeton ou par une personne) ne revient pas dans agent=todo au premier passage.
    op.execute(sa.text(
        "UPDATE cm_comments SET agent_processed_at = updated_at, agent_processed_by = 'migration', agent_action = "
        "CASE WHEN status = 'replied' THEN 'replied' WHEN status = 'hidden' THEN 'hidden' "
        "WHEN private_replied_at IS NOT NULL THEN 'private_replied' ELSE 'skipped' END "
        "WHERE status <> 'new'"))
    op.create_index('ix_cm_comments_agent_todo', 'cm_comments', ['platform', 'account_id', 'published_at'],
                    postgresql_where=sa.text('agent_processed_at IS NULL'))

    op.add_column('cm_keyword_rules', sa.Column('match', sa.String(length=8), nullable=False, server_default='word'))
    op.add_column('cm_keyword_rules', sa.Column('flags', sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
    op.add_column('cm_keyword_rules', sa.Column('per_post', sa.Boolean(), nullable=False, server_default=sa.text('false')))

    op.add_column('cm_keyword_sends', sa.Column('scope_key', sa.String(length=100), nullable=False, server_default=''))
    op.drop_index('uq_cm_keyword_sends_person', table_name='cm_keyword_sends')
    op.create_index('uq_cm_keyword_sends_person_scope', 'cm_keyword_sends',
                    ['rule_id', 'platform', 'account_id', 'author_key', 'scope_key'], unique=True)

    op.create_table(
        'cm_ref_keys',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('organization_id', sa.Integer(), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('owner_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('key', sa.String(length=40), nullable=False),
        sa.Column('label', sa.String(length=80), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("(owner_user_id IS NULL) <> (organization_id IS NULL)", name='ck_cm_ref_keys_owner_xor_org'),
    )
    op.create_index('ix_cm_ref_keys_organization_id', 'cm_ref_keys', ['organization_id'])
    op.create_index('ix_cm_ref_keys_owner_user_id', 'cm_ref_keys', ['owner_user_id'])
    op.create_index('uq_cm_ref_keys_org_key', 'cm_ref_keys', ['organization_id', 'key'], unique=True,
                    postgresql_where=sa.text('organization_id IS NOT NULL'))
    op.create_index('uq_cm_ref_keys_owner_key', 'cm_ref_keys', ['owner_user_id', 'key'], unique=True,
                    postgresql_where=sa.text('owner_user_id IS NOT NULL'))

    op.create_table(
        'cm_ref_values',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('key_id', sa.Integer(), sa.ForeignKey('cm_ref_keys.id', ondelete='CASCADE'), nullable=False),
        sa.Column('post_id', sa.Integer(), sa.ForeignKey('cm_posts.id', ondelete='CASCADE'), nullable=True),
        sa.Column('platform', sa.String(length=20), nullable=True),
        sa.Column('account_id', sa.Integer(), nullable=True),
        sa.Column('media_id', sa.String(length=100), nullable=True),
        sa.Column('value', sa.Text(), nullable=False),
        sa.Column('set_by', sa.String(length=48), nullable=True),
        sa.Column('updated_by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("(post_id IS NOT NULL) <> (media_id IS NOT NULL)", name='ck_cm_ref_values_target'),
    )
    op.create_index('uq_cm_ref_values_post', 'cm_ref_values', ['key_id', 'post_id'], unique=True,
                    postgresql_where=sa.text('post_id IS NOT NULL'))
    op.create_index('uq_cm_ref_values_media', 'cm_ref_values', ['key_id', 'platform', 'account_id', 'media_id'],
                    unique=True, postgresql_where=sa.text('media_id IS NOT NULL'))
    op.create_index('ix_cm_ref_values_post', 'cm_ref_values', ['post_id'])
    op.create_index('ix_cm_ref_values_media', 'cm_ref_values', ['platform', 'account_id', 'media_id'])


def downgrade() -> None:
    op.drop_index('ix_cm_ref_values_media', table_name='cm_ref_values')
    op.drop_index('ix_cm_ref_values_post', table_name='cm_ref_values')
    op.drop_index('uq_cm_ref_values_media', table_name='cm_ref_values')
    op.drop_index('uq_cm_ref_values_post', table_name='cm_ref_values')
    op.drop_table('cm_ref_values')
    op.drop_index('uq_cm_ref_keys_owner_key', table_name='cm_ref_keys')
    op.drop_index('uq_cm_ref_keys_org_key', table_name='cm_ref_keys')
    op.drop_index('ix_cm_ref_keys_owner_user_id', table_name='cm_ref_keys')
    op.drop_index('ix_cm_ref_keys_organization_id', table_name='cm_ref_keys')
    op.drop_table('cm_ref_keys')
    # Retour à « une fois par personne » : les envois par publication en double pour une même personne sont retirés
    # (le plus ancien reste) avant de recréer l'ancien index unique.
    op.execute(sa.text(
        "DELETE FROM cm_keyword_sends s USING cm_keyword_sends t WHERE s.rule_id = t.rule_id AND s.platform = t.platform "
        "AND s.account_id = t.account_id AND s.author_key = t.author_key AND s.id > t.id"))
    op.drop_index('uq_cm_keyword_sends_person_scope', table_name='cm_keyword_sends')
    op.create_index('uq_cm_keyword_sends_person', 'cm_keyword_sends', ['rule_id', 'platform', 'account_id', 'author_key'],
                    unique=True)
    op.drop_column('cm_keyword_sends', 'scope_key')
    op.drop_column('cm_keyword_rules', 'per_post')
    op.drop_column('cm_keyword_rules', 'flags')
    op.drop_column('cm_keyword_rules', 'match')
    op.drop_index('ix_cm_comments_agent_todo', table_name='cm_comments')
    op.drop_column('cm_comments', 'agent_note')
    op.drop_column('cm_comments', 'agent_action')
    op.drop_column('cm_comments', 'agent_processed_by')
    op.drop_column('cm_comments', 'agent_processed_at')
