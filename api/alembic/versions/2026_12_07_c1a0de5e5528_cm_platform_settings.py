"""Administration → Diffusion : publication programmée par plateforme (TikTok coupé) + user story

Revision ID: c1a0de5e5528
Revises: c1a0de5e5527
Create Date: 2027-01-10 10:00:00.000000

Table `cm_platform_settings` (services/cm_diffusion.py) : une ligne par plateforme dont la case a été touchée ;
sans ligne, la publication programmée reste active. TikTok est décoché d'office (02/12/2026) : tant que l'app n'a
pas passé l'audit de TikTok, un compte public ne reçoit qu'un brouillon sans légende ; à l'heure prévue, la cible
passe donc « à publier à la main » et la personne est prévenue.

User story du carnet (/admin/user-stories) posée par migration (comme c1a0de5e5524), à l'état « en cours ».
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5528'
down_revision: Union[str, None] = 'c1a0de5e5527'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


STORY = {
    'title': 'Diffusion : publication programmée par plateforme (TikTok à la main)',
    'story': "En tant qu'administrateur de Chapote CM, je veux choisir pour chaque plateforme si les vidéos programmées "
             "partent toutes seules ou si la personne est prévenue à l'heure pour les publier elle-même, afin de ne "
             "plus envoyer de brouillons TikTok sans légende tant que l'application n'a pas passé l'audit de TikTok.",
    'details': "## Constat (02/12/2026)\n"
               "- Application TikTok pas encore auditée : TikTok refuse toute publication directe sur un compte public "
               "(`unaudited_client_can_only_post_to_private_accounts`), même en « moi uniquement ».\n"
               "- Le repli de cm envoie alors un brouillon dans la boîte TikTok, sans légende ni miniature, 5 au plus en "
               "attente par 24 h et par compte.\n\n"
               "## Solution\n"
               "- Administration → Diffusion : une case par plateforme, « publication programmée » (tous les "
               "utilisateurs), avec l'aperçu de la notification reçue dans chaque cas.\n"
               "- Case décochée : à l'heure prévue, rien n'est envoyé ; la cible passe « À publier à la main » (MANUAL), "
               "notification « C'est l'heure pour TikTok » qui ouvre la fiche (télécharger la vidéo et la miniature, "
               "copier les textes, « Publié dans l'app » avec le lien).\n"
               "- TikTok décoché d'office ; Instagram, YouTube, Threads et Facebook cochés.\n\n"
               "## Critères d'acceptation\n"
               "- Une vidéo TikTok programmée n'arrive plus en brouillon : notification à son heure, fiche prête.\n"
               "- « Publié dans l'app » la fait passer publiée (lien suivi pour les stats).\n"
               "- Recocher TikTok après l'audit rétablit la publication directe sans autre changement.",
    'area': 'publication', 'priority': 'high', 'status': 'in_progress',
}


def upgrade() -> None:
    op.create_table(
        'cm_platform_settings',
        sa.Column('platform', sa.String(length=20), primary_key=True),
        sa.Column('scheduled', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('updated_by', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text("(now() AT TIME ZONE 'utc')")),
    )
    op.get_bind().execute(sa.text(
        "INSERT INTO cm_platform_settings (platform, scheduled, updated_at) "
        "VALUES ('tiktok', false, now() AT TIME ZONE 'utc')"))
    op.get_bind().execute(sa.text(
        "INSERT INTO cm_user_stories (title, story, details, area, status, priority, created_at, updated_at) "
        "SELECT CAST(:title AS VARCHAR(200)), CAST(:story AS TEXT), CAST(:details AS TEXT), CAST(:area AS VARCHAR(40)), "
        "CAST(:status AS VARCHAR(12)), CAST(:priority AS VARCHAR(8)), now() AT TIME ZONE 'utc', now() AT TIME ZONE 'utc' "
        "WHERE NOT EXISTS (SELECT 1 FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200)))"), STORY)


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM cm_user_stories WHERE title = :title"), {"title": STORY['title']})
    op.drop_table('cm_platform_settings')
