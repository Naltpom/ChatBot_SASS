"""Administration : carnet des user stories rangé (02/12/2026)

Revision ID: c1a0de5e5527
Revises: c1a0de5e5526
Create Date: 2027-01-09 10:00:00.000000

État du carnet en production le 02/12/2026 (5 stories, toutes « Idée ») comparé au code :
- « Planning : supprimer un post déjà publié » → Faite (c1a0de5e5526 : « Supprimer » sur toute carte du planning,
  suppression chez Threads / Facebook / YouTube, définitive face à la routine). Son dernier critère (un post supprimé
  directement dans l'app de la plateforme quitte le planning tout seul) n'est pas fait : il devient une story à part.
- Les quatre autres ne sont pas faites (vérifié dans le code) : inchangées.
Par titre (les id diffèrent d'une base à l'autre) ; une story déjà déplacée à la main n'est pas touchée.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5527'
down_revision: Union[str, None] = 'c1a0de5e5526'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


DELETE_TITLE = 'Planning : supprimer un post déjà publié (sur la plateforme et dans le planning)'
DELETE_DONE = """

## Fait (02/12/2026)
- Menu de chaque carte du planning (« ⋯ » / clic droit sur le site, appui long dans l'app) : **Supprimer**, sur toute
  carte, passée ou à venir, même une vidéo publiée hors Chapote. Confirmation simple pour ce qui n'est pas parti ;
  pour ce qui est en ligne, « Supprimer la publication ? » qui dit plateforme par plateforme ce qui se passe.
- `DELETE /api/cm/targets/{id}/published` et `DELETE /api/cm/videos/{id}` (services/cm_remove.py) : supprimée chez
  Threads (`threads_delete`), Facebook (`pages_manage_posts`) et YouTube (si la chaîne a donné `youtube.force-ssl`) ;
  Instagram et TikTok : retirée du planning, message « supprimez-la dans l'app ».
- Définitif : la carte ne revient pas au relevé (`cm_removed_videos`) ; une cible retirée par une personne
  (`cm_targets.removed_at`) n'est plus recréée par la routine (POST /posts/{id}/targets la saute, `REMOVED`) et la
  référence de la publication reste prise (409 `duplicate_ref`). Bug du 01/12/2026 : TikTok supprimé à la main du
  post 280 (Vol du bourdon), recréé par la routine et publié.
- Reste (story à part) : un post supprimé directement dans l'app de la plateforme quitte le planning tout seul."""

NEW_STORY = {
    'title': "Planning : un post supprimé dans l'app de la plateforme disparaît aussi du planning",
    'story': ("En tant que community manager, je veux qu'une publication que j'ai supprimée directement dans "
              "Instagram, TikTok, YouTube, Threads ou Facebook disparaisse aussi de mon planning et de mes "
              "statistiques, sans devoir la supprimer une deuxième fois dans Chapote."),
    'details': """## Contexte
« Supprimer » du planning existe depuis le 02/12/2026 (story « Planning : supprimer un post déjà publié »). Mais une
carte relevée (`CmVideo`) n'est jamais retirée par la synchronisation : supprimée seulement dans l'app de la
plateforme, elle reste dans le planning avec ses derniers chiffres.

## Solution envisagée
- Synchronisation : un post absent de la liste renvoyée par la plateforme, sur la fenêtre relevée, est marqué
  supprimé après 2 passages (éviter les faux négatifs d'une API qui pagine ou rate une page).
- Le traiter comme « Supprimer » (carte effacée, pierre tombale `cm_removed_videos`, cible `removed_at`).

## Critère d'acceptation
- Un post supprimé dans l'app de la plateforme disparaît du planning au plus tard 2 synchronisations après.""",
    'area': 'planning', 'priority': 'medium', 'status': 'idea',
}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text(
        "UPDATE cm_user_stories SET status = 'done', details = COALESCE(details, '') || CAST(:done AS TEXT), "
        "updated_at = now() AT TIME ZONE 'utc' WHERE title = CAST(:title AS VARCHAR(200)) AND status = 'idea'"),
        {"title": DELETE_TITLE, "done": DELETE_DONE})
    bind.execute(sa.text(
        "INSERT INTO cm_user_stories (title, story, details, area, status, priority, created_at, updated_at) "
        "SELECT CAST(:title AS VARCHAR(200)), CAST(:story AS TEXT), CAST(:details AS TEXT), CAST(:area AS VARCHAR(40)), "
        "CAST(:status AS VARCHAR(12)), CAST(:priority AS VARCHAR(8)), now() AT TIME ZONE 'utc', now() AT TIME ZONE 'utc' "
        "WHERE NOT EXISTS (SELECT 1 FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200)))"), NEW_STORY)


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200))"),
                 {"title": NEW_STORY['title']})
    bind.execute(sa.text(
        "UPDATE cm_user_stories SET status = 'idea', details = replace(details, CAST(:done AS TEXT), '') "
        "WHERE title = CAST(:title AS VARCHAR(200))"), {"title": DELETE_TITLE, "done": DELETE_DONE})
