# Kit de référencement de Chapote CM : premiers liens et fiches

Textes prêts à coller et marche à suivre pour obtenir les premiers liens vers cm.chapote.fr : fiches d'annuaires,
corrections des fiches G2 et Trustpilot, registre MCP officiel et annuaires MCP. Rien n'est envoyé par ce document :
chaque soumission est faite par Nathan, depuis ses comptes.

Il part de l'étude de référencement (Search Console, Bing, Trends, annuaires) : aucun lien externe vers cm.chapote.fr,
un seul vers chapote.fr, fiches G2 et Trustpilot à corriger, et « chapote » seul occupé par Le Chapoté et le verbe
« chapoter » : on vise toujours **« Chapote CM »**. Le kit hors site de chapote.fr (Wikidata, profils) est dans
[seo/OFF_SITE_KIT.md](seo/OFF_SITE_KIT.md).

Conditions des annuaires relevées sur leurs sites le 11/12/2026 ; elles changent souvent, relis-les au moment de
soumettre.

## 0. Ce qu'on peut dire, et ce qu'on ne dit jamais

Sources de vérité : `cm/src/core/fonctionnalites.ts` (état par réseau), `cm/src/core/post-kinds.ts`,
`cm/src/landing/` (vue bêta, FAQ), `cm/src/public-head.ts` (JSON-LD), `cm/src/legal/*.md`, `cm/src/core/mcp-tools.ts`,
`cm/src/pages/ConnecteurMcp.tsx`. Si l'une change, ce kit change avec elle avant toute nouvelle soumission.

| Sujet | Formule à employer |
|---|---|
| YouTube | Vidéos et Shorts publiés à l'heure choisie. |
| LinkedIn | Publication sur le profil personnel, sans statistiques pour l'instant. |
| Podcast | Chapote héberge le flux RSS de l'émission (Spotify, Apple Podcasts, Deezer, Amazon Music, YouTube Music). |
| TikTok | La vidéo arrive dans l'app TikTok en brouillon ou en privé pendant l'audit de TikTok ; la personne valide la publication. |
| Instagram, Threads, Facebook | Disponible pour les comptes de la bêta ; l'ouverture à tous attend la validation de Meta. |
| Prix | Gratuit pendant la bêta. |
| Accès | Bêta privée, avec liste d'attente (`GET /api/cm/launch/status` → `available: false`, sans date d'ouverture). |
| Connecteur MCP | Inclus pour les comptes de la bêta (en anglais : « included for beta accounts ») ; page /connecteur-mcp, `fonctionnalites.ts`. |
| Fichiers | Stockés en France (OVHcloud). |
| Plateformes de l'app | Web. L'app Android est en test fermé : ne pas la déclarer sur les annuaires. |

Jamais : « données dans l'UE », « conforme RGPD » (la politique de confidentialité cite des sous-traitants hors UE :
Anthropic et Expo aux États-Unis, transfert de Microsoft Clarity vers les États-Unis), « publication directe sur
TikTok », Instagram « ouvert à tous », un avis, une note, un nombre d'utilisateurs ou une date d'ouverture.

## 1. Textes de base

### 1.1 Nom et éditeur

- Nom : **Chapote CM** (jamais « Cm Chapote », « CM Chapote » ni « Chapote » seul).
- Autres noms : Chapote Content Manager, Chapote Community Manager.
- Éditeur : Chapote (Nathan Provost, mentions légales de cm.chapote.fr). Pays : France.
- Contact public : contact@chapote.fr (déjà dans le JSON-LD du site ; c'est aussi une adresse du domaine, utile pour
  les vérifications « e-mail au domaine du produit »).

### 1.2 Accroche (60 caractères au plus)

| fr (52) | en (44) |
|---|---|
| Programme ton contenu une fois pour tous tes réseaux | Plan your content once for all your networks |

### 1.3 Description courte (160 caractères au plus)

fr (156) :

```text
Planificateur de réseaux sociaux français : vidéos, posts et podcast programmés une fois pour YouTube, Instagram, TikTok, LinkedIn… Gratuit pendant la bêta.
```

en (148) :

```text
French social media scheduler: plan videos, posts and podcast episodes once for YouTube, Instagram, TikTok, LinkedIn and more. Free during the beta.
```

Ces deux textes citent les réseaux comme la description de l'accueil ; dès que la place le permet, utiliser la
description longue, qui porte les réserves TikTok et Meta.

### 1.4 Description longue (environ 800 caractères)

fr (867) :

```text
Chapote CM est un planificateur de réseaux sociaux conçu en France. Tu prépares une vidéo ou une publication une seule fois, tu choisis l’heure, et elle part sur YouTube (vidéos et Shorts), sur LinkedIn (profil personnel) et dans ton podcast, dont Chapote héberge le flux RSS. Sur TikTok, la vidéo arrive dans ton app en brouillon ou en privé pendant l’audit de TikTok, et tu valides la publication. Instagram, Threads et Facebook sont disponibles pour les comptes de la bêta ; l’ouverture à tous attend la validation de Meta. Un planning de la semaine montre le statut de chaque publication, les statistiques et les commentaires sont réunis au même endroit, et tes fichiers sont stockés en France (OVHcloud). Un connecteur MCP, inclus pour les comptes de la bêta, permet de brancher un assistant IA comme Claude ou ChatGPT. Gratuit pendant la bêta privée, sur liste d’attente.
```

en (780) :

```text
Chapote CM is a social media scheduler built in France. You prepare a video or a post once, pick the time, and it goes out on YouTube (videos and Shorts), on LinkedIn (personal profile) and in your podcast, whose RSS feed Chapote hosts. On TikTok, the video lands in your app as a draft or posted privately while TikTok’s audit is under way, and you approve the post. Instagram, Threads and Facebook are available to beta accounts; opening to everyone is waiting on Meta’s review. A weekly schedule shows the status of every post, analytics and comments are gathered in one place, and your files are stored in France (OVHcloud). An MCP connector, included for beta accounts, lets you plug in an AI assistant such as Claude or ChatGPT. Free during the private beta, with a waitlist.
```

Certains annuaires (Appvizer, G2) refusent le texte déjà publié ailleurs : ils ont leur propre version plus bas.

### 1.5 Fonctions

