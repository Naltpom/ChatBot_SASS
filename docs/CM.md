# Gestion des réseaux sociaux — cm.chapote.fr

Planning et publication d'une vidéo sur plusieurs comptes TikTok, YouTube (Shorts et vidéos longues), Instagram (Reels), Threads et
Pages Facebook (Threads et Facebook acceptent aussi image et texte ; Threads, le carrousel),
maintenant ou à une heure précise, et chiffres de chaque compte (abonnés, vues, vidéos récentes).
Même compte que chapote.fr et music.chapote.fr (cookie de session sur `chapote.fr`, `X-Chapote-App: cm`).

## Architecture

- **Front** `cm/` (Vite + React), servi par le service compose `cm` (nginx) sur `127.0.0.1:${CM_PORT:-3003}`.
  Son nginx relaie `/api/cm/`, `/api/tiktok/`, `/api/youtube/` et les routes de connexion
  (`/api/auth/(login|register|google|logout|me|…|2fa/login/totp|2fa/login/recovery)`) vers `api` : même origine, pas de CORS.
  Clé partagée `CM_PROXY_KEY` : vraie IP du visiteur (`X-Cm-Client-IP`) pour les limiteurs.
- **API** `api/src/routers/cm*.py`, `services/cm_*.py`, `models/cm.py` (migration `f1a2b3c4d5e6`). Mêmes règles de
  tenant que TikTok / YouTube : `org_id` absent = espace perso.
  Depuis la fusion du 01/12/2026 (docs/CM_FUSION_SPEC.md), `org_id` désigne un tiroir relatif à la personne qui
  appelle : `null` = le sien, `-N` = celui de la personne N (groupes partagés avec elle), un ancien id d'équipe > 0 est
  traduit pour toujours en son propriétaire (contrat des routines : docs/CM_ROUTINES.md, section 0). Plus aucune
  donnée cm n'est rangée dans une équipe (migration appliquée le 01/12/2026, ménage fait : docs/CM_FUSION.md).
  Le code commun ne connaît aucune plateforme par son nom : il passe par le registre des plateformes (ci-dessous).
