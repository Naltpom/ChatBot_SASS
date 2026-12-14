"""socle : plans (briques permises, limites) et plan de chaque personne

Revision ID: 3f2cda39e8f7
Revises: ce2217c6b365
Create Date: 2027-02-05 10:00:00.000000

Aucun plan créé ni attribué : sans plan, le droit d'une brique ne change pas.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = '3f2cda39e8f7'
down_revision: Union[str, None] = 'ce2217c6b365'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cm_plans',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('code', sa.String(length=40), nullable=False),
        sa.Column('label', sa.String(length=120), nullable=False),
        sa.Column('price_cents', sa.Integer(), nullable=True),
        sa.Column('features', sa.JSON(), nullable=False),
        sa.Column('limits', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('code', name='cm_plans_code_key'),
    )
    op.create_table(
        'cm_user_plans',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('plan_id', sa.Integer(), sa.ForeignKey('cm_plans.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('set_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_cm_user_plans_plan_id', 'cm_user_plans', ['plan_id'])


def downgrade() -> None:
    op.drop_index('ix_cm_user_plans_plan_id', table_name='cm_user_plans')
    op.drop_table('cm_user_plans')
    op.drop_table('cm_plans')
