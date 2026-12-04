# cm face aux 11 outils de programmation, fonction par fonction

Relevé des pages publiques de Metricool, Buffer, Later, Hootsuite, Planable, Agorapulse, Swello, Iconosquare, Publer,
Vista Social et Repurpose.io, le **4 décembre 2026**, en lecture seule (aucune inscription, aucun essai). Détail case par case,
avec le lien de chaque preuve : artefact « Programmation réseaux sociaux : 11 outils »
(https://claude.ai/artifact/8TMQKW2skV4Vbp4bsT8oB3). Ce que cm sait faire : `docs/PLATEFORMES.md`.
Veille marketing et tarifs du 27/11 : `cm/src/promo/articles/22-concurrents.md`. Sert la page publique « Fonctionnalités »
et son comparatif (user story 51).

Règle de lecture : « inconnu » = pas de preuve publique, jamais « non ». Un concurrent peu documenté (Swello) n'est pas
forcément moins complet. Avant de publier un « eux non », revérifier la page (publicité comparative : objective, vérifiable,
datée).

## Où cm se démarque (preuve chez au plus 1 concurrent)

| fonction | cm | concurrents qui le prouvent |
|---|---|---|
| Archivage automatique de chaque vidéo publiée dans Google Drive | 🟢 | Repurpose.io seulement (Drive/Dropbox en destination) ; chez les autres, Drive sert à importer |
| Partage d'un post Threads en story Instagram | 🟢 | Publer seulement |
| Sondage Threads | ⚪ (droits OK, à coder) | **aucun** : premier à le faire |
| Réponse par mot-clé (commentaire → message privé) avec lien suivi par personne | 🟢 Instagram | Metricool (option Flows payante, sans suivi par personne), Vista Social (80 $/mois), Hootsuite (199 €/mois, mot-clé non précisé) |
| Commentaires Threads dans la boîte de réception | 🟢 | Buffer ; payant chez Hootsuite, Planable, Agorapulse, Swello, Iconosquare ; absent chez Metricool et Later |
| Statistiques Threads | 🟢 | Buffer ; payant chez Later, Hootsuite, Swello, Publer, Vista Social ; absent chez Agorapulse |
| Miniature TikTok choisie (couverture collée en fin de vidéo) | 🟢 | Metricool, Publer (image de la vidéo) ; payant chez Buffer, Later, Hootsuite |

## Où cm est en retard (la plupart des concurrents le font)

| fonction | cm | qui le fait | ticket |
|---|---|---|---|
| Photo, carrousel et story Instagram | ⚪ droits OK, pas codé | 8 à 9 outils sur 11 | 48 |
| Carrousel photo TikTok | 🟡 audit TikTok | Metricool (≤ 35), Buffer, Iconosquare, Publer, Repurpose.io ; payant chez Later, Vista Social | 48 |
| Story Facebook | ⚪ | Metricool, Buffer, Publer, Repurpose.io ; payant chez Hootsuite, Agorapulse | 48 |
| Fil Threads | ⚪ | Metricool (≤ 80 posts, gratuit), Buffer (≤ 25), Publer (payant) | 49 |
| Premier commentaire programmé | absent (la routine sait commenter, pas l'interface) | quasiment tous (souvent payant) | à créer |
| Lien en bio | absent | gratuit chez Buffer, Publer, Repurpose.io ; payant ailleurs | 52 |
| Assistant IA / MCP | codé, désactivé (`CM_MCP_ENABLED`) | gratuit chez Metricool et Buffer ; payant chez Hootsuite, Planable, Iconosquare, Publer, Vista Social | — |
| Ouvrir tous les comptes Meta aux clients | bloqué (vérification d'entreprise, App Review) | tous | — |

## Ce que tous font

Statistiques Instagram, TikTok et Facebook, et programmation de vidéos TikTok : le minimum attendu, à afficher sans le
présenter comme un avantage.

## Ce que personne ne prouve

Sondage Threads, collaborateurs TikTok / YouTube / Threads, story TikTok, photo et carrousel YouTube, miniature Threads.
Seul le **sondage Threads** est possible par l'API (les autres n'existent pas par API) : c'est l'avance à prendre.

## Prix d'entrée relevés (4/12/2026)

| outil | gratuit | premier forfait payant |
|---|---|---|
| Metricool | 20 posts/mois | Starter 16 €/mois (annuel) |
| Buffer | 3 canaux, 10 posts/canal | Essentials 5 $/canal/mois |
| Later | non (essai 14 j) | Starter 18,75 $/mois |
| Hootsuite | non (essai 14 j) | Essentials 69 €/mois |
| Planable | 50 posts au total | Basique 33 $/espace/mois |
| Agorapulse | cité dans la FAQ | Standard 79 €/utilisateur/mois |
| Swello | 40 posts/mois, pas de YouTube | Medium 19 €/mois |
| Iconosquare | 2 profils, 10 posts/mois/profil | Starter 9 €/mois |
| Publer | 3 comptes, 10 posts/compte | Professional 3,70 €/mois |
| Vista Social | non (essai 14 j) | Professional 80 $/mois |
| Repurpose.io | 10 posts | Starter 0,96 $/jour |

## Limites du relevé
Codes marqués `*` dans l'artefact : page d'aide lue par l'extrait du moteur de recherche, pas ouverte en entier. Page Vista Social
des types de posts en 404 le 4/12. Contradictions signalées : Buffer (miniature Facebook), Later (offre gratuite), Planable (prix des
options). À revérifier tous les mois (user story 51).
