# Réseaux à ajouter à cm : feuille de route

Notée le 04/12/2026 (Nathan). Ordre = audience mondiale et attente des créateurs d'abord, puis facilité d'accès à l'API.
Audiences : ordres de grandeur publics, à revérifier avant de les afficher. Réseaux couverts par les 11 concurrents :
relevé Claude in Chrome du 04/12 (`docs/CONCURRENTS_FONCTIONS.md`). Aujourd'hui cm : Instagram, TikTok, YouTube, Threads, Facebook.

| rang | réseau | audience (ordre de grandeur) | chez les concurrents | accès API | effort | ticket |
|---|---|---|---|---|---|---|
| 1 | **Podcasts** : Spotify, Apple Podcasts, Deezer, Amazon Music, YouTube Music (un flux RSS pour tous) | Spotify ~700 M d'auditeurs | Repurpose.io seulement (Libsyn, Captivate) | aucun audit : flux RSS hébergé par cm, inscrit une fois à la main | faible | 57 (développé : branche du 04/12, à déployer ; docs/CM_ROUTINES.md §13) |
| 2 | **Pinterest** | ~550 M | 9 sur 11 | API v5 gratuite, app à faire valider | moyen | 58 |
| 3 | **LinkedIn** (pages et profils) | ~1 Md de membres | 11 sur 11 | profil personnel : produits en libre-service (« Share on LinkedIn », `w_member_social`) ; page d'entreprise : accès « Community Management » sur dossier | moyen + attente | 221 (profil personnel : développé, à déployer ; docs/PLATEFORMES.md « LinkedIn : configuration ») ; page d'entreprise : à créer |
| 4 | **X** | ~550 M | 9 sur 11, souvent en option payante | API payante dès qu'on publie | moyen + coût | à créer |
| 5 | **Snapchat** (Spotlight, Stories) | ~900 M | Later, Vista Social, Repurpose.io | API de publication réservée aux partenaires | fort | à créer |
| 6 | **Telegram** (chaînes) | ~1 Md | Publer | Bot API gratuite : le bot de cm admin de la chaîne | faible | 60 |
| 7 | **Discord** (salons d'annonces) | ~200 M | aucun | webhook de salon collé par l'utilisateur, ou un bot cm ajouté au serveur (OAuth2) | faible | 60 |
| 8 | **Google Business Profile** (fiche Maps) | commerces | 6 sur 11 | accès à demander à Google | moyen | à créer |
| 9 | **Bluesky** | ~40 M | 6 sur 11 | protocole AT ouvert, gratuit | faible | 59 |
| 10 | **Webhooks sortants** (Zapier, Make, n8n, Slack…) : couvre tout le reste | — | Metricool, Buffer, Publer (API) | à nous | moyen | 41 (Chain Maker V2) |
| 11 | Mastodon, Tumblr, WordPress, Substack Notes, LINE (compte officiel) | petits | 1 à 2 outils chacun | API ouvertes (Substack : non publique) | faible à moyen | plus tard |

## Hors de portée pour l'instant
- **Chine** (Douyin, Bilibili, Xiaohongshu, Kuaishou, WeChat Channels) : comptes et API réservés aux entités chinoises vérifiées (identité, téléphone chinois, souvent licence ICP). Seulement avec un partenaire local.
- **Japon** : on y publie surtout sur YouTube, X, Instagram, TikTok et LINE ; Niconico n'a pas d'API de publication. LINE (compte officiel, messages) est le seul ajout possible.
- **Plateformes pour adultes** (OnlyFans, Fansly, MYM…) : aucune API de publication publique ; automatiser contre leurs conditions. Et le domaine, les apps mobiles et les comptes Meta de cm seraient exposés. Seulement, un jour, sous une marque, un domaine et une société séparés.
- **WhatsApp** : pas d'API pour les Chaînes ; l'API Business ne sert qu'aux messages un à un (payants, modèles validés).

## Musique (à part des podcasts)
Les pièces du domaine public de ghost-hands peuvent sortir en vrais titres sur Spotify, Deezer, Apple Music via un distributeur
(RouteNote gratuit avec commission, DistroKid payant) : à décider à part, pas par cm.
