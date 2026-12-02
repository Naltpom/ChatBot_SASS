# Proto Cut — une vidéo longue → des clips verticaux (prototype, admin)

`cm.chapote.fr/admin/proto-cut`, superadmins seulement (2FA comme toute l'administration). Sert à faire des démos à
des créateurs avant de décider d'un vrai produit. Domaine isolé : `api/src/protocut/` (API + traitement),
`cm/src/protocut/` (pages), aucune table en base, aucun réglage dans `core/config.py`.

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

Chaque projet tourne dans un **processus à part** (`python -m src.protocut.worker`, `nice 10`), un seul à la fois
(verrou de fichier) ; « Relancer » reprend à l'étape ratée. Retouche d'un clip (bornes, accroche, style, cadrage) =
nouveau rendu de ce clip seul ; « Clip à la main » se choisit phrase par phrase dans la transcription.

## Éditeur avant rendu (« Je valide les moments avant le rendu », par défaut)

Après la sélection, le projet s'arrête « À valider » (notification « Moments à valider ») : rien n'est rendu. L'éditeur montre
une copie légère de la vidéo (`proxy.mp4`, 640 px, faite au téléchargement), la frise de toute la vidéo (courbe d'audience,
moments en bandes : étirer, déplacer, « Ajouter ici »), une frise de détail (±20 s, mots de la transcription, bornes calées sur
les mots), et un aperçu 9:16 dessiné en direct avec l'accroche, les sous-titres mot à mot et les zones des applis.
Cadrage par moment : visage (au rendu), cadre fixe (glisser le cadre), cible (toucher la personne : suivie au rendu par le
traqueur MIL d'OpenCV), fond flou. Enregistré tout seul (`PUT /jobs/{id}/draft`) ; « Créer les clips » (`POST /finalize`)
lance le rendu. Sur un projet fini, « Ajuster les moments » (`POST /review`) rouvre l'éditeur : seuls les moments changés
sont rendus à nouveau. « Programmer » sur un clip ouvre « Nouvelle publication » avec la vidéo, le titre et la légende.

## Emplacement des sous-titres

Réglages : bas des sous-titres, marges, haut de l'accroche, sur une image 9:16 avec les zones recouvertes par TikTok,
Reels et Shorts (approximations) ; réglable aussi par moment dans l'éditeur.

## Modèles et coûts

Un modèle par outil (Réglages) : **sélection des moments** (Opus 5.5 par défaut : lit toute la transcription) et **idées
de consignes** (Haiku 5.5 par défaut : petite tâche) ; le modèle de la sélection se change aussi au lancement d'un projet.
Chaque appel est relevé (`costs.jsonl` : modèle, jetons d'entrée / sortie / cache, coût en $ aux prix publics) et rattaché à
son projet : coût par projet (page du projet) et total par modèle, par outil et par jour (Réglages → Dépenses IA).

## Reprise après un redémarrage

Un déploiement redémarre l'API et tue le processus d'un projet en cours. Chaque worker de l'API regarde toutes les minutes les
projets « en cours » sans signe de vie depuis 2 min et les relance à leur étape (étapes finies gardées ; une nouvelle
sélection déjà remise à zéro continue sans rappeler Claude) ; 3 reprises au plus, puis erreur. L'import depuis le téléphone
patiente pendant la coupure (jusqu'à ~5 min) et reprend à l'octet reçu (`GET /uploads/{id}`).

## Notifications

Type « Proto Cut : projets » du catalogue (superadmins, Réglages → Notifications) : projet lancé, bloqué (avec la raison),
repris après un redémarrage, clips prêts ; cloche, téléphone et navigateur de la personne qui a lancé le projet
(`api/src/protocut/notify.py`). Lien direct vers la page du projet.

## Lien + fichier

Sur la fiche d'une vidéo, « J'ai déjà le fichier de cette vidéo » : la vidéo téléchargée ailleurs sert de source, la fiche
YouTube (vues, courbe d'audience, idées) est gardée.

## Données

Volume `proto_cut` monté sur `PROTO_CUT_DIR=/app/proto_cut` : `settings.json`, `jobs/<id>/` (source, transcript.json,
analysis.json, clips/<cid>/clip.mp4, poster.jpg, hyperframes.zip, log.txt), `models/` (Whisper). Les 40 projets les
plus récents sont gardés (`PROTO_CUT_KEEP_JOBS`). Autres variables : `PROTO_CUT_MAX_MIN` (90), `PROTO_CUT_MAX_UPLOAD_MB` (2048).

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

`api/tests/test_protocut.py` (sans base ni réseau) et `cm/src/protocut/logic.test.ts`.

## Mise en page par calques (cadrage « compose », 02/12/2026)

Un moment peut être composé en calques au lieu d'un simple recadrage : `clip.layout = "compose"` + `clip.composition`
(format dans `api/src/protocut/compose.py`) : un fond (flou, image, couleur) puis des zones de la vidéo (`src`) posées sur
l'image verticale (`dst`), dans l'ordre d'empilement ; formes carré / arrondi / rond, bordure, fenêtre d'affichage
(`start`/`end` depuis le début du moment) et effets d'entrée / sortie (net, fondu, glissé, rebond). Sous-titres et
accroche toujours au-dessus.

- **Modèles** : plein cadre, tête en haut / en bas, incrustation ronde, duo, fond flou au centre
  (`POST /jobs/{id}/clips/{cid}/template`, la tête placée sur le visage le plus grand du moment).
- **Suivi** : `POST /jobs/{id}/track` (`reframe.track_object`, MIL d'OpenCV sur la copie légère) : centres de l'élément et
  fenêtre où il est visible ; le calque n'apparaît que là (rebond à l'entrée, fondu à la sortie).
- **Montage par l'IA** : `montage.py` (5 images du moment, visages, transcription → Claude, modèle `model_montage`,
  Sonnet par défaut) ; `POST /jobs/{id}/clips/{cid}/montage` (bouton « Proposer un montage » de l'éditeur) et, avec
  `montage_auto` (réglage), chaque moment arrive déjà monté après la sélection. Coût relevé sous l'outil « montage ».
- **Éditeur** (`cm/src/protocut/Compose.tsx`) : zone prise réglée sur l'image source, place réglée sur l'aperçu 9:16
  (dessiné en direct comme le rendu), « Ajouter une zone » se trace sur l'image ; calques réordonnés par ↑/↓.
- Le brouillon s'enregistre même incomplet ; « Créer les clips » refuse un cadrage « cible » sans cible ou « calques » sans calque.
