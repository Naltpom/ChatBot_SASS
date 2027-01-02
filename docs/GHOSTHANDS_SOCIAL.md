# Réseau social de l'app Ghost Hands

Code : `api/src/ghosthands/` (`core/auth.py` : session de l'app et droits ; `social/<fonction>/` : `service.py` pour
la logique, `router.py` pour l'app, `admin_router.py` pour l'admin de music). Branché par `src/ghosthands/registry.py`.

## Widgets

`GET /api/music/app/widget/song` (public, `api/src/ghosthands/widget/`) : morceau du jour affiché par les widgets
Android et iPhone, `{song: {day, title, subtitle, image, play} | null}`. `image` est un chemin de l'API, `play` un chemin
de l'app. L'élu de la communauté s'il date d'aujourd'hui ou d'hier, sinon le morceau offert du jour, sinon un morceau
libre tiré au sort pour la journée (heure de Paris).

## Droits

`entitlement` renvoie `pro` (abonnement créateur) et `plan` = `creator`, `player` ou `null`. Morceau offert du jour (`api/src/ghosthands/catalog/today.py`) : chaque jour (heure de Paris), un morceau du catalogue sous droits, à tour de rôle, est ouvert en entier à tous (notes, son, jeu) ; `GET /catalog` le marque `free_today: true`. Un morceau qui a sa vidéo parcours (`music_sheets.ride_decor`, posé par `POST /api/music/ingest/ride`) est dans l'app et ouvert en entier à tous, même sous droits et privé sur la boutique (`api/src/ghosthands/catalog/access.py`) ; ses notes donnent `decor`, le décor où s'ouvre la glissade. Les publications de la
communauté sont jouables en entier par tous (`playable` vaut toujours `true`). Tout compte crée et modifie ses
compositions ; le remix et la modification d'un morceau importé d'une photo, d'un PDF ou d'un audio (`locked: true`
dans la composition, 403 `pro_required`) demandent `pro`. Ce verrou est commercial : les notes de l'aperçu restent lisibles par l'app pour l'écoute et le jeu. Partages par mois (`api/src/ghosthands/quotas/`, table
`gh_share_uses`) : publier ou proposer (`PUT /compositions/{id}/submission`) et créer un lien (`PUT …/share`) comptent
un morceau une fois par mois ; 1 sans abonnement, 3 en Joueur, illimité en Créateur ; au-delà 403
`{code: "share_limit", used, limit}` ; `GET /compositions` donne `shares: {used, limit}` (`limit` null = illimité).

Publication réservée aux amis (`friends_only` à `PUT /compositions/{id}/submission`, table `gh_private_posts`) :
visible de l'auteur et de ses amis seulement (liste de la communauté, profil, fiche, jeu, remix ; 404 pour les autres),
jamais dans le fil « Pour toi », le vote du jour ni les favoris, et ne peut pas être retenue pour les comptes Ghost
Hands (409 `friends_only`). `submission.friends_only` revient dans `GET /compositions` et `GET /compositions/{id}`.
Elle compte dans les partages du mois comme une publication publique.

## Contrat (`/api/music/app`)

| route | rôle |
|---|---|
| `GET/PUT /profile`, `GET /handles/{h}` | son profil (`handle` 3 à 24 caractères `a-z0-9_.`, `display_name`, `bio`, `allow_requests`) |
| `PUT /profile/onboarding {version}` | dernière version de l'accueil guidé vue par le compte (`onboarding_version` du profil, ne fait que monter ; 409 sans profil) : l'app remontre l'accueil quand sa version est plus récente |
| `GET /users?q=`, `GET /users/{h}` | recherche par début de pseudo ; profil public, `relation` (`self`, `none`, `friends`, `incoming`, `outgoing`), `can_message`, `latest` |
| `GET /community?sort=top\|new\|easy\|hard&piece=&author=&instrument=&level=` | publications ; chaque élément a `author`, `piece`, `comments`, `elected` (`day`, `videos`), `playable`, `mine`, `friends_only`, `image`, `level` ; la fiche (`GET /community/{id}`) donne `notes` |
| `GET /library?source=all\|official\|community&sort=new\|top\|easy\|hard&instrument=&level=&level=&tempo=slow\|medium\|fast&style=&q=&saved=&offset=&limit=` | bibliothèque (`src/ghosthands/library/`) : partitions (`kind: sheet`, résumé du catalogue avec `bpm`) et publications (`kind: post`, comme `/community`) dans une liste ; tempo lent < 90, moyen 90-130, rapide > 130 BPM ; `style` : une clé de `STYLES` (`feed/models.py`), posée par l'admin sur la partition, une publication prend celle de son morceau d'origine ; `total` (première page) : le nombre de résultats ; `saved=true` : favoris du compte seulement ; `top` met les likes Instagram des partitions et les likes des publications sur la même échelle |
| `PUT/DELETE /community/{id}/vote` | like |
| `GET /community/{id}/stats` | auteur seul (404 sinon), sur les 90 jours d'événements gardés : `views`, `likes`, `full` ; avec Créateur, `completes`, `players` (joueurs du jeu) et `curve` (écoutes des 30 derniers jours) |
| `PUT /community/{id}/piece` | morceau d'origine (`piece_slug` du catalogue) ou `null` |
| `GET/POST /community/{id}/comments`, `DELETE /comments/{id}` | commentaires (pagination `before`) ; supprimer : l'auteur du commentaire ou de la publication |
| `POST /reports` | `kind` = `post`, `image` (l'image d'une publication), `comment`, `message` (avec `target_id`) ou `profile` (avec `handle`) ; `motive` parmi ceux du type (422 `motive_not_allowed` sinon) : post `spam sexual hate copyright other`, image `sexual violence hate copyright impersonation other`, commentaire et message `spam harassment hate sexual other`, profil `impersonation spam hate other` ; `reason` texte libre (300 car.) |
| `GET /sanctions`, `POST /sanctions/{id}/appeal` `{body}` | contenus du compte retirés par la modération (`unseen` ; les lire les marque vus, sauf `?mark=false`) ; une contestation par sanction (409 `already_appealed`) |
| `GET /blocks`, `PUT/DELETE /blocks/{h}` | bloquer retire l'amitié et cache tout entre les deux comptes |
| `GET /friends`, `PUT/DELETE /friends/{h}` | demande, acceptation, retrait |
| `GET /messages`, `GET/POST /messages/{h}`, `PUT /messages/{h}/accept\|decline` | conversations ; `state` = `open`, `incoming`, `outgoing`, `declined`, `none` |
| `GET /hall-of-fame` | morceaux élus, du plus récent |

