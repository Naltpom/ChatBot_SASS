"""Administration : carnet des user stories (fonctionnalités imaginées, pas encore faites)

Revision ID: c1a0de5e5512
Revises: c1a0de5e5511
Create Date: 2026-12-25 10:00:00.000000

- cm_user_stories : titre, récit, détails (Markdown), domaine, état, priorité (/admin/user-stories).
- Première story posée par la migration : couverture TikTok importée (image ajoutée en dernière image de la vidéo).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5512'
down_revision: Union[str, None] = 'c1a0de5e5511'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TIKTOK_TITLE = "TikTok : importer sa propre image de couverture"
TIKTOK_STORY = (
    "En tant que personne qui publie sur TikTok, je veux pouvoir importer une image de ma galerie comme couverture "
    "de ma vidéo (ou choisir une image de la vidéo, comme aujourd’hui), afin d’avoir la couverture que je veux sans "
    "repasser par l’app TikTok."
)
TIKTOK_DETAILS = """## Contexte
L’API TikTok (Content Posting API, publication directe) n’accepte **pas** d’image de couverture : seulement
`video_cover_timestamp_ms`, l’image de la vidéo à prendre, en millisecondes (vérifié dans la doc TikTok le
29 novembre 2026). L’import depuis la galerie n’existe que dans l’app TikTok. Aujourd’hui on propose le choix d’une
image de la vidéo (timecode) : ça reste l’option par défaut.

## Solution envisagée
Dans le choix de la couverture TikTok, deux options :
- **Choisir une image dans la vidéo** (l’actuel, timecode).
- **Importer une image** : le serveur ajoute l’image à la **fin de la vidéo**, comme dernière image affichée
  **100 ms** (ffmpeg), puis envoie à TikTok `video_cover_timestamp_ms` = cette image exacte (viser le milieu du
  segment, ex. durée − 50 ms, car TikTok réencode la vidéo).

## À prévoir
- Recadrer l’image au format de la vidéo (9:16, en général 1080×1920) ; mêmes fps / codec pour la concaténation.
- La vidéo tourne en boucle : l’image se voit une fraction de seconde à chaque fin (d’où la fin plutôt que le début).
- Réencodage côté serveur : temps de calcul et stockage de la vidéo modifiée.
- Le dire dans l’interface : si le résultat ne convient pas, la couverture peut toujours être changée après coup
  dans l’app TikTok.
"""


def upgrade() -> None:
    # Idempotente : une base déjà posée par create_all (tests, dev) ne casse pas la montée.
    if 'cm_user_stories' not in set(sa.inspect(op.get_bind()).get_table_names()):
        op.create_table(
            'cm_user_stories',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('title', sa.String(200), nullable=False),
            sa.Column('story', sa.Text(), nullable=False),
            sa.Column('details', sa.Text(), nullable=True),
            sa.Column('area', sa.String(40), nullable=True),
            sa.Column('status', sa.String(12), nullable=False, server_default='idea'),
            sa.Column('priority', sa.String(8), nullable=False, server_default='medium'),
            sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
        )
    op.get_bind().execute(
        sa.text("INSERT INTO cm_user_stories (title, story, details, area, status, priority, created_at, updated_at) "
                "SELECT CAST(:title AS VARCHAR(200)), CAST(:story AS TEXT), CAST(:details AS TEXT), 'tiktok', 'idea', 'medium', now() AT TIME ZONE 'utc', now() AT TIME ZONE 'utc' "
                "WHERE NOT EXISTS (SELECT 1 FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200)))"),
        {"title": TIKTOK_TITLE, "story": TIKTOK_STORY, "details": TIKTOK_DETAILS},
    )


def downgrade() -> None:
    op.drop_table('cm_user_stories')
