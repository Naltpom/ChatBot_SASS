"""Administration : user stories « en attente » (état `waiting`) + story « Partager le reel en story » en attente de Meta

Revision ID: c1a0de5e5520
Revises: c1a0de5e5519
Create Date: 2027-01-02 10:00:00.000000

- cm_user_stories.status accepte `waiting` (en attente d'un tiers) : rien à changer en base (String(12)).
- Story posée : publier automatiquement une story qui renvoie vers le reel (carte du post ou sticker lien), bloquée
  par l'API de Meta, avec la demande à envoyer à Meta.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5520'
down_revision: Union[str, None] = 'c1a0de5e5519'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TITLE = "Instagram : partager automatiquement le reel en story (en attente de Meta)"
STORY = (
    "En tant que créateur qui publie un reel avec Chapote CM, je veux qu’une story qui renvoie vers ce reel "
    "(la carte du post, ou au moins un sticker lien vers lui) parte automatiquement juste après, afin de ne plus "
    "avoir à la partager à la main dans l’app Instagram."
)
DETAILS = """## Pourquoi c’est bloqué
L’API officielle (Instagram API with Instagram Login, `POST /{ig-user-id}/media?media_type=STORIES`) n’accepte que
`image_url`, `video_url` et `user_tags` (mentions @). Doc Meta, « Story Limitations » : *« Publishing stickers (i.e.,
link, poll, location) is not supported; however mentioning users without a sticker is supported. »*

Vérifié le 30/11/2026 sur @kiwi.signal et @ghosthands.music (reel publié puis conteneurs story) :
- `video_url` = permalien du reel → ERROR ; `image_url` = permalien → « The image format is not supported » ;
  `video_url` = `media_url` du reel (CDN Instagram) → ERROR ;
- `link`, `link_sticker`, `stickers`, `reshared_media_id`, `story_feed_media` : acceptés… comme un paramètre bidon
  (`zzz_parametre_bidon`) : l’API ignore tout paramètre inconnu ; stories publiées sans lien ni carte.
- Seule la mention `user_tags` est cliquable (elle mène au profil, pas au reel).

Autres pistes écartées : API privée (instagrapi : sticker lien non affiché, mot de passe, risque de ban), Storrito
(automatise l’app Android avec les identifiants ; ses CGU §5.2(iii) interdisent les comptes « non opérés par
l’utilisateur », donc ceux de nos clients), robot Android (appareil à brancher, pas pour tous les utilisateurs).

## En attendant (fait ou à faire)
- Fait : notification « 📣 Story à faire · @compte » (réglage « Rappel : partager le reel en story ») → ouvre le reel
  dans Instagram → ✈️ → « Ajouter à votre story » (2 taps) ; bouton « Partager en story » sur la fiche de la publication.
- À faire : story automatique officielle juste après le reel : couverture du reel au centre + pastille « @compte »
  dessinée + mention `user_tags` posée dessus (cliquable vers le profil). Essai publié sur @kiwi.signal le 30/11/2026.

## Demande à Meta (à envoyer depuis l’app Meta : developers.facebook.com/support)
> **Subject: Feature request — Content Publishing API: share an own Reel/post to Story (or link sticker)**
>
> Our app (Chapote CM, a social media scheduler) publishes Reels for creators via the Instagram API with Instagram
> Login (`instagram_business_content_publish`). Right after publishing a Reel, our users systematically share it to
> their own Story with the native post sticker, which they currently have to do by hand.
>
> We’d like the Story container (`media_type=STORIES`) to accept either:
> 1. the ID of a media **owned by the same account** (e.g. `shared_media_id`), producing the native tappable post
>    sticker, or
> 2. a single **link sticker** URL limited to the account’s own Instagram permalinks.
>
> Both are restricted to the creator’s own content, so they add no spam risk beyond what users already do manually
> in the app. Today `/media?media_type=STORIES` only supports `image_url`, `video_url` and `user_tags` (“Publishing
> stickers is not supported”).
>
> Is this on the roadmap, or is there a partner program that grants it?

## Quand Meta l’ouvre
Une case « Partager en story après publication » sur la cible Instagram ; après `media_publish` du reel, conteneur
STORIES avec le nouveau paramètre (id du reel ou lien) ; la notification « Story à faire » devient inutile pour ces
comptes. Suivre aussi le programme Meta Business Partners (accès anticipé à certaines fonctions).
"""


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("INSERT INTO cm_user_stories (title, story, details, area, status, priority, created_at, updated_at) "
                "SELECT CAST(:title AS VARCHAR(200)), CAST(:story AS TEXT), CAST(:details AS TEXT), 'instagram', 'waiting', 'medium', now() AT TIME ZONE 'utc', now() AT TIME ZONE 'utc' "
                "WHERE NOT EXISTS (SELECT 1 FROM cm_user_stories WHERE title = CAST(:title AS VARCHAR(200)))"),
        {"title": TITLE, "story": STORY, "details": DETAILS},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM cm_user_stories WHERE title = :title"), {"title": TITLE})
    op.get_bind().execute(sa.text("UPDATE cm_user_stories SET status = 'planned' WHERE status = 'waiting'"))