| fr | en |
|---|---|
| Programmation et publication sur YouTube (vidéos et Shorts), LinkedIn (profil personnel, sans statistiques pour l'instant) et en podcast (flux RSS hébergé par Chapote) | Scheduling and publishing on YouTube (videos and Shorts), LinkedIn (personal profile, no analytics yet) and podcasts (RSS feed hosted by Chapote) |
| Instagram, Threads et Facebook : disponible pour les comptes de la bêta ; l'ouverture à tous attend la validation de Meta | Instagram, Threads and Facebook: available to beta accounts; opening to everyone is waiting on Meta’s review |
| TikTok : la vidéo arrive dans l'app TikTok, en brouillon ou publiée en privé, et tu valides la publication | TikTok: the video lands in the TikTok app, as a draft or posted privately, and you approve the post |
| Plusieurs comptes par réseau, un fichier envoyé une seule fois | Several accounts per network, one file uploaded once |
| Types de publication : vidéo, image, texte, carrousel, story, son, sondage, texte long, fil de posts et document, selon ce que chaque réseau accepte | Post types: video, image, text, carousel, story, audio, poll, long text, thread and document, depending on what each network accepts |
| Planning de la semaine avec le statut de chaque publication sur chaque réseau | Weekly schedule with the status of each post on each network |
| Statistiques réunies (vues, abonnés, engagement) : YouTube, Instagram, Threads, Facebook et écoutes du podcast | Combined analytics (views, followers, engagement): YouTube, Instagram, Threads, Facebook and podcast listens |
| Commentaires de YouTube, Instagram, Threads et Facebook réunis dans une seule liste, avec réponse et étiquettes | Comments from YouTube, Instagram, Threads and Facebook in a single list, with replies and labels |
| Brouillons : rien ne part tant que tu ne les as pas programmés | Drafts: nothing goes out until you schedule them |
| Stockage des fichiers inclus, hébergé en France (OVHcloud) | File storage included, hosted in France (OVHcloud) |
| Groupes de comptes et partage en équipe (Admin, Peut publier, Lecture seule) | Account groups and team sharing (Admin, Can post, Read-only) |
| Connecteur MCP pour brancher un assistant IA (Claude, ChatGPT, Mistral…), inclus pour les comptes de la bêta | MCP connector to plug an AI assistant (Claude, ChatGPT, Mistral…) into your account, included for beta accounts |
| Connexion officielle à chaque réseau, sans mot de passe confié | Official sign-in to each network, no password shared |

### 1.6 Catégories

| fr | en |
|---|---|
| Planificateur de réseaux sociaux (principale) | Social media scheduler (main) |
| Gestion des réseaux sociaux | Social media management |
| Statistiques des réseaux sociaux | Social media analytics |
| Hébergement de podcast (flux RSS) | Podcast hosting (RSS) |
| Serveur MCP, intégration d'assistant IA | MCP server, AI assistant integration |

### 1.7 Mots-clés

D'après la synthèse de l'étude (intention et pages de résultats faibles ; volumes trop bas pour Trends en France).

- fr : publier la même vidéo sur tiktok et instagram ; mcp réseaux sociaux ; programmer un post threads ; programmer un
  short youtube ; alternative gratuite metricool ; alternative buffer ; programmer un épisode de podcast ; programmer un
  reel instagram ; programmer publication tiktok ; outil planification réseaux sociaux gratuit.
- en : schedule instagram reels ; schedule youtube shorts ; how to schedule a tiktok ; social media mcp server ;
  schedule linkedin posts ; free social media scheduler ; cross post tiktok to instagram reels ; post to social media
  with chatgpt ; metricool alternative ; buffer alternative.

Étiquettes courtes (annuaires à tags) : social media scheduler, content calendar, youtube shorts, instagram reels,
tiktok, threads, linkedin, podcast hosting, mcp, made in france.

### 1.8 Liens

Pages en ligne (vérifiées : servies et dans le plan du site en production) :

| Page | Adresse |
|---|---|
| Accueil | https://cm.chapote.fr/ |
| Fonctionnalités, réseau par réseau | https://cm.chapote.fr/fonctionnalites |
| Connecteur MCP | https://cm.chapote.fr/connecteur-mcp |
| Types de publication | https://cm.chapote.fr/types-de-publication |
| Vision (réseaux à venir) | https://cm.chapote.fr/vision |
| Donner son avis | https://cm.chapote.fr/avis |
| Confidentialité, conditions, mentions légales | https://cm.chapote.fr/privacy · https://cm.chapote.fr/terms · https://cm.chapote.fr/mentions-legales |

Pages présentes dans le code mais **pas encore en production** (en production, ces adresses renvoient la coquille de
l'app, pas la page) : ne les coller qu'après le déploiement, et vérifier d'abord qu'elles apparaissent dans
https://cm.chapote.fr/sitemap.xml.

| Page | fr | en |
|---|---|---|
| Accueil anglais | — | https://cm.chapote.fr/en |
| Fonctionnalités | — | https://cm.chapote.fr/en/features |
| Connecteur MCP | — | https://cm.chapote.fr/en/mcp-connector |
| Guides (index) | https://cm.chapote.fr/guides | https://cm.chapote.fr/en/guides |
| Programmer une vidéo TikTok | /guides/programmer-video-tiktok | /en/guides/schedule-tiktok-videos |
| Même vidéo sur TikTok, Reels, Shorts | /guides/publier-video-tiktok-reels-shorts | /en/guides/cross-post-tiktok-reels-shorts |
| Short YouTube | /guides/programmer-short-youtube | /en/guides/schedule-youtube-shorts |
| Reel Instagram | /guides/programmer-reel-instagram | /en/guides/schedule-instagram-reels |
| Post Threads | /guides/programmer-post-threads | /en/guides/schedule-threads-posts |
| Post LinkedIn | /guides/programmer-post-linkedin | /en/guides/schedule-linkedin-posts |
| Épisode de podcast | /guides/programmer-episode-podcast | /en/guides/schedule-podcast-episodes |
| Publier depuis une IA | /guides/publier-reseaux-sociaux-depuis-une-ia | /en/guides/post-to-social-media-with-ai |
| Alternatives (index) | https://cm.chapote.fr/alternatives | https://cm.chapote.fr/en/alternatives |
| Alternative à Metricool | /alternatives/metricool | /en/alternatives/metricool |
| Alternative à Buffer | /alternatives/buffer | /en/alternatives/buffer |

Lien à donner selon l'annuaire : la page d'accueil par défaut ; /alternatives/metricool ou /alternatives/buffer
(une fois en ligne) quand le champ parle de comparaison ; /connecteur-mcp pour les annuaires MCP.

### 1.9 Comptes officiels

Les `sameAs` du JSON-LD (`cm/src/public-head.ts`), à remplir dans les champs « réseaux sociaux » :

- YouTube : https://www.youtube.com/@chapotecm
- Instagram : https://www.instagram.com/chapote.cm/
- TikTok : https://www.tiktok.com/@chapote.cm
- X : https://x.com/chapotecm
- LinkedIn (organisation Chapote) : https://www.linkedin.com/company/chapote
- G2 : https://www.g2.com/products/chapote-cm/reviews

Chaque fiche publiée ci-dessous s'ajoute ensuite à cette liste `sameAs` (tâche d'agent, § 5).

### 1.10 Visuels disponibles

| Usage | Fichier |
|---|---|
| Logo carré | `cm/public/logo-800.png` (800 × 800), `cm/public/icon-512.png` (512 × 512) |
| Image d'aperçu | `cm/public/og.jpg` (1200 × 630) |
| Captures du site | `cm/public/promo/ecrans/app/` : planning, publication (post-1, post-3), comptes, statistiques, bibliothèque, brouillons, stockage, réglages |
| Captures mobiles | `cm/public/promo/ecrans/mobile/` (planning, composer, statistiques, partage…) |
| Vidéos courtes | `cm/public/promo/videos/` |

Les captures sont en WebP : la plupart des annuaires demandent du PNG ou du JPEG, à convertir et à recadrer au format
de chacun.

## 2. Corriger les fiches existantes

### 2.1 G2 (fiche revendiquée, g2.com/products/chapote-cm)

Problème : la description ne parle que de TikTok, YouTube Shorts et Instagram Reels.

Où la changer (documentation G2 « Product Information ») : my.G2 → Listings → Manage Listings → G2 →
**Edit in G2.com** pour la description du produit. La description du vendeur (« Chapote ») se change dans
Cross-Marketplaces → Product Information → Seller Information (crayon). Une nouvelle catégorie se demande par
« Request Updates to your categories ». G2 demande un texte objectif, avec les mots que cherchent les acheteurs, et
pas une copie des autres pages.

Nouvelle description (en, 1 019 caractères ; G2 n’affiche pas de limite dans sa documentation) :

```text
Chapote CM is a social media scheduler for creators and small teams who post the same content on several networks. You upload a video or write a post once, choose the time, and Chapote CM sends it to each account in that network's format: YouTube videos and Shorts, LinkedIn posts on a personal profile (no analytics yet), and podcast episodes through an RSS feed hosted by Chapote. On TikTok, the video lands in the TikTok app as a draft or private post while TikTok's audit is under way, and the creator approves it. Instagram, Threads and Facebook are available to beta accounts; opening to everyone is waiting on Meta's review. Supported post types include video, image, text, carousel, story, audio, poll, long text, thread and document, depending on the network. A weekly schedule shows the status of each post, analytics and comments are gathered in one place, files are stored in France (OVHcloud), and an MCP connector lets an AI assistant such as Claude or ChatGPT work with the account. Free during the beta.
```

Version française (si G2 propose un champ par langue) :

```text
Chapote CM est un planificateur de réseaux sociaux pour les créateurs et les petites équipes qui publient le même contenu sur plusieurs réseaux. On envoie une vidéo ou on écrit un post une seule fois, on choisit l’heure, et Chapote CM le publie sur chaque compte au format du réseau : vidéos et Shorts YouTube, posts LinkedIn sur un profil personnel (sans statistiques pour l’instant), épisodes de podcast par un flux RSS hébergé par Chapote. Sur TikTok, la vidéo arrive dans l’app en brouillon ou en privé pendant l’audit de TikTok, et le créateur la valide. Instagram, Threads et Facebook sont disponibles pour les comptes de la bêta ; l’ouverture à tous attend la validation de Meta. Types de publication : vidéo, image, texte, carrousel, story, son, sondage, texte long, fil et document, selon le réseau. Un planning de la semaine montre le statut de chaque publication, statistiques et commentaires sont réunis, les fichiers sont stockés en France (OVHcloud), et un connecteur MCP permet à un assistant IA comme Claude ou ChatGPT de travailler sur le compte. Gratuit pendant la bêta.
```

Autres champs à vérifier sur la fiche :

- Langues : anglais, français (déjà bons).
- Prix : gratuit (déjà bon). Pas de formule payante inventée.
- Catégorie principale : Social Media Management (garder). Catégories à demander si elles existent dans la liste de
  G2 : réseaux sociaux (suites, statistiques), hébergement de podcast. Les noms exacts sont à lire dans le menu de
  G2 au moment de la demande.
- HQ Location : France ; X (Twitter) handle : chapotecm.
- Captures : planning, publication, statistiques (§ 1.10).
- Avis : 0 aujourd'hui. Demander un avis aux bêta-testeurs actifs, sans contrepartie (règles de G2) ; ne rien
  rédiger à leur place.

### 2.2 Trustpilot (fr.trustpilot.com/review/cm.chapote.fr)

Problèmes : nom affiché « Cm Chapote », pays de contact « États-Unis ».

Où les changer, d'après l'aide officielle de Trustpilot Business (article « Customize your business profile ») :
dans l'espace Trustpilot Business, **Settings → Public profile settings → Profile page**, ouvrir **About your
business** : nom de l'entreprise, domaine et logo. Le pays se règle dans les informations du profil (une ancienne
version de l'aide le place sous « Your settings », avec la phrase « Select the country where your business is
registered ») ; l'aide « Categories » précise que le pays du domaine et le pays de la page de profil peuvent différer.