- **Registre des plateformes (API)** `api/src/cm/platforms/` :
  - `__init__.py` : le registre. `platforms.get(nom)` (lève `UnknownPlatform`, à la fois `KeyError` et `ValueError`),
    `platforms.find(nom)` (`None` si inconnu), `platforms.ALL` / `platforms.NAMES` (ordre fixe : tiktok, youtube,
    instagram, threads, facebook ; c'est l'ordre des comptes, des relevés, des clés JSON et des messages 422, à ne pas
    changer), `platforms.INBOX` (plateformes à commentaires), `PlatformName` (le `Literal` des routes : mêmes 422 et
    même OpenAPI qu'avant), `mapping(attr)`, `by_model`, `kind_platforms()`. `register()` / `registered()` servent aux
    tests (plateforme factice).
  - `base.py` : l'interface `PlatformAdapter`, plus les utilitaires communs (`bad`, `_slugify`, `_link`…) et les
    exceptions de publication (`Fail`, `Retry`, `Later`). Un adaptateur incomplet lève `TypeError` à l'import :
    l'API ne démarre pas.
  - `tiktok.py`, `youtube.py`, `instagram.py`, `threads.py`, `facebook.py` : une classe `Adapter` par plateforme, qui
    regroupe tout ce qui en dépend :
    - identité : modèle du compte, libellés FR, clé externe, colonnes de nom ;
    - affichage : nom, slug, avatar, lien du profil ;
    - état du compte : statut, permissions manquantes, chiffres disponibles, publication possible ;
    - publication : natures acceptées, `normalize_options`, `reusable_options` (clés reprises par Chain d'une cible à
      la suivante du même compte, docs/CM_CHAIN_PLATFORMS.md), contrôles vidéo/image, `dispatch`, `follow` ;
    - chiffres : `sync_stats` ;
    - jetons : `clear_tokens`, renouvellement, `valid_token` ;
    - boîte de réception : capacités, lecture des commentaires, répondre / masquer / réponse privée, messages privés
      (Instagram, Facebook) ;
    - conformité : `parse_signed_request` (vérifié avec la clé de l'app concernée), effacement du profil.
  - Les clients HTTP restent à part (`services/tiktok_service.py`, `youtube_service.py`, `instagram_service.py`,
    `threads_service.py`, `facebook_service.py`, `meta_graph.py`) : l'adaptateur les appelle par attribut de module
    (`ig.private_reply(...)`), ce qui garde les `monkeypatch` des tests valables.
  - Ce paquet n'importe ni `cm_service`, ni `cm_jobs`, ni `cm_inbox`, ni les routeurs au niveau module (cycles
    d'import) : imports paresseux dans les méthodes.
  - `services/cm_service.py`, `cm_jobs.py`, `cm_inbox.py` gardent leurs noms historiques (`MODELS`, `ACCOUNT_LABEL`,
    `SERVICES`, `_DISPATCH`, `INBOX_MODELS`…), désormais construits depuis le registre.
  - `models/cm.py` garde `PLATFORMS` et `KIND_PLATFORMS` en littéraux (le registre importe les modèles) ; un test
    vérifie qu'ils sont égaux au registre.
- **Connexion OAuth** : les routes restent dans leur routeur (`routers/tiktok.py`, `youtube.py`, `cm.py` pour
  Instagram, `cm_meta.py` pour Threads et Facebook). Leur logique commune est dans `cm/core/oauth.py` :
  - `start` / `verify_state` : state JWT signé, à usage unique (Redis), scope `oauth_state_scope` de l'adaptateur ;
  - `attach_account` / `finish_connect` : choix de la ligne du compte, reconnexion ;
  - `revoke_local` / `disconnect` : déconnexion (jetons effacés, publications à venir annulées, journal) ;
  - `signed_user` : rappels Meta (désautorisation, suppression) des 3 plateformes Meta, 403 si la signature ne
    correspond pas, 400 sans user_id.
  Les jetons sont chiffrés en base et jamais journalisés.
- **Registre des plateformes (front)** :
  - `shared/cm-core/socle/platforms.ts` : ce qui est identique au site et à l'app (ordre, nom, drapeau de `/config`, famille
    OAuth, routes de déconnexion, natures par défaut, capacités, lien du profil et du contenu publié). Source unique :
    `node shared/sync.mjs` le recopie dans `cm/src/core/` et `mobile/src/core/` (la CI lance `--check`).
  - Site : `cm/src/platforms.ts` (couleur, logo, lien publié à la main, textes de connexion et de mise à niveau,
    fiche du compte, messages) et `cm/src/apps/content/composer/platforms.ts` + `cm/src/composer/<id>.tsx` (panneau d'options du
    Composer, à part pour ne charger les panneaux qu'avec les pages qui publient). Couleurs : `--<id>` et `.dot-<id>`
    dans `cm/src/styles.css`.
  - App : `mobile/src/lib/platforms.ts` (fichier pur, testé sous Node : couleurs, logo, textes, réglages du Composer)
    et `mobile/src/lib/platforms-ui.tsx` (composants : panneau d'options, carte de la fiche).
  - Le reste du code lit ces registres (`can(p, 'capacité')`, `cmPlatform(p)`, `appPlatform(p)`) : pas de
    `platform === 'x'` ailleurs.
- **Publication** : `CmPost` (la vidéo, dans le magasin des médias : bucket privé S3 en production, volume privé
  `cm_media` avec `CM_MEDIA_STORE=local` ; [STOCKAGE_MEDIAS.md](STOCKAGE_MEDIAS.md)) + une `CmTarget` par compte
  (heure, options, statut). Les boucles de fond (`services/schedulers.py`) tournent en production dans le
  service `worker` (`python -m src.worker`, même image que l'API, `SCHEDULERS_IN_API=false` pour l'API), pas dans
  les process de l'API ; en développement et en tests, dans l'API. À l'heure dite, la boucle d'envoi
  (`cm_jobs.dispatch_loop` : toutes les 15 s calées sur l'horloge,
  à part du tick de fond pour qu'aucune tâche lente ne la retarde ; un seul passage à la fois (verrou Postgres) ; 6 envois en
  parallèle dans l'API, `CM_WORKER_DISPATCH_CONCURRENCY` (200) dans le worker, sur sa propre réserve de `CM_WORKER_DB_POOL` (20) connexions :
  aucun envoi ne tient de connexion pendant un appel à une plateforme (transaction close avant, réécriture courte
  après ; vidéo de la bibliothèque réservée par publication le temps du téléchargement Drive, sans verrou de ligne) ; l'un après l'autre pour un même compte, ou un même tenant sur TikTok et YouTube ; prise en charge atomique ;
  notifications des cibles traitées envoyées aussitôt ; une plateforme en publication manuelle ne télécharge pas la
  vidéo) :
  - TikTok : relit les options du créateur (confidentialité proposée, durée max), copie la vidéo et crée une `tiktok_posts`
    que le module TikTok envoie (Direct Post ou brouillon) ;
  - YouTube : crée une `youtube_posts` que le module YouTube envoie (quota `YOUTUBE_DAILY_POSTS` respecté) ; la vidéo
    du post est copiée par la tâche d'envoi (`youtube_jobs.process_post`), pas par le tick. Une vidéo de plus de 180 s
    est une vidéo longue (12 h au plus, 15 min pour une chaîne non vérifiée) : publique et programmée à plus d'1 h sur
    une chaîne qui a `youtube.force-ssl`, elle part à l'avance, en privé avec `publishAt` (`services/youtube_ahead.py`,
    crochet d'adaptateur `upload_ahead` appelé à chaque tick, deux envois par tick et deux en cours au plus), qui la
    retire de YouTube si la cible ne doit plus sortir (annulation, Diffusion coupée, droit retiré, nouvel essai,
    remplacement, déconnexion : crochets `before_retry`, `withdraw_for_replace`, `before_disconnect` ; pas retirée à
    temps, la cible suit sa sortie au lieu d'être arrêtée : crochet `departure_too_late`). Sa miniature est
    la couverture du post (`services/youtube_thumbnail.py`). Après l'envoi, `services/youtube_sync.py` reporte ce qui
    change dans cm (cible publiée comprise : `editable_online`, crochet `target_changed` pour une vidéo sortie depuis
    plus de 30 jours), relit YouTube Studio et passe la main à `youtube_captions.py` (sous-titres) et
    `youtube_playlists.py` (playlists, premier commentaire). Ces tâches écrivent les options de la cible par
    `services/youtube_target.py` (une modification faite pendant leurs appels à YouTube est gardée) et la terminent
    par `cm/apps/content/targets/state.py` (échec, publication), partagé avec cm_jobs. Les options propres à YouTube Studio
    sont contrôlées par `cm/platforms/youtube_options.py`. Contrat : docs/CM_ROUTINES.md §2 et §3 ;
  - Instagram, connexion officielle : conteneur `REELS` avec un **lien valable 2 h** vers la vidéo (lien présigné du
    bucket, ou `/api/cm/media/{cible}/{exp}/{signature}.mp4` en local ou avec `CM_MEDIA_PROXY=1`), suivi, puis
    `media_publish` ;
  - Instagram, compte géré par la routine : la cible passe « à publier par la routine ».
  Limite de 3 envois simultanés par tenant : au-delà, la cible attend le tick suivant. Échec : vidéo gardée 48 h pour « Réessayer ».
- **Statistiques** (toutes les `CM_STATS_EVERY_HOURS`) : YouTube (`youtube.readonly` : vues, abonnés, 50 dernières vidéos,
  ≈ 3 unités de quota), Instagram officiel (profil, médias récents, insights `views,shares,saved,reach`), TikTok seulement si
  `TIKTOK_EXTRA_SCOPES` contient `user.info.stats` / `video.list` (à poser **après** validation TikTok, puis reconnecter les
  comptes). Relevé quotidien par compte (`cm_account_stats`) + vidéos (`cm_videos`). Compte déconnecté : ses chiffres sont supprimés (le compte, lui, reste : voir « États d'un compte »).
  `GET /api/cm/stats` renvoie toujours `metrics` = les `stats_metrics` de chaque plateforme du registre (Threads et
  Facebook compris, même sans compte de ce type) : le pied de page de Stats (site et app) les liste toutes.
  Il renvoie aussi `groups` : une ligne par groupe visible ayant au moins un compte dans le périmètre, chiffres de ses
  comptes additionnés (un compte de deux groupes compte dans les deux), `platforms`, mêmes `q` / `sort` / `order` que
  le tableau par compte.
- **Écran Stats, commun au site et à l'app** : calculs et ordre du contenu dans `shared/cm-core/socle/stats.ts` (recopié
  dans `cm/src/core/` et `mobile/src/core/`, testé par `stats.test.ts`) : périodes (`overviewDays`, `splitPeriods`,
  `trend`), gains par plateforme, carte des créneaux (`slotGrid`), phrase de résumé (`periodText`), « À retenir »
  (`insights`, textes passés par le `t` du projet, morceaux en gras), choix groupes / comptes (`breakdownMode`) et lignes
  sans publication (`splitIdle`). Chaque projet ne fait que la mise en page : site sur ordinateur = tableau triable et
  colonnes, site sur téléphone et app = listes courtes (5 lignes) ; l'app garde tirer pour actualiser, le site les
  exports TikTok repliés.
- **Page Stats (site)**, de haut en bas : phrase de résumé, alertes (publications en échec, comptes à reconnecter),
  4 chiffres clés (vues faites, abonnés, engagement, publications ; les vues
  comparées à la période d'avant de même durée : `/overview` est lu sur 2 périodes quand elles tiennent dans 365 jours),
  « À retenir » (2 à 4 phrases calculées dans le navigateur : meilleure vidéo, meilleur créneau s'il fait ≥ 1,3 fois la
  moyenne, plateforme qui fait ≥ 40 % des vues, plus forte progression, comptes sans publication), courbe, « Par
  plateforme » (dès 2 plateformes) à côté des meilleurs moments, tableau « Par groupe » (dès 2 groupes, bascule
  Groupes / Comptes) ou « Par compte » (dès 2 comptes) : 10 lignes puis « Voir plus », lignes sans publication
  repliées, une ligne choisit ce groupe / ce compte dans la barre « Afficher ». Vidéos qui marchent (6), puis replis :
  exports TikTok Studio (provisoire) et sources des chiffres.
  `GET /api/cm/config` les donne aussi (`stats_metrics`) pour les cartes de plateforme du planning (site et app) ;
  le repli du registre commun (`shared/cm-core/socle/platforms.ts` → `metrics`) est vérifié égal par
  `api/tests/test_cm_planning_menu.py`.
- **Menu des cartes du planning** (appui long dans l'app, « ⋯ » / clic droit / clavier sur le site ; logique commune
  `shared/cm-core/socle/planning-actions.ts`) : les actions portent sur les cibles DE LA CARTE ; la publication est relue
  (`GET /posts/{id}`, qui donne `hidden_targets` : cibles sur des comptes que la personne ne voit pas) au choix d'une
  action. « Supprimer » (sur toute carte, passée ou à venir) annule chaque cible confirmée pas encore partie, retire
  du calendrier ce qui est en ligne (`DELETE /targets/{id}/published`, `DELETE /videos/{id}`, `cm/apps/content/posts/remove.py` :
  rien n'est supprimé chez les plateformes, la publication reste en ligne), puis, si la carte montre toute la publication et qu'il n'en reste rien,
  `DELETE /posts/{id}?only_targets=…` : seules ces cibles peuvent être annulées (une cible ajoutée depuis la
  confirmation reste), `deleted` dit si plus rien n'est à venir (fichier effacé). Fait par une personne, c'est
  définitif : `cm_targets.removed_at` (la routine ne rajoute pas la plateforme, la référence reste prise) et
  `cm_removed_videos` (le relevé ne recrée pas la carte). La confirmation dit, pour ce qui est en ligne, qu'il reste
  en ligne sur chaque plateforme. `GET /calendar` donne la nature de
  la publication (`post_kind`, `item_count`) sur les cibles et sur les vidéos relevées d'une publication Chapote.
- **Fichiers d'une publication et miniature en base** (fiche Publication et fiche Brouillon, site et app ; logique
  d'affichage commune `shared/cm-core/socle/post-preview.ts`). Champs ajoutés à chaque publication rendue
  (`GET /posts/{id}`, `GET /posts`, `GET /drafts`), tous additifs :
  - `mime_type` : type du fichier principal (vidéo, image, son), null s'il n'y en a pas ;
  - `media_available` : fichier principal lisible sur le serveur, dans la bibliothèque ou dans l'archive du Drive
    (faux s'il est perdu partout, si le Drive n'est pas configuré ou si le dossier de la bibliothèque a été retiré ;
    vrai pour un son effacé encore servi par son épisode de podcast) ; carrousel : au moins une diapo lisible ;
    toujours faux pour un texte, un sondage, un texte long ou un fil ;
  - `items` : diapos d'un carrousel, `[{index, mime, duration_sec, available}]` (`index` 0 = la première), jamais de
    chemin serveur ; `[]` pour toute autre nature ;
  - `preview` : `{url, width, height}` de la miniature en base, ou null (texte, sondage, texte long, fil, aucune
    source). `url` = `/api/cm/posts/{id}/preview?v=<updated_at en millisecondes depuis l'époque Unix>`, qui change
    quand elle est refaite.

  Routes (mêmes droits que la fiche ; publication non visible : 404) :
  - `GET /posts/{id}/video` : fichier principal quelle que soit la nature, avec son type et sa vraie extension
    (`cm-<id>.mp4|mov|jpg|png|webp|mp3|m4a`) ; plus sur le serveur : relu depuis la bibliothèque ou l'archive du Drive
    (`archive.video_id`, sans jamais toucher la relance d'une publication) ; son d'un podcast effacé : celui de
    l'épisode. 404 pour un texte, un carrousel, ou un fichier perdu partout.
  - `GET /posts/{id}/items/{index}` : diapo `index`, relue depuis le Drive (`archive.items[index].id`) si elle n'est
    plus sur le serveur ; 404 hors bornes ou perdue partout ; `Cache-Control: private`.
  - `GET /posts/{id}/preview` : WebP de la miniature en base, `ETag`, 304 sur `If-None-Match` ;
    `Cache-Control: private, max-age=31536000, immutable` quand `v` est le bon, `private, no-cache` sinon. Absente :
    faite tout de suite si une source existe, sinon 404.
  - `POST /posts/{id}/download-link?kind=video|thumbnail|item&index=i` : lien signé 10 min
    `/api/cm/dl/{id}/{kind}/{exp}/{sig}` (`kind` = `video`, `thumbnail` ou `item-<i>` : l'index est signé) ;
    `kind=item` sans `index` : 400, hors bornes : 404. `GET /posts/{id}/thumbnail` ne change pas.

  Miniature en base (`cm/apps/content/posts/preview.py`, table `cm_post_previews` : une ligne par publication, octets à
  part pour que les listes ne les chargent jamais) : WebP inscrit dans 480×854, qualité 70 baissée jusqu'à 40 puis
  image réduite pour tenir dans 60 Ko, largeur et hauteur gardées. Source : vidéo et story en vidéo, la couverture
  (serveur, archive du Drive, image du dossier de la bibliothèque) sinon l'image de la vidéo du serveur à l'instant
  choisi ; image et story en photo, l'image ; carrousel, la première diapo ; son, la couverture sinon l'image de
  l'épisode ; en dernier, la miniature relevée sur la plateforme. Une vidéo n'est jamais relue depuis le Drive pour
  cela. Faite dans une session à part, après la réponse ou en tâche de fond (la requête ou l'étape n'attend ni
  ffmpeg ni le Drive), à la réception du fichier (envoi du Composer, vidéo de la bibliothèque), au renvoi de la
  vidéo, à une nouvelle couverture et au changement de l'instant de la miniature ; à la création d'une publication
  par Clip Maker, par la programmation automatique de Proto Cut (attendue par son processus de travail) ou par une
  brique Chain (vidéo de la bibliothèque, fichier reçu par son adresse). Une publication restée sans miniature a
  `preview: null` (les clients ne demandent alors pas `GET /posts/{id}/preview`) jusqu'au prochain rattrapage. Un
  résultat calculé sur une couverture, un fichier ou un instant qui ont changé entre-temps n'est pas écrit : il est
  refait une fois depuis les nouvelles sources ; une couverture ou un fichier seulement effacés du serveur ou
  recopiés depuis le Drive ne le rendent pas périmé. Image de plus de 50 millions de pixels une fois décodée : pas
  de miniature. Elle ne remplace jamais le fichier principal.
  Rattrapage au déploiement : `cd api && python -m src.services.cm_post_preview rattrapage` (publications prêtes à
  fichier sans miniature ; résumé « faites / déjà là / sans source » ; relancé, il ne refait rien de ce qui est en
  base).
- **Exports TikTok Studio** (Stats → repli « Exports TikTok Studio » → « Importer un export TikTok », `POST /api/cm/accounts/tiktok/{id}/export`,
  `cm/apps/content/exports/service.py`) : en attendant les statistiques de l'API TikTok, on dépose les .zip de TikTok Studio
  (Vue d'ensemble, Contenu, Spectateurs, Abonnés ; .xlsx ou .csv acceptés). Jours stockés dans `cm_export_days` (dates
  « 22 novembre » sans année : reconstituées à rebours depuis aujourd'hui), vidéos dans `cm_videos`. **L'API gagne
  toujours** : l'import ne complète que les chiffres que l'API n'a pas donnés (`source` / `stats_source` = `export`), et
  un relevé de l'API remplace ceux de l'export ; tant que l'API ne donne rien, le relevé du jour reprend les derniers
  chiffres importés (30 jours au plus). Les visites du profil et les spectateurs (que l'API ne donne pas) alimentent la
  carte « Vues → profil → abonnés » (`GET /api/cm/stats/funnel`). Mêmes droits qu'« Actualiser les chiffres ».

## Ajouter une plateforme

Exemple : une plateforme `mastodon`. Rien d'autre à toucher que les fichiers ci-dessous ; s'il faut une branche
`if platform == "mastodon"` ailleurs, c'est qu'il manque un attribut ou une méthode à l'interface (`base.py`).

**API**
1. **Client HTTP** `api/src/services/mastodon_service.py` (OAuth, jetons, appels de l'API) et sa configuration dans
   `api/src/core/config.py` (ID / secret / redirect lus dans l'environnement, jamais en dur ; `.env.example` à la racine).
2. **Modèle du compte** dans `api/src/models/cm.py` (table `mastodon_accounts`, sur le modèle de `ThreadsAccount`) et
   ajout de `"mastodon"` à `PLATFORMS` (et à `KIND_PLATFORMS` selon ses natures).
3. **Migration** `api/alembic/versions/…_cm_mastodon.py` : la table du compte (exemple :
   `2026_12_07_c1a0de5e5521_cm_threads_facebook.py`). Les tables communes (`cm_targets`, `cm_comments`…) stockent le
   nom en texte : rien à migrer.
4. **Adaptateur** `api/src/cm/platforms/mastodon.py` : classe `Adapter(PlatformAdapter)` avec les attributs
   d'identité (`name`, `label`, `account_label`, `access_label`, `ext_key`, `name_cols`, `model`, `service`, `kinds`,
   `error_name`, `oauth_state_scope`…) et toutes les méthodes abstraites (`account_name`, `slug_handle`, `avatar`,
   `stats_available`, `can_publish`, `view_extras`, `normalize_options`, `check_video`, `dispatch`, `follow`,
   `sync_stats`, `valid_token`, `inbox_capabilities`). Les autres méthodes ont un défaut documenté dans `base.py`
   (pas de boîte de réception, pas de messages privés, pas de `signed_request`…) : ne surcharger que ce qui change.
5. **Registre** : ajouter le module à `_MODULES` dans `api/src/cm/platforms/__init__.py` (à la fin : l'ordre est
   celui de l'affichage).
6. **Routes de connexion** : dans un routeur (`cm/apps/community/meta/router.py` pour une app Meta, sinon un routeur
   `routers/mastodon.py` monté dans `main.py`), en passant par `cm/core/oauth.py` (`start`, `verify_state`,
   `finish_connect`, `disconnect`) pour garder le state signé à usage unique et la déconnexion à l'identique. Si les
   routes ne sont pas sous `/api/cm/`, ajouter leur préfixe au `location ~ ^/api/(cm|tiktok|youtube)/` de
   `cm/nginx.conf`.
7. **Tests** : `tests/test_platforms_registry.py` vérifie déjà que l'adaptateur est complet et que `models/cm.py`
   suit le registre ; ajouter `tests/test_mastodon*.py` pour le client et l'OAuth.

**Front commun** (`shared/cm-core/`)
8. Une entrée dans `DEFS` de `shared/cm-core/socle/platforms.ts` (nom, `signupHint`, `configFlag` et le type `ConfigFlag`,
   `oauth`, routes de déconnexion, natures, capacités, lien du profil, motif du lien publié), puis
   `node shared/sync.mjs`.

**Site** (`cm/`)
9. Une entrée dans `CM_PLATFORMS` de `cm/src/platforms.ts` (couleur, logo, textes de connexion et de mise à niveau,
   fiche, messages) ; le logo dans `cm/src/platform-parts.tsx`.
10. Le panneau du Composer : `cm/src/composer/mastodon.tsx` (sur le modèle de `threads.tsx`) et son entrée dans
    `cm/src/apps/content/composer/platforms.ts`.
11. La couleur : `--mastodon` (thèmes clair et sombre) et `.dot-mastodon` dans `cm/src/styles.css`.
12. Les traductions anglaises des nouveaux textes dans `cm/src/lib/i18n/en/*.ts` (`npm run i18n:check`).

**App** (`mobile/`)
13. Une entrée dans `APP_PLATFORMS` de `mobile/src/lib/platforms.ts` (TypeScript refuse une plateforme oubliée) et
    une dans `PLATFORM_UI` de `mobile/src/lib/platforms-ui.tsx` (panneau d'options, carte de la fiche).
14. Les traductions anglaises dans `mobile/src/lib/i18n/en/*.ts` (`node scripts/i18n-check.mjs`).

**Vérifier** : `cd api && python -m pytest -q` ; `cd cm && npx tsc --noEmit -p . && npm test && npm run i18n:check &&
npm run build` ; `cd mobile && npx tsc --noEmit && npm test && node scripts/i18n-check.mjs` ;
`node shared/sync.mjs --check`.

## États d'un compte, déconnexion et « Supprimer les données »

`cm/core/account_data.py`, tests `api/tests/test_cm_account_lifecycle.py`.
- **`status`** de chaque compte (`GET /api/cm/accounts`) : `connected`, `update_permissions` (permission nouvelle à
  donner : reconnecter), `expired` (autorisation expirée ou retirée chez la plateforme : reconnecter), `disconnected`.
- **Déconnecter** ne supprime que les jetons. Le compte reste (« Déconnecté », avec `disconnected_at`) et reste dans
  ses groupes ; ses publications à venir passent en attente (`CANCELLED`, motif `account_disconnected`) et reprennent
  à la reconnexion dans le même espace, en brouillon pour celles qui l'étaient (option `draft_before_disconnect` de la
  cible, retirée à la reprise ; celles dont l'heure est passée entre-temps restent annulées). Les chiffres,
  vidéos relevées et commentaires restent, masqués, et reviennent à la reconnexion, jusqu'à « Supprimer les données »
  ou la purge du compte Chapote (`account_purge`, qui efface ses comptes réseau). Exceptions imposées par les
  plateformes :
  - YouTube (`purges_data_on_disconnect` de l'adaptateur) : effacés au ménage horaire. YouTube API Services
    Developer Policies, III.D.2 « Revocation » : les données autorisées sont supprimées dans les 7 jours calendaires
    suivant la révocation ;
  - Meta (Instagram, Threads, Facebook) : gardés tant que le compte Chapote existe. Meta Platform Terms, 3.d :
    suppression sur demande de la personne, quand elles ne sont plus nécessaires à une fin légitime, ou quand la
    personne n'a plus de compte. Une demande de suppression des données (rappel `…/data-deletion`) les efface tout de suite
    (`cm_account_data.erase_collected`, envois des mots-clés compris), même pour un compte déjà déconnecté ; la demande
    passe « terminée » au ménage horaire suivant. Une simple désautorisation les garde, comme une déconnexion ;
  - TikTok : gardés. TikTok Developer Terms et Developer Data Sharing Agreement, annexe I.B : pas de conservation
    plus longue que nécessaire, pas de règle de suppression à la révocation.
  Les données d'un compte qui n'existe plus partent au ménage horaire, sur toutes les plateformes. Les commentaires de
  plus de 12 mois partent aussi au ménage horaire.
- Les comptes déconnectés ne sortent que sur demande : `GET /api/cm/accounts?disconnected=1` (page Comptes, en fin de
  liste) et `GET /api/cm/groups` → `disconnected_accounts` (à part de `accounts`, sur quoi rien ne publie ; modifier
  un groupe ne les en retire pas). Les anciennes versions de l'app ne les voient pas.
- **Reconnexion depuis un autre espace** de la personne (ex. vue « Tous » = comptes perso) alors que le compte est
  gardé déconnecté chez son propriétaire : il y retourne tout seul (même ligne, mêmes groupes, planning en attente
  repris ; la réponse donne son `org_id`), si la personne a le droit de l'y reconnecter ; sinon 409
  `account_disconnected_elsewhere`. Avant, une deuxième ligne était créée et l'ancienne restait seule dans ses
  groupes (groupes « fantômes »).
- **Supprimer les données** (propriétaire du compte, compte déconnecté) :
  `GET /api/cm/accounts/{plateforme}/{id}/erase?posts=future|all&org_id=` (aperçu, rien n'est supprimé),
  `POST …/erase {posts, drive, ticket?, code?}`. `future` : publications pas encore parties ; `all` : aussi
  l'historique. Toujours : chiffres, vidéos relevées, commentaires, réglages (mots-clés, assistant), le compte ; il
  quitte ses groupes et un groupe vidé est supprimé (avec ses partages). Une publication commune à plusieurs comptes ne
  perd que la part de ce compte. **Le Drive n'est jamais touché**, sauf `drive: true` : les fichiers rangés par
  Chapote pour les publications supprimées vont à la corbeille du Drive. Irréversible : toujours confirmé par un code
  à 6 chiffres envoyé par e-mail (`POST …/erase/code` → `ticket`, 10 min, 5 essais, usage unique).
- **Durée légale** : ce que « Supprimer les données » retire est gardé masqué (`cm_erased_data` : compte, publications,
  légendes, groupes ; jamais chiffres ni commentaires des plateformes) `CM_ERASED_RETENTION_DAYS` jours (365), puis
  effacé par le ménage horaire.
- **Demande RGPD** (rgpd@chapote.fr) : Administration → RGPD (`/admin/rgpd`, superadmin) : recherche par nom, pseudo ou
  identifiant (`GET /api/cm/admin/rgpd?q=`), puis effacement immédiat de tout ce que Chapote garde
  (`POST /api/cm/admin/rgpd/accounts/{plateforme}/{id}/erase` : compte encore là, avec son historique ;
  `POST /api/cm/admin/rgpd/archives/{id}/erase` : copie masquée et historique laissé derrière), `{"confirm": "EFFACER"}`.
  Jamais le Drive ni le compte chez la plateforme.
- **Le Drive suit les comptes** : il est dans le tiroir de la personne, avec ses comptes ; partager un groupe ne
  déplace rien (plus d'équipe créée en coulisse depuis la fusion du 01/12/2026, ni de réparation
  `adopt_orphan_links`, retirée au ménage).
- **Stockage (affichage)** : un seul Drive à régler, celui de mon tiroir. L'écran Stockage de l'app le montre (un
  ancien lien `/storage?org=<id>|perso` est ignoré) ; « Relier » (Activité) et « Voir le stockage » y mènent. La
  ligne Stockage des Réglages (site et app) lit le même Drive que la page Stockage.

## Routine Claude (jeton `CM_SERVICE_TOKEN`, au nom de `CM_SERVICE_USER_EMAIL`)

Toutes les routes `/api/cm/*` de lecture et de publication acceptent `Authorization: Bearer <CM_SERVICE_TOKEN>`.
Instagram géré par la routine :

1. `GET /api/cm/routine/due?ahead_minutes=0` : Reels à publier (légende, heure, `video_url`).
2. `POST /api/cm/routine/targets/{id}/claim`, puis `GET /api/cm/routine/targets/{id}/video` (le fichier).
3. `POST /api/cm/routine/targets/{id}/done` `{url, external_id?, published_at?}` ou `/failed` `{message}`.
   Prise en charge non confirmée sous 6 h : remise en file (3 essais).
4. `POST /api/cm/routine/stats` `{username, followers, media_count, views?, likes?, videos: [{external_id, url, caption,
   published_at, views, likes, comments, shares, saves, thumbnail_url}]}` : crée le compte « routine » s'il n'existe pas.

Un compte « routine » connecté ensuite officiellement garde sa ligne (historique) et passe en mode `api`.

## Configuration

| Variable | Rôle |
|---|---|
| `CM_URL` | `https://cm.chapote.fr` (retours OAuth `…/tiktok/callback`, `…/youtube/callback`, `…/instagram/callback`, lien signé Instagram) |
| `CM_PORT`, `CM_PROXY_KEY` | port du conteneur, clé partagée nginx ↔ API |
| `CM_SERVICE_TOKEN`, `CM_SERVICE_USER_EMAIL` | routine Claude |
| `CM_SERVICE_CLIENT` | nom du client noté sur ce qu'écrit le jeton de service (étiquettes des commentaires : `routine` par défaut) |
| `CM_MEDIA_MAX_GB`, `CM_MAX_UPLOAD_MB`, `CM_STATS_EVERY_HOURS` | plafonds et fréquence des relevés |
| `CM_MEDIA_STORE`, `S3_ENDPOINT`, `S3_REGION`, `S3_BUCKET_MEDIA`, `S3_MEDIA_ACCESS_KEY_ID`, `S3_MEDIA_SECRET_ACCESS_KEY`, `CM_MEDIA_PROXY`, `CM_MEDIA_GLOBAL_MAX_GB` | magasin des médias des publications (`local` ou `s3`), repli par l'API, plafond global ; le quota de chaque tiroir se règle en base ([STOCKAGE_MEDIAS.md](STOCKAGE_MEDIAS.md)) |
| `CM_STORY_MEDIA_MAX_MB` | réserve des fichiers joints des user stories (1024 Mo par défaut, à part des vidéos) |
| `TIKTOK_EXTRA_SCOPES` | vide tant que TikTok n'a pas validé les statistiques |
| `TIKTOK_CM_REDIRECT_URI`, `YOUTUBE_CM_REDIRECT_URI` | vides par défaut (voir ci-dessous) |
| `INSTAGRAM_CLIENT_ID`, `INSTAGRAM_CLIENT_SECRET`, `INSTAGRAM_REDIRECT_URI` | app Meta (vides = comptes « routine » seulement) |
| `THREADS_APP_ID`, `THREADS_APP_SECRET`, `THREADS_REDIRECT_URI`, `THREADS_APP_REVIEWED` | app **Threads** (ID et clé propres, différents de l'app Meta). Clé vide = Threads désactivé |
| `META_APP_ID`, `META_APP_SECRET`, `FB_LOGIN_CONFIG_ID`, `FACEBOOK_REDIRECT_URI`, `FACEBOOK_APP_REVIEWED`, `FACEBOOK_WEBHOOK_VERIFY_TOKEN` | Pages Facebook (Facebook Login for Business). Un des trois premiers vide = Facebook désactivé |
| `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`, `TWITCH_REDIRECT_URI` | app **Twitch** « Confidential » de Clip Maker (voir « Twitch »). ID ou clé vide = Twitch désactivé |
| `CM_APP_AVAILABLE`, `CM_APP_OPEN_AT`, `CM_WAITLIST_START`, `CM_WAITLIST_SHOW_MIN`, `CM_APP_MAINTENANCE`, `CM_APP_MAINTENANCE_FIN`, `CM_ACCESS_EMAILS`, `CM_PLAY_TEST_URL` | lancement : bêta privée et maintenance (voir « Lancement ») |

**Retours OAuth TikTok et YouTube.** Par défaut, une connexion lancée depuis cm revient par l'URI déjà déclarée
(`https://chapote.fr/tiktok/callback`, `https://chapote.fr/youtube/callback`). Le `state` signé porte `app: "cm"` ;
la page de chapote.fr (`app/src/utils/cmBounce.ts`) renvoie alors code et state vers la même page de
cm.chapote.fr, qui fait l'échange. La destination est fixe (sous-domaine `cm.`), jamais lue dans le state.
Rien à modifier chez TikTok (une app publiée repasserait en validation). Si l'URI de cm est un jour déclarée
chez la plateforme, poser `TIKTOK_CM_REDIRECT_URI` / `YOUTUBE_CM_REDIRECT_URI` pour un retour direct.

Instagram : URI de retour `https://cm.chapote.fr/instagram/callback` (Meta) ; rappels
désautorisation `https://cm.chapote.fr/api/cm/instagram/deauthorize` et suppression des données
`https://cm.chapote.fr/api/cm/instagram/data-deletion` (403 si la signature est invalide ; les publications à venir
du compte sont annulées, puis reprises s'il est reconnecté). Pages légales : `/legal/instagram-cgu`,
`/legal/instagram-confidentialite`. Connexion Google : origine JavaScript `https://cm.chapote.fr`.

## Threads et Pages Facebook (app Meta « Chapote Publisher »)

`cm/apps/community/meta/router.py`, `services/threads_service.py`, `services/facebook_service.py`, `services/meta_graph.py` (appels,
erreurs, `signed_request`, signature des webhooks), modèles `ThreadsAccount` / `FacebookPage` (migration
`c1a0de5e5521`), tests `api/tests/cm/apps/community/meta/test_cm_meta.py`. Mêmes règles que la connexion Instagram : state signé à usage
unique, un compte dans UN espace, ligne déconnectée réactivée à la reconnexion, jetons chiffrés, jamais loggés.

- **Threads** : `POST /api/cm/threads/oauth/start` → `https://threads.com/oauth/authorize` (client_id = `THREADS_APP_ID`,
  scopes `threads_basic, threads_content_publish, threads_read_replies, threads_manage_replies, threads_manage_insights,
  threads_manage_mentions, threads_delete, threads_share_to_instagram`) → `https://cm.chapote.fr/threads/callback` → `POST /api/cm/threads/oauth/exchange`
  (code → jeton court → jeton long 60 j sur `graph.threads.com`, rafraîchi 10 j avant l'expiration par la tâche
  planifiée). Déconnexion : `DELETE /api/cm/threads/accounts/{id}`.
- **Pages Facebook** : `POST /api/cm/facebook/oauth/start` → `https://www.facebook.com/v27.0/dialog/oauth` avec
  `config_id` = `FB_LOGIN_CONFIG_ID` (pas de `scope` : les permissions viennent de la configuration) →
  `https://cm.chapote.fr/facebook/callback` → `POST /api/cm/facebook/oauth/exchange` (code → jeton utilisateur → jeton
  long → `GET /me/accounts`) : la liste des Pages et un jeton de sélection (15 min, usage unique, jeton utilisateur
  chiffré dedans) ; **la personne choisit ses Pages** → `POST /api/cm/facebook/pages/connect {selection, page_ids}` :
  chaque Page est stockée avec son jeton de Page (sans expiration). Déconnexion : `DELETE /api/cm/facebook/pages/{id}`.
- **Publication** (`CmPost.kind`) : `video` (toutes les plateformes), `image` (Threads, Facebook ; JPEG/PNG, 8 Mo
  Threads, 10 Mo Facebook), `text` (Threads, Facebook ; sans fichier, prête tout de suite ; option `link`), `carousel`
  (Threads, 2 à 20 images/vidéos : `items`, envoi par `PUT /posts/{id}/items/{i}/parts/{n}`). Threads : conteneur
  (`TEXT` / `IMAGE` / `VIDEO`, ou éléments `is_carousel_item` puis `CAROUSEL` quand ils sont prêts) avec lien signé,
  suivi du statut puis `threads_publish` (250 / 24 h). Option Threads `crossreshare_to_ig` (case « Partager aussi en
  story Instagram ») : `crossreshare_to_ig=true` sur le conteneur si le profil a `threads_share_to_instagram` (sinon
  publication seule + remarque « reconnectez ») ; `crossreshare_to_ig_status` de `threads_publish` gardé dans les
  options de la cible, remarque non bloquante s'il n'est pas `SUCCESS`. Facebook : texte + lien `POST /{page}/feed`, photo
  `POST /{page}/photos` (url), vidéo de 3 à 90 s en Reel (`video_reels` start → rupload avec l'en-tête `file_url` →
  finish ; 30 Reels / 24 h), sinon vidéo classique `graph-video…/{page}/videos` (`file_url`) ; suivi par `?fields=status`.
- **Boîte de réception** : réponses Threads (`/conversation`, répondre = conteneur avec `reply_to_id`, masquer =
  `manage_reply`), commentaires des vidéos des Pages (répondre, masquer `is_hidden`, réponse privée Messenger
  `recipient.comment_id`), conversations Messenger (`?platform=facebook` sur les routes `/inbox/conversations…`).
- **Conformité Meta** (à déclarer dans l'app) : désautorisation `https://cm.chapote.fr/api/cm/threads/deauthorize` et
  `…/api/cm/facebook/deauthorize`, suppression des données `…/api/cm/threads/data-deletion` et
  `…/api/cm/facebook/data-deletion` → `{"url", "confirmation_code"}`, page publique de suivi
  `…/api/cm/{threads|facebook}/data-deletion/{code}`. `signed_request` vérifié (HMAC-SHA256 avec la clé de l'app
  concernée : `THREADS_APP_SECRET` / `META_APP_SECRET`, algorithme, `expires`, `issued_at`) ; sinon 403. Les jetons et
  le profil sont effacés tout de suite, les publications relevées, commentaires et chiffres au nettoyage suivant.
  Webhook Messenger : `https://cm.chapote.fr/api/cm/facebook/webhook` (jeton `FACEBOOK_WEBHOOK_VERIFY_TOKEN`).
- **Accès standard** (avant la vérification d'entreprise et l'App Review) : seuls les comptes ayant un rôle sur l'app
  (et les testeurs Threads ayant accepté l'invitation) peuvent se connecter. `THREADS_APP_REVIEWED` /
  `FACEBOOK_APP_REVIEWED` changent seulement le message d'erreur affiché.
- **Connexion Instagram et Threads en phase de test** (`api/src/services/cm_meta_testers.py`,
  `shared/cm-core/apps/espace/accounts/meta-testers.ts`) : un refus de Meta à l'échange du code (Instagram `no_access`, Threads
  `not_tester` = erreur 1349245 « invitation pas acceptée », ou `no_access`) prévient les admins de cm (notification
  `meta_tester`, réservée à l'administration, sans e-mail) : plateforme, pseudo s'il est connu, nom et e-mail de la
  personne, code et message de Meta, et le rappel de vérifier dans l'App Dashboard (Rôles de l'app) que le compte est
  invité comme testeur ; un avis par personne et par plateforme sur 24 h (les autres refus de Meta pendant la
  connexion aussi). Compte pas testeur (tant que `INSTAGRAM_APP_REVIEWED` / `THREADS_APP_REVIEWED` est faux) : 400
  avec le détail `{code: "meta_tester", message, platform, username_known}`. L'écran d'erreur (site : page
  `/{plateforme}/callback`, y compris pendant un parcours d'inscription ; app : retour d'autorisation) remplace le
  texte de l'erreur par les étapes, un bouton vers la page d'invitation
  (Instagram : `https://www.instagram.com/accounts/manage_access/`, onglet « Invitations de testeur » ; Threads :
  `https://www.threads.com/settings/account`, « Autorisations du site web → Invitations » ; dans l'app par
  `Linking.openURL`, l'app Instagram ou Threads la prend si elle est installée) et « J'ai accepté, réessayer ». Une
  erreur rendue par Meta au retour de l'autorisation (paramètre `error`, sauf `access_denied`) est signalée par
  `POST /api/cm/{instagram|threads}/oauth/failure {error}` ; quand le pseudo n'est pas connu, la personne peut
  l'envoyer par la même route `{username}` (lettres, chiffres, `.` et `_`, 30 caractères ; un avis par pseudo sur
  24 h ; 5 envois par heure, sinon 429).
- **Mentions légales** : `https://cm.chapote.fr/mentions-legales` (pré-rendue : le nom de l'éditeur est dans le HTML,
  sans JavaScript ; lien dans le pied des pages publiques).

## Accès par réseau

`services/cm_platform_access.py`, tests `api/tests/test_cm_platform_access.py`. Chaque réseau s'ouvre personne par
personne : une fonctionnalité par réseau dans `cm/core/features.py` (`platform_tiktok`, `platform_youtube`,
`platform_instagram`, `platform_threads`, `platform_facebook`, `platform_podcast`, `platform_linkedin`,
`platform_twitch`), avec son réglage global et ses exceptions par personne (Administration → Utilisateurs, routes des
fonctionnalités). Règle automatique : tous les réseaux ouverts à tout le monde, sauf Twitch, fermé pour tous (admins
compris) tant qu'on ne l'ouvre pas à la main.

- **Lecture** : `GET /api/cm/config` → `features.platform_<réseau>` (booléens) et `platform_access: {tiktok, youtube,
  instagram, threads, facebook, podcast, linkedin, twitch}` pour la personne qui demande. Un réseau fermé ne propose pas
  de connexion.
- **Connexion** : départ OAuth (TikTok et YouTube depuis cm, Instagram, Threads, Facebook, LinkedIn), création ou
  reconnexion d'une émission, départ et échange Twitch : réseau fermé, 403 `{"code": "platform_off", "platform",
  "message"}`.
  L'Espace client chapote.fr (équipes TikTok / YouTube) n'y est pas soumis.
- **Création de cibles** : `POST /posts`, `POST /posts/{id}/targets`, programmation d'un brouillon, blocs de Chain,
  Clip Maker, parcours, et action sur une cible (`PATCH /targets/{id}`, `POST /targets/{id}/publish-now`,
  `POST /targets/{id}/retry`) : réseau fermé pour la personne qui agit (une routine : la personne du jeton), 403
  `platform_off`, rien n'est écrit.
- **Cibles déjà programmées : « En pause : droits »** : le propriétaire du compte perd le réseau ou la nature de la
  publication (`kind_<nature>`, exception ou réglage global) ; ses cibles programmées encore à venir passent `PAUSED`,
  `fail_reason` `platform_off` ou `kind_off` (le réseau d'abord), `error_message` qui l'explique. Jamais envoyées,
  jamais finales (le média reste, ni rotation ni ménage), visibles dans le planning (« Votre compte ne peut plus publier
  sur {réseau}. », ou « … de {nature} sur {réseau}. »), modifiables (`PATCH /targets/{id}`, elles restent en pause)
  et annulables. Une notification par personne et par réglage (type `paused`, cloche et téléphones, nombre de
  publications). Droit revenu : celles dont l'heure est encore devant repassent `SCHEDULED` ; les autres passent
  `DRAFT` (page Brouillons, `fail_reason: "pause_expired"`, `notice` « L'heure est passée pendant la pause :
  reprogrammez cette publication. »), jamais publiées en retard ; compte déconnecté entre-temps : `CANCELLED`, motif
  `account_disconnected`, comme une déconnexion. Une cible arrivée à son heure sans le droit passe `PAUSED` au départ
  (tentative rendue). Un compte d'équipe (sans propriétaire personne) n'est jamais mis en pause ; un compte partagé
  suit les droits de son propriétaire.
- **Apps installées** : une app qui n'envoie pas `X-Chapote-Statuses: PAUSED` reçoit une cible en pause comme
  `CANCELLED` (même `fail_reason`), qu'elle sait afficher ; le site, les routines et l'app à jour reçoivent `PAUSED`.
- **Comptes connectés** : toujours listés, statistiques lisibles. `GET /api/cm/accounts` donne à chacun `can_post`
  (réseau ouvert pour la personne qui demande et pour le propriétaire du compte) et, s'il est faux, `blocked_reason:
  "platform_off"` (sinon null) ; `can_publish` reste l'état de la connexion.
- **Administration** : `GET /api/cm/admin/users/{id}/platforms` → par réseau `{platform, label, feature_key, access:
  {effective, source: "default"|"user", user_override, global_default, note}, kinds: [{kind, feature_key, effective,
  user_override}], quotas: [{kind, max_posts, scope: "user"|"global"|null, rule, global_max_posts}]}` (natures
  acceptées par le réseau, la vidéo sans fonctionnalité, réglées pour la personne et valables sur tous les réseaux ;
  limite effective de chaque nature ; `global_max_posts` : limite des seules règles globales, celle qui s'applique sans
  règle personnelle). Le réglage passe par
  `PUT /api/cm/admin/users/{id}/features/platform_<réseau>`, `PUT /api/cm/admin/features/platform_<réseau>` et les
  routes des quotas.

## Twitch (connexion d'une chaîne pour Clip Maker)

`routers/cm_twitch.py`, `services/twitch_service.py`, modèle `TwitchAccount` (`twitch_accounts`, migration
`0a69895d379b`), tests `api/tests/test_twitch.py`. Twitch ne publie jamais : hors du registre `cm/platforms/`,
du planning, des groupes, des cibles et des statistiques. Les chaînes se connectent, se reconnectent et se
déconnectent dans Mes réseaux (`/comptes`), dans la même liste que les autres comptes : `GET /api/cm/accounts?twitch=1`
(mon tiroir, sans groupe) ajoute mes chaînes aux clés des autres comptes (`platform: "twitch"`, `slug`
`twitch:<login>`, `stats` null, `groups` vide, `can_publish` et `can_post` faux, `blocked_reason: "no_publishing"`,
`can_reconnect` = réseau Twitch ouvert ; « Reconnecter » caché s'il est faux) ; ni avec `group_id`, ni avec
`?account=` ; sans `twitch=1`, rien ne change pour les clients qui ne les connaissent pas.
La page de retour y ramène. Clip Maker → Réglages ne garde que la récupération des streams et l'espace de leurs copies ;
Clip Maker → Nouveau renvoie vers Mes réseaux quand aucune chaîne n'est connectée.

- **App Twitch** : type « Confidential » sur dev.twitch.tv, URL de redirection déclarée telle quelle :
  `https://cm.chapote.fr/twitch/callback` (`TWITCH_REDIRECT_URI`, jamais lue dans une requête). Portée demandée :
  `channel:manage:clips` (lecture et téléchargement des clips de la chaîne).
- **Accès** : connecter (départ et échange) demande le réseau Twitch (`platform_twitch`, voir « Accès par réseau »),
  sinon 403 `platform_off` ; lister et déconnecter ses chaînes reste permis sans lui, sauf la liste sans aucune chaîne
  connectée (403 `platform_off`, que le site et l'app lisent comme une rubrique cachée). Une chaîne appartient à la
  personne qui l'a connectée ; chacun ne voit et ne déconnecte que les siennes (celle d'un autre : 404). La lecture des
  clips et des streams reste celle de Clip Maker (`/api/cm/admin/proto-cut/twitch/…`).
- **Connexion** : `POST /api/cm/twitch/oauth/start` → `{authorize_url}` sur `https://id.twitch.tv/oauth2/authorize`
  (`client_id`, `redirect_uri`, `response_type=code`, `scope`, `force_verify=true`, state signé : portée
  `twitch_oauth`, 10 min, personne qui l'a lancé, usage unique ; 20 départs par heure et par personne) → page
  `https://cm.chapote.fr/twitch/callback` → `POST /api/cm/twitch/oauth/exchange {code, state}` →
  `{account, created}`. Sans `channel:manage:clips` dans les portées accordées, le jeton est révoqué aussitôt et rien
  n'est gardé. Reconnecter la même chaîne réutilise sa ligne. App : « Connecter Twitch » (Mes réseaux) ouvre le navigateur
  par `POST /api/cm/mobile/web-link` (`id.twitch.tv` est dans ses hôtes acceptés), la connexion se termine sur la page
  web et la liste se relit au retour dans l'app.
- **Chaînes** : `GET /api/cm/twitch/accounts` → `{enabled, accounts}` ; chaque chaîne : `id`, `twitch_user_id`,
  `login`, `display_name`, `profile_image_url`, `broadcaster_type` (`""`, `affiliate`, `partner`), `scopes`,
  `status` (`ok` ou `reconnect`), `connected_at`, `checked_at`. Jamais de jeton.
- **Déconnexion** : `DELETE /api/cm/twitch/accounts/{id}` → jeton révoqué chez Twitch (`/oauth2/revoke`), puis la
  ligne est supprimée ; un échec de Twitch est journalisé et n'empêche pas la suppression.
- **Jetons** : chiffrés au repos (`services/crypto`), jamais journalisés ni renvoyés. Le jeton d'accès est rafraîchi à
  l'usage (expiré, ou 401 de Helix, puis l'appel est refait une fois) ; rafraîchissement refusé : chaîne « à
  reconnecter » (jetons effacés, 409 `twitch_reconnect`).
- **Validation horaire** (exigée par Twitch) : le tick de `cm_jobs` appelle `GET /oauth2/validate` pour chaque chaîne
  active dont la dernière validation tentée (`checked_at`) date d'une heure ou plus, 50 par tick ; 401 : jeton
  rafraîchi, sinon « à reconnecter » ; Twitch injoignable : nouvel essai une heure plus tard.
- **Hôtes appelés** : `id.twitch.tv` et `api.twitch.tv` seulement (adresses fixes, tout autre hôte refusé).
- **Erreurs** (`detail` = `{code, message}`) : 403 `platform_off`, 503 `twitch_disabled`, 429 `twitch_too_many` (départs), 400
  `twitch_bad_state`, `twitch_code_invalid`, `twitch_scope_missing`, 404 `twitch_not_found`, 409 `twitch_reconnect`,
  429 `twitch_rate_limited` (Twitch), 502 `twitch_unavailable` (5xx, réseau, réponse illisible).

## Lancement : bêta privée, liste d'attente, maintenance

Réglages du `.env` de l'API, relus à chaque requête : on change le `.env`, on redémarre l'API
(`docker compose -f docker-compose.prod.yml up -d api`), et le site comme l'app Android suivent aussitôt.
Pas de rebuild du site, pas de nouvelle version de l'app. Code : `cm/core/launch.py` (règles et garde),
`routers/cm_launch.py` (routes), `models/cm_launch.py` + `users.cm_access` (migration `a2c4e6f8b1d3`).

| Variable | Défaut | Effet |
|---|---|---|
| `CM_APP_AVAILABLE` | `false` en production (`docker-compose.prod.yml`), `true` ailleurs | `false` = bêta privée (pré-inscription) : inscription et connexion ouvertes (e-mail ou Google), mais un compte sans accès arrive sur la liste d'attente |
| `CM_APP_OPEN_AT` | vide | ouverture programmée (`2026-12-15T09:00`, heure de Paris) : cm s'ouvre seul à cette heure |
| `CM_WAITLIST_START` | `478` | numéro de la première place de la liste (les suivantes : +1, dans l'ordre d'inscription) |
| `CM_WAITLIST_SHOW_MIN` | `20` | le vrai nombre d'inscrits s'affiche sur l'accueil et l'inscription à partir de ce seuil |
| `CM_APP_MAINTENANCE` | `false` | `true` = page « Maintenance en cours » pour tous, sauf le staff ; les publications programmées partent quand même |
| `CM_APP_MAINTENANCE_FIN` | vide | fin prévue affichée (`2026-12-05T18:00`, heure de Paris ; vide = « bientôt ») |
| `CM_ACCESS_EMAILS` | vide | adresses qui passent toujours, même en maintenance (équipe, comptes de test donnés à Meta, Google, TikTok) |
| `CM_PLAY_TEST_URL` | vide | lien « Rejoindre le test » du test fermé Google Play, envoyé aux testeurs Android acceptés |

**Qui a l'accès pendant la bêta privée.** Le staff (superadmins, `CM_ACCESS_EMAILS`, compte de la routine) ;
les comptes avec `users.cm_access` = `actif` (tous les comptes qui existaient avant la migration) ou `beta`
(accès donné depuis l'administration) ; les personnes invitées (groupe partagé avec elles, invitation acceptée
ou en attente ; être membre d'une équipe chapote.fr n'ouvre pas cm). Les autres voient la liste d'attente.

**La garde.** Dépendance posée sur les routeurs `/api/cm/…` (et `/api/tiktok/…`, `/api/youtube/…` quand
l'appel vient de cm : `X-Chapote-App: cm` ou `cm-mobile`). Elle ne regarde que la session : un jeton Bearer
(routine, plugin) n'est jamais bloqué, et sans session la route répond elle-même (401, ou route publique :
liens signés, webhooks Meta). Refus : 403 (liste d'attente) ou 503 (maintenance) avec l'en-tête
`X-Cm-Access`, que le site et l'app lisent pour afficher la bonne page. Restent ouverts : `/api/cm/launch/…`,
`/profile` (apparence, langue), `/public-config`, `/health`, `/mobile/…` (connexion de l'app, identité,
avis), les liens d'invitation et la partie publique de l'assistant.

**Configuration publique.** `GET /api/cm/public-config`, sans session : `google_client_id`, `app_url`,
`apple_client_ids`, `apple_web_client_id`, et `turnstile_site_key` (clé publique Turnstile de l'inscription par
e-mail ; `null` tant que `TURNSTILE_SITE_KEY` et `TURNSTILE_SECRET_KEY` ne sont pas posées toutes les deux).

**Inscription par e-mail : garde anti-robot par client.** `POST /api/auth/register` porte `website` (champ piège,
vide), `elapsed_ms` (temps passé sur le formulaire), `turnstile_token` et `context` (voir « Relevé anti-fraude »). La
garde (`services/signup_guard.py`) choisit son mode d'après l'en-tête brut `X-Chapote-App` (espaces retirés,
minuscules) :

| `X-Chapote-App` | mode |
|---|---|
| `cm` (site cm) | enforce |
| `cm-mobile` (app) | `SIGNUP_GUARD_MOBILE` (défaut `observe`) |
| absent (chapote.fr) ou `music` | `SIGNUP_GUARD_OTHER` (défaut `observe`) |
| toute autre valeur | enforce (aucun client légitime ne l'envoie) |

En enforce, refus sans compte créé ni e-mail envoyé : 400 `signup_rejected` si `website` est rempli ou `elapsed_ms`
absent, non fini (NaN, infini) ou sous 3 000 (négatif : 422) ; 400 `captcha_failed` si les deux clés Turnstile sont
posées et que le jeton manque ou est refusé (le code est dans `detail.code`). Sans les deux clés, aucun jeton n'est
exigé (avertissement dans le journal), le piège et le délai restent vérifiés. En observe, l'inscription passe toujours
et le refus qu'aurait fait la garde est noté dans le relevé : champ piège rempli, `elapsed_ms` envoyé et sous 3 000,
jeton envoyé et refusé ; un champ piège ou un chrono absent n'est pas un refus (client pas encore équipé) mais la
raison `unprotected_client`. `SIGNUP_GUARD_MOBILE=enforce` se pose quand les versions de l'app qui envoient piège,
chrono et jeton dominent ; `SIGNUP_GUARD_OTHER=enforce` quand chapote.fr et music.chapote.fr les envoient. Variables
passées par `docker-compose.yml` et `docker-compose.prod.yml` (`.env.example`).

**Google et Apple.** `POST /api/auth/google` et `POST /api/auth/apple` acceptent, facultatifs, `context` et
`turnstile_token` ; le corps sans eux reste accepté, et ils ne font jamais échouer la connexion : un `context` qui n'est
pas un objet, une valeur hors bornes ou d'un autre type, un jeton de plus de 4 000 caractères sont ignorés. Lus
seulement quand le compte est créé depuis cm (voir le relevé ci-dessous) : le jeton est vérifié si
les deux clés sont posées et son état noté (`captcha`), jamais bloquant ; refusé, il compte comme `guard_would_reject`.
La connexion à un compte existant ne fait aucun relevé.

**Turnstile dans l'app.** `GET /api/cm/mobile/turnstile?lang=fr|en` : page servie sous cm.chapote.fr (nom d'hôte
autorisé pour le widget), chargée par l'onglet « Créer » de l'app dans une WebView de hauteur 0
(`mobile/src/ui/TurnstileView.tsx`, logique `mobile/src/lib/turnstile-logic.ts`), affichée seulement quand Turnstile
demande un geste. Aucun script dans le HTML : `GET /api/cm/mobile/turnstile.js` charge `api.js` de Cloudflare (rendu
explicite, `interaction-only`). CSP de la page : `script-src 'self' https://challenges.cloudflare.com`,
`frame-src https://challenges.cloudflare.com`, `connect-src 'self'`. Clé publique dans la page seulement si les deux
clés Turnstile sont posées. Messages remis à l'app par `window.ReactNativeWebView.postMessage`, en JSON :

| `type` | sens |
|---|---|
| `token` | jeton prêt (`token`) |
| `error` | `code` : `load` (api.js injoignable), `timeout` (geste pas fait à temps), sinon code d'erreur de Turnstile |
| `expired` | jeton expiré, Turnstile en prépare un autre |
| `interactive` | Turnstile demande un geste : la WebView s'affiche |
| `no-key` | pas de clé : l'app s'inscrit sans jeton |

L'inscription n'attend jamais le jeton ; en erreur (ou page injoignable), message traduit et « Réessayer ». Un jeton
envoyé ne sert qu'une fois : la WebView se recharge après chaque envoi. L'app envoie aussi `website` vide,
`elapsed_ms` (depuis le premier affichage du formulaire) et `context` (`origin: "mobile"`, fuseau
d'`expo-localization`, sinon `Intl`, langues du téléphone) ; une connexion Google ou Apple native envoie `context`.
Livré par mise à jour OTA (JS seul, `react-native-webview` et `expo-localization` sont dans la build native) ; une app
sans cette mise à jour s'inscrit sans ces champs, acceptée tant que `SIGNUP_GUARD_MOBILE` vaut `observe`.

**Relevé anti-fraude** (table `signup_signals`, `services/signup_signals.py`). Un relevé par compte : à sa création par
e-mail, Google ou Apple (`kind: signup`) seulement si l'en-tête `X-Chapote-App` (espaces retirés, en minuscules) vaut
`cm` ou `cm-mobile`, ou, pour un compte créé ailleurs (chapote.fr, music.chapote.fr, autre client) ou plus tôt, à la
création de sa ligne `cm_waitlist` (`kind: join`). La garde s'applique à tous les clients ; un compte créé hors de cm
n'a pas de relevé à sa création, et le refus qu'aurait fait la garde en observe n'est alors pas noté. Rien aux
connexions suivantes. Contenu : méthode, en-tête
`X-Chapote-App`, HMAC de l'adresse IP et de son sous-réseau (/24 en IPv4, /48 en IPv6 ; même clé que
`user_sessions.ip_hash`), préfixe tronqué affichable (`203.0.113.x`, `2001:db8:abcd::/48`), pays et ville,
user-agent, langues (`context.langs` et `Accept-Language`), fuseau, page d'origine (`register` | `login` | `mobile`),
`select_by` de Google Identity Services (site), `azp` du jeton Google, état Turnstile (`verified`, `failed`, `absent`,
`unconfigured`), refus qu'aurait fait la garde, `elapsed_ms`, score et raisons. Jamais l'adresse IP en clair, aucune
empreinte de l'appareil. Contexte envoyé par les clients (`signupContext` de `shared/cm-core/socle/sso.ts`) :
`{tz?, langs?, origin, select_by?}`, fuseau de 64 caractères au plus, 5 langues de 35 caractères au plus, `select_by`
de 32 au plus. Le relevé est supprimé avec le compte (ON DELETE CASCADE) et au ménage horaire au bout de
`SIGNUP_SIGNALS_RETENTION_DAYS` jours (180).

**Score.** Explicable, calculé au relevé, sans aucun blocage automatique : seul un superadmin agit.

| code | points | condition |
|---|---|---|
| `guard_would_reject` | 3 | la garde en observe aurait refusé, ou jeton Turnstile envoyé et refusé |
| `unprotected_client` | 1 | client en observe sans champ piège ou sans chrono |
| `no_captcha` | 1 | pas de Turnstile vérifié (jeton absent, clés absentes) ; jamais avec `unprotected_client` |
| `disposable_email` | 3 | domaine d'adresse jetable (liste CC0 disposable-email-domains, `api/src/services/assets/`) |
| `same_subnet` | 1 / 2 | 2 comptes / 3 comptes ou plus créés sur le même sous-réseau en 24 h |
| `burst` | 1 | une autre création de compte dans les 2 minutes |
| `geo_mismatch` | 1 | pays de l'IP hors des pays du fuseau de l'appareil (les deux connus) |
| `automation_ua` | 3 | user-agent absent ou d'automatisation (HeadlessChrome, curl, python-requests, Playwright…) |

`same_subnet` et `burst` ne comptent que les créations de compte et ne notent jamais un relevé `join`. Niveaux : 0–1
`low`, 2–3 `watch`, 4 et plus `suspect`. La langue est relevée, jamais notée.

**Géolocalisation.** Base DB-IP IP to City Lite (MMDB, licence CC BY 4.0 : lien d'attribution vers DB-IP.com sur les
pages qui affichent pays ou ville, donc /admin/beta), lue par `services/geoip.py` au chemin `GEOIP_CITY_DB`.
Téléchargée au build de l'image de production : `deploy.sh` exporte `GEOIP_MONTH` (mois courant, AAAA-MM), argument
de build de `docker-compose.prod.yml` ; `api/scripts/geoip_download.py` prend la base du mois, sinon celle du mois
précédent, et tout échec laisse une image sans base. Sans base (développement, CI, échec du téléchargement), fichier
illisible ou adresse privée : pays et ville `null`, un seul avertissement dans le journal ; l'inscription ne dépend
jamais de la géolocalisation.

Le mail de
confirmation d'une inscription ou d'un renvoi (`POST /api/auth/verify-email/request`) fait depuis cm (site ou app)
pointe vers `{CM_URL}/confirmer-email?token=…`, qui appelle `POST /api/auth/verify-email/confirm` (route relayée
par le nginx de cm.chapote.fr ; 401 sur un compte fermé) ; un compte inscrit depuis cm ne reçoit pas le mail de
bienvenue de chapote.fr.

**Prérequis de déploiement.** Déployer l'API et le site cm ensemble : l'API seule refuse les inscriptions e-mail du
site et envoie des liens vers /confirmer-email, et l'administration lit `risk` sur chaque ligne.

**Liste d'attente.** À sa première visite, la personne a sa ligne sur la liste, sans e-mail et sans ticket affiché
(son numéro vient une fois son adresse confirmée, voir plus bas) : le site la fait passer par un questionnaire
(tutoiement). Intro animée (« Salut Camille, tu es la 1 244ᵉ personne à rejoindre la bêta » ; prénom repris de
Google, sinon demandé), puis une question
par écran, la barre de progression partant de 40 % : rôle, nombre de comptes (passage automatique au clic), comptes
gérés (plusieurs par réseau, compteur gris / orange / vert selon la tranche choisie), budget par mois (seulement
gratuit, moins de 5 €, 5-10, 10-20, 20-50, plus de 50 €, ne sait pas), tests des apps Android et iPhone (de simples
cases : on relance les volontaires quand l'app est prête), message et « préviens-moi à l'ouverture ». Chaque étape
est enregistrée en brouillon (`PUT /me` avec `final: false`, `cm_waitlist.step` de 0 à 7) : la personne reprend où
elle en était, l'administration voit où chacun s'arrête. « Finaliser ma demande » (`final: true`, défaut de l'app
mobile) pose `filled_at`, affiche le ticket doré avec le récap modifiable, et envoie une fois l'e-mail « Ton ticket
n° … » (`welcomed_at`) : tout de suite pour un compte confirmé, sinon dans la minute qui suit la confirmation (tâche
planifiée de `services/cm_jobs.py`, pour une demande finalisée depuis moins de 7 jours, seulement en bêta privée).
Chrono « une minute chrono* » : compte à rebours pendant les questions (temps actif, onglet visible), en pause quand
l'onglet se cache (envoi `POST /me/timing` en keepalive) et repris au retour là où l'API l'a gardé ; l'API borne chaque
envoi au temps réellement écoulé et le fige à la finalisation (`cm_waitlist.timing`, `active_ms`). Le ticket affiche le
temps, deux petites phrases selon la façon de répondre (hésitation, comptes, retours en arrière, pause) et « plus rapide
que X % des inscrits » ; l'administration montre le temps médian et l'hésitation par question. Sans finalisation, une relance part une fois, une semaine après l'inscription
(`reminded_at`, tâche planifiée de `services/cm_jobs.py`, pas pour qui a effacé ses réponses). Elle peut effacer
ses réponses (sa place reste) ; tout part avec le compte. En bêta privée, l'inscription ne propose pas l'accord IA
(l'assistant n'est pas utilisable sur la liste d'attente ; demandé ensuite dans Réglages ou le chat).
Site : `cm/src/apps/accueil/waitlist/Waitlist.tsx`, `Maintenance.tsx` ; app : `mobile/src/apps/accueil/waitlist/WaitlistScreen.tsx`, `maintenance.tsx`
(démo web : `?demo=waitlist`, `waitlist-saved`, `maintenance`). En bêta privée, l'accueil et l'inscription
disent « Rejoindre la bêta privée ».

**Numéro et confirmation de l'adresse.** Seul un compte confirmé est numéroté et compté : adresse vérifiée
(`email_verified`) ou compte Google ou Apple (`services/cm_launch.email_confirmed`). Le numéro (à partir de
`CM_WAITLIST_START`) est le rang parmi les comptes confirmés, dans l'ordre d'inscription (`cm_waitlist.created_at`) :
il n'est pas figé, un compte inscrit plus tôt qui confirme plus tard prend sa place et décale de 1 les numéros
d'après. `GET /api/cm/launch/me` rend `email_confirmed` ; pour un compte non confirmé, `position` et `speed` valent
`null`, et il n'entre ni dans `total`, ni dans `waitlist_count` de `GET /api/cm/launch/status`, ni dans le classement
« plus rapide que ». Sa ligne reste (visible dans l'administration) et le questionnaire reste possible ; le ticket, la
relance, l'e-mail d'ouverture et l'annonce aux superadmins attendent la confirmation. Un compte e-mail jamais confirmé
est supprimé après son échéance de confirmation (`cm_waitlist.confirm_deadline`, sinon 7 jours après la plus récente
des deux créations, du compte et de sa ligne) s'il remplit les conditions de
[docs/ACCOUNT_DELETION.md](ACCOUNT_DELETION.md) (« Comptes jamais confirmés de la liste d'attente de cm »). S'il a
commencé le questionnaire (`step` ≥ 1), il reçoit deux jours avant l'échéance (ou dès que possible si elle est passée
sans rappel) un rappel « ton compte et ta place seront supprimés », une fois (`confirm_reminded_at`), en français ou en
anglais selon `cm_waitlist.lang`, avec le lien de confirmation de cm : seulement s'il remplit ces mêmes conditions deux
jours plus tard (rien pour un compte inscrit hors de cm, Google, de l'équipe, désactivé, avec un bot, un achat…, ni
quand cm est ouvert à tous ou en maintenance). Il n'est supprimé que deux jours au moins après ce rappel, jamais sans
lui. Un compte qui n'a répondu à aucune question (`step` 0) ne reçoit pas de rappel : il est supprimé à l'échéance. Dans l'app, l'écran
de la liste d'attente montre une carte « Confirmez votre e-mail » (adresse, « Renvoyer le lien », « J'ai confirmé »
qui relit l'état, message d'erreur réseau si la relecture échoue) à la place du ticket.

Les superadmins sont prévenus de chaque inscrit (type `beta_signup` du catalogue, catégorie Administration,
invisible pour les autres ; cloche, téléphones et navigateurs selon leurs réglages, pas d'e-mail ; lien
`/admin/beta`) : pas à l'arrivée, mais 5 minutes après sa dernière action sur le questionnaire, avec ce qu'il a fait
(« Manon a rejoint la bêta · A quitté la page à 60 % (question : Réseaux) », ou « … a terminé le questionnaire,
hourra ! » avec rôle, comptes, budget et temps). Le corps commence par méthode · pays · niveau de risque, d'après le
relevé (« Google · France · risque faible · A quitté la page sans commencer le questionnaire. ») ; pour un compte
suspect, « suspect : » suivi des deux premières raisons ; sans relevé : méthode d'après le fournisseur d'identité et « pays inconnu », sans
niveau. Jamais l'adresse IP ni la ville, ni dans le texte ni dans `data` : la notification passe par FCM et APNs et
s'affiche sur l'écran verrouillé. Puis une seconde, une seule, si la personne revient finir
(« Manon est de retour : questionnaire terminé à 100 %, chouette ! ») ; `cm_waitlist.admin_notice`.

**Administration** (superadmin, Réglages → « Bêta et lancement », `/admin/beta`) : la liste et ses chiffres
(`GET /api/cm/launch/admin` : chaque ligne porte `auth_source` et `email_confirmed` ; les chiffres de `stats` ne
comptent que les comptes confirmés, `stats.unconfirmed` compte les autres lignes ; un compte fermé, retiré ou dont la
suppression est demandée, n'est ni listé ni compté, et n'est pas annoncé aux superadmins),
le relevé anti-fraude de chacun (`risk` sur chaque ligne, `null` sans relevé : `level`, `score`,
`reasons` [`{code, points}`], `suspect`, `suspect_source` `admin` | `score` | `null`, `kind`, `method`, `app`,
`country`, `city`, `ip_prefix`, `ua` `{browser, os, device}` (`device` : `app`, `mobile`, `tablet`, `desktop` ou
`null`), `langs`, `tz`, `origin`, `select_by`, `azp`, `captcha`, `elapsed_ms`, `same_subnet_24h` (autres comptes créés
sur le même sous-réseau dans les 24 h avant ou après), `created_at` ; jamais l'adresse ni ses empreintes) ; filtre
`?only=suspect` (marquage d'un superadmin, sinon score de 4 ou plus) et `stats.suspect` (toutes les lignes, confirmées
ou non) ; « Suspect » / « Pas suspect » (`POST /admin/{user_id}/suspect {suspect: bool}` → `{user_id, risk}` avec
`suspect_source: "admin"`, qui prime sur le score et reste quand il change ; 404 `no_signals` sans relevé) ;
« Retirer » (`POST /admin/{user_id}/remove` → `{user_id, removed: true}` : compte fermé sans e-mail, purgé au ménage
suivant ; 409 `already_removed` s'il est déjà fermé, `not_removable` dès qu'il a autre chose que la liste d'attente,
voir [docs/ACCOUNT_DELETION.md](ACCOUNT_DELETION.md) ; 404 compte introuvable) ; 403 pour qui n'est pas superadmin,
la progression de chacun dans le questionnaire (pourcentage et étape, de 0 « compte créé » à 7 « finalisé »,
et la répartition par étape), « Donner l'accès bêta » (e-mail de bienvenue, avec le lien du test Android pour les
testeurs), export CSV (avec l'iPhone, tous les comptes et l'étape),
« Adresses Google Play » (une par ligne, à importer dans la liste des testeurs de la Play Console), et
« Prévenir l'ouverture » (une seule fois par personne, seulement quand `CM_APP_AVAILABLE=true`).

**Ouvrir au public.** `CM_APP_AVAILABLE=true` et redémarrer l'API, ou d'avance `CM_APP_OPEN_AT=<date>` (ouverture
seule à l'heure dite) ; puis « Prévenir l'ouverture » dans l'administration.

## Bibliothèque Google Drive (robot)

Les vidéos restent dans le Drive des utilisateurs ; cm les lit grâce à un **compte de service Google**
(« robot », `GDRIVE_SA_KEY_B64` = base64 de sa clé JSON). Le robot n'a accès qu'aux dossiers qu'on lui partage.

- **Relier un dossier** (cm → Bibliothèque → « Ajouter un dossier Drive ») : partager le dossier avec l'adresse
  du robot (Lecteur, ou Éditeur pour ranger les vidéos publiées), puis coller son lien. Un dossier n'est relié
  qu'à un seul tiroir ; `verified` si celui qui a partagé (ou le propriétaire) est l'utilisateur, le propriétaire du
  tiroir ou une personne qui en a accepté un groupe. Groupe de comptes par défaut par dossier (pré-coché dans
  « Programmer »).
- **Détection automatique** (chaque minute) : le robot liste les dossiers qu'on lui a partagés
  (`sharedWithMe`) et relie tout seul chaque nouveau dossier au tiroir de la personne qui l'a partagé :
  adresse du compte Chapote, ou **adresse Google associée** (cm → Bibliothèque → « Associer un compte Google »,
  prouvée par une connexion Google : ID token vérifié, une adresse = un seul compte Chapote ; ses dossiers vont
  toujours dans le tiroir de cette personne). Un dossier déjà relié une fois (même retiré) n'est
  jamais relié de nouveau automatiquement. Partage depuis une autre adresse : coller le lien.
- **Relecture** toutes les `GDRIVE_SCAN_MINUTES` (et « Relire maintenant ») : vidéos du dossier et de ses
  sous-dossiers (3 niveaux). Un fichier `.txt` du même nom que la vidéo devient sa légende, tant qu'elle n'a pas
  été modifiée dans cm. Vidéo supprimée du Drive : retirée de la bibliothèque.
- **Publication** : `POST /api/cm/posts` avec `asset_id` (pas d'envoi). À l'heure de la 1re publication, la vidéo
  est téléchargée une fois pour tous les comptes, puis la copie locale est effacée quand tout est terminé.
  Option « Ranger dans Publié » (robot Éditeur) : vidéo déplacée dans un sous-dossier `Publié` du Drive.
- Un compte de service n'a pas d'espace de stockage : il peut lire et déplacer, mais pas créer de fichier dans
  « Mon Drive » (seulement dans un Drive partagé Workspace).
- Routes : `cm/apps/content/library/router.py` ; services `gdrive_service.py`, `cm_library.py` ; tests `test_cm_library.py`.

## Navigation et Réglages (web et app, mêmes libellés)

Même cadre pour toutes les apps : en-tête `[tuile de l'app ▾] Titre (+ puce « Afficher : … ») … cloche · avatar`, et
un menu (site) ou une barre du bas (app) propre à l'app ouverte. Pas de flèche retour à la racine d'une app, seulement
sur un détail (publication, projet de clip, fiche vidéo…).

- **App ouverte** : celle de l'adresse (site) ou de la route (app) ; une page partagée (Assistant, Bibliothèque,
  Réglages…) garde l'app d'où l'on vient : sur le site, l'app affichée juste avant, sinon la dernière app choisie au
  lanceur ; dans l'app, la dernière app ouverte pendant la session. À défaut, l'app d'accueil : Content (Community en
  Community seul) : `launcherCurrentApp` de `shared/cm-core/socle/apps.ts`.
- **Ordinateur** (`cm/src/shell/Layout.tsx`, menus `cm/src/shell/home-nav.ts`) : barre latérale = lanceur (le logo
  avec une seule app), menu de l'app ouverte, puis « Gérer » : Mes réseaux (● si un de mes comptes est à reconnecter)
  · Partage (nombre d'invitations) · Bibliothèque (si Content est disponible) · Podcasts. Menus : Content
  [+ Nouvelle publication] Planning · Stats · Brouillons (pastille : vidéos à valider et propositions du Drive) ;
  Community Boîte (pastille : non lus) · Mots-clés · Messages · Étiquettes (si ouvertes) ; Clip Nouveau · Projets ·
  Réglages (`/clip-maker?onglet=projets|reglages`) ; Chain Automatisations (`/chain`). Barre du haut : titre de la page ·
  cloche · avatar ▾ (Réglages · Quoi de neuf · Aide et avis · Administration pour un superadmin · Se déconnecter, sans
  question).
- **Téléphone, site** : en-tête = tuile de l'app ouverte ▾ (le logo avec une seule app ; flèche retour sur un détail,
  dont `/clip-maker/<id>` vers la liste des projets ; son libellé accessible nomme la page où elle mène, « Retour aux
  automatisations », « Retour aux commentaires », « Retour aux projets »…, ou dit « Retour » seul pour une destination
  sans nom : `backLabel` de `cm/src/shell/nav.ts`) · titre · cloche · avatar ; barre du bas = menu de l'app
  ouverte (Content : Planning · Stats · + · Brouillons). L'avatar ouvre la feuille « Moi » : Mes réseaux · Partage ·
  Bibliothèque (si Content) · Podcasts · Réglages · Quoi de neuf · Aide et avis · Administration pour un superadmin ;
  jamais Brouillons, qui est dans le menu de Content.
- **App** (`mobile/src/app/(tabs)/_layout.tsx`, barres dans `mobile/src/lib/nav-logic.ts`, en-tête et feuille « Moi »
  dans `mobile/src/shell/ScopeBar.tsx`) : en-tête = tuile ▾ · titre · cloche · avatar. Une barre du bas par app :
  - Content : Planning · Stats · + (Nouvelle publication) · Brouillons (pastille : vidéos à valider et propositions du
    Drive) · Assistant ;
  - Community : Boîte (pastille : non lus) · Mots-clés · Messages · Assistant ;
  - Clip : Nouveau · Projets · Réglages · Assistant (`/clip`, `/clip?onglet=projets|reglages`) ; un projet
    (`/clip/<id>`) s'ouvre par-dessus, sans barre, avec une flèche vers l'écran d'où il a été ouvert ;
  - Chain : Automatisations · Assistant (`/chain`) ; une automatisation (`/chain/<id>`) et l'éditeur s'ouvrent
    par-dessus, sans barre, avec une flèche vers l'écran d'où ils ont été ouverts.

  Un projet de Clip ou une automatisation ouverts sans écran précédent (lien ouvert à froid) ont une flèche vers leur
  liste ; depuis une notification touchée, la flèche revient à l'écran ouvert dessous, et app fermée à l'onglet
  d'arrivée (Planning, ou la Boîte en Community seul).

  La flèche d'un écran posé sur les onglets (Nouvelle publication, Activité, fiche vidéo, Réglages, Administration…)
  a pour libellé, lu par les lecteurs d'écran et affiché dans le menu de l'appui long d'iOS, le titre de l'onglet
  affiché dessous (Planning, Stats, Boîte, Bibliothèque…). Elle dit « Retour » si aucun onglet n'est connu, et jamais
  le nom de groupe « (tabs) ». Un projet de Clip et une automatisation gardent leur propre libellé (« Projets de Clip
  Maker »…).

  Un seul groupe d'onglets expo-router, `(tabs)`, pour toutes les apps : la barre montre les onglets de l'app ouverte,
  l'Assistant garde la même conversation d'une app à l'autre, et le retour d'Android ne rouvre jamais l'app
  précédente. Feuille « Moi » : Mes réseaux · Partage · Podcasts · Bibliothèque (si Content) · Réglages · Quoi de
  neuf · Aide et avis ; jamais Brouillons. La Bibliothèque n'est dans aucune barre (onglet caché `/library`).
- **Assistant** : sur le site, pas dans la navigation ; une bulle en bas à droite avec une info-bulle
  (`ChapoteAssistant`, voir `docs/WIDGET_CM.md`). Dans l'app, dernier onglet des barres des quatre apps ; sans module
  WebView (web, ancienne version native), pas d'onglet, et rien ne prend sa place.
- **Pastilles** (site et app) : celle de l'avatar n'est qu'un point, pour une nouveauté de « Quoi de neuf » pas lue ;
  invitations et comptes à reconnecter sont dans la cloche et sur leur ligne de la feuille « Moi » (ou de « Gérer »),
  les vidéos à valider sur Brouillons, les commentaires non lus sur la Boîte et sur le lanceur (voir « Apps et
  lanceur »).
- **Puce « Afficher : … »** sous le titre : Planning, Stats, Brouillons, Boîte, Mots-clés et Messages ; jamais sur
  l'Assistant, Clip ni Chain. Site : barre de filtres sur ordinateur, puce sur téléphone, sur ces pages plus Vidéos et
  Étiquettes. « Quoi de neuf » et « Administration » n'apparaissent qu'une fois leur page livrée
  (`cm/src/lib/features.ts`, `FEATURES.whatsNew` dans l'app).
- **Confirmations** (site) : jamais de fenêtre du navigateur ; `confirmDialog()` (`cm/src/ui/confirm.tsx`)
  ouvre une feuille « Annuler / geste », seulement pour ce qui retire, efface ou ne se défait pas.
- **Réglages** = sommaire de rubriques, chacune avec son adresse : web `/reglages/compte|preferences|apps|notifications|
  securite|stockage|ia|aide` (sommaire à gauche sur ordinateur, `/reglages` ouvre « Mon compte ») ; app
  `/settings` (sommaire), `/settings/preferences|apps|notifications|security|help|ai`, `/account`, `/storage`.
  La rubrique Apps n'apparaît qu'à partir de deux apps (voir « Apps et lanceur »). La rubrique « IA & MCP » a deux
  onglets, MCP (assistants externes, docs/CM_MCP_UTILISATEUR.md) puis Chatbot (assistant intégré, docs/CM_MCP.md),
  choisis par `?onglet=mcp|chatbot` ; un onglet sans objet n'est pas proposé, un seul s'affiche sans barre, aucun : pas
  de rubrique. Les anciennes adresses (`/reglages#notifications`, `?avis=1`, `/avis`, `/settings?section=…`,
  `?passkey=1`, `/reglages/assistant-ia`, `/reglages/connexions-ia`) mènent à la bonne rubrique.
- **Préférences** : la langue et la couleur sont enregistrées sur le compte (`/api/cm/profile`, `prefs_rev`) ; le
  thème clair / sombre est propre à chaque appareil (ni envoyé ni repris : `shared/cm-core/apps/espace/settings/appearance.ts`).
  App Android : interrupteur « Icône assortie à la couleur » (module natif).

## Apps et lanceur

Content Manager et Community Manager forment la **maison** (même espace de comptes, même puce « Afficher ») ; Clip
Maker (Proto Cut) et Chain Maker s'y ajoutent (structure : docs/ARCHITECTURE.md). Chaque app a son menu et sa barre
(voir « Navigation et Réglages »). Registre, préférences et règles communes au site et à l'app :
`shared/cm-core/socle/apps.ts` (`node shared/sync.mjs`).

- **Droits** : `GET /api/cm/config` → `apps: {content, community, clip, chain}` (booléens, champ de premier niveau, hors
  de `features`). Fonctionnalités de `cm/core/features.py`, réglables par personne dans Administration →
  Utilisateurs : `app_content` et `app_community` (tout le monde), `app_clip` et `app_chain` (admins de CM). `clip`
  suit `app_clip`, donnée à qui l'on veut (Clip Maker sur invitation) ; `chain` n'est vrai que pour un admin de CM qui
  a `app_chain`. `clip_relay` (« Clip Maker : recherche et liens », admins de CM) ouvre en plus la recherche YouTube,
  les tendances et le téléchargement par lien : `features.clip_relay` vaut `app_clip` et `clip_relay`. Ces clés ne
  règlent que l'interface, l'API ne les fait pas respecter. Sans champ `apps` : la maison seule.
- **Nombre d'apps** : chaque app disponible compte pour une ; Content et Community en font deux. Avec une seule app
  (Content seul ou Community seul, sans Clip ni Chain), ni lanceur, ni portail, ni rubrique Apps, et les préférences
  ne sont pas lues (sauf une relecture quand le lanceur vient de disparaître, pour nettoyer `seen`). Sans champ `apps` :
  la maison seule, sans lanceur.
- **Lanceur** (dès deux apps, app ouverte cochée) : ordinateur, en haut de la barre latérale ; téléphone (site) et
  app, la tuile de l'app ouverte et sa flèche, à gauche du titre, ouvrent la feuille « Tes apps »
  (`cm/src/shell/Launcher.tsx`, `mobile/src/shell/Launcher.tsx`). Commentaires non lus : un point sur la
  tuile quand l'app ouverte n'est pas Community (la pastille de la Boîte suffit là), et leur nombre sur la ligne
  Community Manager. Destinations : Content → `/planning` (app : Planning), Community → `/commentaires` (app : Boîte,
  `/inbox`), Clip → `/clip-maker` (app : onglet `/clip`), Chain → `/chain` (app : onglet `/chain`). Dans l'app,
  changer d'app remplace l'app affichée sans rien empiler. Site : une seule garde pour les quatre apps
  (`cm/src/shell/Shell.tsx`), qui lit l'app d'une adresse dans le registre (`pathApp` de `shared/cm-core/socle/apps.ts`) : une
  adresse d'une app indisponible (Content ou Community retirée, `/chain` sans `apps.chain`, `/clip-maker` sans
  `apps.clip`) mène à l'accueil du site sans rester dans l'historique, qui ouvre une app disponible ; pages partagées
  (Mes réseaux, Partage, Bibliothèque, Réglages, Quoi de neuf, Administration) jamais gardées ; config pas encore lue :
  chargement, jamais de redirection. App : retour en arrière sans `apps.chain` ou `apps.clip`.
  `/admin/proto-cut[/<id>]` (avec `?onglet=`) redirige vers `/clip-maker[/<id>]` ; l'app ouvre `/clip-maker[/<id>]`
  et `/admin/proto-cut[/<id>]` sur `/clip[/<id>]`.
- **Config illisible** (site, `cm/src/lib/session.tsx`, même règle que l'app) : seul un 401 de `/api/auth/me`,
  `/api/cm/config` ou `/api/cm/spaces` mène à la connexion. Une autre erreur de `/config` (réseau, 5xx, 403) garde la
  dernière config lue ; sans config connue, la coque affiche « Chargement impossible » et « Réessayer » à la place de la
  page. `/spaces` en erreur garde les espaces connus. `/api/auth/me` en erreur autre que 401 sur une page protégée, ou
  avec une session connue de ce navigateur : le même message en plein écran, jamais la connexion ; visiteur sur une
  page publique : la page.
- **Chain Maker** (contrat : docs/CM_CHAIN.md ; types, phrase et état de carte communs : `shared/cm-core/apps/chain/rules/chain.ts`) :
  sur le site, `/chain` liste les automatisations (`cm/src/apps/chain/rules/`) : bloquées, arrêtées, actives puis
  inactives, les plus récemment modifiées en tête. Chaque carte donne la phrase « Quand … · si … · alors … » (première
  condition et première étape, les autres en « +N »), l'état (Active, Inactive, Bloquée, Arrêtée) et sa raison, le
  nombre de déclenchements ignorés parce qu'une brique est coupée, le dernier essai sur 7 jours et sa version,
  l'interrupteur (grisé pour une automatisation bloquée, ou inactive avec un paramètre à compléter) et « Réactiver »
  pour une automatisation bloquée dont les briques sont revenues. Liste vide : les modèles utilisables (aucune brique
  manquante), « Pré-remplir » ouvre `/chain/new?modele=<clé>`. Dans l'app, `/chain` donne la même liste
  (`mobile/src/apps/chain/`).
  `/chain/<id>` (ouvert par les notifications « chain ») reprend la carte et son interrupteur, la définition complète,
  « Modifier » (`/chain/<id>/edit`) et « Supprimer » ; puis le journal, de la plus récente exécution à la plus
  ancienne (« Plus anciennes » : page suivante, `?before=<dernier id>`) : statut et raison (« ignorée : déjà
  présente », « en attente : plafond atteint », nom de la brique pour une raison de brique), reprise prévue d'une
  exécution en attente, déclencheur et version de l'automatisation qui a tourné. Une exécution ouverte montre chaque
  étape : brique et version de la brique, statut, tentatives, entrée et sortie. En bas, les versions enregistrées et
  leur phrase.
  L'éditeur (`/chain/new`, `?modele=<clé>` pré-rempli, `/chain/<id>/edit`) dessine « Quand », « Et si » (groupes
  « toutes » / « l'une », « non ») et « Alors faire » (sous-étapes des blocs de contrôle) avec un champ par paramètre
  du schéma de chaque brique (`shared/cm-core/apps/chain/rules/chain-form.ts`, type inconnu : champ JSON), variables compatibles au
  choix, brique coupée visible mais jamais ajoutable, erreur 422 affichée à son champ ; « Tester sur 7 jours » essaie
  la version enregistrée.
- **Adresses** : elles ne dépendent pas des barres. `/comments` ouvre la Boîte, comme `/inbox` ; `/keyword`,
  `/messages`, `/drafts`, `/library`, `/clip`, `/clip?onglet=…` et `/clip/<id>` restent valables (notifications,
  liens de l'assistant). Un lien vers un onglet ouvert depuis un écran posé (notification, activité) revient au groupe
  d'onglets existant au lieu d'en empiler un deuxième.
- **Préférences**, synchronisées entre le site et l'app : `GET /api/cm/profile/apps` → `{open, last, seen,
  portal_new, hide_unavailable_kinds}`, par défaut `{open: "last", last: null, seen: [], portal_new: true,
  hide_unavailable_kinds: false}`. `PATCH /api/cm/profile/apps` est partiel : seuls les champs envoyés changent.
  `open` = `"last"`, `"portal"` ou un id d'app (app épinglée) ; `last` = id d'app ou `null` ; `seen` = ids d'apps
  déjà présentées par le portail ; `portal_new` = booléen ; `hide_unavailable_kinds` = booléen strict, bouton œil de
  la grille « Type de publication » de Nouvelle publication : un type ouvert par le serveur qu'aucun compte où la
  personne peut publier ne reçoit y est grisé avec son motif (« Connectez un compte LinkedIn »), son (i) reste
  ouvert ; `true` le masque, sauf s'il est le type choisi. La vidéo n'est jamais grisée. Toute autre valeur, un champ
  inconnu ou `null` ailleurs que dans `last` → 422. Rangées dans `cm_profiles.apps_prefs` (JSON, vide = valeurs
  par défaut) ; `GET /api/cm/profile` et `prefs_rev` ne changent pas. `last` n'est écrit que quand on choisit une app
  dans le lanceur ou le portail, pas à chaque navigation. Réglages › Apps : « Dernière app utilisée », une app
  épinglée, « Choisir à chaque ouverture », et l'interrupteur du portail des nouvelles apps (`portal_new`).
- **Ouverture** : site, seulement `/` (et le retour de connexion sans `suite`), qui attend la configuration et les
  préférences 4 s au plus avant d'ouvrir la maison ; app, seulement un démarrage à froid sur la route d'accueil
  (Planning, ou la Boîte en Community seul), une fois par lancement. Un lien profond, une notification touchée ou une
  autre redirection du lancement ne sont jamais détournés. Ordre : le portail s'il est dû, sinon l'app épinglée, sinon
  la dernière app choisie, sinon la maison ; une app indisponible ouvre la maison.
- **Portail** (site `/apps`, app écran `portal`) : dès deux apps, la première fois (`seen` vide), à chaque ouverture
  si `open = "portal"`, ou quand une app disponible n'est pas encore vue et que `portal_new` est vrai (elle y porte
  « Nouveau »). Un membre (Content et Community) le voit donc une fois. Choisir une app l'ouvre, la note dans `last`
  et met dans `seen` les apps disponibles (une app retirée puis rendue revient en « Nouveau »). Case « aller
  directement à la dernière app utilisée » décochée : `open = "portal"`.
- **Une seule app de la maison** (un admin retire `app_content` ou `app_community`) : Content seul, sans Boîte,
  Mots-clés ni Messages ; Community seul, accueil `/commentaires` (app : Boîte), sans Planning, Stats, Brouillons ni
  Bibliothèque. Le lanceur n'apparaît que si une autre app (Clip, Chain) est disponible. Les deux retirées : la
  maison complète.

## Parcours d'un nouvel utilisateur et états vides

- **Quatre étapes, les mêmes sur le site et dans l'app, avec les mêmes mots** : 1 Vos informations (prénom, nom,
  date de naissance, conditions ; âge minimum `CM_MIN_AGE`, `PUT /api/cm/mobile/identity`) · 2 Vos comptes ·
  3 Google Drive · 4 Première vidéo. Un invité sans compte à lui s'arrête à l'étape 2.
- **Étape « Vos informations » faite une fois pour toutes** (`done` de `GET /api/cm/mobile/identity` : informations
  enregistrées). Un compte qui ne l'a jamais faite y est envoyé une fois (site : `/bienvenue` étape 1 ; app :
  `onboarding.tsx`). Une nouvelle version des conditions ne la rouvre pas : changer `CM_TERMS_VERSION` ne redemande
  rien, un nouvel accord se demande en publiant une version « avec accord » (Administration → Textes légaux), qui
  passe par le bandeau « Nos conditions évoluent ». L'âge minimum s'applique partout, quelle que soit la version.
- **Site** : l'inscription (`/inscription`) ne demande qu'un e-mail et un mot de passe (ou Google), puis ouvre
  `/bienvenue` (`pages/Welcome.tsx`, une seule fois : drapeau de session posé par `onboarding.ts`). L'étape de départ est
  la première non faite ; après un aller-retour chez TikTok / Google / Instagram / Drive, la personne retombe sur
  Comptes ou Bibliothèque et `Layout` la ramène à l'étape (30 min au plus). Rien n'est bloquant.
- **App** : `onboarding.tsx` → `welcome.tsx` → `setup/drive.tsx` → `setup/first-video.tsx` → `setup/done.tsx`.
  Il n'y a plus d'étape « groupes » (elles vivent dans Partage). Pas de « Passer » tant qu'on n'a rien, mais
  **« Explorer d'abord »** (étape Vos comptes, retenu par personne sur le téléphone : `lib/explore.ts`) laisse
  regarder l'app ; le site propose le même lien. La carte « Bien démarrer » du Planning de l'app porte la suite
  (connecter, Drive, 1re vidéo, notifications).
- **États vides** : chaque page principale dit en une phrase à quoi elle sert et propose l'étape suivante.
  Planning, Stats, Nouvelle publication et Boîte sans compte → « Connecter un compte » (composant web
  `apps/espace/accounts/NoAccount.tsx`, hook `useNoAccount` côté app) ; Boîte avec seulement TikTok → explique que TikTok
  n'a pas d'API de commentaires ; Brouillons → explique « Enregistrer en brouillon » et « Mettre en brouillon » et
  propose une nouvelle publication (l'app ajoute que les brouillons préparés depuis les dossiers Drive y arrivent).
- Test : `api/scripts/seed_test_accounts.py` crée cm-solo / cm-agence / cm-monteur / cm-client @example.com
  (mot de passe `chapote-test`, sans 2FA) pour essayer chaque profil, de 1 compte à une agence.

## Parcours d'inscription

Trois parcours cachés pour comparer des façons de s'inscrire avec des personnes invitées par le product owner. Il
envoie lui-même les liens : ils ne sont liés nulle part et les pages sont en `noindex`. Les adresses sont dans
**une seule constante**, `cm/src/lib/journeys.ts` (`JOURNEY_PATHS`) : `/parcours/classique`, `/parcours/planifier`,
`/parcours/discussion`. Une personne déjà connectée qui ouvre un de ces liens va sur `/planning`.
Code : `api/src/services/cm_journeys.py` (parcours, accès bêta, étapes), `cm_provisional.py` (compte provisoire),
`cm_temp_storage.py` (zone temporaire), `routers/cm_journeys.py` (routes `/api/cm/journeys/…`),
`models/cm_journey.py` + `users.cm_signup_journey` (migration `c1a0de5e5509`) ; site : `cm/src/pages/parcours/*`,
`cm/src/apps/accueil/parcours/journey-logic.ts` (compte à rebours, testé), entonnoir `cm/src/apps/admin/journeys/JourneyFunnel.tsx` ; tests
`api/tests/test_cm_journeys.py`. Parcours « discussion » : voir plus bas.

| Variable | Défaut | Effet |
|---|---|---|
| `CM_JOURNEY_WINDOW_MINUTES` | `15` | temps laissé pour finaliser l'inscription une fois la vidéo programmée |
| `CM_TEMP_POOL_GB` | `10` | place totale de la zone temporaire, tous comptes provisoires confondus |

**Accès bêta direct, décidé par le serveur.** Toute personne qui crée son compte par un parcours a l'accès bêta
(`users.cm_access = beta`, sans l'e-mail « vous faites partie de la bêta ») et son parcours est noté
(`users.cm_signup_journey`). Rien n'est cru du site : « classique » pose au départ un marqueur **signé** (cookie
httpOnly `chapote_journey`, 24 h, limité à `/api/auth`) que `POST /api/auth/register` et la création d'un compte
Google vérifient (`cm_journeys.apply_signup_marker`) ; un marqueur absent ou falsifié ne donne rien. Les comptes
provisoires reçoivent l'accès à leur finalisation.

**Étapes mesurées** (`cm_journey_milestones`, aucun outil tiers) : parcours ouvert, compte créé, compte connecté,
publication programmée, Drive connecté, première publication partie, et « temps écoulé » (compte provisoire effacé).
Une fois par visiteur et par étape ; le visiteur est tiré au départ, les chiffres restent après l'effacement d'un
compte. `cm_journeys.milestone(db, user, étape)` ne fait jamais échouer l'action mesurée. Entonnoir par parcours
dans **Bêta et lancement** (`/admin/beta`, `GET /api/cm/journeys/admin`), avec les comptes créés, ceux en cours et
la place utilisée dans la zone temporaire.

**Parcours 1 « classique ».** L'inscription habituelle (`/inscription` puis `/bienvenue`), inchangée ; elle ne parle
simplement pas de liste d'attente.

**Parcours 2 « planifier ».** On programme d'abord, on s'inscrit après (`pages/journeys/Schedule.tsx`) :
1. vidéo, titre, légende, jour et heure (au moins 20 minutes plus tard : `cm_provisional.MIN_LEAD`) ; au clic, le
   compte provisoire est créé et la vidéo part dans la zone temporaire (les morceaux passent par la route habituelle
   `PUT /api/cm/posts/{id}/parts/{n}`) ;
2. connexion du compte TikTok, YouTube ou Instagram (vraie connexion ; les retours `/…/callback` reviennent au
   parcours), réglages obligatoires du réseau (panneaux de « Nouvelle publication »), « Planifier » : mêmes contrôles
   que toute publication (`_plan_targets`, puis `submit_post`), et le compte à rebours commence ;
3. le planning, avec le bandeau « Votre vidéo est prête. Il vous reste 15 minutes… » et le temps restant en direct ;
   finalisation : e-mail + mot de passe ou Google, l'étape « Vos informations » (âge minimum compris), puis Google
   Drive. À la connexion du Drive (`cm_library.drive_oauth_exchange` → `cm_provisional.on_drive_connected`), la vidéo
   sort de la zone temporaire et part dans le Drive (même rangement que les publications archivées,
   `<compte>/<AAAA-MM>/<date — titre>/`, par `cm_archive` dans la minute), l'accès bêta est donné et une session
   normale remplace la session provisoire. Sans finalisation à temps, tout est effacé et l'onglet le dit.

**Compte provisoire** (`cm_provisional.py`, table `cm_provisional_users`). Une ligne `users` ordinaire, sans adresse
réelle (`p-…@provisoire.invalid` : aucun e-mail n'y part jamais, `email_service.send_email` les écarte, les alertes
aussi), mot de passe aléatoire jamais donné. Création limitée par adresse IP (5 par heure ; 30 départs par heure tous
parcours). Lié au navigateur : la seule entrée est la session posée au départ (`method = provisional`, courte), dont
le jeton porte `prov`. `cm_provisional.path_allowed` (lu par `get_current_user` et la garde cm, sans lecture en base)
ne laisse passer que le parcours, l'envoi de sa vidéo, la connexion des comptes et du Drive, l'étape d'identité,
l'apparence et la déconnexion (le compte et l'état du lancement en lecture seulement ; chemin entier comparé) ; tout
le reste répond 403 `X-Cm-Access: provisional`, y compris chapote.fr et music qui partagent le cookie. Maintenance :
le parcours s'arrête comme le reste (503), et aucun départ. Connexion par mot de passe ou Google, app mobile, lien vers le navigateur et réinitialisation
du mot de passe : refusés tant que le compte n'est pas finalisé. Durée : 2 h après le départ, puis
`CM_JOURNEY_WINDOW_MINUTES` à partir de `start_window`. Le ménage (`cm_provisional.purge_expired`, chaque minute dans
la tâche de fond `cm_jobs.tick`) révoque les jetons des comptes connectés chez la plateforme quand elle le permet
(TikTok, Google ; Instagram : jetons effacés), retire l'accès Drive éventuel, supprime la vidéo puis le compte (la
publication, les comptes, les sessions suivent en cascade). Une révocation en échec ne bloque jamais le ménage.
Finalisation et ménage verrouillent la ligne du compte provisoire : un compte finalisé n'est jamais supprimé ; une
fois le temps écoulé, il est trop tard pour finaliser et plus rien ne se prépare (410 `journey_expired`). Sous l'âge
minimum, `GET /me` reste ouvert (l'écran dit pourquoi) et « Recommencer » aussi.
Adresse seulement tapée (e-mail + mot de passe, jamais vérifiée) : dès que Google prouve ailleurs qu'elle appartient
à quelqu'un, le compte provisoire la rend (`release_unproven_claim`) ; personne ne bloque ainsi la connexion ou
l'inscription d'une autre personne.

**Zone temporaire** (`cm_temp_storage.py`) : `<CM_MEDIA_DIR>/parcours/`, dans le volume privé des vidéos programmées
(jamais servi, jamais sous `UPLOAD_DIR`, fichiers 0600). `CM_TEMP_POOL_GB` pour tous ensemble, réservés avant
l'envoi sous un verrou Postgres ; zone pleine : 507 `temp_full` et un message poli. Une seule vidéo par compte
provisoire (une nouvelle remplace l'ancienne), limites d'envoi habituelles (`CM_MAX_UPLOAD_MB`). Pour qu'une seule
personne ne bloque pas les parcours de tous : une même adresse IP réserve au plus le quart de la zone (une vidéo au
moins ; 507 `temp_ip_full`), et un envoi arrêté (vidéo pas entière, aucun morceau depuis 10 minutes) rend sa place.

**Publier exige un compte finalisé.** Une seule règle, à un seul endroit : `cm_provisional.publish_refusal`, appelée
par `cm_jobs.dispatch_target` (heure arrivée, « Publier maintenant », « Réessayer », nouvelles tentatives) et par
l'envoi des modules TikTok et YouTube (`tiktok_jobs` / `youtube_jobs.process_post`). Refus : la cible passe en échec
`signup_unfinished`, rien n'est envoyé. Seule exception : la publication de test du parcours « discussion ». Les routes de publication elles-mêmes sont fermées à la session provisoire.

**Parcours 3 « discussion ».** Une conversation guidée, surtout scriptée (`pages/journeys/Discussion.tsx`), qui
fait publier une vraie vidéo de test avant de créer le compte. Serveur : `services/cm_discussion.py`, routes
`/api/cm/journeys/discussion/…` (`routers/cm_journeys_discussion.py`, ouvertes à la session provisoire comme tout
`/journeys/`), migration `c1a0de5e5510` ; tests `api/tests/test_cm_journey_discussion.py`, `cm/src/apps/accueil/parcours/journey-estimate.test.ts`,
`cm/src/apps/accueil/parcours/journey-discussion.test.ts`.
1. Pour qui (ses comptes, ceux d'autres personnes), combien de comptes, quelles plateformes (TikTok, YouTube,
   Instagram : Facebook n'est pas branché). Le compte provisoire est créé à la première réponse.
2. Place dans Google Drive : « 0 » ou « Je ne sais pas » montre l'offre au Go « bientôt » avec « Me prévenir »
   (`PUT /discussion/plan-notify`, `users.cm_plan_notify_at`, étape `plan_notify` comptée dans Bêta et lancement ;
   aucun paiement, aucun envoi). Tailles et limites expliquées : `cm/src/apps/accueil/parcours/journey-estimate.ts` (logique pure, testée)
   lit les limites que l'API rend (`platform_limits`), reprises des constantes du code : TikTok
   `tiktok_service.MAX_DURATION_SEC` (600 s) et `max_upload_bytes()`, YouTube Shorts `youtube_service.MAX_DURATION_SEC`
   (180 s) et `max_upload_bytes()`, Instagram `instagram_service.MAX_VIDEO_SIZE` (300 Mo), `MIN_DURATION_SEC` (3 s),
   `MAX_DURATION_SEC` (900 s), le tout borné par `CM_MAX_UPLOAD_MB` (les mêmes que `cm_service.check_video_for`, sauf
   YouTube : le parcours montre la limite d'un Short, alors que `check_video_for` accepte au-delà une vidéo longue
   jusqu'à `youtube_service.LONG_MAX_DURATION_SEC` (12 h), ou `UNVERIFIED_MAX_SEC` (15 min) pour une chaîne dont
   `long_uploads` vaut `eligible` ou `disallowed`).
   Estimation : N vidéos à la fois × durée × débit (1080p ≈ 10 Mbit/s par défaut, puis le débit mesuré sur la vidéo
   de test) + 10 %, arrondie au demi-Go ; dite « estimation », elle se précise avec les publications. Chapote ne
   compresse pas : au-delà de la limite d'une plateforme, la vidéo est refusée pour elle avant la programmation.
3. Vidéo de test : même zone temporaire et même envoi que « planifier » (`POST /video`, morceaux) ; poids et durée
   montrés, « C'est typique ? » ajuste l'estimation.
4. Légende : écrite par la personne (« Corriger l'orthographe seulement », « Reformuler » seulement sur demande) ou
   proposée à partir de ce qu'elle dit de la vidéo (`POST /discussion/caption`, modes `suggest`, `spelling`,
   `reword`). Même prestataire, même modèle, même clé que l'assistant de cm (bot assistant de chapote.fr, adaptateurs
   d'`ai_service`), dans la langue de la personne, 12 demandes par heure et par compte provisoire. « Orthographe
   seulement » ne change jamais un mot : `cm_discussion.keeps_wording` compare mot à mot et rend le texte d'origine
   sinon. `MOCK_AI` : réponse fixe, sans appel.
5. UN compte connecté (vraie connexion, retour au parcours), puis « dans 3 minutes » : `POST /schedule` décide l'heure
   côté serveur (`cm_discussion.test_time` : maintenant + 3 min ; une heure proposée n'est gardée qu'entre 2 et 5
   minutes), un seul compte, un seul essai (409 `test_used`), sous le verrou de la ligne provisoire ; il pose
   `CmProvisional.test_post_id` (retiré si le format est refusé). C'est **la seule exception** à « publier exige un
   compte finalisé » : `publish_refusal` laisse partir cette publication-là, seulement au parcours « discussion » et
   avant expiration ; « planifier » reste refusé. À son envoi, `note_test_sent` lance les 15 minutes
   (`start_window`) et note l'étape `test_published` (filet : `GET /discussion/state` le fait si l'envoi a échoué
   avant). La vidéo reste dans la zone temporaire après sa publication (`cm_jobs.cleanup` ne la retire pas) pour
   partir dans le Drive à la finalisation.
6. Pendant l'attente : couleur et clair / sombre (`/api/cm/profile`, déjà ouvert), notifications « Tout / Seulement
   l'important / Le strict minimum » (réglages de la personne, `GET|PATCH /api/cm/notifications/settings` : seule
   entrée ajoutée à la liste de la session provisoire, ces deux méthodes seulement), et les trois écrans (Planning,
   Comptes, Commentaires).
7. En ligne : lien vers la publication, puis le commentaire guetté (`GET /discussion/comments`, toutes les 20 s
   pendant 10 minutes, relecture limitée) : la lecture habituelle des commentaires (`cm_inbox.sync_one_video`, même
   code que la boîte de réception, pour cette seule vidéo ; Instagram routine : ceux remontés par la routine).
   « … c'est vous ! » quand l'auteur est le compte lui-même ; TikTok (pas de lecture) ou Instagram sans la
   permission : on passe poliment. Étape `comment_seen`.
8. Finalisation de « planifier » (compte, identité, Drive) avec le bandeau des minutes restantes ; la vidéo de test
   part dans le Drive.
La conversation se déduit des réponses (`PUT /discussion/chat`, `cm_provisional_users.chat`, aussi gardées dans
l'onglet) et de l'état du serveur (`cm/src/apps/accueil/parcours/journey-discussion.ts`) : elle reprend au même endroit après la connexion
chez la plateforme ou un rechargement. Temps écoulé : 410 `journey_expired`, puis l'écran « Le temps est écoulé ».
Entonnoir : parcours ouvert, compte connecté, publication programmée, publication de test envoyée, commentaire vu,
compte créé, Drive connecté.

## Partage, groupes et droits

Vocabulaire : dans l'interface on parle de **comptes**, de **groupes** et de **Partage** ; jamais d'« espace »,
d'« organisation » ni de « tenant ». Dans le code, tout est dans le tiroir d'une personne (`Tenant(org_id=None,
owner_user_id=…)`) ; les équipes (`Organization`) ne servent plus qu'à chapote.fr, et le champ `org_id` des routes
`/api/cm` désigne un tiroir (absent = le mien) : c'est un détail d'implémentation, personne ne le voit. Un compte
TikTok / YouTube / Instagram n'appartient qu'à un seul tiroir :
le connecter ailleurs est refusé (409 `account_taken`) et la personne qui le contrôle peut le **reprendre** (jeton
signé, 15 min, usage unique, donné à qui vient de s'authentifier chez la plateforme).

- **Page Partage** (web `/partage`, app `people.tsx`) : « Donner accès » (assistant : à qui, sur quels comptes, quel
  niveau), liste des **personnes** avec leurs groupes, « Partagé avec moi », invitations reçues (Accepter / Refuser).
  Les groupes se créent ici, au moment de partager (« Enregistrer comme groupe : Client A ») ; il n'y a plus
  d'étape « groupes » à l'inscription. Adresses : `/partage?groupe=<id>`, `?personne=<e-mail>`,
  `?invitation=<id>` (invitation reçue par e-mail), `?lien=<jeton>` (lien d'invitation, aperçu puis adhésion).
  Dans l'app, les mêmes liens (cloche, assistant, « Quoi de neuf ») passent par `mobile/src/lib/web-route.ts` :
  `/people?group=&person=&invitation=&view=`, `/comptes?compte=` → `account-sheet/<clé>`. Un compte connecté
  depuis la fiche d'un groupe (site) ramène à `/partage?groupe=<id>`, pas à Comptes. Seule la page Partage gère
  les groupes (plus rien sur Comptes ni dans la feuille « Afficher », qui renvoie vers Partage pour les invitations).
- **Niveaux** : *Lecture seule* (viewer), *Peut publier* (editor, le défaut), *Admin*. Un niveau reçu sur un groupe
  ne vaut **que pour les comptes de ce groupe** (compte par compte : `account_roles` / `group_roles` dans
  `cm/core/access.py`). Dans le tiroir d'une autre personne, on ne voit que les comptes de ses groupes partagés
  avec soi, et on n'en est jamais administrateur de tout (rôle plafonné à « Peut publier »).
- **Qui peut quoi** :
  - *Propriétaire du tiroir* : tout, dont créer, renommer et supprimer les groupes (`CmGroup` n'a pas de
    `created_by` : « créateur » = propriétaire du tiroir).
  - *Admin d'un groupe* : publier, répondre, inviter sur CE groupe et régler les niveaux, retirer un compte du
    groupe, ajouter SES propres comptes (connexion avec `group_id` : `oauth/start` TikTok / YouTube / Instagram,
    le `state` porte `grp`). Pas renommer ni supprimer le groupe, pas toucher aux comptes des autres.
  - *Propriétaire d'un compte* (la personne à qui est le tiroir du compte, `cm_access.owns_account`) :
    déconnecter, supprimer les données d'un compte déconnecté, **Changer de propriétaire** (vers une personne ; acceptation sous 14 jours, `cm_transfers`),
    réglage « domaine public » YouTube, retrait d'Instagram. Le compte part avec son planning à venir
    (publication commune à plusieurs comptes coupée en deux), ses chiffres et ses vidéos ; l'historique reste.
- **Invitations** : e-mail FR/EN (qui invite, quel groupe, combien de comptes, quel niveau, un lien) et cloche
  (`kind="invitation"`, `data.link=/partage?invitation=<id>`) ; renvoi limité (3 par heure). Personne sans compte :
  le lien passe par `/inscription?suite=…`. Lien d'invitation (`POST /groups/{id}/invite-link`) : `web_url`
  (site, bouton « Continuer sur le site ») et `url` (`/api/cm/join?t=`, ouvre l'app).
- **API de la page Partage** (`cm/apps/espace/sharing/router.py`) : `GET /api/cm/sharing/people`, `PATCH|DELETE
  /sharing/people/{email}`, `POST /sharing/people/{email}/resend`, `GET /sharing/shared-with-me`, `POST
  /sharing/leave`, `POST /sharing/give`. Un membre restreint ne voit pas les personnes hors de ses groupes.
- **Anciennes routes** (apps Android déjà installées, jamais cassées) : `POST /shares` crée désormais une
  invitation à accepter (groupe implicite « Accès de <e-mail> » pour un compte seul ou « tout ») ; `PATCH /people`
  ne sait que réduire (étendre renvoie 400 `LEGACY_NO_EXTEND`) ; `GET /people` et `/api/cm/spaces` gardent leur
  forme. Les routes `/api/cm/team…` (équipes de cm : création, invitations, rôles, retrait) sont supprimées
  (ménage du 01/12/2026). Nom affiché d'une personne = `User.name` (Réglages → Mon compte), exposé en `display_name`.
- **Filtre « Afficher »** : `?account=tiktok:12` ou `?group_id=` sur toutes les routes `/api/cm`. Les outils de liste
  suivent le **nombre d'éléments**, pas la taille de l'écran : ≤ 5 liste seule ; ≥ 6 pastilles de filtre
  (plateforme, « À traiter ») ; ≥ 15 recherche ; ≥ 50 sections par groupe repliables, actions en lot, rendu
  progressif. La puce « Afficher : … » n'est que sur les pages listées dans « Navigation et Réglages » ; Comptes,
  Partage et Bibliothèque portent sur tout ce que la personne gère.
- **Actions en lot de Comptes** (≥ 50 comptes, site et app) : actualiser, donner accès, notifications, et :
  « Ajouter à un groupe » = `POST /api/cm/groups/add-accounts?org_id=` `{group_id | group_name, accounts}` (une
  transaction, résultat par compte `added | already | not_yours | not_found | full`, mêmes droits que
  `PATCH /groups/{id}` ; les comptes d'un autre propriétaire que le groupe sont écartés avant l'envoi et signalés) ;
  « Reconnecter » = file guidée (`shared/cm-core/apps/espace/accounts/reconnect.ts`)
  gardée en sessionStorage / AsyncStorage : une page d'autorisation par compte (chaque plateforme ne rend qu'un
  compte par connexion), « Compte 3 sur 12 — Passer / Arrêter », comptes que seul leur propriétaire peut
  reconnecter écartés et expliqués. Limite des démarrages OAuth : 20 par heure et par plateforme.

## Notifications : réglages par personne

- **Un catalogue** (`cm/core/notif_catalog.py`) : 16 types, chacun avec une catégorie, un niveau par défaut
  (critique / important / info), les plateformes concernées et s'il peut partir par e-mail : *failed* (échec de
  publication), *reconnect* (compte à reconnecter : cloche + e-mail toujours actifs), *permissions*, *storage*,
  *published*, *tiktok_inbox* (« À terminer dans TikTok »), *manual_due* (« À publier à la main »), *drafts_ready*,
  *comments*, *messages*, *keyword_blocked*, *invitation* (catégorie Partage ; e-mail complet écrit par
  `services/cm_share.py`), *new_login* (cloche + e-mail toujours actifs, comme *reconnect*), *beta_signup*,
  *protocut* et *chain*. TikTok n'a ni commentaires ni permissions à demander. Seuls les types que les comptes de la
  personne peuvent produire s'affichent.
  - *keyword_blocked* (« Mot-clé : message non envoyé ») : catégorie Communauté, niveau important, e-mail possible,
    Instagram seulement et `instagram_api_only` (comptes Instagram connectés par l'API officielle ; rien pour un
    compte en mode routine), `kind` de la cloche `keyword_blocked`.
  - *beta_signup* (« Nouvel inscrit sur la bêta ») : catégorie Administration, niveau info, sans compte, proposé aux
    seuls administrateurs de cm (`staff_only`).
  - *protocut* (« Clip Maker : projets ») : catégorie Clip Maker, niveau info, sans compte, proposé à qui a l'app Clip
    (`feature="app_clip"`). Une catégorie dont tous les types sont réservés (`staff_only`, `feature`) n'apparaît
    qu'avec un de ses types.
  - *chain* (« Automatisations (Chain Maker) ») : catégorie Administration, niveau important, e-mail possible, sans
    compte, `staff_only` ; une exécution qui échoue, une automatisation arrêtée après plusieurs échecs de suite ou
    une étape « Me prévenir ». `kind` de la cloche `chain`.
- **Préférences par personne**, synchronisées partout (colonnes de `cm_profiles` : `notif_prefs`, `notif_accounts`,
  `locale`) : trois colonnes **Téléphone** (tous mes téléphones) / **Navigateur** (tous mes navigateurs) /
  **E-mail**, plus un interrupteur **« Recevoir ici »** par appareil (`enabled` sur `cm_mobile_devices` et
  `cm_web_push_subscriptions`) et des exceptions par compte (`default`, `important`, `none`, `custom`). Seuls les
  écarts au défaut sont stockés : changer un niveau côté admin s'applique à qui n'a pas touché ce type.
  Par défaut, téléphone et navigateur sont actifs ; l'e-mail seulement pour les types critiques ou importants.
  Jamais d'e-mail pour commentaires et messages.
- **Anti-doublon** : pas de notification sur le téléphone quand la personne est active sur le site (appel de la
  cloche avec `X-Chapote-App: cm` dans les 2 dernières minutes) ; la cloche et le navigateur la reçoivent. Sauf
  les types marqués `quiet_when_on_site=False` : *new_login* (la personne « sur le site » pourrait être l'intrus),
  *manual_due*, *beta_signup* et *protocut*.
- **Groupes et fermeture** (`cm/core/push.py`) : un envoi peut porter une clé de groupe `group_key` (une par
  vidéo et par cause, 120 caractères au plus). Une personne n'a qu'une ligne ouverte par clé : tant qu'elle est
  ouverte, un nouvel envoi de la même clé ne lui envoie rien (ni cloche, ni téléphone, ni navigateur, ni e-mail).
  Deux envois simultanés de la même clé ne créent qu'une ligne : verrou Postgres par clé
  (`pg_advisory_xact_lock`) pendant l'envoi. `close_group(db, group_key, state)`, `state` = `resolved` ou
  `expired`, ferme les lignes ouvertes de la clé pour toutes les personnes (colonnes `closed_at` et
  `closed_state` de `cm_notifications`) ; une ligne déjà fermée garde sa date ; la session n'est pas validée
  (à l'appelant). Après la fermeture, un nouvel envoi de la clé crée une nouvelle ligne.
- **Liens d'action** (`data.links`) : liste de `{label, url}`, filtrée par `notifLinks` de
  `shared/cm-core/socle/notifications.ts` : libellé non vide, `url` en `https://…` (lien externe) ou `/chemin` (page du
  site ; `//…`, `/\…` et les espaces sont refusés), les 2 premiers liens valides gardés. Cloche du site : boutons
  sous la ligne, lien externe dans un nouvel onglet. Activité de l'app : un chemin qui a son écran l'ouvre, le
  reste part dans le navigateur. Une ligne fermée est grisée, avec la pastille « Résolue » ou « Expirée », sans
  point non lu.
- **Envoi pour un compte** : `cm_push.notify_account(db, platform, account, key, *, title, body, data, link,
  group_key)` envoie tout de suite aux personnes actives qui voient le compte (propriétaire du tiroir et personnes
  qui ont accepté le partage d'un de ses groupes, ou membres de l'espace d'équipe), dans la limite de leur
  périmètre cm, puis selon les réglages de chacune (type, canal, exception du compte). Rien si le type ne vient
  pas de ce compte (plateforme hors de sa liste, compte Instagram hors API pour un type `instagram_api_only`).
  Sans `group_key`, chaque appel donne une ligne par personne. `link`, chemin du site (`/…`) : page ouverte par
  la cloche, le navigateur et l'e-mail (l'e-mail le colle derrière l'adresse de cm), prioritaire sur `data.link` ;
  sans l'un ni l'autre, page par défaut du type. Il part aussi dans les données du push du téléphone, où un
  `data.link` reste prioritaire.
- **E-mails** (`cm/core/notif_email.py`, thème `cm_alert`) groupés par personne + type + compte dans une
  fenêtre glissante (échec 3 h, reconnexion et permissions 24 h, stockage 6 h, nouvelle connexion 10 min, message
  de mot-clé non envoyé 3 h, automatisation de Chain Maker 3 h). Langue : celle de la personne ; en
  « Automatique », celle que le client envoie (`X-Chapote-Lang`).
- **Automatisations** (*chain*, admins de CM) : `cm_push.notify_person(db, user_id, "chain", …,
  data={"rule_id", "run_id"}, link="/chain/<règle>", ref=<événement>, group="chain:<règle>")`. `ref` empêche un
  double envoi ; `group` limite l'e-mail à un par règle dans la fenêtre, quels que soient ses événements ; sans
  `group_key`, chaque événement a sa ligne dans la cloche. Cloche, navigateur et e-mail ouvrent `/chain/<règle>`
  (`/chain` sans règle) ; l'app ouvre l'écran `/chain/<règle>` (`chainNotifPath`) depuis le téléphone comme depuis
  son centre d'activité. Icône : éclair.
- **Toucher une notification dans l'app** (Activité et push du téléphone) : l'écran de son type s'il en a un
  (compte à reconnecter, commentaires, stockage, invitation, nouvelle connexion, vidéos à valider, Proto Cut,
  automatisation de Chain Maker) ; sinon `notifTarget` (`mobile/src/lib/web-route.ts`) : rien pour un type de
  publication (publiée, échec, À terminer dans TikTok, À publier à la main), qui garde sa publication ; puis la page
  de `data.link` si l'app a son écran ; puis l'écran Mot-clé pour *keyword_blocked* ; sinon sa vidéo ou sa
  publication.
- **API** : `GET|PATCH /api/cm/notifications/settings` (page Réglages → Notifications, web et app ; `?compte=` /
  `?account=` pour un compte), `GET /api/cm/notifications` (cloche, 50 dernières lignes, chacune avec `state` =
  `open` | `resolved` | `expired` et `closed_at` ; `unread` ne compte que les lignes ouvertes non lues que la
  personne veut voir), `PUT|DELETE /api/cm/web-push`, `GET|PUT /api/cm/mobile/push`. Le réglage par appareil
  (`prefs` de `PUT /api/cm/web-push` et `PUT /api/cm/mobile/push`, clés `legacy` du catalogue) reste lu et
  traduit en réglages de la personne, pour les apps déjà installées. Envoi direct :
  `cm_push.notify_person(db, user_id, "new_login", …)`.
- **Niveaux administrables** : `cm_notif_catalog.set_level_loader(fn)` permet à l'administration de la plateforme
  de changer le niveau d'un type ; la personne garde le dernier mot, sauf pour la cloche et l'e-mail de
  *reconnect* et de *new_login*.

## Connexion, sessions et appareils de confiance

- **Sessions web** : table `user_sessions` (identifiant, dates de création et de dernière activité, user-agent,
  IP hachée, méthode, mfa, appareil de confiance, révocation). Le jeton porte le `sid` ; **glissante 30 jours**
  d'inactivité (jeton renouvelé au-delà d'un jour, plafond 90 jours), révocable. Connexions simultanées
  illimitées. Une révocation faite par un autre worker s'applique en 30 s au plus. Changer ou réinitialiser le
  mot de passe coupe les autres navigateurs, téléphones et appareils de confiance. Les jetons d'avant sans `sid`
  restent valables jusqu'à leur expiration (pas de déconnexion générale au déploiement). L'app porte l'identifiant de
  son appareil (`did`) : retirer le téléphone invalide son jeton aussitôt.
- **« C'est mon appareil »** (14 jours, case cochée par défaut) : la double vérification n'est redemandée que toutes
  les deux semaines sur ce navigateur. Cookie `chapote_trusted` (httpOnly, `SameSite=Lax`, chemin `/api/auth`, sans
  domaine : cm seulement, jamais chapote.fr), jeton haché en base (`trusted_devices`), révocable. Une session
  « de confiance » n'est pas une session mfa : les zones superadmin (`/admin` de cm, chapote.fr et music,
  emails.chapote.fr) n'acceptent qu'une session mfa (liste blanche : jeton du téléphone, lien de l'app vers le
  navigateur ou ancien jeton sans `sid` refusés aussi) et demandent une re-vérification (`POST /api/auth/2fa/step-up`,
  sinon 403 `twofa_session_required`) : cm, chapote.fr (`app/src/components/StepUpHost.tsx`) et music
  (`music/src/components/StepUp.tsx`) l'ouvrent dans une fenêtre puis rejouent l'appel. Une session de confiance seule ne crée ni jeton de téléphone (`/cm/mobile/devices`,
  `/connect`), ni lien vers le navigateur (`/web-link`), ni nouveau second facteur (TOTP, clé d'accès, empreinte de
  l'app) pour un compte qui en a déjà un.
- **Alerte « Nouvelle connexion »** (`services/login_alerts.py`) quand l'appareil n'apparaît pas dans les sessions
  des 90 derniers jours : même cookie d'appareil `chapote_device` (httpOnly, 1 an, empreinte en base), ou même
  libellé ET même adresse ; jamais à l'inscription, ni depuis un appareil de confiance, ni pendant les 14 jours qui
  suivent la première session enregistrée d'un compte antérieur aux sessions (apprentissage). L'e-mail détaillé (appareil, date) part toujours ; la cloche, les téléphones (même pendant une visite
  du site) et les navigateurs passent par `cm_push.notify_person`, donc par les réglages de notifications (type
  *new_login* : cloche et e-mail impossibles à couper). Le lien mène au bloc « Appareils connectés » :
  `/reglages/securite#appareils` sur le site, `settings/security?bloc=appareils` dans l'app.
- **Connexion** : mot de passe, Google (One Tap), **clés d'accès** (Windows Hello, Touch ID : connexion sans mot de
  passe, ou seconde vérification), TOTP, codes de secours. Ajouter une première clé d'accès sur le site renvoie aussi
  des codes de secours. Les routes sont dans `cm_passkey.py`, `twofa.py`, `auth.py` ; `cm/nginx.conf` doit relayer
  chacune.
- **Réglages → Sécurité et connexion** (web `/reglages/securite`, app `settings/security`) : « Appareils
  connectés » (liste, déconnecter, tout fermer sauf celui-ci), vérification en deux étapes (clés d'accès,
  application d'authentification, codes de secours), appareils de confiance.
- **Web push et déconnexion** : un abonnement du navigateur est lié à sa session ; déconnecter cette session
  (Sécurité, « tous les autres », mot de passe) le supprime. Purge horaire (`cm_jobs.housekeeping`) des sessions et
  appareils de confiance terminés, de la cloche de plus de 30 jours et des réservations d'envoi.
- **Re-vérification** (web) : `cm/src/apps/espace/settings/StepUp.tsx` (`useStepUp().guard(fn)`) ouvre la fenêtre du second
  facteur sur un 403 `twofa_session_required`, puis rejoue l'appel ; l'administration s'en sert pour toutes ses
  lectures et écritures (une seule fenêtre même si plusieurs appels la demandent).

## Administration de la plateforme (superadmin)

Réservée au superadmin (`require_superadmin` : session mfa exigée en production ; sur une session « de confiance »,
la fenêtre de re-vérification s'ouvre puis l'appel est rejoué), accessible depuis l'avatar → « Administration »
(web `/admin`, `cm/src/apps/admin/`, drapeau `ADMIN_ENABLED` dans `cm/src/lib/features.ts`) :
- `/admin/notifications` : niveau de chaque type (critique / important / info), qui fixe ses réglages par défaut ;
  « Rétablir » revient au niveau du catalogue (`PUT|DELETE /api/cm/admin/notifications/{key}`, branché sur
  `cm_notif_catalog.set_level_loader` par `cm/apps/admin/admin/levels.py`).
- `/admin/legal` : versions des CGU, de la confidentialité et des CGV (page publique `/cgv`) ; un brouillon par
  document, publication numérotée et figée, date d'effet, résumé, e-mail à tous et / ou acceptation demandée
  (`cm/apps/admin/legal/service.py`). Les e-mails partent en arrière-plan (tâche planifiée de cm, 50 par minute, jamais deux
  fois) ; le bandeau d'acceptation (web `apps/espace/settings/LegalBanner.tsx`, app `apps/espace/settings/LegalBanner.tsx`) ne bloque
  rien. Lecture publique : `GET /api/cm/legal/{terms|privacy|sales}[?version=N]` ; `GET /api/cm/legal/pending`,
  `POST /api/cm/legal/accept`. Les routes d'administration des textes (`GET /api/cm/admin/legal`,
  `PUT|DELETE /api/cm/admin/legal/{kind}/draft`, `POST /api/cm/admin/legal/{kind}/publish`) acceptent aussi le jeton
  de service quand son compte est superadmin ou admin de cm (docs/CM_ROUTINES.md « Textes légaux (routine) »).
- `/admin/nouveautes` : journal « Quoi de neuf » (site, app ou les deux ; une date future le programme), lu sur
  `/quoi-de-neuf` (web, avec le point « N nouveautés » du menu de l'avatar) et `whats-new` (app, feuille « Moi »,
  `FEATURES.whatsNew`) : `GET /api/cm/changelog?platform=`, `/changelog/unseen`, `POST /changelog/seen`.
  Une nouveauté est un texte simple ou un article (`/quoi-de-neuf/<id>`, app `news/[id]`) : chapeau, couleur, couverture et
  blocs (titre, texte, étapes, encadré, média, bouton), avec un fichier par format (site, app) et par langue. `body`
  reste la version texte des blocs, lue par les apps qui ne les affichent pas. Fichiers sous `CM_MEDIA_DIR/changelog`,
  servis sans session par un nom impossible à deviner (`GET /api/cm/changelog/media/<nom>`). Tant qu'une nouveauté n'est
  pas lue, une fenêtre la propose ; fermée, elle revient au changement de page suivant. Brouillons par le jeton de
  service : docs/CM_ROUTINES.md « Nouveautés (routine) ».
- `/admin/user-stories` : carnet des fonctionnalités imaginées qu'on ne fait pas tout de suite (titre, récit
  « En tant que…, je veux…, afin de… », détails en Markdown, domaine, état idée → prévue → en cours → faite /
  abandonnée, priorité). Interne : rien n'est montré aux utilisateurs (`cm/apps/admin/user_stories/service.py`, table
  `cm_user_stories`). Depuis le 02/12/2026, c'est un tableau de **tickets** que la routine Claude fait avancer avec
  le jeton de service pendant le développement (compte du jeton superadmin ; routes `/api/cm/routine/user-stories/…`,
  docs/CM_ROUTINES.md « User stories (routine) ») :
  - **Historique** (`cm_user_story_events`) : chaque changement, par l'administration (auteur « human », nom de la
    personne) ou par la routine (auteur « service », affiché « Claude (jeton de service · <client>) », client
    `CM_SERVICE_CLIENT`), écrit par le service dans la même transaction : création, état, priorité, champ modifié
    (un événement par champ), commentaire, fichier ajouté ou retiré, suppression. Une story supprimée garde ses
    événements (`story_id` vidé, `story_ref` gardé) et un dernier « deleted » avec son titre.
    `GET /api/cm/admin/user-stories/history[?since=&story_id=&after_id=&before_id=&limit=]` : fil rendu le plus
    récent d'abord (panneau « Historique » de la page, rafraîchi en direct) ; avec `after_id`/`since`, les `limit`
    premiers après le curseur (page pleine = il en reste). Création avec un état ou une priorité autres que les
    défauts : un événement `status`/`priority` de plus (`old_value` vide).
  - **Commentaires** Markdown (`cm_user_story_comments`) : `POST /api/cm/admin/user-stories/{id}/comments {body}`.
  - **Fichiers** (`cm_user_story_media`) : images, SVG, PDF, source Mermaid, 10 Mo au plus, type vérifié par le
    contenu, rangés dans le volume privé `CM_MEDIA_DIR/user_stories/<story>/` (jamais servi par nginx, jamais sous
    UPLOAD_DIR ; supprimés avec la story, ou si le commit de l'envoi échoue ; réserve propre `CM_STORY_MEDIA_MAX_MB`,
    1024 Mo, à part des vidéos : 507 pleine, 503 disque presque plein) : `POST /api/cm/admin/user-stories/{id}/media` (multipart `file`, `caption?`,
    `comment_id?`), `GET|DELETE /api/cm/admin/user-stories/{id}/media/{media_id}` (superadmin seulement ; SVG en
    pièce jointe sous CSP `sandbox`, `nosniff` partout).
  - `GET /api/cm/admin/user-stories/{id}` : la story avec ses commentaires, fichiers et historique (frise du détail).
  - **Page web** (`cm/src/apps/admin/stories/Stories.tsx`, `StoryTicket.tsx`, règles sans React dans `cm/src/apps/admin/stories/stories-live.ts`) :
    vues tableau, liste et **Historique** (fil de toutes les stories, auteur et changement, lien vers la story ;
    bouton « Voir les changements plus anciens » par `before_id`) ; au-dessus du tableau, le dernier changement en
    une ligne. Suivi **en direct** : `history?after_id=<dernier − 20>` toutes les 5 s tant que l'onglet est visible (et
    dès qu'il le redevient), page après page tant qu'elles sont pleines, doublons écartés (le recouvrement rattrape un
    événement commité dans le désordre par deux écritures simultanées) ; un changement recharge le tableau et la story ouverte (le formulaire suit, sauf
    modifications non enregistrées). Détail d'une story : bloc « Suivi » sous le texte, frise du plus ancien au plus
    récent (changements, commentaires en Markdown, fichiers ; un fichier joint à un commentaire s'affiche dedans),
    puis la boîte de commentaire (Écrire/Aperçu, Ctrl+Entrée) et la zone de dépôt (glisser, choisir ou coller une
    capture ; légende par fichier ; envoyés avec le commentaire, `comment_id`, ou seuls). Les fichiers sont lus avec
    la session (`fetch` → adresse `blob:`), jamais par une adresse publique : images et SVG en aperçu `<img>` (un SVG
    n'est jamais ouvert dans un onglet, seulement téléchargé), PDF ouvert dans un onglet ou téléchargé, source
    Mermaid affichée en code (pas de bibliothèque Mermaid dans cm).

Routes `api/src/cm/apps/admin/admin/router.py` (superadmin) et `cm_admin_public.py`, modèles `models/cm_admin.py`, tests
`api/tests/cm/apps/admin/admin/test_cm_admin.py` et `api/tests/cm/apps/admin/user_stories/test_cm_user_stories_v2.py` (tickets). `/promo` n'en fait pas partie : c'est un outil personnel.

## Routines (claude-cloud) : voir docs/CM_ROUTINES.md

Couverture personnalisée : `PUT /posts/{id}/cover` (JPEG/PNG ≤ 8 Mo) ou image à côté de la vidéo dans le Drive ;
envoyée à Instagram en `cover_url` (lien signé `/api/cm/cover/…`), téléchargeable par la routine. Après une erreur
Instagram, cm cherche le Reel parmi les dernières publications (même légende) avant de conclure à l'échec.

## Prévisions (KPI prédictifs des publications, 04/12/2026)
- **Quoi** : pour chaque publication, vues, j'aime et abonnés du compte prévus à 24 h, 72 h et 7 jours, en fourchette
  (bas, médiane, haut), comparés au réel. Tables `cm_predictions` (une ligne par mesure et horizon, on ajoute sans
  jamais réécrire) et `cm_video_snapshots` (chiffres datés des vidéos récentes, gardés à chaque relevé des
  plateformes : `cm_service.upsert_video` → `cm_predictions.record_snapshot` ; purge horaire au-delà de 180 jours).
- **Qui écrit** : le jeton de service (routines claude-cloud, `scripts/predictions.py`) et l'assistant MCP (action
  `add_prediction`) seulement. Le site et l'appli les affichent en lecture seule (`POST /predictions` refuse une
  session : `403 read_only`). Contrat complet : docs/CM_ROUTINES.md §12.
- **Où on les voit** : Planning, vue Jour (ordinateur) et Agenda (téléphone), bouton « Prévisions » (éteint par défaut,
  retenu sur l'appareil comme le thème, `localStorage` `cm.planning.forecast`) : sous chaque publication, une carte par
  plateforme. **Lecture** (refonte du 04/12/2026, le tableau noir et blanc était illisible) : le **réel** est le gros
  chiffre coloré, **vert** mieux que prévu (au-dessus de la fourchette), **bleu** comme prévu (dedans), **rouge** moins
  bien (en dessous) ; la **prévision** est en **violet** (barre de la fourchette, trait du chiffre le plus probable,
  « prévu ≈ N ») ; un horizon pas encore atteint dit « dans 2 j » ; pastille de bilan en haut (vues au dernier horizon
  connu, sinon « Pas encore sortie » / « Chiffres à venir ») ; avant la sortie, une phrase (« On attend environ … ») ;
  j'aime et nouveaux abonnés en « réel / prévu » ; légende sous le bloc ; pied « Prévu le … d'après N vidéos du compte »
  (`apps/content/planning/PlanningForecast.tsx`, `forecast-logic.ts`). **Appli mobile** : même bouton « Prévisions » dans la vue du jour
  du Planning (et les résultats de recherche), retenu sur le téléphone (AsyncStorage, même clé), même carte, une ligne par
  horizon (`mobile/src/apps/content/planning/Forecast.tsx`). Règles communes au site et à l'app : `shared/cm-core/socle/forecast.ts`
  (types, tableau, verdict, ton, bilan, échelle des barres, temps restant, valeur du bouton).
  **Toutes les publications** en ont une (04/12/2026) : à venir, la prévision « pre » (routine de 20 h, publications
  ajoutées à la main et Proto Cut comprises) ; passées, une prévision « après coup » faite comme juste avant la sortie,
  **reconstituée** quand cm n'avait pas encore de relevés datés (vidéos d'avant avec leurs derniers chiffres, rien de la
  vidéo elle-même ; marquée au pied de la carte, hors score). Sur la carte d'une vidéo sortie : « Aujourd'hui : N vues
  (J+n) », le réel du moment. **Sans prévision**, la carte dit pourquoi (`missingReason`) : réseau non suivi (Threads,
  Facebook : pas de vues exploitables), calculée ce soir à 20 h, ou moins de 3 vidéos avant elle sur le compte.

## Commentaires et messages (page Commentaires)

- `cm_comments` : commentaires de toutes les vidéos (filtrés par la barre de comptes), statut new / replied / hidden /
  ignored / contacted ; recherche, tri, pages keyset. Onglets : À traiter, Mot-clé (ex. SHEET : une ligne par personne,
  réponse privée si possible, sinon message prêt à copier + lien profil / ig.me), Messages (Instagram, fenêtre 24 h).
- **Relevé des commentaires** (`cm/apps/community/inbox/service.py`, 02/12/2026 : 374 commentaires de ghost-hands, 34 de kiwi et
  quelques-uns sur YouTube manquaient, dont un « SHEET ») : chaque passage de la tâche planifiée (`sync_due`, 15 min ;
  5 min pour un compte visé par une règle de mot-clé Auto) relit les 15 vidéos des 30 derniers jours
  comme avant (**première page seulement**, 1 appel par vidéo, comme le webhook Instagram `ig_live.sync_comments`),
  **plus les vidéos « en retard »** quel que soit leur âge, relues entièrement : jamais relues entièrement et dont le
  nombre de commentaires de la plateforme (`cm_videos.comments`, relevé des chiffres) dépasse les commentaires gardés
  par cm pour ce média (sans ceux que cm a masqués : YouTube les retire de son nombre), ou relues entièrement mais dont
  ce nombre a changé depuis (`cm_videos.inbox_synced_count` / `inbox_synced_at`), même sans écart visible (un
  commentaire supprimé par son auteur peut en cacher un manquant). `GAP_VIDEOS_PER_PASS` (10) au plus par compte et
  par passage, le plus grand écart d'abord (les récentes en tête), le reste journalisé (« reportée(s) au passage
  suivant »). Erreurs (`_error_kind`) : limite de la plateforme (Instagram `rate_limited` = 4/17/32/613, 80001-80006,
  368 ; YouTube `quotaExceeded`…) → passage du compte arrêté aussitôt ; accès du compte → l'erreur remonte ; vidéo
  disparue (`no_access`, `commentsDisabled`, `videoNotFound`) → laissée jusqu'au prochain changement de son nombre ;
  toute autre erreur (passagère, 5xx, code inconnu) → retentée au passage suivant, laissée après `MAX_VIDEO_FAILURES`
  (3) passages en échec (`cm_videos.inbox_sync_failures`). Une vidéo n'est laissée ou comptée en échec que si le compte
  se lit au même passage (vidéos récentes lues, ou une autre vidéo lue) ; 2 échecs de suite arrêtent le passage : une
  panne de tout le compte ne note rien. Ce qui a été lu d'une vidéo avant une erreur est toujours gardé ; une vidéo
  récente en erreur n'empêche pas les vidéos en retard. **Pagination complète** (relecture entière seulement) :
  Instagram (`paging.next` / `after`, réponses par `/{comment-id}/replies` quand la liste incluse est tronquée),
  YouTube (`nextPageToken`, réponses au-delà des 5 incluses par `comments.list?parentId=` d'après `totalReplyCount`),
  Facebook (réponses par `/{comment-id}/comments` au-delà de 50), Threads (`/conversation`) ; plafonds par vidéo et par
  passage (1 000 commentaires, 200 réponses par commentaire) ; réponses d'un commentaire supprimé entre-temps : les
  réponses incluses sont gardées, le reste de la vidéo est lu. L'enregistrement (`upsert`) est idempotent et ne touche
  jamais `status` ni `agent_*` d'une ligne existante ; une nouvelle ligne arrive `new` / agent todo (la routine la
  voit). Un commentaire de plus de `FRESH_DAYS` (7 jours) retrouvé ainsi ne déclenche **ni réponse automatique par
  mot-clé** (`cm_keywords.scan` : moins de 7 jours, comme la réponse privée Instagram) **ni notification** (`cm_push` :
  même borne sur `published_at`) ; un commentaire publié il y a plus de 12 mois (`COMMENT_RETENTION`, durée de
  conservation de `cm_jobs`) n'est pas ajouté. **Relecture complète** : `POST /api/cm/inbox/sync?full=1` (personne ou
  jeton de service, 30 appels/h) relit entièrement les vidéos jamais relues de tous les comptes du périmètre (sauf
  celles à 0 commentaire ; YouTube : seulement celles où il en manque, quota), `FULL_VIDEOS_PER_CALL` (25) et 40 s au
  plus par appel → `{comments, videos, remaining, blocked, stopped, partial, errors}` (`remaining` : vidéos encore à
  relire des comptes lisibles ; `blocked` : celles des comptes en erreur d'accès, listés dans `errors` ; `stopped` :
  comptes arrêtés par la limite de la plateforme ; `partial` : comptes interrompus par la durée de l'appel) ; rappeler
  tant que `remaining` > 0. `POST /inbox/sync` (bouton « Relire ») relit les récentes et les vidéos en retard (40 s
  au plus pour celles-ci, tous comptes ; le reste à la tâche planifiée) ; l'échec d'un compte (rollback) n'arrête plus
  les autres ni ne fait de 500 (les comptes sont relus par leur id, `errors` : « plateforme:id » en échec). Tests
  `api/tests/cm/apps/community/inbox/test_cm_inbox_backfill.py`.
- « Lu » (statut `ignored`, affiché « Lu ») : bouton visible sur chaque carte à traiter ; c'est la seule façon de sortir
  un commentaire de « À traiter » sans y répondre, le compteur de l'onglet (`GET /inbox/unread`, `status = new`) ne
  baisse que comme ça. En lot : `POST /api/cm/inbox/comments/read` `{ids?, media?, before?}` sur le périmètre demandé
  (`org_id`, `group_id`, `account`, `scope`), seulement sur les comptes où la personne peut agir (« Peut publier » ou
  Admin sur le compte ; vue combinée : jugé dans l'espace du compte ; aucun : 403) ; `before` = heure du chargement de la
  liste (un commentaire relevé depuis, `created_at`, reste à traiter) ; une réponse en file pour la routine
  (`pending_action`) n'est jamais touchée. Rend `{count}`. Le front relit le compteur aussitôt (événement `cm-unread`).
- **Deux statuts de traitement** (Nathan, 02/12/2026) :
  - **Traité interface** = `status` (new / replied / hidden / ignored / contacted) : changé SEULEMENT par une personne
    (site ou app, cookie de session) ou par cm lui-même (règle de mot-clé qui envoie → `contacted` ; commentaire écrit
    par l'un de mes comptes → `ignored`). « À traiter », le compteur et « Lu » ne regardent que lui.
  - **Traité MCP** = `agent_processed_at` / `agent_processed_by` (client : `CM_SERVICE_CLIENT`, client MCP, ou `human`)
    / `agent_action` (flagged | replied | private_replied | hidden | skipped, la dernière) / `agent_note` : posé par
    toute action d'un client du jeton de service ou du MCP. Avec le jeton, `POST /comments/{id}/reply|private-reply|hide`
    font l'action sur la plateforme (ou la mettent en file pour la routine) **sans changer `status`** ; `/ignore` ne
    fait rien d'autre que `agent_action = skipped` ; `POST /inbox/comments/read` aussi (statut inchangé) ; des
    étiquettes posées par le jeton notent `flagged` si aucune action plus forte n'est déjà notée. « Traité » sans
    action : `POST /api/cm/inbox/comments/{id}/agent-done` `{action?: "skipped", note?}` (jeton ou cookie) et en lot
    `POST /api/cm/inbox/comments/agent-done` `{items: [{id, note?}]}` (≤ 200 ; ok | not_found | forbidden |
    own_comment). Chaque commentaire porte `agent: {processed_at, by, action, note} | null` ; filtre `agent=done|todo`
    (todo = `agent_processed_at` vide) sur `GET /inbox/comments`, `GET /inbox/videos` et `POST /inbox/comments/read`.
    Les actions faites par cookie gardent exactement leur comportement. `GET /config` → `features.agent_status`.
    Un `skipped` (ignore, agent-done) ou une étiquette n'écrase jamais une action plus forte déjà notée (replied,
    private_replied, hidden). Action du jeton mise en file pour la routine puis jamais faite (routine `ok=false`,
    étiquette « never », compte déplacé) : « Traité MCP » retiré, le commentaire revient dans `agent=todo`. « Remettre à
    traiter » (cookie) un commentaire masqué par un agent le rend de nouveau visible et note `skipped` par `human`.
    Une règle de mot-clé ne prend jamais un commentaire qu'un agent a masqué ou auquel il a répondu (`replied_at`,
    `agent_action`), même s'il est resté « new ». Migration : les commentaires déjà traités avant le changement (statut
    autre que « new ») sont notés « Traité MCP » (`by = migration`, action déduite du statut).
- Vues de « À traiter » (apps/community/inbox/InboxViews.tsx, choix gardé sur l'appareil) : **Fil** (+ « Tout marquer comme lu »),
  **Par vidéo** (`GET /api/cm/inbox/videos` : vidéos du périmètre ayant des commentaires à traiter, groupées par
  plateforme / compte / média, la plus récemment commentée d'abord, 50 au plus ; `media` = « plateforme:compte:média »,
  filtre de `GET /inbox/comments?media=` et du « Lu » en lot), **Un par un** (tri rapide : vidéo par vidéo dans le même
  ordre, les plus récents d'abord ; Répondre, « Lu → suivant », Passer ; clavier L ou →, S, R, ← ; glisser à gauche = lu,
  à droite = passer), **Trier** (étiquettes, seulement si la fonction est ouverte : voir ci-dessous).
- **Étiquettes des commentaires** (lot 1 ; contrat complet, règles et lots suivants : docs/CM_FLAGS.md ; routes pour les
  routines : docs/CM_ROUTINES.md §5 ter). Code : `cm/apps/community/flags/service.py` (règles), `cm/apps/community/flags/router.py` (inclus avant
  `cm_inbox` dans `main.py` : `POST /comments/{id}/{action}` capturerait sinon les chemins), tables `cm_flags`,
  `cm_comment_flags`, `cm_flag_settings` + `cm_comments.classified_at` / `classified_by` (migration `c1a0de5e5529`).
  - Un commentaire porte une ou plusieurs étiquettes, chacune avec une valeur facultative (« Vivaldi – Les Quatre
    Saisons » pour `demande_morceau`). Catalogue : étiquettes **système** (fournies par Chapote, lecture seule, posées
    par `ensure_system_flags`), du **tiroir** (tous mes comptes), ou pour des **comptes / groupes** (même portée que les
    mots-clés). Chaque étiquette a un mode de réponse `never` · `suggest` · `auto` ; celui d'un commentaire est le plus
    strict de ses étiquettes (`reply_mode`), et le serveur refuse à une routine de répondre en `never`
    (`409 reply_blocked_by_flag` ; une personne peut toujours répondre).
  - Qui pose : une personne (puces des cartes, menu « … » → « Étiquettes… », vue Trier) → pose confirmée ; une routine
    par le jeton de service → pose active tout de suite, en pointillés « à confirmer » (✓ confirmer, × retirer). Une
    routine qui invente une étiquette la **propose** (`POST /api/cm/flags`) : section « Proposées » de la page
    Étiquettes (Valider, Refuser). Une étiquette retirée par une personne n'est jamais reposée par une routine. Origine
    décidée par le serveur : Bearer = `source ai`, client `CM_SERVICE_CLIENT` ; cookie = `human`.
  - Jamais d'étiquette sur un commentaire écrit par l'un des comptes connectés du tiroir, toutes plateformes (`409
    own_comment`, champ `own`, exclu de « À classer ») ; un compte perso non connecté est un auteur comme un autre.
  - Filtre de la liste (gardé dans l'adresse, `?cetiq=`) : Toutes · À classer · À confirmer · une étiquette · sans
    étiquette (`GET /inbox/comments?flags=&no_flags=&unclassified=1&unconfirmed=1`, mêmes filtres pour « Tout marquer
    comme lu » et la vue Par vidéo). Chaque commentaire porte `flags`, `reply_mode`, `classified_at`, `own`.
  - Vue **Trier** (apps/community/inbox/InboxSort.tsx) : la file « À classer » (`unclassified=1` : pas classé, publié après la date
    « Classer à partir du »), du plus récent au plus ancien, toutes vidéos confondues, avec un compteur ; un commentaire
    à la fois avec sa vidéo et son fil. Touches **1-9** = les 9 premières étiquettes du compte (une étiquette avec
    valeur ouvre un champ, Entrée valide), **0** = « Rien à signaler », **Entrée** = classer et suivant, **S** = passer,
    **←** = précédent, **R** = répondre. Boutons et clavier seulement, pas de glissement. Lecture seule : consultable
    sans boutons. Liste vide : « Tout est classé ».
  - Page **`/commentaires/etiquettes`** (apps/community/flags/EtiquettesPage.tsx) : Système (lecture seule), Tous mes comptes, Comptes et
    groupes (création, modification, ordre, archivage) ; Proposées (Valider, Refuser) ; « Classer à partir du » par
    défaut et par compte (tout l'historique, ou une date : `PUT /api/cm/flags/settings`).
  - Droits : voir une étiquette = voir le commentaire ; poser, retirer, confirmer = « Peut publier » ou Admin sur le
    compte ; catalogue et réglages = administrateur du tiroir, site seulement (sauf la proposition par une routine).
    Pas de nouvelle case de partage au lot 1. Un périmètre combiné (`?scope=`) reste en lecture seule.
  - **Porte** : fonctionnalité « flags » du **propriétaire** du tiroir, réglée dans Administration → Utilisateurs
    (`cm/core/features.py` : exception de la personne, sinon réglage global, sinon équipe Chapote
    `cm_launch.is_staff`) ; jamais jugée sur la personne du jeton de service. Plus aucune variable du serveur. Fermée : `403 feature_off` sur les routes
    d'étiquettes, champs ajoutés aux commentaires présents mais vides, vue Trier et lien Étiquettes cachés
    (`GET /api/cm/config` → `features.flags`). Logique pure partagée : `shared/cm-core/socle/flags.ts` (`node shared/sync.mjs`).
    App mobile : rien au lot 1 (champ `flags` ignoré).
- Sources : Instagram officiel (`instagram_business_manage_comments` / `_messages`, demandées seulement si
  `INSTAGRAM_EXTRA_SCOPES` les liste, après la revue Meta) ; Instagram « routine » : la routine remonte les commentaires
  (`POST /routine/comments`) et exécute les réponses demandées dans cm (`GET /routine/actions`, `POST …/done`) ;
  YouTube : lecture si `YOUTUBE_COMMENTS_ENABLED` (après la vérification Google), réponse/masquage avec
  `youtube.force-ssl` (`YOUTUBE_EXTRA_SCOPES`) ; TikTok : pas d'API de commentaires.
- Réponses automatiques par mot-clé (onglet Mot-clé, `cm_keyword_rules` / `cm_keyword_sends`, cm/apps/community/keywords/service.py) :
  une règle par espace = des mots (mot entier, majuscules et accents ignorés : BETA trouve « bêta »), des variantes du
  message privé et de la réponse publique (une tirée au hasard, `{pseudo}` = la personne), les comptes Instagram et/ou
  groupes de comptes visés (toujours choisis, jamais « tous les comptes » : un « beta » sous la vidéo d'un autre compte ne
  déclenche rien ; un groupe est relu à chaque envoi, ses nouveaux comptes sont visés) et « Auto ».
  Accès partagé (groupes, comptes) : la personne voit les mots-clés qui visent ses comptes ou groupes (cibles et
  historique limités à ce qui lui est partagé) ; elle ne les modifie qu'avec la permission « Peut modifier les
  mots-clés » du partage (`cm_group_shares.keywords`, case sous le niveau dans Partage ; incluse en Admin, jamais en
  Lecture seule ; `cm_access.can_keywords`), et seulement si la règle ne vise que des comptes où elle l'a.
  `GET /api/cm/inbox/keyword-targets` : comptes et groupes qu'elle peut viser. Auto : envoyé dès l'arrivée du commentaire (webhook Instagram `comments` →
  `ig_live.sync_comments` → `cm_keywords.auto_due`), et par la tâche planifiée chaque minute en repli (comptes visés
  relus toutes les 5 min) ; une fois par personne et par règle (index unique, réservé avant l'envoi), commentaires de
  moins de 7 jours ; un envoi refusé est noté (historique) et pas retenté. Premier contact (la personne n'a jamais
  écrit au compte, lu par `GET /{ig}/conversations?user_id=` avant l'envoi) : le message arrive dans ses « demandes de
  messages » → réponse publique tirée de `public_replies_new` (si la règle en a) ; noté `first_contact` dans l'historique. Routes : `GET|POST /api/cm/inbox/keyword-rules`,
  `PATCH|DELETE …/{id}`, `GET …/{id}/sends`, `GET …/{id}/preview`, `GET /api/cm/inbox/keyword?rule_id=`.
  Depuis le 02/12/2026 (migration `c1a0de5e5532`) :
  - `match` : `word` (défaut, ci-dessus) ou `exact` : le commentaire, sans @mentions, émojis, ponctuation ni formules
    de politesse (please, pls, plz, svp, stp, por favor, bitte, thanks ; casse et accents ignorés), EST l'un des mots
    (« SHEET », « Sheet please », « @compte SHEET » ; jamais « what is this sheet music there are no bar lines »).
    Depuis le 03/12/2026 : formules de politesse des langues courantes (`POLITE` : por favor, per favore, пожалуйста,
    お願いします, 주세요, 请…) et mots d'une demande (`FILLER` : verbes et tournures de demande, pronoms, articles,
    instruments ; jamais « have », « got », « like » : « I have the sheet » ne correspond pas) ignorés aussi ; écritures
    sans espaces (chinois, japonais, coréen, thaï) : formules retirées dans le mot (« 楽譜をください ») ; le
    commentaire peut enchaîner plusieurs mots de la règle (« sheet pdf »), jamais séparés par un mot de la demande
    (« nota per nota » = note pour note : non) ; 200 caractères au plus une fois réduit.
    Garde-fous (revue du 03/12/2026) : un merci n'est pas une demande (merci AVANT le mot : « thanks for the sheet »,
    « merci pour la partition », « 谢谢乐谱 » ; merci japonais ou coréen : « 악보 감사합니다 ») sauf avec « s'il te
    plaît » ou un verbe de demande ; mot ambigu (`AMBIGUOUS` : notes, nota, hoja, tab…) seulement seul ou avec une
    formule, un verbe ou un instrument (« Notes? », « notas por favor », « Noten für Klavier » ; pas « les notes »,
    « notes 🔥 ») ; article + émoji de réaction seuls, non (« the sheet 🔥 ») ; « kann », « hast », « tiene », « 有 »
    seulement en tête (`START_ONLY`) ; pas « where », « free », « this », « my », « easy », « pf ». Lettres répétées
    (« sheeeet », « notesss »), turc sans point (« NOTASI »), ä → ae (« Notenblaetter »), article arabe collé
    (« النوته », « بالنوتة ») reconnus.
    Filtre SQL d'une règle exacte (`sql_prefilter_exact`) : expression régulière `~*` sur les mots et toutes leurs formes
    (réduites : « 求谱 » → « 谱 »), chaque lettre répétable, σ = ς final. 80 mots par règle (10 avant).
  - `flags` : clés d'étiquettes (système ou du tiroir) qui déclenchent aussi la règle : mots OU étiquette posée ;
    `words` peut alors être vide (au moins l'un des deux).
  - Références dans les messages (`{url_music}`… : voir « Références ») : à l'enregistrement, chaque `{clé}` doit être
    `pseudo` ou une référence du tiroir (`400 {code: "unknown_reference", key}`) ; à l'envoi, une variante dont une
    référence n'a pas de valeur pour la publication du commentaire n'est pas utilisable ; aucune variante utilisable →
    rien n'est envoyé ni noté (la règle enverra dès que la valeur sera posée, dans les 7 jours). Un message rendu de
    plus de 1 000 caractères (privé) ou 300 (public) n'est pas utilisable non plus.
  - `per_post` : une fois par personne ET par publication (`cm_keyword_sends.scope_key` = id du média). Changé sur
    une règle existante, les envois déjà faits comptent dans la nouvelle portée (repassée à « une fois par personne » :
    tout envoi passé compte ; passée à « par publication » : un ancien envoi compte pour le média de son commentaire).
  - Envoi automatique : seulement si cm peut envoyer le message privé lui-même (permission « messages »), ou si une
    routine remonte les commentaires du compte (compte « routine », Instagram officiel sans la lecture des
    commentaires) ; sinon rien n'est tenté et la personne reste dans la liste à contacter à la main.
  - Garde `never` : un commentaire dont les étiquettes disent « personne ne répond » n'est jamais envoyé ; une réponse
    de règle déjà en file (`via: "rule:<id>"`) est annulée si une étiquette `never` arrive (envoi noté
    `reply_blocked_by_flag`).
  - Capacités : comme `inbox.act` (`effective_caps`) : un Instagram officiel sans la permission « messages » confie la
    réponse privée à la routine (en file) au lieu de ne rien tenter.
  - `GET …/{id}/preview` → `{will_send: [commentaire + message rendu], skipped: [commentaire + reason :
    missing_reference:<clé> | reply_never | already_sent]}` : ce que la règle enverrait maintenant (rien n'est envoyé).
  - `GET /inbox/keyword?rule_id=` : chaque personne porte `message` (rendu par le serveur, pseudo sans @) et
    `missing_refs`.
  - `GET /inbox/comments` : chaque commentaire porte `keyword: {rule_id, state} | null` (state : `will_send` (règle
    Auto) | `manual` (règle sans Auto) | `missing_reference:<clé>` | `reply_never` | `already_sent` | `queued` | `sent`
    | `failed:<erreur>`) et `video_refs: {clé: valeur}`.
- **Références des publications** (`cm_ref_keys`, `cm_ref_values`, cm/apps/community/references/service.py, cm/apps/community/references/router.py) :
  une clé par tiroir (`url_music`, `[a-z][a-z0-9_]{1,39}`, jamais `pseudo`, immuable ; `kind` url | text) et une valeur
  par publication cm (une version d'essai hérite de sa publication principale) ou par média en ligne sans publication
  cm (anciens Reels : plateforme, compte, id du média). Un commentaire retrouve sa valeur par son média
  (`CmTarget.external_id`, sinon `CmVideo.target_id`). Routes : `GET|POST /api/cm/references`, `PATCH|DELETE
  /references/{id}` (propriétaire du tiroir ; 409 `reference_in_use` tant qu'un mot-clé la cite ; un commentaire ne lit
  que les clés de son tiroir), `PUT /references/values` (lot ≤ 500 :
  `post_id` | `ref` | `{account, media_id}`), `GET /references/missing?key=&ref_prefix=&status=` ; posts :
  `references` dans `POST /posts`, `PATCH /posts/{id}` (fusion, null efface) et la sortie des posts.
  `GET /config` → `features.references`. Contrat pour les routines : docs/CM_ROUTINES.md §3 bis.
- Routine (claude-cloud) : messages privés par id de la personne et commentaire d'appel, Instagram seulement, par la
  connexion officielle du compte (`GET /inbox/dm/lookup` : conversation, fenêtre de 24 h, `follows` ;
  `POST /inbox/dm/send` : texte ou pièce jointe image / PDF par lien ; `POST /inbox/media/comment` : commentaire du
  compte sous son Reel, épinglé si Instagram l'accepte, enregistré comme écrit par le compte) ; `author_id` sur chaque
  commentaire ; `POST /inbox/conversations/{id}/send` accepte aussi `attachment` ; sonde `features.dm_routine` de
  `GET /config`. Contrat : docs/CM_ROUTINES.md §5 quater.
- Bilans des routines (02/12/2026, migration `c1a0de5e5534`) : `cm_videos.reach`, `avg_watch_ms`
  (`ig_reels_avg_watch_time`), `interactions` (`total_interactions`) relevés pour les Reels (requête Instagram à part,
  coupée 24 h pour un compte après 20 refus du chiffre lui-même, jamais pour une limite ou une panne ; temps regardé
  pour les Reels seulement) et rendus par `GET /videos` (+ `ref` du post, filtre `external_id=`) et la fiche (+ `ref`) ;
  `GET /accounts/instagram/{id}/audience` (`online_followers`, fuseau du Pacifique, gardé 24 h) ;
  `GET /accounts/instagram/{id}/copyright?days=|media_id=` (`copyright_check_information` : son coupé, vidéo bloquée ;
  appel séparé du relevé, liste relue sans le champ s'il est refusé, refus partout retenu 24 h par compte, gardé
  10 min, 6 lectures chez Instagram par compte et par 10 min au plus) ; sondes `features.stats_v2` et
  `features.copyright_check`. Contrat : docs/CM_ROUTINES.md §11.
- Sans permission : message « permission en attente » (403 `permission_pending`), jamais d'échec silencieux.
- Qui a aimé un commentaire : aucune API ne le donne. Relecture auto toutes les 15 min ; commentaires supprimés à la
  déconnexion et après 12 mois ; messages privés jamais stockés.

## Widgets de l'écran d'accueil (app Android et iPhone)

Cinq widgets, faits avec `expo-widgets` (Expo SDK 58 ; SwiftUI sur iPhone, Glance sur Android) : un changement de
leur liste, de leur taille ou de leur dessin demande une nouvelle build, jamais une mise à jour OTA (la version de
l'app change pour qu'une OTA ne touche pas une build qui ne les a pas).

| widget | montre | ouvre |
|---|---|---|
| Prochaines publications | les 3 prochaines (heure, titre, compte), « + N autres », bouton « Programmer » | planning (bouton : nouvelle publication) |
| Commentaires | nombre à traiter, derniers reçus | Commentaires |
| Audience | abonnés, vues, j'aime, évolution depuis hier | Stats |
| Dernière vidéo | écart de ses vues avec la médiane des 10 vidéos d'avant du même compte au même âge (heure du dernier relevé, 168 h au plus) : mieux (≥ +20 %), moins bien (≤ −20 %), comme d'habitude ; il faut au moins 3 vidéos comparables | fiche de la vidéo |
| Nouvelle publication | raccourci | nouvelle publication |

Sur iPhone, l'écran verrouillé reçoit aussi la prochaine publication, les commentaires à traiter et le raccourci.

- **Données** : `GET /api/cm/widgets?org_id=&accounts=plateforme:id,…` (api/src/cm/apps/content/widgets/) : comptes du
  périmètre restreints à ceux demandés, totaux, 6 prochaines cibles programmées, commentaires « à traiter », échecs
  des 7 derniers jours, dernière vidéo et sa comparaison. Lecture de la base seulement : aucune plateforme appelée.
- **Comptes suivis** (Réglages → Widgets, gardés sur le téléphone) : tous les comptes de mon espace par défaut, ou un
  choix (comptes de plusieurs espaces possibles : une lecture par espace, réunies par l'app) ; chaque widget peut
  avoir son propre choix.
- **Actualisation** : l'app prépare les textes (traduits) et les envoie au widget, qui n'appelle jamais l'API : à
  l'ouverture, au passage en arrière-plan, depuis Réglages → Widgets, et par une tâche de fond `expo-background-task`
  (Android : 30 min au moins entre deux passages ; iPhone : quand le système le décide). Déconnexion : widgets vidés.
- **Limites** : Android ne donne pas la taille du widget à son dessin (une mise en page par widget) ; pas de réglage
  par widget dans l'interface du système (le choix se fait dans l'app, pour les deux plateformes).

## Brouillons automatiques (bibliothèque)

- Par dossier : **Bibliothèque → ☰ → Brouillons automatiques**. Analyse du rangement : Gemini 2.5 Flash
  (`GEMINI_API_KEY`) reçoit seulement les chemins et noms de fichiers (jamais les vidéos) + la liste des comptes et
  groupes, et choisit dans des listes fermées (`cm/apps/content/recipe/service.py`, jamais de regex venue de l'IA) ; sans clé ou
  en erreur : règles déterministes. L'admin vérifie sur 4 vidéos réelles, corrige, active.
- Recette (`cm_sources.recipe`) : comptes (groupe par défaut du dossier, ou sous-dossier de niveau N → compte/groupe),
  date/heure lues dans les noms (formats `2026-11-24 18h30`, `2026-11-24`, `24-11-2026 18h30`, `24-11-2026`,
  `20261124_1830`, fuseau Europe/Paris, heure par défaut), titre (fichier, dossier ou 1re ligne du .txt), légende
  (.txt à côté), couverture (image à côté : même nom, `couverture.jpg`, ou seule image du dossier → `cm_assets.cover_file_id`).
- À chaque relecture du dossier, chaque nouvelle vidéo (pas encore programmée, jamais proposée) devient un
  `cm_proposals` « open » (une fois par vidéo ; « Aussi pour les vidéos déjà là » = arriéré). Date passée → heure à choisir.
- Page **Brouillons** (`/brouillons`, menu de Content, toujours visible, pastille quand il y en a), section « Proposés
  depuis le Drive » : « Vérifier et programmer » ouvre le composeur pré-rempli (`/nouvelle?brouillon=<id>`) — mêmes
  règles qu'à la main, dont les choix TikTok ; programmer la vidéo marque le brouillon « used ». « Écarter » :
  plus jamais proposé. Rien ne part sans validation.

## Listes à grande échelle (recherche, tri, pages)

- Recherche et tri **toujours côté API** (jamais en mémoire dans le navigateur) : `q`, `sort`, `order=asc|desc`,
  `limit`, `cursor` sur `/videos`, `/assets`, `/posts` (+ `status`), `/accounts`, `/stats` (tableau par compte),
  `/people`. État dans l'URL de la page (`?q=&tri=&ordre=`).
- Pages « keyset » (`cm/core/paging.py`) : le curseur contient la dernière valeur triée + l'id ; pas d'OFFSET.
  NULL toujours en fin (COALESCE à constantes écrites en dur, mêmes expressions que les index de la migration
  `b5e1a7c9d0f2`). Ancien curseur `o:<offset>` encore lu.
- Index : pg_trgm (ILIKE « contient ») sur titres / noms / légendes / dossiers ; index d'expression par tri.
  Mesuré : 200 000 vidéos, chaque tri ~10 ms.
- Relevés des comptes en 3 requêtes (`_latest_stats_bulk`, DISTINCT ON) au lieu d'une par compte ;
  `/stats` additionné en SQL (GROUP BY).
- Interface : barre de filtres = Tous + épinglés + 3 derniers choix + « Choisir… » (sélecteur : recherche,
  onglets Groupes / Comptes, filtre par plateforme, étoiles ; popover sur ordinateur, feuille sur mobile,
  clavier). Le composeur utilise le même sélecteur en cases à cocher.

## Dev

`cd cm && npm install && npm run dev` (port 3003, proxy `/api` vers `localhost:8001`). Tests : `api/tests/test_cm*.py`, `cm`
`npm test` (logique pure : `*.test.ts`), app `npm test`. Comptes d'essai : `api/scripts/seed_test_accounts.py` (voir
`api/scripts/README.md`). Traductions : tout texte passé à `t('…')` a son anglais dans `src/lib/i18n/en/*.ts`
(`npm run i18n:check` dans `cm/` et `mobile/`).
