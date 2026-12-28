"""gh_game_trials.level : un essai Difficile gratuit par jour en Tuiles, un autre en Glisse

Revision ID: c4a7e2f8d195
Revises: 3f8c1d6a2e94
"""
import sqlalchemy as sa
from alembic import op

revision = "c4a7e2f8d195"
down_revision = "3f8c1d6a2e94"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("gh_game_trials", sa.Column("level", sa.String(12), nullable=False, server_default="hard"))
    op.drop_constraint("gh_game_trials_pkey", "gh_game_trials", type_="primary")
    op.create_primary_key("gh_game_trials_pkey", "gh_game_trials", ["user_id", "day", "level"])


def downgrade() -> None:
    op.execute("DELETE FROM gh_game_trials WHERE level <> 'hard'")
    op.drop_constraint("gh_game_trials_pkey", "gh_game_trials", type_="primary")
    op.drop_column("gh_game_trials", "level")
    op.create_primary_key("gh_game_trials_pkey", "gh_game_trials", ["user_id", "day"])