Commenter, ajouter un ami et écrire demandent un profil (409 `profile_required`). Un message entre amis peut joindre
une publication (`submission_id`) ; un inconnu n'envoie qu'une demande d'un message texte (403 `requests_off` si le
profil les refuse, 409 `request_pending` ensuite). Une demande refusée reste « envoyée » pour son auteur.

## Admin (`/api/admin/music/social`)

- `GET /reports?status=open|hidden|dismissed`, `PATCH /reports/{id}` `{action: hide|dismiss}` : masquer écarte la
  publication, ou cache le commentaire, le message ou le profil, et règle les autres signalements du même contenu.
- `GET /reviews`, `POST /reviews/{submission_id}` `{action: ok|hide_post|hide_image, motive}` : file de vérification.
  Une publication est en ligne dès son partage et attend une vérification sous 24 h (`late` au-delà) ; elle revient
  quand `snapshot.version` ou `snapshot.image` change depuis la dernière (`gh_post_checks`), avec `previous` (ce qui
  a été vu) et `changed` (`notes`, `image`). Masquer l'image ne la retire que du partage. `ok` pose `reviewed_at` de
  la proposition : l'app montre à l'auteur « Accepted » (sinon « In review », et « Removed » une fois retirée). Seule
  la modération retire une publication : l'admin Propositions ne fait que retenir (`selected`) ou remettre en attente.
- `GET /reviews/{submission_id}` : la publication avec ses notes, même réservée aux amis, pour l'écouter.
- Masquer (signalement, page membre, file) crée une sanction (`gh_sanctions`) avec le motif et l'aperçu du contenu, et
  notifie l'auteur (push `sanction`, toujours envoyé, ouvre `/settings/moderation`). Une publication retirée ne se
  repartage pas (409 `moderated`) sauf contestation acceptée.
- `GET /appeals?status=pending|upheld|reversed`, `PATCH /appeals/{id}` `{action: uphold|reverse}` : `reverse` remet le
  contenu en ligne tel qu'il était.
