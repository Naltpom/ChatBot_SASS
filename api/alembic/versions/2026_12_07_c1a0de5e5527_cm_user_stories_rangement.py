"""Administration : carnet des user stories rangé (02/12/2026)

Revision ID: c1a0de5e5527
Revises: c1a0de5e5526
Create Date: 2027-01-09 10:00:00.000000

État du carnet en production le 02/12/2026 (5 stories, toutes « Idée ») comparé au code :
- « Planning : supprimer un post déjà publié » → Faite pour le planning (c1a0de5e5526 : « Supprimer » sur toute carte,
  retrait du calendrier seulement, définitif face à la routine). Ce qui n'est pas fait devient deux stories à part :
  supprimer aussi chez la plateforme (décision du 02/12/2026 : « Supprimer » ne touche jamais aux plateformes), et
  un post supprimé directement dans l'app de la plateforme qui quitte le planning tout seul.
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
# Titre exact une fois faite : la partie « sur la plateforme » est la story PLATFORM_DELETE_STORY.
DELETE_TITLE_DONE = 'Planning : supprimer un post, même déjà publié, du planning'
DELETE_DONE = """

## Fait (02/12/2026)
- Menu de chaque carte du planning (« ⋯ » / clic droit sur le site, appui long dans l'app) : **Supprimer**, sur toute
  carte, passée ou à venir, même une vidéo publiée hors Chapote. Confirmation « Supprimer du planning ? » ; pour ce
  qui est en ligne, elle dit qu'elle quitte le planning et les statistiques mais reste en ligne sur chaque plateforme.
- `DELETE /api/cm/targets/{id}/published` et `DELETE /api/cm/videos/{id}` (services/cm_remove.py) : retirée du
  calendrier SEULEMENT. Décision du 02/12/2026 : « Supprimer » ne supprime rien chez les plateformes.
- Définitif : la carte ne revient pas au relevé (`cm_removed_videos`) ; une cible retirée par une personne
  (`cm_targets.removed_at`) n'est plus recréée par la routine (POST /posts/{id}/targets la saute, `REMOVED`) et la
  référence de la publication reste prise (409 `duplicate_ref`). Bug du 01/12/2026 : TikTok supprimé à la main du
  post 280 (Vol du bourdon), recréé par la routine et publié.
- Reste (stories à part) : « Supprimer aussi chez la plateforme » et « un post supprimé dans l'app de la plateforme
  quitte le planning tout seul »."""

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


PLATFORM_DELETE_STORY = {
    'title': 'Planning : supprimer aussi la publication chez la plateforme (option)',
    'story': ("En tant que community manager, je veux pouvoir, en plus de la retirer du planning, supprimer une "
              "publication directement sur Threads, Facebook ou YouTube depuis Chapote (test, erreur, doublon), "
              "pour ne pas aller dans chaque application."),
    'details': """## Contexte (02/12/2026)
« Supprimer » du planning retire la carte du calendrier SEULEMENT : la publication reste en ligne. C'est voulu, et
ça doit rester le comportement par défaut. Supprimer chez la plateforme serait une option à part, explicite.

## Ce que permettent les plateformes
| Plateforme | Suppression par API | Permission | Où on en est |
|---|---|---|---|
| Threads | `DELETE /{media-id}` | `threads_delete` | déjà demandée (`threads_service.SCOPES`), `delete_media()` existe |
| Pages Facebook | `DELETE /{object-id}` (vidéo, Reel, photo, post) | `pages_manage_posts` | déjà demandée (sert à publier) |
| YouTube | `videos.delete` | `youtube.force-ssl` | optionnelle (`YOUTUBE_EXTRA_SCOPES`), permission sensible : validation Google à prévoir |
| Instagram | pas d'API de suppression | — | à supprimer dans l'app |
| TikTok | pas d'API de suppression (Content Posting API) | — | à supprimer dans l'app |

À revérifier dans la doc de chaque plateforme (et la revue d'app Meta) au moment de le faire.

## Solution envisagée
- Dans la confirmation de « Supprimer » d'une carte en ligne : case à cocher « Supprimer aussi sur Threads /
  Facebook / YouTube » (décochée par défaut), seulement pour les comptes qui ont la permission ; message clair
  « irréversible ».
- Adaptateur par plateforme (`deletes_published`, `can_delete_published(acc)`, `delete_published(db, acc, id)`),
  appelé par `services/cm_remove.py` ; Instagram / TikTok : « supprimez-la dans l'app ».
- Un 404 de la plateforme (déjà supprimée) compte comme supprimée ; un refus (jeton expiré) n'empêche pas le retrait
  du planning, il le dit.

## Critères d'acceptation
- Sans la case cochée : rien ne change chez les plateformes (comportement actuel).
- Case cochée sur un post Threads de test : il disparaît de Threads et du planning.""",
    'area': 'planning', 'priority': 'low', 'status': 'idea',
}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text(
        "UPDATE cm_user_stories SET status = 'done', title = CAST(:new_title AS VARCHAR(200)), "
        "details = COALESCE(details, '') || CAST(:done AS TEXT), updated_at = now() AT TIME ZONE 'utc' "
        "WHERE title = CAST(:title AS VARCHAR(200)) AND status = 'idea'"),
        {"title": DELETE_TITLE, "new_title": DELETE_TITLE_DONE, "done": DELETE_DONE})
    bind.execute(sa.text(
        "INSERT INTO cm_user_stories (title, story, details, area, status, priority, created_at, updated_at) "
        "SELECT CAST(:title AS VARCHAR(200)), CAST(:story AS TEXT), CAST(:details AS TEXT), CAST(:area AS VARCHAR(40)), "
        "CAST(:status AS VARCHAR(12)), CAST(:priority AS VARCHAR(8)), now() AT TIME ZONE 'utc', now() AT TIME ZONE 'utc' "
        "WHERE NOT EXISTS (SELECT 1 FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200)))"), NEW_STORY)
    bind.execute(sa.text(
        "INSERT INTO cm_user_stories (title, story, details, area, status, priority, created_at, updated_at) "
        "SELECT CAST(:title AS VARCHAR(200)), CAST(:story AS TEXT), CAST(:details AS TEXT), CAST(:area AS VARCHAR(40)), "
        "CAST(:status AS VARCHAR(12)), CAST(:priority AS VARCHAR(8)), now() AT TIME ZONE 'utc', now() AT TIME ZONE 'utc' "
        "WHERE NOT EXISTS (SELECT 1 FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200)))"),
        PLATFORM_DELETE_STORY)


def downgrade() -> None:
    bind = op.get_bind()
    for story in (NEW_STORY, PLATFORM_DELETE_STORY):
        bind.execute(sa.text("DELETE FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200))"),
                     {"title": story['title']})
    bind.execute(sa.text(
        "UPDATE cm_user_stories SET status = 'idea', title = CAST(:title AS VARCHAR(200)), "
        "details = replace(details, CAST(:done AS TEXT), '') WHERE title = CAST(:new_title AS VARCHAR(200))"),
        {"title": DELETE_TITLE, "new_title": DELETE_TITLE_DONE, "done": DELETE_DONE})
