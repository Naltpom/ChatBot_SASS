# Ce que cm peut publier, plateforme par plateforme

Relevé du 04/12/2026 : consoles Meta, TikTok et Google (lecture seule), code de cm (`api/src/cm/platforms/*.py`,
`GET /config`) et documentation officielle des API. À tenir à jour à chaque changement de droits ou de fonction.
La version lue par les routines est `comptes/plateformes.json` du dépôt claude-cloud ; `GET /config` (`post_kinds`)
la corrige chaque jour. Ticket de la page admin et de la page publique : user story 51.

## Code couleur

| | droits | cm |
|---|---|---|
| 🟢 | obtenus | le fait |
| ⚪ | obtenus | ne le fait pas encore |
| 🟠 | demandés, en attente | le fait déjà (prêt dès l'accord) |
| 🟡 | demandés, en attente | ne le fait pas encore |
| 🟣 | pas demandés | le fait déjà |
| 🔵 | pas demandés | ne le fait pas encore |
| ❌ | impossible par l'API officielle | |
| – | n'existe pas sur la plateforme | |

\* = chiffre pas trouvé dans la documentation officielle, à revérifier.

**Pour NOS comptes.** Meta n'accorde à l'app « Chapote Publisher » que l'accès **Standard** : il suffit pour les comptes
qui ont un rôle sur l'app (les nôtres). **Pour un client de cm, Instagram, Threads et Facebook restent bloqués** tant que
la vérification d'entreprise (refusée le 02/12 : pas de SIREN) et l'App Review (brouillon de 23 permissions, non soumis)
ne sont pas passées.

## Tableau

| règle | Instagram | TikTok | YouTube | Threads | Facebook | Podcast | LinkedIn |
|---|---|---|---|---|---|---|---|
| **Vidéo verticale** | 🟢 Reel 3 s → 15 min (après ~90 s, absent de l'onglet Reels) | 🟢 3 s → plafond du compte (souvent 3 min, 10 min max) | 🟢 Short ≤ 3 min (sauf option `format` « long ») ; au-delà, vidéo longue (ligne suivante) | 🟢 > 0 s → 5 min | 🟢 Reel 3 → 90 s | 🟢 son extrait par cm (MP3 128 kb/s, −16 LUFS), l'image n'est pas gardée | 🟣 MP4 3 s → 30 min |
| **Vidéo horizontale** | 🟢 publiée en Reel, bandes noires | 🟢 mêmes durées | 🟢 vidéo longue au-delà de 3 min : 15 min, 12 h si chaîne vérifiée (`long_uploads`) ; ≤ 3 min : traitée par cm comme un Short (lien `/shorts/`, pas de miniature), ou en vidéo longue avec l'option `format` « long » | 🟢 > 0 s → 5 min | 🟢 vidéo classique (≤ 4 h\*) | 🟢 idem | 🟣 mêmes durées |
| **Taille vidéo max** | 300 Mo | 4 Go | 256 Go | 1 Go | 1 Go\* | limite d'envoi de cm | 500 Mo (75 Ko min.) |
| **Image seule** | 🟢 JPEG 8 Mo, 4:5 → 1.91:1 (PNG/WebP convertis par cm) | 🟠 photo : JPEG/WebP 20 Mo, ≤ 1080p (PNG converti et image réduite par cm), `kind: image`, ouvert par `TIKTOK_PHOTOS` une fois le domaine vérifié chez TikTok | ❌ | 🟢 JPEG/PNG 8 Mo | 🟢 | – | 🟣 JPEG/PNG/GIF 10 Mo, < 36 152 320 px (WebP refusé) |
| **Carrousel** | 🟢 2 à 20 éléments (= 1 publication) | 🟠 photos 2 à 35, sans vidéo, 1re = couverture, `kind: carousel`, ouvert par `TIKTOK_PHOTOS` une fois le domaine vérifié chez TikTok | – | 🟢 2 à 20 | 🟢 plusieurs photos (2 à 10, sans vidéo) | – | 🟣 2 à 20 images (MultiImage, sans vidéo) |
| **Texte seul** | – | – | ❌ (posts Communauté sans API) | 🟢 500 car. | 🟢 | – | 🟣 3 000 car.\* |
| **Texte long** | – | – | – | 🟢 10 000 car. sous un texte de 500, sans lien joint (`kind: long_text`) | 🟢 | – | – |
| **Story** | 🟢 photo, vidéo 3-60 s, 100 Mo (`kind: story`) | ❌ | – | 🟢 partage du post en story Instagram (`threads_share_to_instagram`) | 🟢 photo, vidéo 3-60 s (`kind: story`) | – | – |
| **Son seul (MP3 / M4A)** | – | – | – | – | – | 🟢 gardé tel quel (`kind: audio`) | – |
| **Document (PDF)** | – | – | – | – | – | – | 🟣 PDF 100 Mo, 300 pages, titre = celui de la publication (`kind: document`, site seulement) |
| **Sticker de story (lien, sondage, lieu)** | ❌ | – | – | – | ❌ | – | – |
| **Sondage** | ❌ | ❌ | ❌ | 🟢 question de 500 car., 2 à 4 choix de 25 octets UTF-8 (`kind: poll`) | ❌ | – | 🟣 question de 140 car., 2 à 4 choix de 30 car., durée 1, 3, 7 ou 14 jours (`kind: poll`) |
| **Fil de posts** | – | – | – | 🟢 1er post et 1 à 10 suites de 500 car. (`kind: thread`) | – | – | – |
| **Lien cliquable** | ❌ bio seulement | ❌ bio seulement | 🟢 vidéos longues (description) · ❌ Shorts | ⚪ aperçu, 5 liens max | ⚪ post avec lien | 🟢 description HTML de l'épisode (réglages de l'émission) | 🟣 dans le texte · 🟣 aperçu d'article sur un texte (option `link`, titre et description fournis par cm : LinkedIn ne lit pas la page) |
| **Légende** | 🟢 2 200 car., 30 hashtags | 🟢 2 200 car. (règle maison : 5 hashtags) | 🟢 titre 100, description 5 000 | 🟢 500 car., 1 sujet | 🟢 | 🟢 titre 255, description 4 000 | 🟣 3 000 car.\*, caractères réservés échappés par cm |
| **Couverture** | 🟢 | 🟢 image de la vidéo, ou image importée ajoutée 0,5 s en fin de vidéo | 🟢 vidéos longues (`format` « long » compris) : couverture du post en miniature (chaîne vérifiée) · Shorts : image choisie par YouTube | ❌ | ⚪ | 🟢 image de l'émission ou de l'épisode, carré 1 400-3 000 px | ⚪ |
| **Collaborateurs** | 🟢 | ❌ | ❌ | ❌ | ❌ | – | ❌ |
| **Musique de la plateforme** | ❌ | ❌ | ❌ | ❌ | ❌ | – | – |
| **Commentaires** | 🟢 | ❌ | 🟢 lecture et réponse | 🟢 | 🟢 | – | ❌ lecture réservée (`r_member_social`) |
| **Réponse privée à un commentaire** | 🟢 | ❌ | ❌ | ❌ | 🟢 | – | ❌ |
| **Messages privés** | 🟢 fenêtre de 24 h | ❌ | ❌ | ❌ | 🟢 | – | ❌ |
| **Réponse auto par mot-clé** | 🟢 commentaire → message privé (et réponse publique) ; message privé reçu → message privé | ❌ | 🟢 commentaire → réponse publique (plafond par jour) | 🟢 commentaire → réponse publique | 🟢 commentaire → message privé (et réponse publique) ; message reçu sur Messenger → message privé | – | ❌ |
| **Statistiques** | 🟢 | 🟢 abonnés, j'aime ; vues de chaque vidéo publique (60 récentes chaque heure, toutes chaque jour) | 🟢 publiques · 🟢 Analytics (`yt-analytics.readonly` : rétention, durée moyenne regardée, sources de trafic) | 🟢 | 🟢 | 🟢 écoutes comptées par cm (`views`) | ❌ profil personnel (lecture réservée) |
| **Veille (comptes similaires)** | 🔵 Business Discovery (`instagram_manage_insights` + `pages_read_engagement`, voie Facebook Login) | ❌ (Research API réservée) | ⚪ recherche publique, 100 req./jour | 🔵 `threads_keyword_search`, `threads_profile_discovery` | ❌ | – | ❌ |
| **Limite d'envois** | 100 / 24 h par compte | ≈ 15 / jour par compte ; sans audit : 5 comptes / 24 h, en privé | 100 envois / jour pour tout le projet (cm : `youtube_daily_posts`) | 250 / 24 h par profil | 30 Reels / 24 h par Page | aucune (flux RSS) | 150 requêtes / jour par membre, 100 000 pour l'app |
| **Blocage actuel** | clients : accès Avancé | audit Direct Post en revue | aucun | clients : accès Avancé | clients : accès Avancé | aucun | app LinkedIn et variables à configurer |

YouTube, en plus du tableau (Short comme vidéo longue ; contrat : docs/CM_ROUTINES.md §2 et §3). Tout ce qui touche
une vidéo déjà envoyée exige `youtube.force-ssl` (ligne « Dates de revue », accordé) ; une chaîne qui ne l'a pas
(`missing_scopes`) l'obtient en se reconnectant, et d'ici là envoie à l'heure une vidéo qui ne se modifie plus.
- 🟢 **Short ou vidéo** : option `format` (`short`, `long`, sinon selon la durée) ; YouTube classe lui-même en Short
  toute vidéo verticale ou carrée de 3 min au plus, `format` décide du lien, de la miniature et de l'envoi anticipé ;
- 🟢 **envoi anticipé** d'une vidéo longue publique programmée à plus d'1 h (en privé, `publishAt`) ;
- 🟢 **sous-titres** `.srt` ou `.vtt`, 2 Mo, un fichier par langue (ajout sur le site ; l'app les liste et les retire) ;
- 🟢 **playlists** : 5 au plus, par id ou par titre (créée publique si absente) ;
- 🟢 **premier commentaire** posté à la sortie · ❌ épinglage (pas d'API : à faire dans YouTube Studio) ;
- 🟢 **modifier après la sortie** : textes, visibilité (dépublier), réglages de Studio, playlists ; date, « Prévenir
  les abonnés » et `format` figés ; vidéo remplaçable tant qu'aucune cible du post n'est partie ;
- 🟢 réglages de Studio à l'envoi : catégorie, langues de la vidéo et de l'audio, licence, intégration, statistiques
  publiques, date d'enregistrement, placement de produit payant, public enfant, contenu synthétique (écrit, jamais
  relu) ;
- ❌ restriction d'âge (lue seulement), réglage et tri des commentaires, Première, lieu d'enregistrement : pas dans
  l'API, à régler dans YouTube Studio ; traductions du titre et de la description (`localizations`) : pas prises par
  cm.

Réponses par mot-clé : aucune plateforme n'est nommée dans le moteur (`api/src/cm/apps/community/keywords/service.py`) ; tout vient
de l'adaptateur du registre (`api/src/cm/platforms/`), et une plateforme qui gagne la capacité gagne les
mots-clés sans autre code. Contrat des routes : docs/CM_ROUTINES.md.
- **Déclencheurs** (`keyword_triggers`, déduits des méthodes redéfinies) : `comment` si la plateforme a une boîte de
  réception et redéfinit `reply_comment` ou `private_reply` ; `dm` si elle redéfinit `dm_reply` et prévient de chaque
  message reçu (`pushes_dm`, webhook : cm ne relit pas les conversations). `GET /inbox/keyword-targets` les expose dans
  `platforms`, avec les canaux ; une règle ne vise que des comptes de plateformes à déclencheur.
- **Canaux** (`keyword_replies`) : un commentaire reçoit le message privé de la règle (réponse privée) si la plateforme
  et la règle le permettent, puis sa réponse publique si elle en a une ; sinon la réponse publique seule ; plateforme
  sans réponse privée et règle sans réponse publique : rien n'est envoyé (état `no_public_reply`). Un message privé
  reçu est répondu en message privé (`{pseudo}` inconnu : variante écartée). Une réponse par personne, règle et
  déclencheur (et par publication si `per_post`).
- **Fenêtres** déclarées par l'adaptateur : réponse privée à un commentaire (`private_reply_window`, Meta : 7 jours),
  réponse à un message reçu (`dm_reply_window`, Meta : 24 h ; hors fenêtre, aucun appel à la plateforme). Commentaires
  repris sur 7 jours pour toutes les plateformes.
- **Débits** déclarés par l'adaptateur : `keyword_sends_per_tick` (Instagram : 30 par tour) ; `keyword_daily_max()`
  (YouTube : `YOUTUBE_KEYWORD_DAILY_REPLIES`, 50 par défaut, sur 24 h glissantes pour tout cm, une réponse coûtant
  50 unités du quota Google de 10 000 par jour ; annoncé par `GET /config` → `youtube_keyword_daily_replies`) ; sans
  débit propre, le budget commun du tour (30 envois par minute pour toute l'instance) et la limite des réponses du
  tiroir. Un message reçu au-delà du débit ou hors fenêtre n'est ni envoyé ni noté.

LinkedIn : profil personnel seulement (la page d'entreprise demande la Community Management API, validée par LinkedIn).
Produits en libre-service, sans revue : les droits s'obtiennent en les activant sur l'app (🟣 = fait par cm, app à
créer). Un jeton qui n'a que `w_member_social` écrit mais ne relit rien (ni posts, ni images, ni commentaires).

## LinkedIn : configuration

- **App** : une app LinkedIn Developer associée à une page LinkedIn, avec les produits « Sign In with LinkedIn using
  OpenID Connect » et « Share on LinkedIn ». cm demande `openid`, `profile` et `w_member_social`, pas `email`.
- **URL de redirection** autorisée : `https://cm.chapote.fr/linkedin/callback`.
- **Variables** de l'API : `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET` (sans elles, `GET /config` → `linkedin:
  false` et LinkedIn n'est proposé nulle part), `LINKEDIN_REDIRECT_URI` (défaut
  `https://cm.chapote.fr/linkedin/callback`), `LINKEDIN_API_VERSION` (version de la Posts API au format AAAAMM, en-tête
  `Linkedin-Version`, défaut `202611` ; chaque version est tenue au moins un an).
- **Connexion** : dans Mes réseaux (site et app), routes `/api/cm/linkedin/oauth/start` et `/exchange`, déconnexion
  `DELETE /api/cm/linkedin/accounts/{id}`. cm garde le nom, la photo et l'identifiant du membre (auteur
  `urn:li:person:<sub>`).
- **Jeton** : accès de 60 jours, chiffré ; refresh token seulement si LinkedIn l'accorde à l'app (réservé aux
  partenaires approuvés), sinon le profil passe « à reconnecter » à l'expiration.
- **Publication** : Posts API (`POST /rest/posts`), images par l'Images API, plusieurs images en MultiImage, vidéo par
  la Videos API (envoi par morceaux de 4 Mo), document PDF par la Documents API (100 Mo et 300 pages au plus, titre =
  celui de la publication ; proposé sur le site, pas dans l'app, qui n'a pas de sélecteur de documents). Natures, limites et options : docs/CM_ROUTINES.md §2 bis.
- **Pas de statistiques** ni de commentaires : la lecture (`r_member_social`) est réservée ; le relevé relit seulement
  le profil (nom, photo) et repère un accès retiré.

## Podcasts : où le flux de l'émission est relayé

La plateforme Podcast n'a ni API ni jeton : son compte est une **émission** dont cm sert le flux RSS
(`https://cm.chapote.fr/podcast/<slug>.xml`), inscrit une fois à la main sur chaque plateforme d'écoute, qui relève
ensuite seule chaque épisode publié par une cible podcast (docs/CM_ROUTINES.md §13).

| règle | Spotify | Apple Podcasts | Deezer | Amazon Music | YouTube Music | Podcast Index |
|---|---|---|---|---|---|---|
| **Inscription** | 🟢 Spotify for Creators, code à l'e-mail du flux | 🟢 Apple Podcasts Connect, revue 1-5 j | 🟢 Deezer for Podcasters, revue | 🟢 Amazon Music for Podcasters, code à l'e-mail | 🟡 YouTube Studio → flux RSS (pas encore dans tous les pays) | 🟢 sans compte |
| **Audio** | 🟢 MP3 / M4A | 🟢 MP3 / M4A (Range obligatoire) | 🟢 MP3 | 🟢 MP3 / M4A | 🟢 devient une vidéo (image fixe) | 🟢 |
| **Image** | 🟢 carré 1 400-3 000 px | 🟢 carré 1 400-3 000 px, RVB | 🟢 | 🟢 | 🟢 | 🟢 |
| **Programmation** | 🟢 l'épisode entre dans le flux à son heure ; relevé en minutes ou heures (pas d'API d'envoi) | 🟢 idem | 🟢 idem | 🟢 idem | 🟢 idem | 🟢 idem |
| **Statistiques** | 🟢 écoutes comptées par cm (téléchargements dédoublonnés, robots exclus) ; pas d'API des plateformes | 🟢 idem | 🟢 idem | 🟢 idem | 🟢 idem | 🟢 idem |
| **Transcription** | ⚪ | 🟢 `podcast:transcript` | ⚪ | ⚪ | ⚪ | 🟢 |
| **Limite d'envois** | aucune (flux) | aucune | aucune | aucune | aucune | aucune |
| **Blocage actuel** | aucun | aucun | aucun | aucun | disponibilité par pays | aucun |

## Dates de revue

| plateforme | élément | état | source |
|---|---|---|---|
| TikTok | `user.info.basic`, `video.upload`, `video.publish` | Live depuis le 16/11/2026 | console + mail du 16/11 |
| TikTok | Publication directe (Direct Post) | accepté le 22/12/2026 | console |
| TikTok | `user.info.profile`, `user.info.stats`, `video.list` | acceptés le 22/12/2026 (`TIKTOK_EXTRA_SCOPES`) | console |
| Google | audit de conformité YouTube API Services | **accepté le 01/12/2026** (100 envois/jour, plus de vidéos forcées en privé) | mail du 01/12 |
| Google | `youtube.upload`, `youtube.readonly` | validés le 26/11 | console |
| Google | `youtube.force-ssl` | **accordé** : les chaînes connectées l'ont (relevé du 11/12/2026) | comptes connectés à cm |
| Meta | vérification d'entreprise | refusée le 02/12 | console |
| Meta | App Review (23 permissions) | brouillon, non soumis | console |
| LinkedIn | « Sign In with LinkedIn using OpenID Connect », « Share on LinkedIn » | libre-service, sans revue ; app à créer | documentation Microsoft Learn |

## Sources
- Instagram : [Content Publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/),
  [stories (2023)](https://developers.facebook.com/blog/post/2023/05/16/introducing-stories-publishing-to-the-content-publishing-api-on-instagram/),
  [limite de publication](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/content_publishing_limit),
  [business_discovery](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery)
- Threads : [overview](https://developers.facebook.com/docs/threads/overview), [sondages](https://developers.facebook.com/documentation/threads/create-posts/polls),
  [texte long](https://developers.facebook.com/documentation/threads/create-posts/text-attachments), [publication](https://developers.facebook.com/documentation/threads/reference/publishing)
- Facebook : [Reels Publishing](https://developers.facebook.com/docs/video-api/guides/reels-publishing), [Page Stories](https://developers.facebook.com/docs/page-stories-api)
- TikTok : [posts photo](https://developers.tiktok.com/docs/en/content-posting-api-reference-photo-post),
  [Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines),
  [Media Transfer Guide](https://developers.tiktok.com/doc/content-posting-api-media-transfer-guide)
- YouTube : [videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert),
  [videos.update](https://developers.google.com/youtube/v3/docs/videos/update),
  [thumbnails.set](https://developers.google.com/youtube/v3/docs/thumbnails/set),
  [captions.insert](https://developers.google.com/youtube/v3/docs/captions/insert),
  [playlistItems.insert](https://developers.google.com/youtube/v3/docs/playlistItems/insert),
  [commentThreads.insert](https://developers.google.com/youtube/v3/docs/commentThreads/insert),
  [channels (`status.longUploadsStatus`)](https://developers.google.com/youtube/v3/docs/channels),
  [coût des appels](https://developers.google.com/youtube/v3/determine_quota_cost)
- LinkedIn : [Share on LinkedIn](https://learn.microsoft.com/linkedin/consumer/integrations/self-serve/share-on-linkedin),
  [Posts API](https://learn.microsoft.com/linkedin/marketing/community-management/shares/posts-api),
  [Images API](https://learn.microsoft.com/linkedin/marketing/community-management/shares/images-api),
  [MultiImage](https://learn.microsoft.com/linkedin/marketing/community-management/shares/multiimage-post-api),
  [Documents API](https://learn.microsoft.com/linkedin/marketing/community-management/shares/documents-api),
  [Videos API](https://learn.microsoft.com/linkedin/marketing/community-management/shares/videos-api),
  [little text](https://learn.microsoft.com/linkedin/marketing/community-management/shares/little-text-format),
  [jetons](https://learn.microsoft.com/linkedin/shared/authentication/authorization-code-flow),
  [versions](https://learn.microsoft.com/linkedin/marketing/versioning)