- `GET /members/{user_id}` : page de modération d'un compte : profil, forfait (`entitlement`), compteurs (publications, commentaires, messages
  envoyés, amis, bloqué par, signalements reçus et faits), ses 50 dernières publications et commentaires, et ses
  messages privés signalés (jamais les autres). `POST /members/{user_id}/hide` `{kind, target_id}` masque un de ses
  contenus (un message seulement s'il a été signalé) et règle ses signalements ouverts.
- `GET /daily` (réglages, élus, candidats), `PUT /daily/settings` `{daily_auto, daily_hour}`, `POST /daily/pick`,
  `PUT /daily/{jour}/videos`, `DELETE /daily/{jour}`, `GET /daily/{jour}/notes.json` (format de production).

Candidats du jour : likes des 7 derniers jours, jamais une publication déjà élue ni un morceau d'origine déjà élu. En
automatique, la tâche de fond élit le premier candidat à `daily_hour` (heure de Paris). L'élu passe en `selected`.

## Mode admin de l'app (`src/ghosthands/admin/`)

- Les routes admin de music (`/api/admin/music/*`, `/api/music/admin/members`) acceptent le cookie du site ou le jeton
  d'appareil de l'app (`music_admin`, `ghosthands/core/auth.py`). Depuis l'app : admin de music, et en production un
  appareil qui a franchi le second facteur (`music_app_devices.mfa_at`, posé par `POST /2fa`, par une liaison depuis une
  session du site déjà vérifiée, ou par `POST /api/music/app/admin/unlock` `{code, kind: totp|recovery}`, limité par IP et par appareil comme la
  connexion). Un jeton Bearer qui n'est pas celui de l'app laisse la main au cookie. Sinon 403
  `admin_required` ou `twofa_session_required`.
- `GET /api/music/app/me` renvoie `admin`. `GET /api/music/app/admin/todo` : `{reports, checks, appeals, beta, feedback}`, ce qui
  attend un admin, pour les badges des onglets.

## Numéro d'inscrit (`src/ghosthands/members/`)

- `GET /api/music/app/me` renvoie `member` : `{number, total, seen, platform}`. `number` suit l'ordre des premières connexions à
  l'app (un compte qui n'utilise que le site ou cm n'en a pas) et ne change jamais. `total` est le dernier numéro donné :
  un compte effacé y reste compté, pour que personne n'ait un numéro plus grand que le total.
  `platform` : `{name, number, total}`, même compte parmi les seuls comptes connectés depuis la plateforme de l'appareil
  (`android` ou `ios`), null si elle est inconnue. Un compte utilisé sur les deux a un rang sur chacune.
- `POST /member/seen` : annonce du numéro affichée ; 204, elle ne revient sur aucun appareil du compte.

## Notifications push (`src/ghosthands/notify/`)

Envoyées par le service Expo (`exp.host`, APNs pour iOS et FCM pour Android, identifiants chargés dans le projet EAS
`@naltpom/ghosthands`), après la réponse de la requête ; `DeviceNotRegistered` retire le jeton.

| route | rôle |
|---|---|
| `PUT /push` `{token, lang}` | jeton Expo de l'appareil connecté (`en` ou `fr` pour les textes) ; `DELETE /push` le retire |
| `GET/PUT /notifications` | `kinds` : `likes`, `comments`, `friends`, `messages`, `requests`, `daily`, `offers`, `streak`, `songday`, `scores`, `comeback` (vrai = reçu) |

| événement | destinataire | `data.url` |
|---|---|---|
| like (une fois par jour et par compte) | auteur de la publication | `/community/{id}` |
| commentaire | auteur de la publication | `/community/{id}` |
| demande d'ami, demande acceptée | l'autre compte | `/u/{pseudo}` |
| message (texte, ou « vous a envoyé un morceau »), demande de message (texte jamais montré) | destinataire | `/inbox/{pseudo}` |
| morceau élu du jour | auteur de la publication | `/community/{id}` |

Rien n'est envoyé à l'auteur de l'action, ni entre deux comptes dont l'un a bloqué l'autre, ni pour un type coupé.

## Jeu de rythme (`src/ghosthands/game/`)

Sur la fiche d'un morceau du catalogue ou d'une publication de la communauté, l'app ouvre un jeu (tuiles tirées des
notes). Le classement garde le meilleur score de chaque compte par morceau et par mode (Tuiles : `easy`, `normal`, `hard`,
`deathmatch`, `speedrun` ; Glisse : `slide`, `slide3`, `slide4`, `slide_death`, `slide_speed`, dans le même ordre), table `gh_game_scores` : `sheet_id` pour le catalogue, `post_id` pour une publication, jamais
les deux. Les routes `/sheets/{id}/game…` ont leurs jumelles `/community/{id}/game…` (même contrat ; une publication
masquée, refusée ou d'un compte bloqué est en 404, son « morceau entier » est celui que le compte peut jouer). Un défi
(`POST /challenges`) porte `sheet_id` ou `post_id` (un seul, sinon 422 `one_song`), et `GET /challenges` rend les deux. Au speedrun, `score` est un chrono en millisecondes : le plus petit gagne.

| route | rôle |
|---|---|
| `GET /sheets/{id}/game?level=` | `total` (joueurs classés), `top` (10 premiers : `rank`, `handle`, `score`, `stars`, `mine`), `around` (3 places devant le joueur, lui et 1 derrière, s'il est après le top ; sinon vide) et `me` (son score ; `rank` nul sans profil) ; ouvert sans compte |
| `POST /sheets/{id}/game/runs` `{level}` | connecté ; ouvre une partie et rend `run`, jeton signé (2 h, usage unique) qui date le départ |
| `PUT /sheets/{id}/game` `{level, score, stars, run}` | connecté ; garde le meilleur score et renvoie le classement |
| `GET /season?level=` | saison du mois (heure de Paris) du mode : `month` (`AAAA-MM`), `total`, `top` (10 premiers : `rank`, `handle`, `stars`, `mine`), `me` ; ouvert sans compte |

Seuls les comptes avec un profil (pseudo) non masqué apparaissent dans `top`. Une partie sur l'aperçu ne compte pas
(403 `full_song_required`) ; `deathmatch`, `speedrun`, `slide_death` et `slide_speed` sont réservés aux abonnés Joueur et Créateur (403
`subscription_required`). Un compte sans abonnement a une partie `hard` et une partie `slide4` par jour (heure de Paris), comptée à
l'ouverture dans `gh_game_trials` (403 `hard_trial_used` ensuite, `full_song_required` sur l'aperçu d'un morceau non libre) ; `GET …/game` d'un compte connecté donne
`hard_trial_left`, pour le jeu du mode demandé. Sans compte, pas de partie `hard` ni `slide4`. Un score sans jeton valable pour ce compte, ce morceau et ce mode
est refusé (422 `invalid_run`). Hors bornes, 422 `score_out_of_range` : plus de 600 points par note jouée atteinte depuis
le départ (avec 3 s de marge), ou un speedrun sous 20 ms par tuile (100 tuiles au plus). Le score reste calculé par
l'app : ces bornes ralentissent la triche sans la rendre impossible.

Saison (`game/season.py`, table `gh_season_scores`) : chaque score accepté y garde les étoiles de la meilleure partie du
mois par morceau et par mode ; le classement d'un mode est la somme de ces étoiles, à égalité le premier arrivé à son
total passe devant. Le profil public (`GET /users/{handle}`) porte `creator` (abonné Créateur) et `season_badge` (`{month, rank, level}`, meilleure
place dans un top 10 du mois écoulé) ou null.

## Favoris (`src/ghosthands/favorites/`)

Un compte connecté met en favori un morceau du catalogue (`sheet`, id de `music_sheets`) ou une publication de la
communauté (`post`, id de la proposition), table `gh_favorites` (500 au plus, 409 `too_many_favorites`).

| route | rôle |
|---|---|
| `GET /favorites` | `sheets` (ids) et `posts` (comme `/community`), du plus récent ; une cible retirée, masquée ou d'un compte bloqué est omise |
| `PUT/DELETE /favorites/{sheet\|post}/{id}` | ajouter (404 si la cible n'est pas visible), retirer ; 204 |

## Écoute, images, niveau (`src/ghosthands/catalog/`, `src/ghosthands/images/`)

| route | rôle |
|---|---|
| `GET /catalog` | chaque partition a aussi `level` (1 à 5) et `preview_audio` (extrait du son de la vidéo, ou `null`) |
| `GET /sheets/{id}/notes` | aussi `level`, `audio` (son complet pour un morceau libre ou un abonné, sinon l'extrait ; `null` sans son) et `videos` (`[{platform, url}]`, Instagram, YouTube, TikTok) |
| `GET /sheets/{id}/preview.mp3`, `GET /sheets/{id}/audio.mp3` | son de la vidéo ; complet : morceau libre ou abonné (403 `plan_required`) |
| `PUT /compositions/{id}/image` (fichier `file`), `DELETE …/image` | image de la composition, recadrée carrée par l'app, ré-encodée en JPEG 768×768 ; suit la publication existante |
| `PUT /compositions/{id}/background` (fichier `file`), `DELETE …/background` | photo de fond verticale, JPEG 720×1280, mêmes règles que l'image ; `background` dans la composition et la publication |
| `GET /images/{nom}` | image ou fond, public, nom nouveau à chaque envoi |
| `GET /backdrops/{sheet|post}/{id}.jpg` | fond dessiné (`ghosthands/backdrops/`), public, rendu au premier appel puis gardé ; `background` d'un morceau du catalogue et d'une publication sans photo de fond |
| `PUT /compositions/{id}/backdrop` `{backdrop}` | fond dans le feed, offre Créateur seulement (`403 pro_required`) : `basic`, `photo` ou un décor de Glisse (`winter`, `haunted`, `candy`, `canyon`, `jungle`, `reef`, `neon`, `volcano`, `space`, `lac`, `sakura`), `null` = décor choisi par l'app ; `backdrop` dans la composition |

Niveau : calculé depuis les notes (densité au plus fort, accords de 3 notes, sauts de main), gardé en base
(`music_sheets.level`, remis à `NULL` par une nouvelle ingestion de notes ; `music_composition_submissions.level`).
À la publication (`PUT /compositions/{id}/submission`), `level` facultatif : le créateur ajuste le niveau calculé d'un
cran au plus. La publication garde son image et son fond dans `snapshot.image` et `snapshot.background` ; la vérification d'une
publication compare `snapshot.version`, `snapshot.image` et `snapshot.background`, et masquer l'image (`image`) retire
aussi le fond. `snapshot.backdrop` fige à l'envoi le fond du feed choisi par un créateur (`auto` sans offre Créateur) : il
reste si l'abonnement s'arrête ; une publication sans cette clé garde sa photo de fond. Posts des vidéos du catalogue : admin music, onglet Partitions, « Vidéos »
(`PATCH /api/admin/music/sheets/{id}` `videos`) ; le Reel déclaré par la production compte comme le post Instagram.

## Droits et session de l'app

- Chaque route payante recalcule l'abonnement en base (`src/ghosthands/core/auth.py`, `entitlement`) ; l'app n'est jamais crue.
- Chaque appel vérifie l'appareil (non déconnecté), le compte (actif) et l'adhésion à music : un compte en « accès refusé »
  (`user_apps.status = blocked`) reçoit 401 `account_blocked` (403 à la connexion), et le bloquer déconnecte ses appareils.
- L'app relit `/me` au retour au premier plan, toutes les 5 min, et après un 403 `pro_required`, `plan_required`,
  `subscription_required` ou `full_song_required`. Un changement de don par l'admin et chaque notification Google Play
  ou App Store envoient une notification silencieuse `{"refresh": "plan"}` qui la fait relire tout de suite.
- `POST /refresh` `{refresh_token, rotate: true}` rend aussi un nouveau `refresh_token`. Le jeton remplacé reste accepté
  (réponse perdue, téléphone en veille) jusqu'à ce que le nouveau serve à son tour ; un jeton plus ancien est refusé.
  `/logout` accepte les deux.
- Achat App Store : `/me` donne `apple_account_token`, que l'app passe comme `appAccountToken` ; une transaction qui en
  porte un autre est refusée (409). `POST /billing/apple/offer` `{product_id, with_account_token: true}` signe l'offre
  avec le même jeton (sans le drapeau, nom d'utilisateur vide, pour les builds qui ne le passent pas).
- La notification silencieuse part en priorité normale (exigence d'Apple) ; l'app déclare le mode d'arrière-plan
  `remote-notification`. Un compte bloqué ne reçoit plus de notification.
- Les achats Sandbox (TestFlight, vérification d'Apple) donnent les mêmes droits que la production : choix de Nathan.
- Une transaction Apple signée avant la dernière reçue ne change pas l'état de l'abonnement (`signed_at`) : renvoyer une
  ancienne preuve d'achat n'annule pas un remboursement.
- Changer ou réinitialiser son mot de passe, « déconnecter partout » et la reprise d'un compte par Google ou Apple
  déconnectent aussi les téléphones Ghost Hands (`auth_sessions.revoke_others`).
- `POST /login` d'une adresse jamais prouvée : 403 `email_unverified` avec `token` ; le code reçu par e-mail se rend à
  `POST /signup/verify`. Les comptes créés avant `GHOSTHANDS_PROVEN_EMAIL_FROM` en sont dispensés.
- Rappels AdMob : seuls les paramètres signés comptent, et seuls les blocs `GHOSTHANDS_REWARD_AD_UNITS` donnent une
  récompense.
- Bêta : le forfait offert et l'e-mail d'accès ne se donnent qu'une fois par compte (`gh_beta_leavers`) ; l'e-mail part
  à l'adresse du compte, jamais à l'adresse Google Play saisie.
- Un message privé ne se signale que par un participant, un contenu réservé aux amis que par qui le voit (404 sinon).
- Tout quota d'un forfait se compte en base par l'API, jamais sur le téléphone.

## Feed (`src/ghosthands/feed/`)

Une carte se nomme `s<id>` (morceau du catalogue) ou `p<id>` (publication de la communauté).

| route | rôle |
|---|---|
| `GET /feed?tab=foryou\|friends\|top&skip=s1,p2&install_id=&instrument=&level=` | 10 cartes `{items, more}` ; `skip` = cartes déjà chargées (300 max) ; `instrument` (un ou plusieurs, séparés par des virgules), `level` = choix de l'onboarding, point de départ des goûts |
| `POST /feed/events` | `{install_id, events: [{item, action, ms}]}` (100 max, compte facultatif, 240 envois par heure et par installation) ; `action` : `view` (avec sa durée), `done`, `replay`, `like`, `comment`, `save`, `share`, `learn`, `battle`, `follow`, `search`, `nope` |
| `GET /feed/{carte}/likers` | qui a liké, amis d'abord (50 max, `total`) |
| `PUT`, `DELETE /sheets/{id}/like` | like d'un morceau du catalogue (compte) → `{likes, liked}` |
| `GET`, `POST /sheets/{id}/comments` | commentaires d'un morceau du catalogue, mêmes règles que ceux des publications |
| admin `GET /api/admin/music/feed/styles`, `PUT …/styles/{sheet_id}` `{style}` | style d'un morceau du catalogue (liste fermée `STYLES`) ; une reprise prend le style de son morceau d'origine |

Carte : `key, kind (sheet|post), id, title, composer, author (OFFICIAL pour le catalogue), instrument, level, bpm,
style, image, background, backdrop (`ride`, `photo` ou `basic`), decor (décor de la vue parcours, `null` = tiré par l'app depuis l'id), audio (extrait du catalogue), piece (morceau d'origine, celui de la fiche pour le catalogue), likes, liked, comments, created_at` (+ `likes_today`
dans « Top du jour »). Les notes se chargent par `GET /sheets/{id}/notes` ou `GET /community/{id}`.

Classement « Pour toi » (`rank.py`) : goûts = somme des gestes pondérés (`WEIGHTS`) sur les traits des cartes
(instrument, niveau, tempo et densité en trois classes, compositeur, morceau d'origine, style, auteur), divisée par 2
tous les 14 jours ; score = 0,55 goût + 0,25 qualité (likes et écoutes complètes lissés) + 0,10 fraîcheur (72 h) +
0,10 amis, plus 0,04 pour une publication d'un abonné Créateur ; une carte vue depuis moins de 3 jours compte pour un quart sauf si elle a été aimée ; `nope` l'écarte
90 jours. Par page de 10 : 3 cartes d'exploration hors de l'instrument et du style dominants (5 pour un nouveau
profil), jamais le même auteur ou le même morceau d'origine d'affilée. « Amis » : publications des amis, récentes
d'abord. « Top du jour » : likes depuis minuit (heure de Paris). Tempo et densité du catalogue lus une fois dans les
notes (`gh_sheet_traits`, relus si la partition change). Gestes purgés après 90 jours avec la télémétrie.

## Plantages et événements (`src/ghosthands/telemetry/`)

- `POST /telemetry` (compte facultatif, 120 envois par heure et par installation) : `{install_id, platform, version,
  events: [{name, at?}] (50 max), crashes: [{message, stack, fatal}] (5 max)}`. `name` fait partie d'une liste fermée
  (`Name` du service) ; un `at` futur ou de plus de 90 jours devient l'heure de réception.
- Un plantage est regroupé par empreinte (message et 4 premières lignes de la pile, adresses et numéros de ligne
  ignorés) et version de l'app : `count` et `last_at` montent à chaque répétition.
- Admin `GET /api/admin/music/telemetry?days=7` : parcours (installations distinctes par étape), installations actives
  par jour, 50 plantages les plus graves. Onglet « Santé de l'app » de music.chapote.fr/admin.
- Purge toutes les 6 h de ce qui a plus de 90 jours.

## Progression (`src/ghosthands/progress/`)

Compte connecté seulement. `day` est la date du téléphone (à un jour au plus de celle du serveur, sinon 422 `bad_day`).

| route | rôle |
|---|---|
| `POST /practice` | `{day, seconds (1-3600), sheet_id?, tempo (10-190), full_pass}` : ajoute le temps au jour et au morceau du catalogue ; `full_pass` à 100 % du tempo ou plus marque le morceau maîtrisé (pour toujours) ; le temps compté est borné par le temps réellement écoulé entre l'envoi précédent du compte (ou la connexion de l'appareil) et celui-ci, plus 5 s (`gh_practice_clocks`) ; 204 |
| `GET /progress?day=` | `streak` (jours consécutifs d'au moins 60 s, jusqu'à hier tant qu'aujourd'hui n'est pas joué ; un jour gelé relie la série sans la faire monter), `best_streak`, `today_seconds`, `total_seconds`, `week` (7 jours), `history` (7 jours sans abonnement, tout l'historique avec, un an au plus) et `history_full`, `mastered`, `songs` (20 derniers : temps, meilleur tempo, maîtrisé), plus les récompenses : `points`, `freezes`, `max_freezes`, `frozen` (jours gelés de la semaine), `moment` (dernier moment fort pas vu : `{id, kind: milestone\|mastered\|freeze_used\|freeze_won, points, n, title}` ou null), `ring` (choisi), `rings` (achetés), `all_rings`, `costs` |

## Récompenses (`src/ghosthands/rewards/`)

Points gagnés en jouant, jamais achetés ni dépensés pour liker, commenter ou voter. Journal `gh_points` (solde = somme,
une ligne par compte, raison et référence : un gain ne compte qu'une fois), gels `gh_freezes`, anneau choisi
`gh_profiles.ring` (rendu avec chaque profil public, `ring`).

- Gains : 1 point par minute du jour (30 au plus), passage complet d'un morceau 5 (une fois par morceau et par jour,
  5 par jour, séance d'au moins 20 s comptées), morceau maîtrisé 50 (une fois), paliers de série 3, 7, 14, 30, 60,
  100, 365 jours.
- Gels (2 au plus) : un gagné tous les 7 jours de série, un offert par semaine aux abonnés (posé à `GET /progress`),
  ou acheté. Posés d'office, à `GET /progress`, `POST /practice` et au rappel de 19 h, sur les jours manqués depuis le
  dernier jour couvert, s'il y en a assez pour tous ; sinon la série est perdue et les gels restent.
- Dépenses (`costs`) : gel 200, partie Difficile au-delà de l'essai du jour ou Deathmatch/Speedrun pour un compte
  gratuit 30 (`points: true` sur `POST …/game/runs` ; l'essai Difficile du jour passe d'abord ; 403
  `not_enough_points`), anneau d'avatar 300 (une fois).

| route | rôle |
|---|---|
| `POST /rewards/freeze` | achète un gel ; 409 `not_enough_points` ou `freezes_full` ; `{points, freezes}` |
| `PUT /rewards/ring` | `{ring}` parmi `all_rings` (acheté au premier choix) ou null ; 422 hors liste, 409 `handle_required` ou `not_enough_points` ; `{points, ring, rings}` |
| `POST /rewards/moments/{id}/seen` | marque vus ce moment et les précédents ; 204 |

60 achats ou marquages par heure et par compte au plus (429).

## Rappels (`src/ghosthands/notify/reminders.py`)

- `PUT /push` accepte `utc_offset` (minutes, -720 à 840), le décalage horaire du téléphone.
- Série (`streak`) : toutes les 15 min, un compte dont il est 19 h sur le téléphone (UTC+1 sans décalage connu), dont
  la série d'au moins 2 jours tient jusqu'à hier (jour joué ou gelé) et qui n'a pas encore joué aujourd'hui, reçoit un
  rappel qui ouvre l'accueil (`/`), une fois par jour.
- Morceau du jour (`songday`) : à chaque élection, tous les comptes avec un téléphone sauf l'auteur (qui reçoit `daily`).
- Score battu (`scores`, événement `beaten`) : voir les défis.
- Relance (`comeback`, `notify/comeback.py`) : à midi sur le téléphone, un compte qui n'a pas ouvert l'app depuis 3, 7, 14
  puis 30 jours, et ensuite tous les 30 jours (`STEPS`, `REPEAT`), reçoit un message qui ouvre l'accueil. Les 8 textes
  (`texts.COMEBACK`) se suivent d'une relance à l'autre, puis recommencent. Un palier manqué ne se rattrape pas. Une app
  antérieure à la 0.2.0, ou plus ancienne que le dernier build publié, reçoit à la place l'invitation à se mettre à jour
  (`texts.COMEBACK_UPDATE`). Rien ne part dans les 12 h qui suivent un like, un message ou un autre événement. Le
  morceau du jour saute un compte relancé depuis moins de 12 h ou qui va l'être dans les 12 h (`comeback.reserved`) ; le
  rappel de série, un compte relancé depuis moins de 12 h. Dernier envoi : table `gh_comebacks`.

## Défis (`src/ghosthands/game/challenges.py`)

| route | rôle |
|---|---|
| `POST /challenges` | `{handle, sheet_id, level}` : défie un ami (403 `not_friends`) de battre son meilleur score sur ce morceau et ce mode (409 `no_score` sans score) ; push `challenge` vers `/game/{id}?level=` ; 30 par heure ; 201 `{id, score}` |
| `GET /challenges` | défis reçus des 30 derniers jours : `from`, `sheet_id`, `title`, `level`, `score`, `beaten` |

Un nouveau meilleur score marque gagnés les défis reçus qu'il bat, et prévient (`beaten`, type `scores`, une fois par
jour, morceau et mode) chaque ami que ce score vient de dépasser.

## Plan du site (`src/ghosthands/web/sitemap.py`)

`GET /api/music/sitemap.xml`, servi en `music.chapote.fr/sitemap.xml` par `music/nginx.conf` et annoncé dans
`robots.txt` : pages publiques fixes, fiche `/s/<slug>` de chaque morceau publié (date de dernière modification) et
profil `/u/<handle>` de chaque joueur non masqué qui a au moins une partition partagée.

## Pages web publiques

- `music.chapote.fr/u/<handle>` : profil public (nom, bio, partitions partagées) lu sur `GET /api/music/app/users/{handle}`,
  avec « Ouvrir dans l'app » (`ghosthands://u/<handle>`).
- Fiche d'un morceau `/s/<slug>` : classement du jeu (top 10 par niveau) de la partition affichée, lu sur
  `GET /api/music/app/sheets/{id}/game`, pseudos liés à leur profil web.

## Parrainage (`src/ghosthands/referral/`)

- Code = @pseudo du parrain. `GET /api/music/app/referral` → `{code, invited, rewarded, referred_by, can_redeem,
  reward_days}` ; `POST /api/music/app/referral {code}` (10/h) → même réponse, ou 404 `unknown_code`, 400 `own_code`,
  409 `already_referred`, 403 `account_too_old` (compte de plus de 30 jours).
- Récompense quand l'invité atteint 60 s de pratique dans une journée (`POST /practice`) : un mois de Joueur offert
  (`music_pro_gifts`, prolonge un cadeau en cours, Créateur reste Créateur, un cadeau sans fin n'est pas touché) à
  l'invité, et au parrain dans la limite de 12 par an. Push `referral` au parrain, `referral_welcome` à l'invité.

## Dernier build publié (`src/ghosthands/release/`)

`GET /api/music/app/release` (public, 5 min de cache) → `{android: {build, version}, ios: {build, version}}` : le
dernier build disponible pour tous sur chaque store. Saisi par un admin de music dans l'onglet « Santé de l'app »
(`GET/PUT /api/admin/music/release/{android|ios} {build, version}`), ou par le workflow « Build publié Ghost Hands »
(`ghosthands-release.yml`, script `api/scripts/ghosthands_release.py`). L'app dont le build est plus ancien affiche
« Nouvelle version disponible » avec un bouton vers son store.

## Avis des testeurs (`src/ghosthands/feedback/`)

Compte connecté seulement ; 20 envois par heure et par compte. `platform`, `version` et `device` accompagnent chaque envoi.

| route | rôle |
|---|---|
| `POST /feedback` | `{kind: bug\|idea\|other, body, screen?, song? (s<id>\|p<id>), platform, version, device}` : 201 `{id}`, chaque admin de music reçoit une notification |
| `PUT /feedback/{id}/image` | capture (12 Mo au plus) de son propre avis, réduite, ré-encodée et gardée en base ; seule la route admin la sert |
| `GET /feedback` | ses 20 derniers avis : statut, `messages` (`{id, team, body, created_at}`, du plus ancien au plus récent) et `reply`, dernière réponse de l'équipe |
| `POST /feedback/{id}/messages` | `{body}` sous son propre avis : 201 avec l'avis à jour, qui repasse à `new` ; chaque admin de music est prévenu |
| `GET /feedback/ask` | `{due}` : vrai à partir d'une heure d'utilisation, tant que la demande de notes ne s'est jamais affichée ; `POST /feedback/ask/seen` l'enregistre. L'utilisation est la somme des écarts de 10 min au plus entre deux événements du compte, et du temps joué donné par `play_end` au-delà (`gh_events`, 90 jours) |
| `POST /feedback/rating` | `{overall?, ease?, sound? (1 à 5, une au moins), body?}` |
| admin `GET /api/admin/music/feedback?status=new\|doing\|done&offset=` | avis avec auteur et sa dernière activité dans l'app (`last_seen_at`), téléphone, écran, morceau |
| admin `GET …/ratings` | nombre de notes et moyenne par question |
| admin `PATCH …/{id}` | `{status?, reply?}` : `reply` s'ajoute à la discussion et fait passer un avis `new` à `doing` si `status` manque ; l'auteur est prévenu d'une réponse, ou d'un bug réglé (`data.url` = `/feedback`) |
| admin `GET …/{id}/image` | la capture |
| service `GET /api/music/service/feedback?status=&offset=`, `GET …/{id}/image` | lecture par un agent, Bearer `MUSIC_INGEST_TOKEN` : mêmes avis, sans le nom de l'auteur |
| service `POST …/{id}/reply` | `{body}` : réponse de l'équipe, mêmes effets que celle d'un admin (le testeur est prévenu) ; 10 par heure |

## Bêta de l'app

- `POST /api/music/beta` (compte connecté) : une inscription par compte. La première offre le forfait Créateur sans date
  de fin (`music_pro_gifts`, retirable dans l'admin Membres).
- Android, `GH_PLAY_TRACK` choisit la piste des testeurs : `internal` (liste d'e-mails de la Play Console tenue à la
  main, statut `invited` posé dans l'admin) ou `alpha` (test fermé ouvert au groupe public `GH_BETA_GROUP`
  @googlegroups.com : la Play Console n'accepte pas un groupe Workspace d'un autre domaine que le compte développeur).
  En `alpha`, chaque inscrit Android est invité et reçoit l'e-mail dès l'inscription (`service.welcome`, rattrapé au
  passage horaire), et son adresse est ajoutée au groupe `GH_BETA_TESTERS_GROUP` (Cloud Identity, par le compte de
  service Google Play, rôle « Administrateur de groupes », `tester_added_at`). Si ce groupe, membre du groupe public,
  suffit au Play Store, `GH_BETA_JOIN_STEP=false` retire l'étape « rejoindre le groupe » ; sinon /beta et l'e-mail
  montrent rejoindre puis installer. `GET /api/music/beta` renvoie `play_url` et `group_url` (null sans cette étape).
- E-mails tous automatiques (`ghosthands/beta/service.py`, passage au démarrage puis à chaque heure pile) : accès dès
  l'inscription (iPhone : lien TestFlight public ; Android en `alpha`), sauf à qui a déjà relié l'app sur sa
  plateforme ; relance unique 7 jours après si toujours pas connecté ; testeurs prévenus avec le lien du test interne :
  un e-mail unique du passage au test fermé (`moved_at`). Un envoi raté pose `email_failed_at` et se réessaie au
  passage suivant. L'admin ne fait que lire : `GET /api/admin/music/beta` donne `mails` (type, date, destinataire,
  objet, texte recomposé) et `email_failed_at` ; `GET /api/admin/music/beta/move` le nombre restant à prévenir et un
  exemple.