À saisir :

- Nom affiché : `Chapote CM`
- Domaine : `cm.chapote.fr` (ne pas le changer : un changement de domaine passe par une fusion de profils chez
  Trustpilot)
- Pays : France
- Catégorie : logiciel de réseaux sociaux (la plus proche dans la liste de Trustpilot)
- Description (fr) : la description courte du § 1.3 ; site : https://cm.chapote.fr/ ; e-mail : contact@chapote.fr
- Logo : `cm/public/icon-512.png` (l'aide conseille 120 × 120 px au moins)

Si le champ du nom est grisé, ou si le pays ne se change pas, écrire au support depuis l'espace Business (Trustpilot
traite un changement de nom comme une demande, pas comme une simple modification).

Réserve : le centre d'aide de Trustpilot est une application JavaScript que mes outils n'ont pas pu lire en entier ;
le chemin ci-dessus vient des extraits de ses articles. Les libellés peuvent différer un peu dans l'interface.

## 3. Annuaires, dans l'ordre de priorité

### 3.1 AlternativeTo (fr et en)

- Soumission : https://alternativeto.net/, menu en haut à droite → **Suggest new application** (compte avec e-mail
  vérifié).
- Conditions relevées (FAQ officielle) : champs Platforms, License, Descriptions, Tags ; l'app entre dans une file de
  revue qui compte « plusieurs milliers » d'apps, sans délai annoncé ; une revue prioritaire payante (« Get reviewed
  sooner », prix affiché avant paiement, remboursable avant la revue) est traitée en 1 à 2 jours ouvrés et n'achète
  pas l'acceptation. Liens vers le site **nofollow** sauf décision des éditeurs ; un lien suivi ne s'achète pas.
