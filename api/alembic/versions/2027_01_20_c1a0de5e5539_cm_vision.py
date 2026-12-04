"""cm : « Notre vision », feuille de route des réseaux à ajouter (cm_vision_entries, user story 62)

Revision ID: c1a0de5e5539
Revises: c1a0de5e5538
Create Date: 2027-01-20 10:00:00.000000

Une ligne par réseau, dans l'ordre de priorité (`position`), modifiable seulement depuis l'administration
(/admin/vision) et lue par tout le monde sur /vision (lignes `public` seulement, sans les champs internes : effort,
user story, note). Données de départ : docs/RESEAUX_FEUILLE_DE_ROUTE.md (04/12/2026). États choisis : « prévu » pour
les réseaux qui ont déjà leur user story (57 à 60), « idée » pour les autres ; les lignes « Hors de portée pour
l'instant » (Chine, plateformes pour adultes, Chaînes WhatsApp) sont « écarté » et masquées au public. Le Japon et
la musique (distribution des titres de ghost-hands) sont en note interne. La version publique de ces lignes est aussi
le contenu de repli de la page (shared/cm-core/vision.ts → VISION_DEPART ; tests/test_cm_vision.py vérifie qu'elles
sont identiques). Pas de nouvelle insertion si la table a déjà des lignes.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c1a0de5e5539'
down_revision: Union[str, None] = 'c1a0de5e5538'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _row(network, network_en, detail, detail_en, status, audience, audience_en, competitors, competitors_en,
         api_access, api_access_en, effort, story_ref=None, note=None, public=True) -> dict:
    return {"network": network, "network_en": network_en, "detail": detail, "detail_en": detail_en, "status": status,
            "audience": audience, "audience_en": audience_en, "competitors": competitors,
            "competitors_en": competitors_en, "api_access": api_access, "api_access_en": api_access_en,
            "effort": effort, "story_ref": story_ref, "note": note, "public": public}


SEED = [
    _row("Podcasts", "Podcasts",
         "Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube Music : un seul flux RSS pour tous",
         "Spotify, Apple Podcasts, Deezer, Amazon Music and YouTube Music: one RSS feed for all",
         "planned", "Spotify : environ 700 millions d’auditeurs", "Spotify: about 700 million listeners",
         "Repurpose.io seulement (par Libsyn ou Captivate)", "Only Repurpose.io (through Libsyn or Captivate)",
         "Aucun audit : un flux RSS hébergé par Chapote CM, inscrit une fois à la main sur chaque plateforme",
         "No review: an RSS feed hosted by Chapote CM, submitted once by hand to each platform",
         "faible", 57,
         "Musique, à part des podcasts : les pièces du domaine public de ghost-hands peuvent sortir en vrais titres sur "
         "Spotify, Deezer, Apple Music via un distributeur (RouteNote gratuit avec commission, DistroKid payant) : à "
         "décider à part, pas par cm."),
    _row("Pinterest", "Pinterest", None, None,
         "planned", "Environ 550 millions d’utilisateurs", "About 550 million users",
         "9 outils sur 11", "9 tools out of 11",
         "API v5 gratuite, application à faire valider par Pinterest", "Free API v5, app to be approved by Pinterest",
         "moyen", 58),
    _row("LinkedIn", "LinkedIn", "Pages et profils", "Pages and profiles",
         "idea", "Environ 1 milliard de membres", "About 1 billion members",
         "11 outils sur 11", "11 tools out of 11",
         "API gratuite, mais l’accès « Community Management » s’obtient sur dossier",
         "Free API, but “Community Management” access is granted on application",
         "moyen + attente", None, "User story à créer."),
    _row("X", "X", None, None,
         "idea", "Environ 550 millions d’utilisateurs", "About 550 million users",
         "9 outils sur 11, souvent en option payante", "9 tools out of 11, often as a paid add-on",
         "API payante dès qu’on publie", "Paid API as soon as you post",
         "moyen + coût", None, "User story à créer."),
    _row("Snapchat", "Snapchat", "Spotlight et Stories", "Spotlight and Stories",
         "idea", "Environ 900 millions d’utilisateurs", "About 900 million users",
         "Later, Vista Social et Repurpose.io", "Later, Vista Social and Repurpose.io",
         "API de publication réservée aux partenaires de Snap", "Publishing API reserved for Snap partners",
         "fort", None, "User story à créer."),
    _row("Telegram", "Telegram", "Chaînes", "Channels",
         "planned", "Environ 1 milliard d’utilisateurs", "About 1 billion users",
         "Publer", "Publer",
         "Bot API gratuite : le bot de Chapote CM devient administrateur de la chaîne",
         "Free Bot API: the Chapote CM bot becomes an admin of the channel",
         "faible", 60),
    _row("Discord", "Discord", "Salons d’annonces", "Announcement channels",
         "planned", "Environ 200 millions d’utilisateurs", "About 200 million users",
         "Aucun des 11 outils", "None of the 11 tools",
         "Webhook de salon collé par l’utilisateur, ou bot Chapote CM ajouté au serveur (OAuth2)",
         "Channel webhook pasted by the user, or a Chapote CM bot added to the server (OAuth2)",
         "faible", 60),
    _row("Google Business Profile", "Google Business Profile", "Fiche Google Maps", "Google Maps listing",
         "idea", "Commerces et lieux", "Shops and venues",
         "6 outils sur 11", "6 tools out of 11",
         "Accès à demander à Google", "Access to request from Google",
         "moyen", None, "User story à créer."),
    _row("Bluesky", "Bluesky", None, None,
         "planned", "Environ 40 millions d’utilisateurs", "About 40 million users",
         "6 outils sur 11", "6 tools out of 11",
         "Protocole AT ouvert et gratuit", "Open and free AT Protocol",
         "faible", 59),
    _row("Webhooks sortants", "Outgoing webhooks",
         "Zapier, Make, n8n, Slack… : pour relier tout le reste", "Zapier, Make, n8n, Slack…: to connect everything else",
         "idea", None, None,
         "Metricool, Buffer et Publer (par leur API)", "Metricool, Buffer and Publer (through their API)",
         "À construire par Chapote CM", "To be built by Chapote CM",
         "moyen", 41, "Chain Maker V2."),
    _row("Mastodon, Tumblr, WordPress, Substack Notes, LINE", "Mastodon, Tumblr, WordPress, Substack Notes, LINE",
         "LINE : compte officiel", "LINE: official account",
         "idea", "Plus petites audiences", "Smaller audiences",
         "1 à 2 outils chacun", "1 to 2 tools each",
         "API ouvertes (Substack : pas d’API publique)", "Open APIs (Substack: no public API)",
         "faible à moyen", None,
         "Plus tard. Japon : on y publie surtout sur YouTube, X, Instagram, TikTok et LINE ; Niconico n’a pas d’API de "
         "publication : LINE (compte officiel, messages) est le seul ajout possible."),
    # Hors de portée pour l'instant : écartés et masqués au public.
    _row("Chine", "China", "Douyin, Bilibili, Xiaohongshu, Kuaishou, WeChat Channels",
         "Douyin, Bilibili, Xiaohongshu, Kuaishou, WeChat Channels",
         "dropped", None, None, None, None,
         "Comptes et API réservés aux entités chinoises vérifiées (identité, téléphone chinois, souvent licence ICP)",
         "Accounts and APIs reserved for verified Chinese entities (ID, Chinese phone number, often an ICP licence)",
         "fort", None, "Hors de portée pour l’instant : seulement avec un partenaire local.", False),
    _row("Plateformes pour adultes", "Adult platforms", "OnlyFans, Fansly, MYM…", "OnlyFans, Fansly, MYM…",
         "dropped", None, None, None, None,
         "Aucune API de publication publique ; automatiser irait contre leurs conditions",
         "No public publishing API; automating would breach their terms",
         None, None,
         "Hors de portée : le domaine, les apps mobiles et les comptes Meta de cm seraient exposés. Seulement, un jour, "
         "sous une marque, un domaine et une société séparés.", False),
    _row("WhatsApp", "WhatsApp", "Chaînes", "Channels",
         "dropped", None, None, None, None,
         "Pas d’API pour les Chaînes ; l’API Business ne sert qu’aux messages un à un (payants, modèles validés)",
         "No API for Channels; the Business API only handles one-to-one messages (paid, approved templates)",
         None, None, "Hors de portée pour l’instant.", False),
]


def upgrade() -> None:
    op.create_table(
        'cm_vision_entries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('network', sa.String(120), nullable=False),
        sa.Column('network_en', sa.String(120), nullable=True),
        sa.Column('detail', sa.String(300), nullable=True),
        sa.Column('detail_en', sa.String(300), nullable=True),
        sa.Column('status', sa.String(12), nullable=False, server_default='idea'),
        sa.Column('audience', sa.String(200), nullable=True),
        sa.Column('audience_en', sa.String(200), nullable=True),
        sa.Column('competitors', sa.String(300), nullable=True),
        sa.Column('competitors_en', sa.String(300), nullable=True),
        sa.Column('api_access', sa.String(400), nullable=True),
        sa.Column('api_access_en', sa.String(400), nullable=True),
        sa.Column('effort', sa.String(80), nullable=True),
        sa.Column('story_ref', sa.Integer(), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('public', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_via', sa.String(10), nullable=True),
    )
    op.create_index('ix_cm_vision_entries_position', 'cm_vision_entries', ['position', 'id'])

    bind = op.get_bind()
    if bind.execute(sa.text("SELECT count(*) FROM cm_vision_entries")).scalar():
        return
    insert = sa.text(
        "INSERT INTO cm_vision_entries (position, network, network_en, detail, detail_en, status, audience, audience_en, "
        "competitors, competitors_en, api_access, api_access_en, effort, story_ref, note, public, created_at, updated_at) "
        "VALUES (:position, :network, :network_en, :detail, :detail_en, :status, :audience, :audience_en, "
        ":competitors, :competitors_en, :api_access, :api_access_en, :effort, :story_ref, :note, :public, "
        "now() AT TIME ZONE 'utc', now() AT TIME ZONE 'utc')")
    for i, row in enumerate(SEED, start=1):
        bind.execute(insert, {**row, "position": i})


def downgrade() -> None:
    op.drop_index('ix_cm_vision_entries_position', table_name='cm_vision_entries')
    op.drop_table('cm_vision_entries')
