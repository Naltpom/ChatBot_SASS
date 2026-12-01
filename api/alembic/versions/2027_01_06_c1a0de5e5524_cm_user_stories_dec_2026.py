"""Administration : trois user stories du 01/12/2026 dans le carnet (/admin/user-stories)

Revision ID: c1a0de5e5524
Revises: c1a0de5e5523
Create Date: 2027-01-06 10:00:00.000000

Posées par migration (comme la story TikTok de c1a0de5e5512) faute de navigateur pour les saisir dans l'administration :
supprimer un post déjà publié, archiver toute vidéo publiée même sans `ref`, logo d'une plateforme inconnue de l'app.
Une story dont le titre est déjà dans le carnet n'est pas recréée (ni modifiée).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5524'
down_revision: Union[str, None] = 'c1a0de5e5523'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


STORIES = [
    {'title': 'Planning : supprimer un post déjà publié (sur la plateforme et dans le planning)', 'story': "En tant que community manager, je veux supprimer depuis le planning un post déjà publié (test, erreur, doublon), pour qu'il disparaisse à la fois de la plateforme et de mon planning, sans aller dans chaque application.", 'details': "## Constat (01/12/2026)\n- Deux posts de test publiés sur Threads (« 👻 New video is out! ») restent dans le planning : aucune route ne permet\n  de les supprimer, ni sur Threads ni dans le CM.\n- `DELETE /posts/{id}` et `POST /targets/{id}/cancel` n'agissent que sur ce qui n'est pas parti (ou en échec).\n- Les cartes « vidéos relevées » (`CmVideo`) ne sont jamais retirées par la synchronisation, même si le post a été\n  supprimé sur la plateforme : supprimer dans l'app Threads ne suffit pas.\n- `threads_service.delete_media()` existe et le scope `threads_delete` est déjà demandé, mais rien ne l'appelle.\n\n## Solution proposée\n- Appui long sur une carte publiée → menu « Supprimer partout » (confirmation : « supprimé sur Threads, irréversible »).\n- `DELETE /api/cm/targets/{id}/published` (ou `/videos/{id}`) : suppression chez la plateforme quand l'API le permet\n  (Threads : `DELETE /{media-id}` ; Facebook Page : `DELETE /{video-id}` ; YouTube : `videos.delete` ;\n  Instagram et TikTok : pas d'API de suppression → retirer seulement du CM et afficher « à supprimer dans l'app »).\n- Puis suppression de la `CmVideo`, de ses commentaires et stats, cible passée à un statut final « DELETED »\n  (masquée du planning, gardée dans l'historique).\n- Synchronisation : un post absent de la liste renvoyée par la plateforme sur la fenêtre relevée est marqué supprimé\n  (après 2 passages pour éviter les faux négatifs).\n\n## Critères d'acceptation\n- Un post Threads de test supprimé depuis le CM disparaît de Threads et du planning.\n- Un post supprimé directement dans l'app de la plateforme disparaît du planning au plus tard 2 synchronisations après.\n- Instagram/TikTok : message clair « supprimez-le dans l'app », la carte quitte le planning.", 'area': 'planning', 'priority': 'high', 'status': 'idea'},
    {'title': 'Archive Drive : toute vidéo publiée est gardée, même sans référence', 'story': "En tant que community manager, je veux pouvoir retélécharger et retrouver la couverture de n'importe quelle vidéo publiée depuis le CM, même créée sans référence, pour ne jamais perdre un fichier.", 'details': "## Constat (01/12/2026)\n- Une vidéo créée par l'API sans `ref` (Bumblebee « ruche », post 277) n'est pas rangée dans le Drive\n  (`archive_state` seulement si `ref`) : après publication, `remove_media` efface vidéo et couverture →\n  « Téléchargement impossible (404) » dans l'app et plus de couverture.\n- Réparé à la main : `PATCH /posts/277` (ref) + `PUT /posts/277/video` (renvoi) + couverture.\n\n## Solution proposée\n- Archiver toute publication vidéo publiée : sans `ref`, en générer une (`<compte>/<date>-<id>`) ou ranger par titre/date.\n- Ne jamais effacer la vidéo du serveur tant qu'elle n'est pas archivée (au plus 7 jours, comme le renvoi).\n- Dans l'app : si la vidéo n'est plus là, proposer « Ouvrir dans le Drive » au lieu d'une erreur technique\n  (« Call to function FileSystem.downloadFileAsync… 404 »).", 'area': 'publication', 'priority': 'medium', 'status': 'idea'},
    {'title': 'App : logo de plateforme inconnue ≠ TikTok', 'story': "En tant qu'utilisateur de l'app, je veux voir le bon logo (Facebook, Threads) ou un logo neutre, pour ne pas croire qu'une publication est partie sur TikTok.", 'details': "## Constat (01/12/2026)\n- `PlatformLogo` dessine le logo TikTok pour une plateforme que l'app installée ne connaît pas : les publications\n  Facebook et Threads apparaissent avec le logo TikTok sur un téléphone qui n'a pas la dernière version\n  (Facebook ajouté au registre de l'app le 01/12/2026).\n\n## Solution proposée\n- Logo neutre (globe) + nom renvoyé par le serveur (`platform_label`) pour une plateforme inconnue.\n- Publier la mise à jour de l'app (registre des plateformes avec Facebook et Threads) dès la fin de la refonte.", 'area': 'app mobile', 'priority': 'low', 'status': 'idea'},
]


def upgrade() -> None:
    insert = sa.text(
        "INSERT INTO cm_user_stories (title, story, details, area, status, priority, created_at, updated_at) "
        "SELECT CAST(:title AS VARCHAR(200)), CAST(:story AS TEXT), CAST(:details AS TEXT), CAST(:area AS VARCHAR(40)), "
        "CAST(:status AS VARCHAR(12)), CAST(:priority AS VARCHAR(8)), now() AT TIME ZONE 'utc', now() AT TIME ZONE 'utc' "
        "WHERE NOT EXISTS (SELECT 1 FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200)))")
    for story in STORIES:
        op.get_bind().execute(insert, story)


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM cm_user_stories WHERE title IN :titles")
                          .bindparams(sa.bindparam("titles", expanding=True)),
                          {"titles": [s["title"] for s in STORIES]})