- Accès développeur (https://alternativeto.net/developers/) : vos modifications passent sans revue ; demande par
  formulaire avec une adresse e-mail **au domaine du produit** (contact@chapote.fr), lien de confirmation, puis
  validation par l'équipe. Gratuit (aucun prix indiqué).
- Ensuite, sur chaque page concurrente, « Suggest alternative » : Metricool
  (https://alternativeto.net/software/metricool/about/, 169 alternatives), Buffer
  (https://alternativeto.net/software/buffer/about/, 422), Hootsuite
  (https://alternativeto.net/software/hootsuite/about/, 452).

Champs :

| Champ | Texte |
|---|---|
| Name | Chapote CM |
| Website | https://cm.chapote.fr/ |
| Platforms | Online / Web-based (pas Android : app en test fermé) |
| License | Free (gratuit pendant la bêta ; propriétaire, pas open source) |
| Short description (en) | French social media scheduler: plan videos, posts and podcast episodes once for YouTube, Instagram, TikTok, LinkedIn and more. Free during the beta. |
| Description (en) | Description longue en (§ 1.4) |
| Description (fr), si un champ par langue existe | Description longue fr (§ 1.4) |
| Tags | social-media-scheduler, schedule-youtube-shorts, schedule-instagram-reels, schedule-tiktok-videos, schedule-threads-posts, schedule-linkedin-posts, podcast-hosting, mcp-server (Metricool utilise déjà les étiquettes `schedule-instagram-reels`, `schedule-tiktok-videos`, `Social Media Scheduler`) |
| Category | Social & Communications |
| Company | Chapote, France |

### 3.2 SaaSHub

- Soumission : https://www.saashub.com/ → « Submit » (compte requis).
- Conditions : les pages de SaaSHub (soumission, FAQ) **bloquent mes outils** (403), je n'ai pas pu les relire.
  Ce que dit l'étude, relevé à la main : soumission gratuite, 3 à 15 jours observés pour d'autres produits. Ce que
  disent des sources secondaires, non vérifié : badge « verified » gratuit si on pose le badge SaaSHub sur son site,
  liens suivis seulement pour les fiches vérifiées. Poser un badge d'annuaire sur cm.chapote.fr est un changement de
  code à décider par Nathan (§ 5).

Champs :

| Champ | Texte |
|---|---|
| Name | Chapote CM |
| URL | https://cm.chapote.fr/ |
| Tagline | Plan your content once, it goes out on all your networks |
| Description | Description longue en (§ 1.4) |
| Categories | Social Media Management, Social Media Scheduling, Podcast Hosting, MCP |
| Alternatives à lier | Metricool, Buffer, Hootsuite, Later, Publer |
| Pricing | Free (during beta) |
| Logo | `cm/public/icon-512.png` |

### 3.3 Capterra, GetApp, Software Advice

Ces trois annuaires appartiennent désormais à G2 (« Capterra, part of the G2 ecosystem » sur
https://www.capterra.com/vendors/, accord de rachat annoncé par G2). Le bouton « Get Your Product Listed » de Capterra
mène à https://www.g2.com/add_product_requests/new, et la documentation G2 décrit la gestion des fiches Capterra,
Software Advice et GetApp depuis my.G2 : **Listings → Manage Listings → (place de marché) → onglet Descriptions**,
avec un texte différent par place de marché. L'ancienne page capterra.fr/vendors/sign-up n'existe plus (404).

Marche à suivre : se connecter à my.G2 avec le compte qui gère déjà la fiche G2, ouvrir Listings → Manage Listings et
voir si Capterra, GetApp et Software Advice y sont proposés pour Chapote CM. Sinon, demander l'ajout depuis la page
Capterra ci-dessus (ou https://app.g2digitalmarkets.com/login). Le coût d'une fiche de base n'est pas affiché sur les
pages publiques : ne rien payer sans l'avoir vu.

Textes (un par place de marché, comme le demande G2) :

Capterra (en) :

```text
Chapote CM helps creators and small teams publish the same content on several social networks without posting by hand on each one. Upload a video or write a post once, pick a time, and it goes out on YouTube (videos and Shorts), LinkedIn (personal profile) and your podcast feed hosted by Chapote. TikTok videos arrive in the TikTok app as drafts or private posts during TikTok's audit. Instagram, Threads and Facebook are available to beta accounts while Meta's review is pending. Weekly schedule, combined analytics, one comment inbox, team roles and file storage in France. Free during the beta.
```

GetApp (en) :

```text
Social media scheduling for people who reuse one video across YouTube, TikTok, Reels and podcasts. Chapote CM publishes each post in the network's own format at the chosen time: YouTube videos and Shorts, LinkedIn personal posts, podcast episodes through a hosted RSS feed, and TikTok drafts or private posts while TikTok's audit runs. Instagram, Threads and Facebook work for beta accounts until Meta opens them to everyone. Includes a weekly calendar with post status, analytics for YouTube, Instagram, Threads, Facebook and podcasts, and an MCP connector for AI assistants. Free in beta.
```

Capterra France et GetApp France (fr) :

```text
Chapote CM aide les créateurs et les petites équipes à publier le même contenu sur plusieurs réseaux sans tout refaire à la main. On envoie une vidéo ou on écrit un post une fois, on choisit l’heure, et il part sur YouTube (vidéos et Shorts), sur LinkedIn (profil personnel) et dans le flux du podcast hébergé par Chapote. Sur TikTok, la vidéo arrive en brouillon ou en privé pendant l’audit de TikTok. Instagram, Threads et Facebook sont disponibles pour les comptes de la bêta ; l’ouverture à tous attend la validation de Meta. Planning de la semaine, statistiques réunies, commentaires dans une seule liste, rôles d’équipe, fichiers stockés en France. Gratuit pendant la bêta.
```

Champs communs : catégorie Social Media Management ; déploiement Cloud / Web ; prix gratuit ; langues anglais et
français ; pays France ; captures § 1.10.

### 3.4 Appvizer

- Soumission : https://www.appvizer.fr/partenaires/inscription (formulaire de compte éditeur ; compte validé sous
  24 h, puis on remplit la fiche). Déjà inscrit : connexion sur https://i.app.appvizer.fr/connexion, puis « demander
  l'ajout du logiciel » en bas de l'accueil du compte. Cette adresse a répondu 404 à mon outil : si c'est le cas pour
  toi, passer par le lien « Référencer un logiciel » du centre d'aide (https://help.appvizer.com/fr).
- Conditions relevées (centre d'aide Appvizer) : référencement **gratuit et sans engagement** ; **aucun lien vers le
  site** (pas de backlink) : le bouton vers le site n'apparaît qu'avec une campagne au clic payante ; description de
  1 000 à 5 000 caractères, **jamais copiée** d'un autre site (y compris le nôtre), écrite à la troisième personne
  (« Chapote CM est… », jamais « nous »), qui dit aussi les limites ; titre court, centré sur le bénéfice, sans la
  catégorie.

Intérêt : pas de lien, mais Appvizer sort dans le top 5 de « alternative gratuite metricool ». À faire pour la
visibilité, pas pour le lien.

Titre (57) :

```text
Programmer vidéos et posts sur 7 réseaux en un seul envoi
```

Description (fr, rédigée pour Appvizer seulement, environ 2 000 caractères ; Appvizer demande 1 000 à 5 000) :

```text
Chapote CM est un logiciel français de programmation des réseaux sociaux, pensé pour les créateurs, les indépendants et les petites équipes qui publient la même vidéo ou le même message sur plusieurs réseaux.

Que fait Chapote CM ?
L’utilisateur envoie son fichier une seule fois, écrit son texte, choisit les comptes et l’heure. Chapote CM publie ensuite au format de chaque réseau : vidéos et Shorts sur YouTube, posts sur un profil LinkedIn personnel, épisodes de podcast par un flux RSS hébergé par Chapote et lu par Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube Music. Les types de publication suivent ce que chaque réseau accepte : vidéo, image, texte, carrousel, story, son, sondage, texte long, fil de posts et document.

Où en sont les réseaux ?
YouTube, LinkedIn et le podcast fonctionnent sans réserve. Sur TikTok, la vidéo arrive dans l’application en brouillon ou en privé tant que l’audit de TikTok n’est pas terminé, et l’utilisateur valide la publication. Instagram, Threads et Facebook sont disponibles pour les comptes de la bêta ; l’ouverture à tous attend la validation de Meta. Les statistiques LinkedIn ne sont pas encore disponibles.

Suivi et travail en équipe
Un planning de la semaine affiche le statut de chaque publication sur chaque réseau. Les statistiques (vues, abonnés, engagement) de YouTube, Instagram, Threads, Facebook et du podcast sont réunies, ainsi que les commentaires, avec réponse et étiquettes. Les comptes se rangent en groupes partagés avec trois rôles : Admin, Peut publier, Lecture seule.

Données et sécurité
Chaque réseau se connecte par sa page officielle, sans mot de passe confié. Les fichiers sont stockés en France chez OVHcloud.

Limites
Chapote CM est en bêta privée, avec liste d’attente. Il n’y a pas encore de lien en bio ni de premier commentaire programmé sur Instagram. Le connecteur MCP, qui permet de piloter le compte depuis Claude ou ChatGPT, est inclus pour les comptes de la bêta.

Tarif : gratuit pendant la bêta.
```

Autres champs : catégorie principale « Gestion des réseaux sociaux » ; édition gratuite ; taille d'entreprise :
indépendants et TPE ; langues français et anglais ; déploiement SaaS ; captures et vidéo § 1.10.

### 3.5 Product Hunt

- Lien : https://www.producthunt.com/ → « Launch » (le guide officiel est
  https://help.producthunt.com/en/collections/19793093-launch-guide). Gratuit, compte requis ; les autres makers
  créent leur compte bien avant le jour J.
- Conditions relevées (guide officiel) : mise en ligne à **12:01 AM, heure du Pacifique**, pendant 24 h ;
  programmable **de demain jusqu'à 30 jours** à l'avance ; brouillon possible à tout moment ; 2 lancements par jour et
  par personne au plus ; même lien lancé dans les deux derniers mois → demande de « relaunch ». Champs obligatoires :
  nom, tagline, description, logo, une image de galerie, étiquettes de lancement, rôle.
- Point bloquant à trancher avant : « Product Hunt is for products people can use » et « A closed beta that nobody
  can join usually isn't a good fit ». Chapote CM est en bêta privée : lancer quand la bêta est ouverte
  (`CM_APP_AVAILABLE`), ou annoncer que Nathan ouvre lui-même l'accès aux inscrits venus de Product Hunt le jour même
  (accès bêta donné depuis l'administration de la liste d'attente) et le faire vraiment.
- Règles de promotion : « Never ask for upvotes » ; pas de concours lié au vote, pas de votes ou commentaires achetés,
  pas de messages en masse, un compte = une vraie personne. Permis : partager le lien partout où l'audience est déjà,
  demander d'essayer, de commenter, de donner un avis.
- Heure à Paris : 12:01 AM PT = **9 h 01** à Paris, sauf quand les changements d'heure ne tombent pas le même jour
  (de mi-mars à fin mars, et de fin octobre au début novembre : 8 h 01).
- Jour : le guide dit qu'aucun jour ne garantit le haut du classement ; la semaine apporte plus de trafic et plus de
  concurrence, le week-end est plus calme et convient aux petites équipes. Choisir un jour où Nathan est disponible de
  9 h à 23 h (heure de Paris) pour répondre aux commentaires ; pour une équipe d'une personne, un samedi ou un dimanche.

Champs :

| Champ | Limite | Texte |
|---|---|---|
| Product link | lien direct | https://cm.chapote.fr/en (une fois en ligne), sinon https://cm.chapote.fr/ |
| Name | 40 | Chapote CM |
| Tagline | 60 | `Schedule one post for YouTube, TikTok, Reels and podcasts` (57) |
| Description | 500 | voir ci-dessous (415) |
| Launch tags | 3 | Social Media, Marketing, Artificial Intelligence |
| Logo | 240 × 240, JPG/PNG/GIF, 2 Mo | `cm/public/icon-512.png` réduit à 240 × 240 |
| Gallery | 1 au moins, 3 conseillées, 1270 × 760 | voir ci-dessous |
| Video | facultative, par lien | une des vidéos de `cm/public/promo/videos/`, mise sur YouTube |
| Pricing | | Free |
| Links | | comptes du § 1.9 |
| Role | | I made this |

Description (415) :

```text
Chapote CM schedules one video or post to YouTube, LinkedIn and your podcast (we host the RSS feed). On TikTok it lands as a draft or private post while TikTok’s audit runs. Instagram, Threads and Facebook work for beta accounts; opening to everyone is waiting on Meta. Weekly schedule, combined analytics, one comment inbox, files stored in France, and an MCP connector for Claude or ChatGPT. Free during the beta.
```

Galerie conseillée (1270 × 760, PNG, texte anglais en surimpression courte) :

1. Le planning de la semaine avec les statuts (`app/planning.webp`) : « One schedule for every network ».
2. Une publication et ses réseaux (`app/post-1.webp`) : « Upload once, each network gets its own format ».
3. Les statistiques réunies (`app/stats.webp`) : « Analytics in one place ».
4. Le connecteur MCP (capture de /connecteur-mcp ou de Claude qui appelle `content_calendar`) : « Ask Claude to plan your week ».
5. L'état réel par réseau (capture de /fonctionnalites) : « What works today, network by network ».

Premier commentaire du créateur (en, environ 1 300 caractères ; limite 5 000 ; à reprendre avec ses propres mots) :

```text
Hi Product Hunt 👋 I'm Nathan, the maker of Chapote CM.

I built it to publish the same videos on several networks and several accounts without redoing each post by hand.

What it does today:
• You upload a video or write a post once, pick the accounts and the time, and Chapote CM publishes it in each network's format: YouTube videos and Shorts, LinkedIn posts on your personal profile, and podcast episodes through an RSS feed we host.
• TikTok: the video lands in your TikTok app as a draft or private post while TikTok's audit is under way, and you approve it.
• Instagram, Threads and Facebook: available to beta accounts; opening to everyone is waiting on Meta's review.
• A weekly schedule with the status of each post, analytics for YouTube, Instagram, Threads, Facebook and podcasts, and comments in one list.
• An MCP connector, so Claude, ChatGPT or Cursor can read your schedule and stats and prepare posts with your approval. It is included for beta accounts.

What it doesn't do yet: link in bio, first comment on Instagram, LinkedIn analytics. The full table, network by network, is on the Features page.

It's free during the beta. Files are stored in France (OVHcloud).

One question for you: which network or post type should come next? Your feedback goes straight into the roadmap.
```

Checklist Product Hunt :

1. Bêta ouverte, ou accès donné le jour même aux inscrits de Product Hunt (décision de Nathan).
2. Pages anglaises en ligne (/en, /en/features, /en/mcp-connector) et vérifiées dans le plan du site.
3. Compte Product Hunt de Nathan actif, profil rempli, quelques commentaires sur d'autres lancements les semaines
   d'avant.
4. Galerie de 5 images 1270 × 760, logo 240 × 240, vidéo sur YouTube.
5. Brouillon complet (champs ci-dessus), lancement programmé de 1 à 30 jours à l'avance.
6. Premier commentaire prêt, à poster dès la mise en ligne.
7. Le jour J à 9 h 01 : partager le lien sur les comptes du § 1.9 et auprès des bêta-testeurs (« try it, comment »,
   jamais « upvote ») ; répondre à chaque commentaire jusqu'au soir.
8. Le lendemain : ajouter l'adresse de la page Product Hunt aux `sameAs` (§ 5).

### 3.6 BetaList

- Soumission : https://betalist.com/submit (redirige vers /submissions/new ; connexion par e-mail, Google, Apple
  ou X).
- Conditions relevées (pages Criteria, Submitting, FAQ) : **plus de soumission gratuite** (« all submissions now
  require payment ») ; prix affichés seulement à la fin du formulaire ; remboursement complet et automatique si le
  produit n'est pas retenu ; délai indiqué au choix de la formule. Critères : nouveau pour leur audience (liste
  d'attente, bêta privée ou publique acceptées), jamais présenté (deux passages au plus : avant le lancement et au
  lancement), startup technologique, page d'accueil propre au produit sur son domaine, possibilité de s'inscrire ou
  de rejoindre la liste. Lien vers le site « full link credit » (suivi).
- Chapote CM remplit les critères (bêta privée avec liste d'attente, page d'accueil propre). C'est payant : à décider
  par Nathan une fois le prix vu.

Champs :

| Champ | Texte |
|---|---|
| Product name | Chapote CM |
| Pitch (une phrase concrète) | `Chapote CM schedules one video or post to YouTube, Instagram, Threads, Facebook, LinkedIn, TikTok and your podcast.` |
| Description (un ou deux paragraphes, sans liste) | voir ci-dessous (488) |
| Website URL | https://cm.chapote.fr/ (ou /en une fois en ligne) |
| Icon | `cm/public/icon-512.png` |
| Gallery | 4:3, par exemple 800 × 600 : planning, publication, statistiques |
| Topics (5 au plus, par pertinence) | Social Media, Marketing, Productivity, Podcasting, Artificial Intelligence |

```text
Chapote CM is a social media scheduler built in France. You upload a video or write a post once, pick a time, and it goes out on YouTube, LinkedIn and your podcast, whose RSS feed Chapote hosts. On TikTok the video lands as a draft or private post while TikTok's audit runs, and Instagram, Threads and Facebook work for beta accounts until Meta opens them to everyone. A weekly schedule shows every post's status, and analytics and comments sit in one place. Free during the private beta.
```

## 4. MCP : registre officiel et annuaires

### 4.1 Le serveur MCP de cm, tel qu'il est dans le code

| Élément | Valeur | Source |
|---|---|---|
| Adresse | `https://cm.chapote.fr/mcp` | `cm/src/core/mcp-access.ts` (`mcpConnectorUrl`), `api/src/core/config.py` (`cm_user_mcp_resource`) |
| Transport | **Streamable HTTP**, sans état, réponses JSON | `api/src/services/cm_user_mcp.py` (`StreamableHTTPSessionManager(json_response=True, stateless=True)`) |
| Relais | nginx de cm : `/mcp` → API `/api/cm/user-mcp` | `cm/nginx.conf` |
| Authentification | OAuth 2.1 : découverte RFC 9728 et RFC 8414, inscription dynamique RFC 7591, PKCE S256, révocation | `api/src/routers/cm_user_mcp_oauth.py` |
| Découverte | `https://cm.chapote.fr/.well-known/oauth-protected-resource/mcp`, `https://cm.chapote.fr/.well-known/oauth-authorization-server/mcp` | idem |
| Portées | `content:read`, `content:write`, `community:read`, `community:write` | idem |
| Outils | 59 outils (Content Manager, Community Manager, `my_access`) | `cm/src/core/mcp-tools.ts` |
| Nom court des clients | `chapote-cm` | `cm/src/core/mcp-access.ts` (`MCP_SERVER_NAME`) |

Vérifié en production : `POST https://cm.chapote.fr/mcp` sans jeton répond 401 avec
`WWW-Authenticate: Bearer resource_metadata="https://cm.chapote.fr/.well-known/oauth-protected-resource"`, et la
découverte répond avec la ressource `https://cm.chapote.fr/mcp`.

**Accès** : le connecteur sert à un compte de la bêta dont l'interrupteur « MCP disponible » est allumé
(`api/src/services/cm_features.py`, `mcp_enabled`), allumé d'office à l'activation du compte et réglable depuis le
profil de la personne dans l'administration ; une personne en liste d'attente voit une page de refus. Le MCP est ouvert à tous les
comptes de la bêta : la condition pour publier dans le registre et les annuaires est remplie. Mention à employer
partout : « inclus pour les comptes de la bêta » / « included for beta accounts ».

### 4.2 Registre MCP officiel (registry.modelcontextprotocol.io)

Ce que dit la documentation officielle (dépôt modelcontextprotocol/registry, `docs/modelcontextprotocol-io/`) :

- Le registre est **en préversion** (« breaking changes or data resets may occur »).
- Un serveur distant se déclare par `remotes` dans `server.json`, sans `packages` ; il doit être joignable
  publiquement. Le transport conseillé est `streamable-http` (SSE est déprécié).
- Le registre vérifie l'**espace de noms**, jamais l'adresse du serveur.
- Vérification par domaine : nom de la forme `<domaine inversé>/<nom>`. **DNS** : enregistrement TXT à la **racine**
  du domaine donné (jamais sous `_mcp-auth.`), qui donne aussi tous les sous-domaines (`fr.chapote/*` et
  `fr.chapote.*`). **HTTP** : fichier `https://<domaine>/.well-known/mcp-registry-auth`, qui ne donne que ce domaine
  exact (code du registre : `allowSubdomains := false` pour HTTP, `true` pour DNS).
- `description` : 100 caractères au plus ; une version publiée ne se modifie plus : pour changer un texte, publier
  une nouvelle `version`.
- Les identifiants du jeton du registre expirent en cinq minutes : `login` juste avant `publish`.

Nom retenu : **`fr.chapote.cm/chapote-cm`** (domaine cm.chapote.fr inversé, et le nom court déjà donné aux clients
VS Code et Cursor).

`server.json` proposé (aussi dans [mcp/server.json](mcp/server.json), validé contre le schéma
`2025-12-11/server.schema.json`) :

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "fr.chapote.cm/chapote-cm",
  "title": "Chapote CM",
  "description": "Schedule and publish social posts, read analytics and handle comments in your Chapote CM account.",
  "version": "1.0.0",
  "websiteUrl": "https://cm.chapote.fr/connecteur-mcp",
  "icons": [
    {
      "src": "https://cm.chapote.fr/icon-512.png",
      "mimeType": "image/png",
      "sizes": ["512x512"]
    }
  ],
  "remotes": [
    {
      "type": "streamable-http",
      "url": "https://cm.chapote.fr/mcp"
    }
  ]
}
```

Choix faits : pas de `repository` (le dépôt n'est pas public) ; pas de `headers` (OAuth découvert par le client,
aucune clé à fournir) ; `websiteUrl` sur la page française, la seule en ligne : à remplacer par
`https://cm.chapote.fr/en/mcp-connector` dans une version 1.0.1 une fois la page anglaise déployée.

#### DNS ou HTTP : lequel pour cm.chapote.fr

**Le plus simple : DNS, sur `chapote.fr`.** La zone est chez OVH (serveurs `dns109.ovh.net`, `ns109.ovh.net`) et
porte déjà des TXT de vérification (Google, Facebook, TikTok) : un TXT de plus à la racine, sans déploiement. Comme
DNS donne les sous-domaines, `--domain chapote.fr` couvre `fr.chapote.cm/chapote-cm`, et plus tard d'autres serveurs
de Chapote (emails.chapote.fr…).

HTTP sur cm.chapote.fr marcherait aussi, mais demande un déploiement : aujourd'hui
`https://cm.chapote.fr/.well-known/mcp-registry-auth` répond **200 en HTML** (le repli de nginx sert la coquille de
l'app), ce qui fait échouer la vérification. Il faudrait ajouter le fichier `cm/public/.well-known/mcp-registry-auth`
(servi tel quel par `try_files $uri`), le livrer, puis vérifier qu'il répond en texte, sans redirection, et que
l'adresse n'a pas d'AAAA injoignable (aujourd'hui : une seule adresse IPv4, pas d'AAAA).

#### Commandes pour Nathan (méthode DNS)

Dans un terminal bash avec OpenSSL 3 (Git Bash, WSL, Linux ; sur macOS, l'OpenSSL de Homebrew). La clé privée reste
sur la machine de Nathan, hors de tout dépôt.

1. Installer `mcp-publisher` :

   ```bash
   # Linux, WSL, macOS
   curl -L "https://github.com/modelcontextprotocol/registry/releases/latest/download/mcp-publisher_$(uname -s | tr '[:upper:]' '[:lower:]')_$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/').tar.gz" | tar xz mcp-publisher && sudo mv mcp-publisher /usr/local/bin/
   ```

   ```powershell
   # Windows (PowerShell), puis placer mcp-publisher.exe dans un dossier du PATH
   $arch = if ([System.Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -eq "Arm64") { "arm64" } else { "amd64" }; Invoke-WebRequest -Uri "https://github.com/modelcontextprotocol/registry/releases/latest/download/mcp-publisher_windows_$arch.tar.gz" -OutFile "mcp-publisher.tar.gz"; tar xf mcp-publisher.tar.gz mcp-publisher.exe; rm mcp-publisher.tar.gz
   ```

2. Créer la paire de clés et afficher l'enregistrement TXT :

   ```bash
   MY_DOMAIN="chapote.fr"
   openssl genpkey -algorithm Ed25519 -out key.pem
   PUBLIC_KEY="$(openssl pkey -in key.pem -pubout -outform DER | tail -c 32 | base64)"
   echo "${MY_DOMAIN}. IN TXT \"v=MCPv1; k=ed25519; p=${PUBLIC_KEY}\""
   ```

3. Dans l'espace client OVH : Domaines → chapote.fr → Zone DNS → Ajouter une entrée → TXT ; sous-domaine **vide**
   (racine), valeur `v=MCPv1; k=ed25519; p=<PUBLIC_KEY>`. Ne toucher à aucun autre TXT. Attendre la propagation, puis
   vérifier :

   ```bash
   dig TXT chapote.fr +short
   # ou, sans dig :
   curl -s "https://dns.google/resolve?name=chapote.fr&type=TXT"
   ```

4. Valider, se connecter, publier, depuis le dossier qui contient `server.json` (copie de `docs/mcp/server.json`) :

   ```bash
   mcp-publisher validate
   MCP_PRIVATE_KEY="$(openssl pkey -in key.pem -noout -text | sed -n '/priv:/,/pub:/p' | sed '1d;$d' | tr -d ' :\n')" \
     mcp-publisher login dns --domain "chapote.fr"
   mcp-publisher publish
   ```

5. Vérifier :

   ```bash
   curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=fr.chapote.cm/chapote-cm"
   ```

6. Garder `key.pem` dans un coffre (gestionnaire de mots de passe) : il sert à chaque nouvelle version. Clé perdue
   ou exposée : retirer le TXT, en créer une autre.

Variante HTTP (seulement si le DNS est impossible) : même étape 2 sans le `echo` DNS, puis
`echo "v=MCPv1; k=ed25519; p=${PUBLIC_KEY}" > mcp-registry-auth`, fichier livré à
`https://cm.chapote.fr/.well-known/mcp-registry-auth`, contrôle par
`curl -sS -o - -w '\n%{http_code}\n' -H 'Accept: text/plain' -A 'mcp-registry/1.0' https://cm.chapote.fr/.well-known/mcp-registry-auth`,
puis `mcp-publisher login http --domain "cm.chapote.fr"` (même `MCP_PRIVATE_KEY`) et `mcp-publisher publish`.

Retirer plus tard : `mcp-publisher status --status deleted --all-versions --message "…" fr.chapote.cm/chapote-cm`
(caché des listes, jamais effacé de l'historique).

### 4.3 PulseMCP

Les soumissions sont suspendues (« We are not accepting new MCP server or client submissions right now ») ; PulseMCP
conseille de publier dans le registre officiel, qu'il reprendra tout seul à la réouverture. Rien à faire de plus que
le § 4.2.

### 4.4 Glama

- Conditions relevées (FAQ de Glama) : un serveur hébergé n'a pas besoin de dépôt ; **aucune soumission séparée si le
  serveur est dans le registre officiel** : Glama reprend chaque heure les adresses Streamable HTTP publiées, sans
  revue manuelle. Sinon : https://glama.ai/mcp/connectors → **Add Server** → onglet **Hosted endpoint** (nom,
  description courte, adresse HTTPS en streamable-http), revue, puis lien de revendication par e-mail.
- Revendiquer la fiche (gratuit) : pour un nom `fr.chapote.cm/…`, prouver `cm.chapote.fr` par un TXT à
  `_glama-claim.cm.chapote.fr` (le plus simple, chez OVH, à côté du TXT du registre) ou par
  `https://cm.chapote.fr/.well-known/glama.json` contenant le jeton `"claim": "glama_claim_…"` affiché par Glama.
- Compte de test : un serveur OAuth s'y liste, mais Glama demande ensuite un **compte de test** (Admin → Test Profile
  → OAuth 2.0 → « Authenticate with OAuth ») : compte dédié, au moins de droits possible (lecture seule), sans données
  réelles de clients, sans action facturable. Glama ne s'en sert que pour le contrôle horaire (ouverture de session et
  liste des outils, jamais d'appel d'outil). Il faut donc un compte cm de démonstration avec l'accès MCP ouvert :
  interrupteur « MCP disponible » allumé sur son profil (administration → Utilisateurs), sinon le contrôle de Glama échoue.
- Texte si la soumission manuelle est nécessaire :
  - Name : `Chapote CM`
  - Description : `Schedule and publish social posts, read analytics and handle comments in your Chapote CM account.`
  - URL : `https://cm.chapote.fr/mcp`

Glama compte pour la liste « awesome-mcp-servers », qui exige un lien vers la fiche Glama, mais cette liste ne prend
que des dépôts GitHub publics installables : Chapote CM relève d'awesome-remote-mcp-servers (§ 4.6).

### 4.5 mcp.so

- Soumission : https://mcp.so/submit, type **Remote Server**, connexion requise (bouton « Sign In »).
- Conditions relevées : gratuit avec revue (« free review »), ou **69 $** une fois pour une publication sans revue,
  un badge vérifié, une mise en avant et un lien suivi. Le formulaire affiche « Repository URL » (obligatoire) et
  « Name » ; pour un serveur distant, la page parle d'« a hosted endpoint URL ». Sans dépôt public, mettre l'adresse
  du serveur ou de la page /connecteur-mcp si le champ l'accepte ; sinon, la soumission gratuite n'est pas possible
  telle quelle (point non vérifiable sans compte).
- Texte :
  - Name : `Chapote CM`
  - URL : `https://cm.chapote.fr/mcp`
  - Description : `Remote MCP server (Streamable HTTP, OAuth 2.1) for Chapote CM, a social media scheduler, included for beta accounts: read your schedule, analytics and comments, and create, schedule or publish posts on YouTube, LinkedIn, podcasts, TikTok (drafts during its audit), and Instagram, Threads and Facebook for beta accounts.`
  - Page : `https://cm.chapote.fr/connecteur-mcp`

### 4.6 awesome-remote-mcp-servers (github.com/jaw9c/awesome-remote-mcp-servers)

- Conditions relevées (README et CONTRIBUTING) : liste choisie, serveurs officiels de préférence ; prêts pour la
  production, maintenus, sûrs (OAuth 2.0 exigé, OAuth 2.1 du protocole MCP), fiables, avec un canal de support. Un
  **🔐** après « OAuth2.1 » signale l'absence d'inscription dynamique : cm la gère, donc pas de 🔐. Contribution par
  fork et pull request qui ajoute une ligne au tableau du README (ordre alphabétique) ; la PR explique pourquoi le
  serveur remplit les critères, comment il sert en production, et ses points forts.
- Catégorie : la liste des catégories du CONTRIBUTING est courte (Language Models, Software Development,
  RAG-as-a-Service, Payments, Data Analysis, Other), mais le tableau emploie déjà `Social Media` (TweetSave) :
  prendre `Social Media`.

Ligne à ajouter, entre « Carbon Voice » et « Circleback » :

```markdown
| Chapote CM | Social Media | `https://cm.chapote.fr/mcp` | OAuth2.1 | [Chapote](https://cm.chapote.fr/connecteur-mcp) |
```

Titre de la PR : `Add Chapote CM (social media scheduling)`

Texte de la PR (en) :

```text
Adds Chapote CM, the official remote MCP server of Chapote CM (https://cm.chapote.fr), a social media scheduler made in France.

Why it fits the list
- Official: run by Chapote, the company behind the product, on its own domain.
- Remote only: Streamable HTTP at https://cm.chapote.fr/mcp, stateless, no package to install.
- Security: OAuth 2.1 with discovery (RFC 9728 / RFC 8414), dynamic client registration (RFC 7591), PKCE S256 and token revocation. The assistant acts with the user's own rights; users pick which apps and whether it is read-only or read-and-act, see every connected client with a log of its calls, and can revoke any of them. Write tools carry MCP annotations so clients ask for confirmation.
- Production: the same server powers the "Chapote CM" connector documented at https://cm.chapote.fr/connecteur-mcp (Claude, ChatGPT, Perplexity, Mistral, VS Code, Cursor, Claude Code).

What it does
59 tools: read the posting schedule, analytics and comments; create, schedule, publish, cancel or retry posts on YouTube, LinkedIn and podcasts, TikTok (as drafts or private posts during TikTok's audit), and Instagram, Threads and Facebook for beta accounts; reply to, hide or label comments.

The connector is included for beta accounts.

Support: contact@chapote.fr, feedback form at https://cm.chapote.fr/avis.
```

Prérequis : un compte GitHub pour forker ; le MCP est ouvert à tous les comptes de la bêta (§ 4.1).

## 5. Checklist

Temps estimés pour une personne qui a déjà ses accès.

### Nathan

| # | Action | Prérequis | Temps |
|---|---|---|---|
| 1 | G2 : nouvelle description, HQ France, handle X, captures (§ 2.1) | accès my.G2 | 20 min |
| 2 | Trustpilot : nom « Chapote CM », pays France, description, logo (§ 2.2) ; support si bloqué | accès Trustpilot Business | 15 min |
| 3 | AlternativeTo : compte, « Suggest new application », puis « Suggest alternative » sur Metricool, Buffer, Hootsuite ; demande d'accès développeur avec contact@chapote.fr (§ 3.1) | e-mail vérifié | 30 min |
| 4 | Capterra, GetApp, Software Advice depuis my.G2 → Manage Listings (§ 3.3) | même compte que G2 | 30 min |
| 5 | Appvizer : compte éditeur, puis fiche sous 24 h (§ 3.4) | — | 15 min + 40 min |
| 6 | SaaSHub : soumission (§ 3.2) | compte | 20 min |
| 7 | Fait : MCP ouvert à tous les comptes de la bêta (§ 4.1) | — | — |
| 8 | Registre MCP : clé, TXT chez OVH, `validate`, `login dns`, `publish` (§ 4.2) | point 7 | 30 min + propagation |
| 9 | Glama : vérifier la reprise depuis le registre (jusqu'à une heure), revendiquer par TXT `_glama-claim.cm.chapote.fr`, compte de test (§ 4.4) | points 8 et 14 | 30 min |
| 10 | mcp.so : soumission gratuite « Remote Server » (§ 4.5) | compte | 10 min |
| 11 | awesome-remote-mcp-servers : fork, ligne, PR (§ 4.6) | points 7 et 8, compte GitHub | 20 min |
| 12 | BetaList : voir le prix, décider (§ 3.6) | — | 20 min |
| 13 | Product Hunt : décider l'accès des visiteurs, préparer le brouillon, programmer (§ 3.5) | pages anglaises en ligne | 2 h + la journée du lancement |
| 14 | Créer un compte cm de démonstration, lecture seule, sans données réelles, MCP ouvert (pour Glama) | — | 15 min |

### Un agent, ensuite, dans le code (chacun avec sa user story)

| # | Action | Fichiers |
|---|---|---|
| A | Déployer les pages anglaises, guides et alternatives, puis vérifier qu'elles sont dans le plan du site en production | `cm/` (livraison avec l'accord de Nathan) |
| B | Ajouter aux `sameAs` du JSON-LD chaque fiche publiée (AlternativeTo, Capterra, Product Hunt, Trustpilot, registre MCP, Glama…), avec son adresse réelle | `cm/src/public-head.ts` |
| C | Si Nathan choisit HTTP plutôt que DNS : poser `cm/public/.well-known/mcp-registry-auth` avec la clé publique qu'il fournit (jamais la clé privée), et le `glama.json` de revendication si besoin | `cm/public/.well-known/` |
| D | Si Nathan accepte un badge d'annuaire (SaaSHub vérifié) : l'ajouter au pied de page | `cm/src/landing/PiedDePage.tsx` |
| E | Une fois `/en/mcp-connector` en ligne : `server.json` en 1.0.1 avec ce `websiteUrl` (Nathan republie) | `docs/mcp/server.json` |
| F | Tenir ce kit à jour quand `fonctionnalites.ts` change (ouverture Meta, fin de l'audit TikTok, ouverture de la bêta) | `docs/REFERENCEMENT-KIT.md` |

## 6. Points non vérifiables

- **Trustpilot** : le centre d'aide (application JavaScript) ne s'est pas affiché à mes outils ; le chemin des menus
  vient d'extraits de ses articles.
- **SaaSHub** : pages de soumission et FAQ bloquées (403) ; conditions reprises de l'étude et de sources secondaires.
- **Capterra / GetApp / Software Advice** : coût d'une fiche de base et présence de ces places de marché dans
  Manage Listings pour Chapote CM non visibles sans connexion.
- **Appvizer** : l'adresse d'inscription donnée par son aide a répondu 404 à mon outil.
- **BetaList** : prix et délai affichés seulement en fin de formulaire, après connexion.
- **mcp.so** : comportement du champ « Repository URL » pour un serveur distant sans dépôt public, non visible sans
  compte.
- **Product Hunt** : l'aide ne dit pas si un produit en liste d'attente peut être mis en avant ; elle dit seulement
  qu'une bêta fermée que personne ne peut rejoindre convient mal.
- **G2** : noms exacts des catégories à demander, à lire dans my.G2.
- **AlternativeTo** : délai de la file normale non communiqué ; prix de la revue prioritaire affiché au paiement.
