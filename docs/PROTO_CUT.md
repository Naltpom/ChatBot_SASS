# Proto Cut — une vidéo longue → des clips verticaux (prototype, sur invitation)

`cm.chapote.fr/clip-maker` (app Clip Maker), pour qui a l'app Clip (`app_clip`, sur invitation) ; l'API
(`/api/cm/admin/proto-cut`) suit les mêmes droits, réglages réservés aux admins de CM (voir « Accès et limites »).
`/admin/proto-cut[/<id>]` redirige vers `/clip-maker[/<id>]`, `?onglet=` gardé. Sert à faire des démos à
des créateurs avant de décider d'un vrai produit. Domaine isolé : `api/src/cm/apps/clip/` (API + traitement),
`cm/src/apps/clip/` (pages), aucune table à lui en base (il lit le planning de cm pour l'état de publication des clips),
aucun réglage dans `core/config.py`.

## Accès et limites

Code : `api/src/cm/apps/clip/router.py` (dépendances `clip_person`, `relay_person`, `admin_person`), `store.py` (propriétaires,
élagage, limites). L'adresse de l'API reste `/api/cm/admin/proto-cut/…`.

- **Trois niveaux, vérifiés par route** :
  - **Clip** (fonctionnalité `app_clip`, Administration → Utilisateurs) : toutes les routes, avec la session cm
    normale (garde de lancement `cm_launch.gate`, cookie), sans la re-vérification de l'administration. Sans Clip :
    403 `clip_off` sur chaque route, réglages compris, rien n'est écrit.
  - **Recherche et liens** (`clip_relay`, seulement avec Clip) : `GET /search`, `GET /trending`, `POST /probe`,
    `POST /jobs` avec `url` (avec ou sans `upload_id`), `POST /jobs/{id}/retry` d'un projet à lien dont le
    téléchargement n'est pas fini. Sans : 403 `clip_relay_off`, sans appel à yt-dlp, au relais du PC ni à l'API YouTube.
    L'import d'un fichier (`POST /uploads`, `PUT /uploads/{id}`, `POST /jobs {upload_id}`) n'en a pas besoin.
    Pour une personne qui n'est pas admin de CM, le lien de ces routes doit être en `https://` et son nom ne mener qu'à
    des adresses publiques (`services/safe_fetch.resolve_public_ip` : ni réseau local, ni bouclage, ni métadonnées du
    cloud) : sinon 422 « Lien refusé… », avant tout appel à yt-dlp ou au relais du PC. yt-dlp du serveur lit alors
    ses liens sans l'extracteur générique (`allowed_extractors: ["default", "-generic"]`, `source.LIMITED_EXTRACTORS`) :
    seuls les sites connus de yt-dlp, jamais une page quelconque ni le fichier vidéo direct d'un site inconnu, ce qui
    écarte une redirection 302 vers les métadonnées du cloud ou le réseau Docker. Risque restant : yt-dlp résout le
    nom à nouveau (changement de DNS entre le contrôle et la lecture) et un extracteur connu suit les redirections
    des pages de son site ; le relais du PC lit le lien avec son propre yt-dlp, sur le réseau du PC, sans ces
    garde-fous. Une reprise automatique d'un tel projet dont la fiche ou le téléchargement ne sont pas finis, alors
    que la personne n'a plus « recherche et liens », s'arrête en erreur avec la raison (avis « bloqué » à la personne)
    au lieu de relancer.
  - **Admin de CM** (`memberships.is_admin_db`, puis 2FA de l'administration) : `PUT /settings`,
    `POST /settings/test-key`, `POST /settings/test-pc`, `GET /costs` ; sinon 403 `admin_only`. Un admin de CM a
    toujours Clip et la recherche (l'app éteinte pour lui ne règle que son lanceur) et n'a aucune limite.
- **Projets et imports par personne** : chaque projet porte `owner_user_id` (posé à sa création), chaque import un
  fichier `owner`. Le projet ou l'import d'une autre personne répond 404 (« Projet introuvable. », « Import
  introuvable. ») exactement comme un id inexistant, sur toutes les routes `/jobs/{id}…` (fichiers, `proxy.mp4`,
  `thumb.jpg` compris) et `/uploads/{id}`. `GET /jobs` ne liste que les projets de la personne ; un admin y voit aussi
  les projets sans propriétaire, que personne d'autre ne voit. Un coût (`cost_ids`, `POST /suggestions {job_id}`) ne se
  rattache qu'à un projet et à des relevés de la même personne (un `job_id` inexistant ou d'une autre personne : coût
  relevé sans projet, sans erreur). Chacun garde ses projets les plus récents (10 pour un
  invité, `PROTO_CUT_KEEP_JOBS` pour un admin) : l'élagage ne touche jamais ceux d'une autre personne ni un projet en
  file ou en cours. Les projets lancés par une automatisation sont élagués à part (« Projets lancés par une
  automatisation »).
- **Planification** : la programmation automatique (`auto_schedule`) contrôle espace et comptes pour la personne de la
  requête comme `POST /posts`, et les publications sont créées en son nom ; Clip Maker n'ajoute aucun droit de publier.
  « Programmer » depuis l'écran passe par `POST /posts`.
- **Limites des invités** (personnes qui ne sont pas admins de CM), une seule série de valeurs réglée par un admin dans
  Réglages → « Limites des invités » (`PUT /settings`, appliquées dès la requête suivante) :

  | réglage | défaut | contrôlé par |
  |---|---|---|
  | `guest_projects_day` | 3 projets lancés par jour de Paris | `POST /jobs` |
  | `guest_active` | 1 projet en file ou en cours (rendu des clips validés dans l'éditeur compris, s'il a donné signe de vie depuis moins de 2 min) | `POST /jobs`, `POST /jobs/{id}/retry`, `POST /jobs/{id}/analyze`, `POST /jobs/{id}/clips`, `PATCH /jobs/{id}/clips/{cid}` qui refait le rendu, `POST /jobs/{id}/finalize`, `POST /jobs/{id}/clips/{cid}/validate` |
  | `guest_minutes_day` | 120 min de vidéo source par jour | `POST /jobs` pour un fichier importé (durée lue par ffprobe) ; sinon fiche relue par le serveur, puis téléchargement |
  | `guest_minutes_video` | 60 min au plus par vidéo | idem |
  | `guest_claude_day` | 20 appels de Claude à la demande par jour | `POST /suggestions`, `POST /jobs/{id}/clips/{cid}/montage`, `POST /jobs/{id}/analyze`, `POST /jobs/{id}/derush` quand il demande Claude (faux départs ou hors sujet, réponse pas encore gardée), et deux appels par clip passé « à rendre » par `finalize` ou `validate` d'un projet aux réglages choisis par l'IA (relecture, puis seconde relecture possible après une correction) ; avec une clé |
  | `guest_keep` | 10 projets gardés | création d'un projet |

  Refus : HTTP 429, `detail = {code: "clip_quota", message, limit, retry_at}` ; `message` dit la limite et quand elle
  se libère (« Limite du jour atteinte : 3 projets par jour. De nouveau possible demain. ») ; `limit` est la clé
  (`projects_day`, `active`, `minutes_day`, `minutes_video`, `claude_day`, `uploads`) ; `retry_at` = minuit suivant à Paris en
  ISO avec fuseau, `null` quand la libération dépend de la fin d'un projet. Rien n'est appelé ni créé quand c'est
  refusé. La durée envoyée par le client dans `source` n'est jamais reprise pour un invité : la fiche est relue par
  le serveur (yt-dlp ou relais du PC) à l'étape « source », et yt-dlp du serveur refuse avant tout octet une vidéo
  plus longue que ce qui reste à la personne (minutes par vidéo, minutes du jour) ou que `max_source_min` (aussi
  pour les admins). Une vidéo qui dépasse à la fiche ou au téléchargement : projet « bloqué » avec la même raison,
  avant la transcription ; ses minutes ne comptent pas. Les minutes sont comptées sur le jour du contrôle (un projet
  relancé un autre jour compte ce jour-là). Un appel de Claude raté ne compte pas, ni un dérush qui reprend une
  réponse gardée.
  **Imports** : un invité a au plus 2 imports pas finis à la fois (`POST /uploads` → 429 `clip_quota`,
  `limit: "uploads"`, `retry_at: null`) ; un import fini ne compte plus. À chaque `POST /uploads` (sous le même
  verrou), tout import, fini ou non, sans morceau reçu depuis plus d'un jour est effacé, sauf s'il sert à un projet
  qui ne l'a pas encore pris. `PUT /uploads/{id}` refuse un morceau qui dépasserait la taille annoncée (413, rien
  n'est écrit).
  Relevé : `PROTO_CUT_DIR/usage.jsonl` (projets lancés, minutes, appels, par personne et par jour), gardé deux jours,
  indépendant des projets : effacer un projet ne rend rien. Contrôle et écriture du relevé sous un seul verrou de
  fichier, sans attente réseau au milieu : deux lancements simultanés (deux workers ou deux requêtes d'un même worker)
  ne passent pas tous les deux.
- **Coûts** : chaque appel de Claude est relevé avec sa personne (`user_id` : celle de la requête, sinon le
  propriétaire du projet). Le montant n'est rendu qu'aux admins : pour un invité, `cost` des réponses ne contient que
  `id`, et `GET /jobs/{id}` n'a ni `costs` ni `usage`.

### Contrat pour le site et l'app

- `GET /api/cm/config` : `apps.clip` (Clip ouvert) et `features.clip_relay` (recherche et liens).
- `GET /settings` (toute personne qui a Clip) ajoute :
  - `access: {admin, relay}` : `admin` = onglet Réglages et Dépenses IA ; `relay` = recherche, filtres, tendances et
    champ de lien ;
  - `quota` : `null` pour un admin ; sinon `{limits: {projects_day, active, minutes_day, minutes_video, claude_day,
    keep}, used: {projects, minutes, claude, active}, left: {projects, minutes, claude, active}, resets_at}` (minutes
    en minutes, `resets_at` = minuit suivant à Paris, ISO avec fuseau). L'écran Nouveau affiche ce qui reste
    (« 2 projets, 75 min ») et se relit après chaque lancement.
  Pour un invité, les réglages ne contiennent que les valeurs par défaut du lancement (`clips`, `min_sec`, `max_sec`,
  `style`, `layout`, `language`, `whisper_model`, `whisper_models`, `review`, `derush`, `montage_auto`,
  `instructions`, `sub_bottom`, `sub_side`, `hook_top`, `max_source_min`) : ni clé ni indice, ni modèles de Claude,
  ni relais du PC, ni limites `guest_*`. Le modèle de Claude d'un invité est toujours celui des réglages.
- `GET /status` : `{tools, ready}` pour un invité ; `disk` et `dir` en plus pour un admin.
- **Plan de cadrage gardé sur le clip** (`clip.frame_plan`, rendu par `GET /jobs/{id}` avec le clip) : le cadrage
  réellement rendu, pour montrer sur la vidéo d'origine ce que le clip garde.
  ```
  frame_plan = {
    "source": {"w": int, "h": int},           # taille de la source (rotation appliquée)
    "kind": "crop" | "whole" | "compose",
    "shots": [[t, x], ...],                   # "crop" seulement
    "fixed_size": true,                       # "compose" seulement, si le repli taille fixe a servi
    "kept": [[a, b], ...],                    # seulement avec des coupes actives
    "settings": {"start", "end", "layout", "crop_x", "target", "composition", "derush", "cuts"}
  }
  ```
  - `kind` : « crop » = recadrage 9:16 (Visage, Qui parle et son repli sur Visage, Cible, Fixe, Gauche, Centre,
    Droite) ; « whole » = vidéo entière sur fond flou (Flou, ou source verticale ou presque, largeur / hauteur < 0,75,
    quel que soit le cadrage hors calques) ; « compose » = calques (`clip.composition` : zones et suivi sont dans le
    clip).
  - `shots` : la liste passée telle quelle à `reframe.crop_filter`, plans en escalier : `t` en secondes depuis
    `start`, temps de la source (le plan `i` vaut de `t[i]` jusqu'au `t` suivant, le dernier jusqu'à la fin), `x` =
    centre du cadre en part de la largeur de la source ; cadre de la hauteur entière de la source, au rapport 9:16.
  - `fixed_size` : ffmpeg a refusé le zoompan d'un calque à taille suivie, le clip a été rendu avec `follow_size`
    faux sur tous les calques.
  - `kept` : passages gardés du dérush, ceux du rendu (`cut_timeline`, bords calés sur les images), secondes absolues
    de la source ; absent sans coupe active.
  - Ordre du rendu : recadrage sur la source, puis passages coupés retirés. Instant `t` du clip.mp4 → instant de la
    source : `cuts.to_source(t, kept)` avec `kept`, sinon `start + t`.
  - `settings` : les huit réglages de cadrage du clip au moment du rendu (avant le repli taille fixe), absents à
    `null`. Le plan ne vaut pour le clip en cours que si ces huit valeurs sont égales aux siennes.
  - Retiré au début de tout nouveau rendu du clip (comme `speaker_plan`) : un rendu en erreur n'en a pas. Un clip
    rendu sans ce champ n'a pas de plan : l'éditeur retombe sur le cadre calculé d'après le clip.
- Erreurs à afficher telles quelles (`detail.message`) et à reconnaître par `detail.code` : `clip_off` (403),
  `clip_relay_off` (403), `admin_only` (403, réglages, essais et dépenses), `clip_quota` (429). Un autre 403 sur ces
  routes réservées = 2FA de l'administration.

## Chaîne

1. **Recherche** : YouTube via yt-dlp (sans clé d'API), triée par vues, filtre Creative Commons par défaut, durée et
   date ; ou un lien collé (YouTube, archive.org, Vimeo… ~1 800 sites) ; ou un fichier importé depuis le téléphone
   (morceaux de 9 Mo : le nginx de cm limite les requêtes à 10 Mo).
2. **Fiche** : vues, j'aime, licence, chapitres et courbe « moments les plus revus » (heatmap YouTube, pics repérés).
3. **Téléchargement** (1080p max) → **transcription Whisper** (faster-whisper, CPU, int8, mots horodatés ; modèle
   `base` par défaut, ~15× le temps réel sur 4 cœurs).
4. **Sélection** : Claude (clé Anthropic posée dans l'onglet Réglages, chiffrée par `ENCRYPTION_KEY`, jamais renvoyée ;
   Opus 5.5 par défaut, sorties structurées, transcription en cache pour les nouvelles sélections) choisit N clips
   (accroche, idée complète, pics d'audience) ; sans clé : fenêtres autour des pics. Chaque clip est recalé sur les phrases.
5. **Rendu** ffmpeg : recadrage 9:16 qui suit le visage (OpenCV, plans fixes comme un cadreur), fond flou, ou centre ;
   sous-titres mot à mot (ASS : Karaoké, Pop, Sobre, police Montserrat ExtraBold OFL incluse) ; accroche 3 s en haut.
6. **HyperFrames** (HeyGen, Apache-2.0) : `hyperframes.zip` par clip (vidéo sans texte + composition HTML/GSAP des
   sous-titres et de l'accroche), fabriqué à la première demande, pour retoucher puis `npx hyperframes render`.

Chaque projet tourne dans un **processus à part** (`python -m src.cm.apps.clip.worker`, `nice 10`), un seul à la fois
(verrou de fichier) ; « Relancer » reprend à l'étape ratée. Retouche d'un clip (bornes, accroche, style, cadrage) =
nouveau rendu de ce clip seul ; « Clip à la main » se choisit phrase par phrase dans la transcription.

## Éditeur avant rendu (« Je valide les moments avant le rendu », par défaut)

Après la sélection, le projet s'arrête « À valider » (notification « Moments à valider ») : rien n'est rendu. L'éditeur montre
une copie légère de la vidéo (`proxy.mp4`, 640 px, faite au téléchargement), la frise de toute la vidéo (courbe d'audience,
moments en bandes : étirer, déplacer, « Ajouter ici »), une frise de détail (±20 s, mots de la transcription, bornes calées sur
les mots), et un aperçu 9:16 dessiné en direct avec l'accroche, les sous-titres mot à mot et les zones des applis.
Cadrage par moment : visage (au rendu), cadre fixe (glisser le cadre), cible (toucher la personne : suivie au rendu par
`reframe.track_object`, voir « Suivi » plus bas), qui parle (au rendu, voir « Cadrage Qui parle »), fond flou. Enregistré tout seul (`PUT /jobs/{id}/draft`) ; « Créer les clips » (`POST /finalize`)
lance le rendu. Sur un projet fini, « Ajuster les moments » (`POST /review`) rouvre l'éditeur : seuls les moments changés
sont rendus à nouveau. « Programmer » sur un clip ouvre « Nouvelle publication » avec la vidéo, le titre et la légende.

## État de publication des clips

Chaque clip montre où il en est dans le planning de cm (`api/src/cm/apps/clip/publications.py`), calculé à chaque lecture
et jamais stocké dans `job.json` : une seule requête SQL pour tous les clips de tous les projets rendus
(`cm_posts` joint à `cm_targets`), aucune quand il n'y a aucun clip, publications de tous les espaces du propriétaire
du projet.

- **Champs** : toute route qui rend un projet (création, lecture, relance, nouvelle sélection, ajout, retouche,
  suppression d'un clip, brouillon, `finalize`, `validate`, `review`, `scheduled`) ajoute à chaque clip
  `publication: {state, published, scheduled, failed, removed, draft, manual, next_at, published_at, platforms}` :
  `state` ∈ `none` | `scheduled` | `published` | `failed` ; compteurs = nombres de cibles ; `next_at` et
  `published_at` en ISO UTC terminé par `Z` ou `null` ; `platforms` = plateformes des cibles en ligne, en attente ou
  en échec, sans doublon, triées. Jamais de titre, de compte, d'espace, d'id de publication ni de lien.
  `GET /jobs` ajoute à chaque projet `publications: {published, scheduled, failed, none}` : nombre de clips dans
  chaque état, quel que soit leur statut, sauf `none` qui ne compte que les clips créés (`status == "done"`).
- **Publications d'un clip** : celles de référence `proto-cut/<projet>/<clip>`, plus celle de `scheduled.post_id` si
  elle a été créée par la personne qui l'a notée (`scheduled.by`) et n'a pas de référence ou porte celle du clip.
  Seules comptent les publications créées par le propriétaire du projet (`owner_user_id`) : une autre personne qui
  recopie la référence ne change pas l'état du clip. Projet sans propriétaire : toutes.
  Écartées : publication qui n'est pas prête (`RECEIVING`, `CANCELLED`), version d'essai (`variant_of`), publication
  créée avant le clip (`created_at` du clip, voir plus bas).
- **Cibles** : `PUBLISHED`, ou `CANCELLED` avec `published_at` (retirée du planning mais toujours en ligne) → en ligne
  (`published`, `published_at` = la plus ancienne) ; `SCHEDULED`, `AWAITING_ROUTINE`, `ROUTINE_CLAIMED`,
  `DISPATCHING`, `PUBLISHING` → en attente (`scheduled`, `next_at` = la plus proche) ; `MANUAL`, `INBOX` → en attente
  à terminer à la main (`scheduled` et `manual`, sans `next_at`) ; `DRAFT` → brouillon (`draft`, sans effet sur
  l'état) ; `FAILED` → `failed` ; `CANCELLED` sans `published_at` → ignorée (`removed` si retirée par une personne).
- **État** : `published` s'il y a une cible en ligne, sinon `scheduled` s'il y en a une en attente, sinon `failed`
  s'il y en a une en échec, sinon `none`.
- **`created_at` d'un clip** (secondes epoch, écrit dans `job.json`) : posé à la création (sélection, clip à la main,
  nouveau moment de l'éditeur), jamais modifié. Les ids de clip se réutilisent (nouvelle sélection, clip supprimé puis
  ajouté) : une publication plus ancienne que le clip appartient à un clip précédent du même id. Un clip sans
  `created_at` accepte toutes ses publications.

## Emplacement des sous-titres

Réglages : bas des sous-titres, marges, haut de l'accroche, sur une image 9:16 avec les zones recouvertes par TikTok,
Reels et Shorts (approximations) ; réglable aussi par moment dans l'éditeur.

## Modèles et coûts

Un modèle par outil (Réglages) : **sélection des moments** (Opus 5.5 par défaut : lit toute la transcription), **idées
de consignes** (Haiku 5.5 par défaut : petite tâche), **montage par calques** (`model_montage`) et **réglages choisis par
l'IA, relecture et miniature** (`model_review`, Sonnet 5.5 par défaut : regardent des images) ; les **textes par
plateforme** passent par le modèle des idées (`model_suggest`) ; le **dérush** (faux départs, hors sujet) par le modèle
du montage (`model_montage`) ; le modèle de la sélection se change aussi au lancement d'un projet. Outils des coûts
(`costs.TOOLS`) : `selection`, `idees`, `montage`, `reglages`, `relecture`, `textes`, `miniature`, `derush` (« Dérush »).
Chaque appel est relevé (`costs.jsonl` : modèle, jetons d'entrée / sortie / cache, coût en $ aux prix publics) et rattaché à
son projet et à sa personne : coût par projet (page du projet, admins) et total par modèle, par outil, par jour, par
projet et par personne (Réglages → Dépenses IA, `GET /costs` → `users: [{user_id, name, email, usd, calls}]`, du plus
cher au moins cher).

## IA de A à Z : réglages choisis par l'IA et relecture

Option du projet `auto_settings: true` (`POST /jobs`, `POST /jobs/{id}/analyze`), envoyée par le choix « Clips + montage ».
Absente ou fausse : comportement inchangé (réglages envoyés respectés, aucune relecture).

- **Contrôles** : sans clé Anthropic → 422 « Ajoutez une clé Anthropic dans les réglages… » ; avec `montage: "simple"`
  → 422. Avec l'option, l'API force `montage: "ai"`, `clips: 0` (nombre choisi par l'IA), `min_sec: 15`, `max_sec: 90`
  (durée de chaque clip choisie par l'IA dans ces bornes) ; `style` et `layout` des options ne servent que de repli.
  La « Consigne pour Claude » (`instructions`) et la « Consigne de montage » (`montage_instructions`) priment.
- **Sélection** : chaque clip dit pourquoi il a sa durée (`duration_reason`).
- **Réglages** (outil de coût `reglages`, modèle `model_review`) : un appel pour tous les clips, avec ce qui est dit et
  3 images de la source prises dans chaque clip (`proxy.mp4`) ; Claude regarde ce qui est affiché (texte incrusté,
  sous-titres d'origine, score, chat, logos, jeu, visages) et décide par clip. Échec de l'appel : réglages par défaut,
  le projet continue. Ce qu'il a vu d'affiché est gardé dans `analysis.screen` et passé au montage avec le suivi décidé.
- **`clip.ai_settings`** : `{duration, style, sub_bottom, hook_top, framing, tracking, facecam}`, chacun `{value,
  reason}` (raison courte en français) ; un réglage illisible est absent (valeur par défaut). `style` ∈ `karaoke` |
  `pop` | `sobre` ; `sub_bottom` ∈ [0,19 ; 0,80] et `hook_top` ∈ [0,07 ; 0,30] (parts de la hauteur depuis le haut) ;
  `framing` ∈ `compose` (montage par calques) | `auto` | `center` | `left` | `right` | `blur` ; `tracking` booléen ;
  `duration` en secondes ; `facecam` = `{value, reason, boxes?}` (voir plus bas). Posés sur le clip : `style`,
  `sub_bottom`, `hook_top`, `layout` (= `framing`, sauf `compose` : `blur`, la vidéo entière sur fond flou, jusqu'à ce
  que le montage réussisse ; rien de l'image n'est coupé tant que les calques ne sont pas placés). Seuls les clips
  `compose` passent au montage par calques.
- **Facecam sur un écran** (`api/src/cm/apps/clip/framing.py`) : un recadrage garde une bande verticale de la source ;
  `auto` suit le plus grand visage, donc la facecam d'un jeu ou d'un logiciel filmé, et ce dont on parle à l'écran
  sort du cadre. Le signal est vrai si la détection voit une facecam **ou** si Claude le dit (champ `facecam` des
  réglages, booléen ; réponse sans ce champ lue sans erreur : détection seule ; détection des visages en échec :
  signal de Claude seul).
  - **Détection**, sans IA, sur les visages des 3 images déjà prises pour les réglages (`montage.faces`) : petit
    visage (boîte de `FACECAM_MAX_AREA` = 6 % de l'image au plus) dans un coin (centre à `CORNER_X` = 22 % au plus du
    bord gauche ou droit, et à `CORNER_Y` = 30 % au plus du bord haut ou bas), au même endroit (`SAME_PLACE` : centres
    à 5 % au plus en x et en y) sur au moins 2 images sur 3 ; aucun visage plus grand que 6 % sur aucune image. Refus
    si un autre visage stable (vu au même endroit sur autant d'images) est centré à plus de `OTHER_FACE_GAP` = 20 % de
    lui en x ou en y : les personnages d'un jeu bougent, les personnes d'un plan large non. Un visage stable plus près
    est dans la facecam (deux personnes, poster derrière la personne) : `boxes` ne garde que le visage repéré.
  - **`ai_settings.facecam`** : `{value, reason, boxes?}` ; `boxes` = boîtes `[x, y, w, h]` (parts de l'image) du
    visage repéré, seulement quand la détection l'a vu ; signal de Claude seul : `{value: true, reason}` ; sans
    facecam : `{value: false, reason}`.
  - **Limites** : un personnage de jeu immobile loin de la facecam (plus de `OTHER_FACE_GAP`) compte comme un visage
    stable et fait refuser la détection ; reste alors le signal de Claude seul. Une personne seule (ou un groupe
    serré, visages à moins de `OTHER_FACE_GAP` l'un de l'autre) à petit visage près d'un coin dans un plan large peut
    passer pour une facecam (faux positif) : le clip est monté par calques au lieu d'être recadré (un appel `montage`
    de plus). Un plan large avec plusieurs personnes éloignées est refusé.
  - **Garde-fou** : clip facecam avec un cadrage décidé `auto`, `center`, `left` ou `right` → `framing` =
    `{value: "compose", asked: <valeur de Claude>, reason: <raison du changement>}` ; `blur` et `compose` restent.
    Sans facecam, la décision de Claude est gardée.
  - **Montage raté** d'un clip décidé `compose` (et d'un clip sans décision d'un projet `auto_settings`) : cadrage sûr
    au lieu de garder le cadrage provisoire, jamais `auto`. Facecam : `layout` `compose` avec le modèle `facecam_haut`
    (tête en haut, jeu en bas ; tête placée sur `boxes`, ou à l'endroit par défaut du modèle, en haut à droite, sans
    boîtes ; deux personnes dans une même facecam : la tête suit la boîte repérée) ; sinon `blur`. Trace
    `clip.montage_fallback` = `{layout, template, error}` (`template` null pour `blur`, `error` coupé à 300 caractères) :
    elle dit ce qu'a fait le dernier passage automatique ; un montage réussi la retire, une modification dans l'éditeur
    non.
- **Relecture** (outil de coût `relecture`, modèle `model_review`) : après le rendu de chaque clip (projet complet, clips
  validés dans l'éditeur ; pas après une retouche à la main), 4 images du `clip.mp4` (sous-titres et accroche compris),
  ses réglages, ce qui y est dit (mots de la transcription gardés par les coupes, recalés sur le temps du clip, une
  ligne par tranche de 5 s, 4 000 caractères au plus), ce qui est affiché dans la source (`analysis.screen`) et le
  signal facecam : visage coupé, sous-titre sur un visage ou sur du texte affiché, élément important dans les zones des
  applis, bande ou zone vide, sujet perdu, sujet hors de l'image (ce dont on parle n'est sur aucune image alors que la
  source le montre). Un calque dont le suivi est perdu (qualité < 0,3, `layer.track_lost`) est toujours un problème.
  Problème → une correction au plus (réglages changés : style, `sub_bottom`, `hook_top`, cadrage, calques retirés ;
  calque au suivi perdu retiré, ou recadrage `auto` s'il était seul (cadrage sûr pour un clip facecam)), nouveau rendu
  de ce clip, seconde relecture ; jamais un deuxième nouveau rendu, même après une coupure (`ai_review.pending`
  pendant la correction).
  - **`topic_offscreen` sur un clip qui reste en recadrage** (`auto`, `center`, `left`, `right`) après la correction
    de Claude : la correction passe sur les calques du clip s'il en a et n'y est pas déjà (`layout` `compose`), sinon
    sur le cadrage sûr du montage raté ; sans appel de montage en plus. Un `layout` ou une `composition` que le clip a
    déjà est retiré de la correction : vide, elle ne lance aucun nouveau rendu (`fixed` faux).
    `changes.layout` note le nouveau cadrage, `changes.template` le modèle posé quand ses calques ne sont pas ceux du
    clip.
  - **Clip facecam** : un cadrage `auto`, `center`, `left` ou `right` proposé par Claude est ignoré ; le dernier calque
    retiré (suivi perdu, ou demandé par Claude dans `remove_layers`) donne le cadrage sûr au lieu de `auto` (aucune
    correction s'il est déjà celui du clip).
- **`clip.ai_review`** : `{ok, problems: [{kind, detail}], fixed, reviews, changes}` ; `kind` ∈ `face_cut` |
  `sub_on_face` | `sub_on_text` | `app_zone` | `empty_band` | `subject_lost` | `topic_offscreen` | `other` ; `fixed` =
  une correction a été rendue ; `reviews` = 1 ou 2 ; `changes` = réglages changés (`removed_layers` pour les calques
  retirés, `template` pour un modèle posé) ; `error` si la relecture n'a pas pu se faire. **« À revoir »** = `ok` faux
  (encore mauvais après la correction, aucune correction possible, ou relecture impossible). Un nouveau rendu du clip
  retire `ai_review`.

## Programmation automatique

Option du projet `auto_schedule` (`POST /jobs`, `POST /jobs/{id}/analyze`), envoyée par la case « Programmer
automatiquement » ; seulement avec `auto_settings` (sinon 422). Absente : aucune programmation. Code :
`api/src/cm/apps/clip/autoschedule.py` (contrôle, placement, création), `publish_kit.py` (textes, miniature).

- **Option** : `{org_id, accounts: [{platform, account_id}], per_day, from: "HH:MM", to: "HH:MM", tz, tiktok:
  {privacy_level, allow_comment, allow_duet, allow_stitch, is_aigc}}`. Gardée normalisée dans `job.options`, chaque
  compte avec son `label` (« TikTok studio.demo »). Refus 422 avec un message : aucun compte, compte d'un autre espace
  que `org_id`, plateforme autre que TikTok, YouTube, Instagram, Facebook, compte qui ne peut pas publier (à
  reconnecter), même compte deux fois, `per_day` hors de 1 à 24, heures pas au format HH:MM, plage de moins de 30 min
  (`to` après `from`, le même jour), fuseau IANA inconnu, `tiktok.privacy_level` absent avec un compte TikTok
  (`PUBLIC_TO_EVERYONE`, `MUTUAL_FOLLOW_FRIENDS`, `FOLLOWER_OF_CREATOR`, `SELF_ONLY`). Nouvelle sélection : une fiche qui
  envoie `auto_settings` envoie aussi la case (absente = décochée) ; sans `auto_settings`, l'option du projet est gardée.
- **Quand** : à la fin du rendu du projet, tous les clips d'un coup, meilleure note (`score`) d'abord ; avec « Je valide
  les moments avant le rendu », chaque clip dès qu'il est validé, rendu et relu. Seuls les clips relus et bons
  (`ai_review.ok` vrai) sont programmés ; les autres restent « à revoir » (programmables à la main). Un refus ne bloque
  ni les autres clips ni la fin du projet (« Terminé »).
- **Placement** (règle de « Programmer les clips » : `daySlots` et `planSeries` en mode « fill » de
  `shared/cm-core/apps/clip/jobs/clip.ts`, portés en Python) : `per_day` créneaux répartis dans la plage, dans le fuseau `tz` (3 par jour
  de 9 h à 21 h : 11 h 07, 15 h 07, 19 h 07) ; « déjà prévu » = les cibles de clips (référence `proto-cut/…`, tous
  projets, en attente ou en ligne) des comptes choisis, lues par `publications.clip_slots` ; les autres publications ne
  comptent pas ; un créneau est pris s'il y a une cible de clip à moins de la moitié de l'écart entre créneaux ; un jour
  est plein quand un des comptes y a `per_day` clips ; premier créneau à maintenant + 20 min au plus tôt.
- **Publication** : une par clip (`cm_post_create.create_video_post_detached`), référence `proto-cut/<projet>/<clip>`,
  une cible par compte, toutes à la même heure, textes de chaque réseau dans les options de sa cible ; YouTube public,
  pas pour enfants, langue de la vidéo ; couverture de la publication = `cover.jpg` (Instagram). Avec un compte TikTok,
  le fichier publié (pour tous les réseaux de la publication) est le clip suivi de la miniature pendant 0,2 s
  (`render.with_cover_end`) et `cover_timestamp_ms` désigne le milieu de ces 0,2 s. Publication active de même
  référence (relance, reprise, « Programmer les clips » fait avant) : aucune seconde publication, clip « déjà programmé ».
- **Textes** (`clip.texts`) : `{tiktok: {caption, hashtags}, youtube: {title, description, tags}, instagram: {caption},
  facebook: {description}}`, écrits par Claude dans la langue de la vidéo d'après ce qui est dit dans le clip, puis
  bornés : légende TikTok sans hashtag et 5 hashtags au plus (`#mot`), titre YouTube de 100 caractères au plus,
  description avec `#Shorts`, mots-clés sans `#` ; légende Instagram suivie de 10 hashtags au plus. Appel raté : titre,
  légende et hashtags de la sélection.
- **Miniature** (`clips/<cid>/cover.jpg`, 1080×1920 JPEG, `GET /jobs/{id}/clips/{cid}/cover.jpg` ; `clip.cover = {t,
  text, position}`, `t` en s dans le clip, `position` ∈ `top` | `middle` | `bottom`) : Claude regarde 6 images du
  `clip.mp4` avec les visages détectés et choisit l'image, un texte de 40 caractères au plus et sa place ; le serveur
  déplace le texte s'il recouvre un visage, puis compose l'image du clip sans sous-titres (même cadrage que le rendu)
  et le texte (Montserrat, blanc cerné de noir). Appel raté : l'image où les visages sont les plus grands et l'accroche.
  Un nouveau rendu du clip retire la miniature.
- **`clip.auto_schedule`** : `{state, reason, post_id, at}` ; `state` ∈ `scheduled` (publication créée, `at` = heure
  ISO UTC en `Z`) | `already` (publication active de même référence, `post_id` la sienne) | `review` (relecture pas
  bonne, `reason`) | `failed` (`reason` : limite de publications par 24 h, compte à reconnecter, vidéo refusée,
  stockage plein, référence encore prise par la publication d'un clip précédent du même numéro après une nouvelle
  sélection…). Un clip `scheduled` ou `already` n'est jamais repris ; `failed` est retenté à la relance du projet.
  `clip.scheduled` rempli comme « Programmer les clips » (`{post_id, at, accounts, by, saved_at, auto: true}`).

## Dérush des clips

Coupe dans chaque clip les silences, les hésitations, les faux départs et répétitions, et propose ce qui sort du sujet.
Par clip dans le studio, et au lancement d'un projet (même rythme pour chaque moment trouvé). La vidéo longue n'est
jamais coupée : transcription, courbe d'audience, chapitres et copie légère gardent leur base de temps. Code :
`api/src/cm/apps/clip/derush.py` (détection), `cuts.py` (table, coupes, ligne de temps du clip final), `render.py` (rendu).

- **Table des rythmes** (`cuts.RHYTHMS`, recopiée telle quelle dans `shared/cm-core`, mêmes clés) :

  | clé | `light` (Léger) | `normal` (Normal) | `nervous` (Nerveux) |
  |---|---|---|---|
  | `silence_min` : silence coupé à partir de (s) | 1.0 | 0.6 | 0.35 |
  | `breath` : respiration gardée à la place (s) | 0.30 | 0.20 | 0.10 |
  | `fillers` : euh / hum / bah | true | true | true |
  | `false_starts` : faux départs et répétitions (IA) | false | true | true |
  | `off_topic` : hors sujet proposé (IA, à valider) | false | false | true |
  | `keep_reactions` : rires et réactions gardés | true | true | false |

  `silence_min` de 0,3 à 2 s, `breath` de 0 à 0,5 s.
- **`clip.derush`** : `{rhythm, silence_min, breath, fillers, false_starts, off_topic, keep_reactions}` ; `rhythm` ∈
  `none` (aucune coupe appliquée ; seul champ) | `light` | `normal` | `nervous` | `custom`. Le serveur recalcule `rhythm` :
  valeurs d'une ligne de la table → son nom, sinon `custom` (« Personnalisé »). Les valeurs envoyées priment sur celles du
  rythme envoyé.
- **`clip.cuts`** : `[{start, end, kind, reason, active}]`, secondes de la source, triées, dans les bornes du clip ;
  `kind` ∈ `silence` | `filler` | `false_start` | `off_topic` ; `reason` en français (« Silence de 1,5 s »,
  « Hésitation : « euh » », « Répétition : « on va » », raison de Claude) ; seules les coupes `active` d'un clip dont le
  rythme n'est pas `none` sont appliquées. Durée finale = bornes moins la réunion des coupes actives
  (`cuts.final_duration`) : indice de durée et notes par réseau (`kpis.py`), relecture, miniature.
- **Détection** :
  - silence = trou d'au moins `silence_min` entre deux mots (ou entre un bord du clip et le mot le plus proche), coupé de
    `breath`/2 après le dernier mot à `breath`/2 avant le suivant ; niveau sonore mesuré par ffmpeg sur la plage (tranches
    de 50 ms) : avec `keep_reactions`, un trou dont au moins 20 % des tranches dépassent le seuil (20 dB sous le niveau
    médian des mots, borné à -55 / -35 dB) est gardé (rire, réaction) ; sans, tout trou au-delà du seuil est coupé
    (« Passage sans parole ») ;
  - hésitations : euh, heu, hum, hmm, mmh, uh, um, erm (lettres répétées comprises) ; « bah » et « ben » seulement avec
    une pause d'au moins 0,25 s avant et après, ou signalés par Claude ;
  - faux départs, répétitions et hors sujet : un appel à Claude (modèle `model_montage`) avec les mots numérotés et le
    sujet du clip, qui rend des plages de mots ; réponse gardée par plage (`derush_ai.json` du projet) et réutilisée pour
    toute plage contenue dedans (± 0,05 s) : changer le rythme, le seuil ou resserrer les bornes ne rappelle pas Claude.
    Sans clé : répétitions immédiates de 1 à 3 mots, la première occurrence coupée (« nous nous », « vous vous », « non
    non », « oui oui », « très très », « si si », « bye bye » gardés) ; hors sujet indisponible (`notice`). Échec de
    l'appel : même repli, `ai` = `error` ;
  - bords d'une coupe de mots : au moins 0,04 s gardées autour des mots gardés, au plus `breath`/2 de la pause d'origine
    de chaque côté ; une coupe `off_topic` arrive toujours inactive (jamais appliquée sans acceptation, donc jamais en
    rendu direct).
- **Calcul pour le studio** : `POST /jobs/{id}/derush` `{start, end, derush, cuts?, title?, hook?}` (le clip n'a pas
  besoin d'exister ; `cuts` = coupes actuelles, `title` et `hook` = sujet pour le hors sujet) → `{derush, cuts, duration,
  ai, notice, cost}` ; `duration` = durée finale ; `ai` ∈ `off` (aucun appel utile) | `cache` | `claude` | `local` (sans
  clé) | `error` ; `notice` = message à afficher ou `null` ; `cost` = `{id, usd, model}` d'un appel à Claude ou `null`.
  Une coupe recalculée reprend l'état `active` d'une coupe actuelle de même sorte qui recouvre au moins la moitié de la
  plus courte des deux (choix de la personne gardés dans les bornes). Refus 409 sans transcription, 422 hors des bornes
  d'un clip (3 s à 3 min) ou si le clip coupé durerait moins de 3 s. Rien n'est enregistré : le studio envoie `derush` et
  `cuts` avec le brouillon.
- **Enregistrement** (`PUT /draft`, `POST /finalize`, `POST /clips/{cid}/validate`, `PATCH /clips/{cid}`) : `derush` et
  `cuts` absents → ceux du serveur gardés (application sans dérush) ; `cuts: []` → effacées ; coupes hors des bornes
  ignorées, à cheval ramenées dans les bornes ; clip coupé de moins de 3 s → 422 « Après les coupes, le clip durerait
  moins de 3 secondes… ». `derush` et `cuts` sont des champs visuels : les changer sur un clip créé le remet « à valider »
  et refait son rendu à la validation.
- **Lancement** : option `derush` ∈ `none` | `light` | `normal` | `nervous` (`POST /jobs`, `POST /jobs/{id}/analyze`),
  défaut `settings.derush` (`none` par défaut, `PUT /settings`). Après la sélection et le montage, chaque moment reçoit
  `derush` et `cuts` (`pipeline.step_derush`, coût sous `derush`) ; un moment qui a déjà `derush` n'est pas repris, et la
  réponse gardée évite un second appel après une reprise. Coupes qui laisseraient moins de 3 s : gardées inactives.
- **Rendu** : cadrage (visage, cible, fixe, flou) et calques (`compose` : fenêtres `start`/`end`, effets, suivi) calculés
  sur le temps de la source comme sans dérush, puis passages gardés pris dans l'image et le son et mis bout à bout
  (`cuts.concat_graph` : `trim`/`atrim` puis `concat`), bords des coupes calés sur les images de la source (début arrondi à
  l'image suivante, fin à la précédente), fondu du son de 10 ms de chaque côté d'un raccord ; sous-titres et accroche posés
  ensuite sur le temps du clip final (mots recalés, mots coupés absents ; accroche de 0,15 à 3,2 s du clip final).
  Projet HyperFrames : même vidéo coupée, mots recalés, `clip.json` → `kept` (passages gardés, s de la source).
  Miniature : l'instant choisi dans le clip est ramené à celui de la source pour le cadrage. Sans coupe active (pas de
  `derush`, rythme `none`, coupes vides ou toutes inactives) : commande ffmpeg et sous-titres inchangés.

## Twitch : clips de la chaîne et streams récupérés

Code : `api/src/cm/apps/clip/twitch.py` (listes, sources des projets), `twitch_copies.py` (copies des streams,
récupération en arrière-plan, plafond, conservation), `twitch_router.py` (routes
`/twitch/*`, incluses par `router.py`). Connexion de la chaîne : socle (`docs/CM.md`, `services/twitch_service.py`,
`/api/cm/twitch/*`). Aucune URL de fichier n'est rendue : le lien temporaire d'un clip (Get Clips Download) est
demandé à l'étape « téléchargement » du projet, avec le jeton de la chaîne, et n'est gardé ni dans `job.json`, ni dans
un message, ni dans `log.txt`.

**Accès** : celui de l'import d'un fichier (`clip_person`, 403 `clip_off` sans Clip) ; les projets suivent les
limites des invités comme un fichier importé (429 `clip_quota`). Seulement les chaînes de la personne : celle d'une
autre répond 404 `twitch_not_found`, comme un id inexistant.

**Routes** (préfixe `/api/cm/admin/proto-cut`, erreurs `{code, message}` dans `detail`) :

- `GET /twitch/clips?account_id=&period=7d|30d|all&after=` (30d par défaut) → `{items: [{id, title, creator_name,
  views, duration, created_at, thumbnail_url, url, has_job, job_id}], cursor}` : clips faits par tout le monde, du
  plus vu au moins vu, 20 par page ; `cursor` (ou `null`) se renvoie en `after`. Pages gardées 2 min en mémoire.
- `GET /twitch/videos?account_id=&type=all|archive|highlight|upload&after=` → `{items: [{id, type, title, url,
  thumbnail_url, duration, created_at, view_count, expires_at, live, gone, has_job, copy: {state, bytes, keep_until,
  progress, note}}], cursor}`. `expires_at` : archive + 7 jours (+ 60 pour une chaîne `partner` ; Turbo et Prime non
  vus par l'API), `null` pour les temps forts et vidéos importées. `live` : archive du stream en cours (Get Streams),
  jamais copiée. `gone` : archive effacée par Twitch dont le serveur garde l'état (première page seulement).
  `copy.state` : `none`, `queued`, `downloading` (`progress` 0-1), `ready` (`bytes`, `keep_until`), `expired`
  (effacée par Twitch, pas de copie : bouton désactivé), `skipped_disk` ; `note` : raison d'un échec ou d'un
  effacement (plafond, conservation, place libre).
- `POST /twitch/clips/jobs {account_id, clip_ids: [1 à 10], …options de POST /jobs}` → `{items: [projet],
  refused}` : un projet par clip, source `twitch_clip`. 11 clips : 422 `twitch_too_many_clips` ; id invalide : 422
  `twitch_bad_clip` ; clip d'une autre chaîne : 404 `twitch_clip_not_found`. Une limite d'invité atteinte en route
  garde les projets créés : `refused: {count, code: "clip_quota", message, limit}` ; aucun créé : 429.
- `POST /twitch/videos/{video_id}/jobs {account_id, start, end, …options}` → projet d'un passage (secondes),
  source `twitch_vod`, titre « Stream du <jj/mm/aaaa> : <titre> (<début>–<fin>) ». Fin avant le début, passage
  plus long que `max_source_min` (la limite est dans le message) ou après la fin du stream : 422
  `twitch_bad_passage` ; stream effacé par Twitch sans copie : 409 `twitch_vod_expired`.
- `GET /twitch/storage` → `{max_bytes, keep_days, used_bytes, accounts: [{account_id, fetch, fetch_auto, copies,
  used_bytes}]}` (plafond et conservation : tout le serveur ; place : chaînes de la personne ; `fetch_auto` faux pour
  qui n'est pas admin de CM : l'interrupteur se règle mais ses streams ne sont pas copiés).
- `PUT /twitch/storage/{account_id} {fetch: bool}` → l'entrée de la chaîne. Éteindre garde les copies déjà faites.
- Autres erreurs : 409 `twitch_reconnect`, 429 `twitch_rate_limited`, 502 `twitch_unavailable`, 503
  `twitch_disabled`.

**Projet depuis un clip** : fichier paysage téléchargé (`safe_fetch.download` : https, adresses publiques, sans
redirection). Lien refusé (403, 404 : expiré) : un nouveau lien, une seule fois ; second refus : « Lien de
téléchargement Twitch expiré : relancez le projet. », que « Relancer » reprend. Projet en erreur avec `error_code` :
`twitch_forbidden` (la personne n'est ni la chaîne ni éditrice), `twitch_link_expired`, `twitch_reconnect`,
`twitch_not_found` (chaîne déconnectée), `twitch_no_file`, `twitch_file_error`, `twitch_rate_limited`,
`twitch_unavailable`, `twitch_disabled`. Un clip plus court que la durée minimale arrive à l'éditeur avec un seul
moment, le clip entier, sans sélection.

**Projet depuis un passage** : coupé dans la copie du serveur (ffmpeg, sans réencodage : début calé sur l'image clé
précédente) ; sans copie, ou si la coupe rate, yt-dlp du serveur ne télécharge que le passage (jamais par le relais
du PC).

**Copies des streams** (`twitch_copies.py`) : toutes les 15 min (après 2 min), chaque worker de l'API lance un
tour dans un processus détaché de priorité basse (`nice -n 10 python -m src.cm.apps.clip.twitch_copies`, sortie dans
`twitch/fetch.log`), sauf si un tour tient déjà le verrou `twitch/.fetch.lock` : un seul tour à la fois, tous
processus confondus, un téléchargement à la fois. Pour chaque chaîne connectée (pas à reconnecter) d'un **admin de
CM** (compte ouvert) dont l'interrupteur est allumé (par défaut), les 20 dernières archives terminées et pas encore
effacées par Twitch sont copiées par yt-dlp en 1080p au plus dans `twitch/<id de la chaîne dans cm>/<id de la
vidéo>.mp4`, de la plus ancienne à la plus récente ; état dans `twitch/<chaîne>/copies.json`. Les chaînes d'un invité
ne sont pas copiées (`fetch_auto: false` dans `GET /twitch/storage`) : il garde les clips et les passages. Un essai
est compté dès le départ du téléchargement (une coupure compte) ; trois essais : plus de nouvel essai. Durée du stream
inconnue : pas de copie (`skipped`, affiché `none` avec sa note). Un stream dont la taille estimée (3 Go par heure)
dépasse le plafond n'est pas copié. Taille du fichier bornée (`max_filesize` de yt-dlp) par la place sous le plafond
que laissent les copies lues par un projet, et par la place libre au-dessus du seuil. Place libre sous
`PROTO_CUT_TWITCH_MIN_FREE_GB` : `skipped_disk`, nouvel essai au tour suivant. Après chaque copie : copies plus
vieilles que `PROTO_CUT_TWITCH_KEEP_DAYS` effacées, puis les plus anciennes tant que `PROTO_CUT_TWITCH_MAX_GB` est
dépassé ; jamais une copie qu'un projet en file, en cours ou interrompu doit encore couper. Une copie effacée n'est
pas refaite. `copy.note` est un message fixe ; l'erreur de yt-dlp ne va que dans le journal. Stream refusé par Twitch
(réservé aux abonnés ?) : message propre à Twitch. Déconnexion d'une chaîne : ses copies et son interrupteur effacés
aussitôt (crochet `twitch_service.on_disconnect`), ses projets gardés ; chaîne supprimée autrement (purge du compte) :
dossier effacé au tour suivant. `PROTO_CUT_TWITCH_FETCH=0` arrête les tours.

## Projets lancés par une automatisation

Code : `api/src/cm/apps/clip/jobs.py`, partagé par `POST /jobs` (même réponse) et par les automatisations de Chain Maker.
`jobs.defaults()` donne les options d'un projet tirées des réglages ; `jobs.start(db, source, options, owner_user_id,
…, chain=…)` crée le projet de la personne donnée, pose ses repères de vues, le lance et envoie l'avis « lancé ».
- **Bloc `chain`** posé dans `job.json` : `{rule_id, run_id, org_id, ref}`, `ref` = référence de l'étape qui crée le
  projet (`chain/<règle>/<exécution>/<chemin>`, obligatoire). Le même `ref` chez la même personne rend le projet déjà
  créé, sans rien relancer ni notifier : une étape rejouée ne crée jamais un second projet (recherche et création
  sous un même verrou de fichier, `jobs/.chain.lock`). `jobs.find_by_ref(owner_user_id, ref)` fait la même recherche.
- **Empreinte** `jobs.subject_id(id)` : entier stable de 53 bits (blake2b de l'id texte) pour les sujets d'événements
  et les objets produits de Chain Maker, qui sont des entiers ; 53 bits restent exacts une fois lus en JavaScript.
- **Tiroir du projet** `jobs.org_id(job)` : `chain.org_id` (tiroir de la règle tel que l'API l'émet pour la personne
  de la règle : null ou -P), sinon `options.auto_schedule.org_id`, sinon aucun.
  Ces deux fonctions sont définies dans `notify.py` (événements des projets, « Notifications »), que `jobs.py` importe.
- **Élagage à part** : chaque personne garde ses `PROTO_CUT_KEEP_CHAIN_JOBS` (20) projets automatiques les plus
  récents ; ils ne comptent pas dans les `PROTO_CUT_KEEP_JOBS` (ou `guest_keep`) des projets faits à la main, et un
  projet automatique n'en élague jamais un fait à la main (ni l'inverse). Un projet en file ou en cours n'est jamais
  effacé.

## Reprise après un redémarrage

Un déploiement redémarre l'API et tue le processus d'un projet en cours. Chaque worker de l'API regarde toutes les minutes les
projets « en cours » sans signe de vie depuis 2 min et les relance à leur étape (étapes finies gardées ; une nouvelle
sélection déjà remise à zéro continue sans rappeler Claude) ; 3 reprises au plus, puis erreur. Projet d'un invité qui doit
encore lire son lien sur internet alors que la personne n'a plus « recherche et liens » : erreur avec la raison. L'import depuis le téléphone
patiente pendant la coupure (jusqu'à ~5 min) et reprend à l'octet reçu (`GET /uploads/{id}`).

## Notifications

Type « Clip Maker : projets » du catalogue (qui a l'app Clip, Réglages → Notifications) : projet lancé, bloqué (avec la raison),
repris après un redémarrage, clips prêts, clips programmés automatiquement (nombre, premier et dernier créneau),
programmation ratée (clips à revoir ou refusés, avec la raison) ; cloche, téléphone et navigateur de la personne qui a lancé le projet
(`api/src/cm/apps/clip/notify.py`) ; jamais à une autre personne. Lien `/clip-maker/<id>` (l'app l'ouvre sur `/clip/<id>`).

### Événements des projets

Projet à valider, clips prêts ou projet bloqué : un événement de cm_events (`services/cm_events.py`) écrit par
`notify._send` dans sa session et validé avant la notification (une notification ratée ne le perd pas, un événement
raté n'empêche pas la notification). Rien pour un projet lancé, repris ou programmé.
- Clés `clip.job.review`, `clip.job.done`, `clip.job.blocked` (version 1). Clé d'unicité = celle de la notification
  (`protocut:<id>:<événement>:<reprises>:<exécutions>`) : une seule ligne par passage, même relu ou renvoyé ; un
  nouveau passage (« Relancer », nouvelle sélection) en donne une nouvelle.
- Sujet `clip_job` = `subject_id(id)` (empreinte de 53 bits de l'id texte) : l'anti-boucle de Chain Maker le compare
  tel quel aux objets produits (`cm_chain_produced`, `("clip_job", subject_id)`) ; un projet sans propriétaire n'a
  ni notification ni événement.
- Tiroir : toujours celui d'une personne (`notify.drawer`), rangé comme les règles et les autres événements de cm :
  `org_id(job)` = -N → la personne N ; > 0 (équipe) → le propriétaire de son tiroir (`cm_access.org_drawer_owner`) ;
  aucun → la personne propriétaire du projet.
- `data` : `job_id`, `title`, `link` (`/clip-maker/<id>`), `count` (moments proposés pour `review`,
  clips rendus sinon) ; `clips` pour `done` (clips rendus : `{job_id, clip_id, title, score, duration}`) ; `error`
  pour `blocked` (raison, 500 caractères au plus).

## Lien + fichier

Sur la fiche d'une vidéo, « J'ai déjà le fichier de cette vidéo » : la vidéo téléchargée ailleurs sert de source, la fiche
YouTube (vues, courbe d'audience, idées) est gardée.

## App mobile

Clip Maker dans l'app « Chapote CM » : écran `/clip` (onglets Nouveau, Projets et, pour un admin de CM, Réglages,
choisis par `?onglet=`), page d'un projet `/clip/<id>` et studio, mêmes actions que le site, mêmes droits et limites
(`shared/cm-core/apps/clip/jobs/clip-access.ts`). Les notifications et les liens `/clip-maker[/<id>]` ou
`/admin/proto-cut[/<id>]` ouvrent ces écrans. Code : `mobile/src/app/clip/`, `mobile/src/apps/clip/` ; logique et types communs au site et à
l'app dans `shared/cm-core/clip*.ts`.

- **Accès** : `apps.clip` de `GET /api/cm/config` (fonctionnalité `app_clip`) ; sinon l'écran revient en
  arrière. Projets, import, médias et aperçu passent par la session normale de l'app, sans demande de code ni
  d'empreinte. Seules les routes réservées aux admins de CM (`PUT /settings`, `POST /settings/test-key`,
  `POST /settings/test-pc`, `GET /costs`) passent par la re-vérification de l'administration (`adminCall` : code ou
  biométrie, session vérifiée d'1 h) ; vérification annulée : message et « Réessayer ».
- **Écran Nouveau** : droits lus dans `access` de `GET /settings` (relu à chaque retour sur l'onglet). Import d'une
  vidéo du téléphone pour tous ; recherche, thèmes, tendances, filtres et lien avec « recherche et liens ». Pour un
  invité : ce qui reste aujourd'hui (`quotaLines`), « Lancer le découpage » désactivé quand une limite bloque
  (`canLaunch`, `sourceTooLong`), réglages relus après un refus `clip_quota` ; les refus `clip_quota` et
  `clip_relay_off` s'affichent tels que l'API les écrit. Montants en $ montrés seulement quand l'API les donne
  (`costUsd`).
- **Réglages** (admins de CM) : en plus de ceux du site, Dépenses IA par personne et « Limites des invités ». Pour une
  autre personne : « Réglages réservés aux admins de CM. ».
- **Rafraîchissement** : liste toutes les 3 s tant qu'un projet est en attente ou en cours, projet toutes les 2 s tant
  qu'il travaille ; seulement quand l'app est au premier plan.
- **Médias** (vignettes, posters, clips) : en-têtes de session (`authHeaders()`), jamais de jeton dans l'adresse ;
  sources recréées quand la session est renouvelée ou re-vérifiée.
- **Aperçu 9:16 du studio** : WebView réduite à une page embarquée (`<video>` caché qui lit `proxy.mp4`, `<canvas>`
  dessiné comme l'éditeur du site), sans script distant ni navigation. Le cookie `chapote_session` y est posé avec
  `Path=/api/cm/admin/proto-cut/jobs/<id>/; Secure; SameSite=Strict` et une durée au plus égale au reste de la session
  en cours, reposé à chaque nouvelle session (renouvelée, ou re-vérifiée chez un admin), effacé à la sortie du studio.
  Vidéo refusée (cookie expiré) : un appel à l'API renouvelle la session, le cookie est reposé et la vidéo rechargée.
  Sous-titres, accroche, zones des applis et poignées : couche native posée au-dessus. Sans le module WebView (web de
  démo) : aperçu simplifié et « Aperçu des calques indisponible sur cette version de l'app ».
- **Import d'une vidéo du téléphone** : même protocole par morceaux que le site, lus un à un dans le fichier (jamais la
  vidéo entière en mémoire) ; après une coupure, l'import reprend à l'octet reçu par le serveur.

## Données

Volume `proto_cut` monté sur `PROTO_CUT_DIR=/app/proto_cut` : `settings.json`, `jobs/<id>/` (source, transcript.json,
analysis.json, clips/<cid>/clip.mp4, poster.jpg, cover.jpg, hyperframes.zip, log.txt), `uploads/<id>/` (data, meta,
owner), `costs.jsonl`, `usage.jsonl` (limites des invités), `models/` (Whisper), `twitch/<chaîne>/` (copies des
streams Twitch et `copies.json`). Chaque admin garde ses 40 projets les plus
récents (`PROTO_CUT_KEEP_JOBS`), chaque invité `guest_keep`, plus 20 projets lancés par une automatisation
(`PROTO_CUT_KEEP_CHAIN_JOBS`). Autres variables : `PROTO_CUT_MAX_MIN` (90),
`PROTO_CUT_MAX_UPLOAD_MB` (2048), `PROTO_CUT_TWITCH_MAX_GB` (20), `PROTO_CUT_TWITCH_KEEP_DAYS` (7),
`PROTO_CUT_TWITCH_MIN_FREE_GB` (10), `PROTO_CUT_TWITCH_FETCH` (1). Interrupteurs de récupération des streams
éteints : `twitch_fetch_off` dans `settings.json`.

## YouTube depuis le serveur : relais par le PC

YouTube refuse souvent les IP de serveurs (« confirmez que vous n'êtes pas un robot »), pas une connexion de particulier.
**Relais par mon PC** (Réglages) : le serveur de voix du PC de Nathan (dépôt claude-cloud, `scripts/relais_video.py`, routes
`/relais/…` derrière son tunnel) télécharge avec yt-dlp, Proto Cut récupère le fichier puis le fait effacer. Adresse du PC +
jeton dédié (`python3 scripts/relais_video.py jeton` sur le PC), chiffré ici. Par défaut le PC ne sert que quand YouTube refuse
le serveur (fiche et téléchargement) ; « Toujours télécharger par le PC » le force. Sur le PC, une fois :
`.venv-qwen\Scripts\pip install -U "yt-dlp[default]" deno`, puis relancer le serveur de voix.

## Autres solutions

YouTube demande souvent aux IP de serveurs de « confirmer qu'on n'est pas un robot ». Réglages → Accès à YouTube :
cookies.txt d'un compte dédié et/ou proxy (chiffrés). Sinon : lien d'un autre site ou import du fichier.
Le téléchargement de vidéos de tiers ne sert qu'aux démos privées : licence affichée partout, rien n'est publié d'ici.

## Tests

`api/tests/cm/apps/clip/test_clip.py` (sans base ni réseau), `api/tests/cm/apps/clip/test_clip_access.py` (accès par personne, projets
séparés, limites, coûts par personne : vraie base, vraie session), `api/tests/cm/apps/clip/test_clip_publications.py` (état de publication :
règle sans base, routes sur une vraie base), `api/tests/cm/apps/clip/test_clip_ai_settings.py` et `api/tests/cm/apps/clip/test_clip_review.py`
(réglages choisis par l'IA et relecture, Claude simulé), `api/tests/cm/apps/clip/test_clip_framing.py` (facecam sur un écran :
détection, garde-fou, cadrage sûr, correction de `topic_offscreen`, sans base ni réseau),
`api/tests/cm/apps/clip/test_clip_autoschedule.py` (programmation automatique : placement, contrôle de l'option, publications
sur une vraie base, vraie vidéo, Claude simulé),
`api/tests/cm/apps/clip/test_clip_derush.py` (dérush : détection, route, brouillon, rendu ffmpeg, Claude simulé),
`api/tests/cm/apps/clip/test_clip_jobs.py` (démarrage d'un projet : options par défaut, bloc `chain`, projet retrouvé par la
référence de l'étape, empreinte, tiroir, élagage à part ; liste par `GET /jobs` sur une vraie base),
`api/tests/cm/apps/clip/test_clip_events.py` (événements des projets : une ligne par passage, tiroir, rien pour un projet
lancé, repris ou programmé, écrits même si la notification échoue ; vraie base),
`api/tests/cm/apps/clip/test_clip_speaker.py` (cadrage « Qui parle » : plan de coupe, activité de la bouche, repli, rendu ffmpeg),
`api/tests/cm/apps/clip/test_clip_render_plan.py` (plan de cadrage gardé sur le clip, ffmpeg simulé),
`api/tests/cm/apps/clip/test_clip_twitch.py` (Twitch : listes, projets, lien temporaire, copies, accès ; Twitch, yt-dlp et
ffmpeg simulés, une coupe par le vrai ffmpeg sautée sans lui) et `cm/src/clip/logic.test.ts`.

## Mise en page par calques (cadrage « compose », 02/12/2026)

Un moment peut être composé en calques au lieu d'un simple recadrage : `clip.layout = "compose"` + `clip.composition`
(format dans `api/src/cm/apps/clip/compose.py`) : un fond (flou, image, couleur) puis des zones de la vidéo (`src`) posées sur
l'image verticale (`dst`), dans l'ordre d'empilement ; formes carré / arrondi / rond, bordure, fenêtre d'affichage
(`start`/`end` depuis le début du moment) et effets d'entrée / sortie (net, fondu, glissé, rebond), zoom, taille suivie
et formes libres (ci-dessous). Sous-titres et accroche toujours au-dessus.

- **Modèles** : plein cadre, tête en haut / en bas, incrustation ronde, duo, fond flou au centre
  (`POST /jobs/{id}/clips/{cid}/template`, la tête placée sur le visage le plus grand du moment).
- **Suivi** : `POST /jobs/{id}/track` → `reframe.track_object(video, start, end, t0, box, fps=8)` sur la copie légère
  (images de 360 px décodées par ffmpeg, 8 par seconde, vers l'avant puis vers l'arrière depuis t0). Si la zone contient
  un visage (YuNet), le visage est détecté à chaque image et relié au précédent (place prévue, taille voisine) : la zone
  garde sa place et sa taille par rapport à lui ; sinon VitTrack (réseau siamois d'opencv_zoo : place, taille, score)
  contrôlé par le flot optique (Lucas-Kanade) et par la ressemblance avec l'élément du départ ; sans le modèle : flot
  optique + corrélation. Perdu plus d'1 s (disparu, sorti de l'image) : le suivi s'arrête de ce côté. Trajectoire lissée
  sans retard, trous bouchés, gardée dans l'image. Rend `{"points": [[t_abs, cx, cy, w, h], …], "window": [t1, t2] | None,
  "quality": 0-1, "method": "face"|"vit"|"flow"|"none"}` (centre et taille de la zone en parts de l'image ; la forme de
  la zone tracée est gardée, seule son échelle suit l'élément). Le calque n'apparaît que dans la fenêtre (rebond à
  l'entrée, fondu à la sortie) ; `montage.fill_tracks` laisse le calque fixe si `quality` < 0,3. ~0,05 s de calcul par
  seconde de vidéo pour un visage, ~0,1 s sinon (4 cœurs). Modèles dans `api/src/cm/apps/clip/models/` : YuNet
  (`face_detection_yunet_2023mar.onnx`, 227 Ko, MIT) et VitTrack (`object_tracking_vittrack_2023sep.onnx`, 698 Ko,
  Apache-2.0), d'opencv_zoo, licences à côté.
- **Ce qui bouge** : `reframe.detect_candidates(video, start, end, t=None, max_items=6)` → `[{"kind": "face"|"person"|"motion",
  "label": "Visage"|"Personne"|"Objet en mouvement" (+ « (gauche) », « (centre) », « (droite) » s'il y en a plusieurs),
  "t": instant absolu, "box": {x, y, w, h}, "score": 0-1, "motion": 0-1}]` : visages (YuNet, les plus présents et les plus
  grands d'abord), personnes (HOG d'OpenCV), régions qui bougent vraiment (mouvement de la caméra compensé par une
  affine estimée sur le flot optique, différence avec l'image d'avant et celle d'après, régions reliées dans le temps,
  classées par énergie × présence ; un panoramique seul ne donne rien). Boîtes à l'instant `t` s'il est donné, sinon là où
  l'élément est le plus visible : la boîte et son `t` se passent tels quels à `track_object`. `reframe.motion_heatmap(video,
  start, end, grid=(16, 9))` : 9 lignes de 16 valeurs 0-1 (mouvement propre cumulé), pour une surimpression. ~1 s pour
  un moment de 10 s, ~2 s pour 60 s.
- **Zoom et taille suivie** (champs du calque) : `zoom` (0,5 à 4, 1 par défaut : > 1 grossit le centre de la zone, < 1
  prend plus large, gardé dans l'image) ; `follow_size` (faux par défaut : vrai = la zone suit la taille de l'élément
  suivi, l'élément garde la même taille à l'écran quand il s'approche ou s'éloigne). Zone prise à l'instant t
  (`compose.taken_area`, à refaire à l'identique dans l'aperçu) :
  1. `cw = src.w × largeur source`, `ch = src.h × hauteur source` ; rapport de la place `a = (dst.w × 1080) / (dst.h × 1920)` ;
     si `cw / ch > a` alors `cw = ch × a`, sinon `ch = cw / a` (« cover » : la zone vue est centrée dans src) ;
  2. `k = follow_size ? clamp(√(w(t)·h(t) / (w(t_ref)·h(t_ref))), 0,25, 4) : 1`, avec `t_ref = track.t` et `w`, `h`
     interpolés linéairement entre les points (constants hors des bornes ; points à 3 valeurs → k = 1) ;
  3. `aw = cw × k / zoom`, `ah = ch × k / zoom` ; si `aw` > largeur source, tout est réduit d'autant, puis pareil pour la hauteur ;
  4. centre = point suivi interpolé à t (`cx × largeur`, `cy × hauteur`), sinon centre de src ; `x = clamp(centre_x − aw/2,
     0, largeur − aw)`, idem pour y ; la zone (aw × ah) remplit la place dst.
  Rendu : taille fixe → `crop` dont x et y sont des expressions de t (trajectoire simplifiée à 100 points au plus,
  0,5 px près) ; taille suivie → la plus grande zone du moment est prise en fenêtre fixe autour de l'élément, puis
  `zoompan` (30 images/s) y prend la zone de chaque image (ffmpeg 5.1 : `crop` n'a qu'une taille fixe).
- **Formes libres** : `shape` = `"free"` + `path` = `[[x, y], …]` (3 à 200 points, parts 0-1 **de la boîte dst** : le
  contour du masque dans la place) ; masque lissé (tracé 4× puis réduit), bordure qui suit le contour (à l'intérieur) ;
  contour absent ou invalide → `"round"`. `compose.layer_extras(layer)` et `compose.clean_points(points)` vérifient ces
  champs et les points à 5 valeurs côté API.
- **Montage par l'IA** : `montage.py` (5 images du moment, visages, transcription → Claude, modèle `model_montage`,
  Sonnet par défaut) ; `POST /jobs/{id}/clips/{cid}/montage` (bouton « Proposer un montage » de l'éditeur) et, avec
  `montage_auto` (réglage), chaque moment arrive déjà monté après la sélection. Coût relevé sous l'outil « montage ».
  Un calque qui montre une personne est cadré sur son nez. La consigne cite la bande des sous-titres du moment
  (`sub_bottom` − 12 % à `sub_bottom`) ; après les suivis, `montage.clear_faces` remonte, même taille, la place d'un
  calque dont le visage touche cette bande ou passe sous 80 % ; s'il ne peut pas monter assez ou recouvrirait un
  autre calque, elle propose un `sub_bottom` qui dégage les visages (posé sur le moment en montage automatique, rendu dans `composition.sub_bottom`
  par la route).
- **Éditeur** (`cm/src/apps/clip/editor/Compose.tsx`) : zone prise réglée sur l'image source, place réglée sur l'aperçu 9:16
  (dessiné en direct comme le rendu), « Ajouter une zone » se trace sur l'image ; calques réordonnés par ↑/↓.
- Le brouillon s'enregistre même incomplet ; « Créer les clips » refuse un cadrage « cible » sans cible ou « calques » sans calque.

## Cadrage Qui parle (`layout: "speaker"`)

Quand plusieurs personnes sont à l'image, le cadre 9:16 montre celle qui parle, et parfois une autre pour ses
réactions, en plans fixes coupés comme au montage. Calculé au rendu par `api/src/cm/apps/clip/speaker.py`.

- **Valeur** : `speaker` est accepté partout où `layout` l'est (`POST /jobs`, `PUT /settings`, `POST /jobs/{id}/clips`,
  `PATCH /jobs/{id}/clips/{cid}`, `PUT /jobs/{id}/draft`, `POST /finalize`, `POST /clips/{cid}/validate`) ; une valeur
  inconnue reste refusée (422). Les réglages choisis par l'IA et le montage par calques ne le proposent pas.
- **Personnes** : visages YuNet (avec le nez et les coins de la bouche, `reframe.Faces.landmarks`) sur des images de
  360 px de haut, 6 par seconde, reliés d'une image à l'autre ; deux pistes jamais vues ensemble au même endroit sont la
  même personne ; une personne vue sur moins de 30 % des images est écartée. Numérotées de gauche à droite (0 = la plus
  à gauche).
- **Qui parle** : activité de la bouche = différence d'une image à l'autre de la zone sous le nez entre les coins de la
  bouche, moins celle du haut du visage (mouvement de la tête, lumière), moyennée sur chaque phrase (mots d'un même
  segment Whisper, coupés aux silences de 0,5 s ou plus). La phrase va à la personne la plus active si elle dépasse la
  suivante de × 1,3 ; sinon la personne d'avant garde la parole.
- **Plan de coupe** (fonction pure, sans hasard : même entrée, même plan), durées comptées sur le temps du clip final
  (passages coupés par le dérush retirés), coupes placées sur le temps de la source :
  - R1 chaque plan dure au moins 2 s (le dernier aussi : pas de coupe à moins de 2 s de la fin) ;
  - R2 une coupe tombe au début d'un mot gardé, jamais au milieu d'un mot ni dans un passage coupé ;
  - R3 quand la parole change, coupe vers la nouvelle personne au début de sa phrase, repoussée au premier début de mot
    où le plan en cours a 2 s ;
  - R4 après 8 s de suite sur la même personne qui parle, plan de réaction de 2 à 3 s (au plus près de 2,5 s) sur une
    autre personne (la dernière qui a parlé, sinon la plus à gauche), puis retour sur celle qui parle ; seulement si la
    parole ne change pas pendant la réaction ni dans les 2 s qui suivent ; jamais en premier ni en dernier plan.
- **Rendu** : les plans deviennent la liste `[(t, x du nez)]` de `reframe.crop_filter` (x = médiane du nez de la
  personne sur le plan), comme les plans fixes du cadrage visage ; `frame.txt` les garde pour HyperFrames et la
  miniature.
- **Repli** : moins de deux personnes, aucune phrase mesurable ou vidéo illisible → mêmes plans que le cadrage `auto`.
  Source verticale ou presque : fond flou, comme pour les autres cadrages.
- **Plan gardé sur le clip** (rendu par `GET /jobs/{id}`) :
  `clip.speaker_plan = {"persons": int, "shots": [{"start", "end", "person", "role": "speaker"|"reaction"}]}`,
  secondes de la source, plans bout à bout du début à la fin du clip ; `shots` vide en repli (`persons` < 2, ou 0 pour
  une source verticale). Présent seulement après un rendu en `speaker`, retiré au début de tout nouveau rendu du clip.
  Le site et l'app n'ont rien à en afficher : c'est une trace pour la relecture et la QA.
- **Écran** : simple choix « Qui parle » dans le cadrage du lancement et de chaque moment ; l'aperçu de l'éditeur reste
  centré comme pour `auto`, avec le texte d'aide « Le cadre montre la personne qui parle, et parfois l'autre, au
  rendu. ».
- **Note du cadrage** (indicateurs) : comme `auto` (15/15, « Cadrage qui montre la personne qui parle au rendu. »).
- **Temps** : une ligne `[qui parle] <n> personne(s), <n> plan(s), <s> s` par clip dans `log.txt` du projet. Mesure
  locale : 4,2 s pour un moment de 60 s en 1280×720 avec deux visages.
