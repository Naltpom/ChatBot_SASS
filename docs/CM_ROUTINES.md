# Publier depuis une routine (claude-cloud) par cm.chapote.fr

Une seule API pour Instagram, TikTok et YouTube : `https://cm.chapote.fr/api/cm`, en-tête
`Authorization: Bearer <CM_SERVICE_TOKEN>` (agit au nom de `CM_SERVICE_USER_EMAIL`). Le jeton ne s'écrit
jamais dans un fichier commité, un log ou un message.

## 0. `org_id` : un tiroir, plus une équipe (fusion du 01/12/2026, docs/CM_FUSION_SPEC.md)
Dans cm, tout ce qui est à une personne (comptes, groupes, publications, Drive) est dans SON tiroir. Le paramètre
`org_id` (requêtes et réponses) désigne un tiroir, relatif à la personne du jeton :
- absent ou `null` : mon tiroir (celui de `CM_SERVICE_USER_EMAIL`) ; **c'est le cas normal des routines** ;
- `-N` (négatif) : le tiroir de la personne N, qui m'a partagé un groupe (seulement les comptes de ce groupe, au rôle
  du partage) ;
- un `org_id` > 0 (ancienne équipe, ex. `3` dans les `cm.json` déjà commités) est **accepté et toujours traduit**, sur
  toutes les routes cm : équipe migrée → le tiroir de la personne qui a reçu ses données (`cm_migrated_teams`), sinon le
  tiroir du propriétaire de l'équipe (moi : `null` ; une autre personne : `-N`, 404 sans partage), même si l'équipe
  change ensuite de propriétaire sur chapote.fr. Il n'y a plus de chemin d'équipe dans cm (migration appliquée et
  ménage fait le 01/12/2026 : docs/CM_FUSION.md) ; seuls les modules TikTok / YouTube de l'Espace client chapote.fr
  gardent leurs équipes.
- Les réponses (`GET /accounts`, `GET /posts`, `POST /posts`, `/spaces`…) donnent ce même identifiant relatif : `null`
  pour les comptes et publications de Nathan (jamais plus `3`).
- `GET /spaces` → `[{org_id: null, …}]` (mon tiroir) puis un élément par personne qui m'a partagé un groupe
  (`org_id: -N`, `name` « Comptes de <nom> », `owner: false`, `cm_role` = mon rôle le plus haut, `accounts` = nombre de
  comptes partagés).
- Un `slug` désigne un compte parmi TOUS ceux que le jeton voit : si deux comptes visibles ont le même (le mien et
  celui d'une personne qui me l'a partagé), `POST /posts` et `POST /posts/{id}/targets` répondent **409** « Plusieurs
  comptes « … » parmi vos comptes : donnez « account_id » » (jamais un choix au hasard) ; donner alors `account_id`
  (ou l'`org_id` du bon tiroir).

## 1. Comptes : des noms lisibles, pas des numéros
`GET /accounts` (ou `?org_id=<tiroir>`, voir section 0) → `[{platform, id, slug, name, can_publish, mode, org_id, …}]`.
`slug` est le nom lisible et stable du compte : `instagram:@ghosthands.music`, `tiktok:@ghosthands.music`,
`youtube:@ghosthandsmusic` (pseudo de la plateforme ; TikTok : lu auprès de TikTok au premier affichage). C'est lui
qu'on écrit dans `compte.json` (`diffusion.comptes_cm`), jamais l'`id`. Tiroirs visibles : `GET /spaces`.

## 2. Programmer une vidéo (au dépôt, pas à l'heure)
1. `POST /posts` `{org_id?, title, caption, file_name, video_size, ref, targets: [...]}` → `{post_id, part_count, part_size}`
   - `org_id` : à omettre (mon tiroir) ; un ancien `3` est encore traduit (section 0).
   - `ref` (recommandé) : « compte/id » de la vidéo (le même que `infos.json` → `compte` + `id`). Relie la publication à
     sa vidéo du Drive (bibliothèque : « Programmée », fiche vidéo : lien Drive) et **refuse un doublon** : tant qu'une
     publication non annulée porte cette référence, 409 :
     `{"detail": {"code": "duplicate_ref", "post_id": …, "message": "…"}, "code": "conflict", "message": "Conflit avec l'état actuel."}`.
     Lire `detail.code` (le `code` de premier niveau vaut `conflict` pour toute 409) et réutiliser le post
     `detail.post_id` (corps d'erreur : section 2 bis, « Erreurs »).
     Une publication retirée par une personne garde sa référence (section 3, `POST /posts/{id}/targets`), sauf une
     référence `proto-cut/…` (clip de Clip Maker) : retirée ou annulée, elle la libère et le clip peut être reprogrammé.
   - `archive` (contes seulement) : `{dossier: "KHM-040 — Le Voleur", partie: "2"|"longue", id: "khm-040", titre: "Le Voleur"}`
     → rangé dans `contes/<dossier>/` (voir section 8). Pour les autres comptes, rien à donner.
   - `rights` : droits d'auteur de l'œuvre jouée, `"public_domain"` | `"protected"` | `"unknown"` (absent = non précisés),
     et `rights_note` (texte libre, 300 car., ex. « reprise — Wicked, Stephen Schwartz »). Modifiables ensuite par
     `PATCH /posts/{id} {rights, rights_note}`, quel que soit le statut. Une chaîne YouTube réglée « domaine public
     seulement » (page Comptes, ou `PATCH /accounts/youtube/{id} {public_domain_only}`) refuse toute cible sur un post
     qui n'est pas `public_domain` (non précisé compris) : `422 {"code": "rights_protected", "message": …}` — à la
     création, à l'ajout d'une cible (`POST /posts/{id}/targets`) et au passage d'un post visant cette chaîne en
     `protected`/`unknown` (`PATCH`). Un post `protected`/`unknown` porte `rights_warning` (bandeau dans cm) ; sa
     publication déclenche une notification « ⚠️ Œuvre protégée publiée » (app mobile). `infos.json` reprend `droits`
     et `droits_note`.
   - cible : `{platform, account: "tiktok:@pseudo", scheduled_at: "2026-12-24T17:30:00Z", options}` (UTC ; `null` =
     tout de suite). `account_id` reste accepté.
   - options TikTok : `{mode: "direct"|"draft", privacy_level: "PUBLIC_TO_EVERYONE"|…, allow_comment, allow_duet,
     allow_stitch, brand_organic, brand_content, caption? (= title), hashtags?: [], fallback_draft?}` — `fallback_draft: true` = le repli de
     `tiktok.py` : si TikTok refuse la visibilité (application pas encore auditée), la vidéo repart en brouillon
     dans l'app TikTok (`notice` de la cible l'indique) au lieu d'échouer. `cover_timestamp_ms?` : miniature = l'image de
     la vidéo à cet instant (ms ; publication directe seulement, TikTok n'accepte pas d'image à part).
   - options YouTube : `{title?, description?, tags: [], category_id: "10", default_language?: "fr",
     default_audio_language?: "fr", privacy_status: "public"|"unlisted"|"private", made_for_kids: false,
     synthetic_media: false, notify_subscribers: true, license?: "youtube"|"creativeCommon", embeddable?: true,
     public_stats_viewable?: true, recording_date?: "AAAA-MM-JJ", paid_product_placement?: false,
     playlists?: [{id} | {title}], first_comment?: "…", publish_at?, format?: "short"|"long"}` — mêmes options
     pour un Short et pour une vidéo longue (« Vidéo YouTube : Short ou vidéo longue » ci-dessous). Une clé absente
     ou `null` prend la valeur de la colonne « Si absent » du tableau, sauf `made_for_kids` (obligatoire).
     `youtube_upload` (avancement, section 3) est écrit par cm : ne pas l'envoyer.
   - options Instagram : `{caption?, hashtags?: [], collaborators?: ["pseudo"], share_to_feed: true, thumb_offset_ms?}` —
     `thumb_offset_ms` : couverture = l'image de la vidéo à cet instant, si aucune image n'est envoyée par `PUT /cover`
   - options Podcast : `{title?, description?, episode_number?, season_number?, episode_type?: "full"|"trailer"|"bonus",
     explicit?: true|false|null}` — textes de l'épisode créé à l'heure (section 13). Une valeur du mauvais type (titre
     qui n'est pas un texte, `explicit` qui n'est pas un booléen) → 400 « Podcast : … ».
   - Champs propres à chaque plateforme, limites et replis (champ absent = repli) :

     | Plateforme | Champ | Limite | Si absent |
     |---|---|---|---|
     | TikTok | `caption` (ou `title`) | 2 200 caractères (UTF-16), hashtags compris | `caption` commune du post, sinon `title` du post |
     | TikTok | `hashtags` | ajoutés à la fin s'ils manquent | aucun |
     | YouTube | `title` | 100 caractères, sans `<` `>` | `title` du post |
     | YouTube | `description` | 5 000 octets, sans `<` `>` | `caption` commune |
     | YouTube | `tags` | 500 caractères au total, sans `,` | aucun |
     | YouTube | `category_id` | nombre de 1 à 3 chiffres (`"10"` = Musique) ; le site et l'app de cm proposent les 15 catégories que YouTube laisse choisir : 1, 2, 10, 15, 17, 19, 20, 22, 23, 24, 25, 26, 27, 28, 29 | `"22"` |
     | YouTube | `default_language` | code langue (`fr`, `en`, `pt-BR`) | non précisée |
     | YouTube | `default_audio_language` | code langue | celle de `default_language` |
     | YouTube | `privacy_status` | `public`, `unlisted` ou `private` | `public` |
     | YouTube | `made_for_kids` | obligatoire (règle YouTube) | — refusé (400) |
     | YouTube | `synthetic_media` | booléen (contenu modifié ou synthétique réaliste) ; écrit chez YouTube, jamais relu (YouTube ne le renvoie pas) | `false` |
     | YouTube | `notify_subscribers` | booléen ; part avec l'envoi de la vidéo, ne se change plus ensuite (400) | `true` |
     | YouTube | `license` | `youtube` ou `creativeCommon` | `youtube` |
     | YouTube | `embeddable`, `public_stats_viewable` | booléens (intégration, statistiques publiques) | `true`, `true` |
     | YouTube | `recording_date` | `AAAA-MM-JJ` (une date et heure ISO est ramenée à son jour) | aucune |
     | YouTube | `paid_product_placement` | booléen (placement de produit payant) | `false` |
     | YouTube | `playlists` | 5 au plus, `{id}` (2 à 64 lettres, chiffres, `_` ou `-`) ou `{title}` (150 caractères), doublons retirés | aucune |
     | YouTube | `first_comment` | 10 000 caractères ; posté à la sortie | aucun |
     | YouTube | `format` | `short` (180 s au plus, sinon 400) ou `long` (« Vidéo YouTube : Short ou vidéo longue ») ; ne se change plus une fois la vidéo envoyée à YouTube (400) ; jamais repris d'une cible à la suivante | selon la durée |
     | YouTube | `publish_at` | date ISO, gardée en UTC si la vidéo est publique, retirée sinon ; choix « Planifiée » du composeur, jamais lu pour la sortie : la vidéo sort à `scheduled_at` de la cible | aucune |
     | Instagram | `caption` | 2 200 caractères, 30 hashtags au plus | `caption` commune |
     | Instagram | `hashtags` | ajoutés à la fin s'ils manquent (compte dans les 30) | aucun |
     | Instagram | `collaborators` | 3 pseudos au plus (invitation de collaboration) | aucun |
     | Instagram | `share_to_feed` | booléen | `true` |
     | Podcast | `title` | 255 caractères | `title` du post (coupé à 255) |
     | Podcast | `description` | 4 000 caractères | `caption` commune, sinon `title` du post (coupée à 4 000) |
     | Podcast | `episode_number`, `season_number` | entier de 1 à 100 000 | aucun |
     | Podcast | `episode_type` | `full`, `trailer` ou `bonus` | `full` |
     | Podcast | `explicit` | `true`, `false` ou `null` | `null` = réglage de l'émission |
2. `PUT /posts/{id}/parts/{n}` (octets bruts, morceaux de `part_size`, dans l'ordre ; renvoyer un morceau déjà reçu est sans effet)
3. `PUT /posts/{id}/cover` (facultatif ; JPEG/PNG ≤ 8 Mo) → couverture Instagram (`cover_url`) et miniature d'une
   vidéo YouTube longue (« Vidéo YouTube : miniature, playlists, premier commentaire » ci-dessous) ; gardée sur le serveur jusqu'à la publication (`GET /posts/{id}` →
   `has_cover`), renvoyable tant que la cible Instagram n'est pas partie. Une seule couverture par publication : la
   même image sert aux deux.
4. `POST /posts/{id}/submit` → vérifie la vidéo pour chaque compte, puis programme.

### Vidéo YouTube : Short ou vidéo longue
Sans option `format` (ou à `null`), cm décide d'après la durée : jusqu'à `GET /config` → `youtube_max_duration_sec`
(180 s) la vidéo est un **Short**, au-delà une **vidéo longue**. `format: "long"` traite en vidéo longue une vidéo de
180 s ou moins (lien `watch?v=`, miniature, envoi anticipé, comme au-delà de 180 s) ; `format: "short"` garde le
traitement d'un Short. YouTube classe lui-même en Short toute vidéo verticale ou carrée de 3 min au plus, quel que
soit ce choix : `format` dit seulement comment cm la traite (lien, miniature, envoi anticipé). Une fois la vidéo
envoyée à YouTube (envoi anticipé compris), `format` ne se change plus : `PATCH /targets/{id}` → 400 « YouTube : le
format (Short ou vidéo) ne se change plus après l'envoi. » ; valeur inconnue → 400 « YouTube : format inconnu
(« short » ou « long »). » ; `format: "short"` pour une vidéo de plus de 180 s → 400 « YouTube : un Short dure 3 min
au plus. » au `submit`, à l'ajout d'une cible, au remplacement de la vidéo, au `PATCH /targets/{id}` et à l'envoi
d'une vidéo de la bibliothèque (cible `FAILED`, `invalid_video`). Clés de `GET /config` :
- `youtube_max_duration_sec` : 180, durée maximale d'un Short ;
- `youtube_long_max_duration_sec` : 43200 (12 h, limite de YouTube), durée maximale d'une vidéo longue ;
- `features.youtube_long` : vidéo longue acceptée ; `features.youtube_edit` : cible publiée modifiable, couverture
  reposée en miniature, remplacement de la vidéo (`replace`), relecture de YouTube Studio ; `features.youtube_captions` :
  sous-titres ; `features.youtube_playlists` : options `playlists` et `first_comment` ; `features.youtube_format` :
  option `format`. Absentes : cm ne le fait pas.

Le parcours d'inscription « discussion » garde la limite des Shorts (180 s) dans les limites qu'il affiche : sa
publication de test part 3 min plus tard, trop tôt pour l'envoi anticipé d'une vidéo longue.

Une chaîne non vérifiée par YouTube n'envoie pas plus de 15 min. `GET /accounts` → chaque compte YouTube porte
`long_uploads`, relu au relevé des statistiques de la chaîne (`status.longUploadsStatus` de YouTube) : `allowed`
(vérifiée), `eligible` (peut se faire vérifier sur youtube.com/verify), `disallowed`, ou `null` (pas encore relevé).
Au `submit` (et à l'ajout d'une cible ou au remplacement de la vidéo), une vidéo de plus de 15 min est refusée pour une
chaîne `eligible` ou `disallowed` ; `null` : acceptée, YouTube tranche à l'envoi (refus → cible `FAILED`, « Vidéo
refusée par YouTube : trop longue. »).

Lien de la cible publiée (`url`) : `https://youtube.com/shorts/<id>` pour un Short, `https://www.youtube.com/watch?v=<id>`
pour une vidéo longue. Une vidéo longue suit le planning comme un Short (`scheduled_at`, `PATCH`, annulation, `retry`) ;
seuls l'envoi anticipé et la miniature lui sont propres.

### Vidéo YouTube : prérequis `youtube.force-ssl`
Tout ce qui touche une vidéo déjà chez YouTube passe par des appels qui exigent la permission Google
`youtube.force-ssl` (`youtube.upload` ne suffit pas) : envoi anticipé, modifications après l'envoi, sous-titres,
playlists, premier commentaire. `GET /accounts` → `missing_scopes` liste les permissions que cm demande et que la
chaîne n'a pas encore données : reconnecter la chaîne les accorde. Sans `youtube.force-ssl` :
- une vidéo longue part **à l'heure** (pas d'envoi anticipé) ;
- `PATCH /targets/{id}` d'une cible publiée → 409 « YouTube : reconnectez la chaîne pour modifier une vidéo publiée. » ;
  `playlists` ou `first_comment` donnés par `PATCH` → 409 « YouTube : reconnectez la chaîne pour ajouter la vidéo à une
  playlist ou poster un commentaire. » (donnés à la création : gardés, état `pending` avec ce message dans
  `options.youtube_upload`, envoyés après la reconnexion) ;
- sous-titres → 409 « YouTube : reconnectez la chaîne pour ajouter ou retirer des sous-titres. ».
La miniature (`thumbnails.set`) ne demande que `youtube.upload`.

### Vidéo YouTube longue : envoi anticipé
YouTube met de quelques minutes à plus d'une heure à traiter une vidéo longue : envoyée à l'heure, elle sortirait en
retard. Une cible YouTube est donc envoyée **dès sa programmation** (au passage suivant du planificateur, chaque minute)
quand : vidéo longue (plus de 180 s, ou `format` `long`), `privacy_status` `public` (ou absent), sortie à plus
d'1 h, chaîne avec `youtube.force-ssl`, publication programmée de YouTube active (Administration → Diffusion,
section 3 « À publier à la main »). La vidéo part en privé avec `status.publishAt` = `scheduled_at` : YouTube la
rend publique à l'heure. Une cible
que la publication refuserait (compte provisoire, réseau fermé, limite d'envois) n'est pas envoyée à l'avance : elle
part à son heure, avec ses règles. Sinon (vidéo non publique, sortie à moins d'1 h) : envoi à l'heure, comme un Short.
Deux envois anticipés au plus par passage, et deux en cours au plus pour tout cm : les suivants partent aux passages
suivants (une vidéo longue pèse parfois plusieurs Go ; sa copie se fait dans la tâche d'envoi).
- La cible reste `SCHEDULED` jusqu'à son heure ; l'avancement est dans `options.youtube_upload` (section 3).
- Refus de YouTube pendant l'envoi ou le traitement → cible `FAILED` **avant l'heure** (`fail_reason`,
  `error_message`) ; `POST /targets/{id}/retry` renvoie toute la vidéo.
- À l'heure : cible `PUBLISHED` dès que YouTube l'a rendue publique, `published_at` = heure prévue, un seul envoi en
  tout ; la vidéo déjà chez YouTube (ou en cours d'envoi) n'a plus besoin du fichier du post. Envoi interrompu par
  un redémarrage de cm, ou sans nouvelles de sa tâche depuis 10 min (base injoignable) : relancé depuis la copie de la
  vidéo s'il a commencé depuis moins de 3 h, sinon cible `FAILED` (« Envoi de la vidéo vers YouTube interrompu.
  Relancez la publication. ») ; une tâche encore vivante qui finit son envoi après la relance supprime la vidéo
  qu'elle vient de créer, une seule reste chez YouTube. Encore privée 30 min après l'heure (projet Google pas audité) : `PUBLISHED` quand même, `notice` « YouTube a
  gardé la vidéo privée : … Passez-la en public depuis YouTube Studio. ».
- Avant la sortie, ce qui change dans cm est reporté sur la vidéo au passage suivant :
  - cible annulée, en pause, à publier à la main, en échec, ou post annulé → vidéo supprimée de YouTube ; de même pour
    une cible encore programmée que la publication arrêterait à son heure : publication programmée de YouTube coupée
    (Administration → Diffusion), droit retiré au propriétaire du compte, compte provisoire (elle n'est plus envoyée à
    l'avance, et à son heure suit les règles de la publication : « à publier à la main », pause…) ; une vidéo déjà
    sortie, ou à moins de 2 min de sa sortie, ne l'est jamais : cible notée publiée, ou `notice` « Publication annulée
    trop tard : la vidéo est déjà sortie sur YouTube. » si elle a été annulée. Changement survenu pendant l'envoi :
    la vidéo est supprimée dès que YouTube l'a reçue (il la traite encore, elle n'est pas sortie), même après son
    heure ; pour une cible encore programmée que seule la publication arrêterait, seulement si sa sortie n'est pas
    passée de plus de 10 s. Une cible encore programmée dont la vidéo n'a pas pu être retirée à temps, ou dont l'envoi n'est pas fini
    à son heure, n'est pas arrêtée à son heure (ni « à publier à la main », ni en pause) : elle suit l'envoi puis la
    sortie de YouTube jusqu'à `PUBLISHED`, `notice` « YouTube : la vidéo est sortie malgré l'arrêt de la
    publication, faute d'avoir pu être retirée de la chaîne à temps. » ;
  - nouvelle heure (à plus de 2 min) → `publishAt` déplacé ; plus proche, cm la rend publique lui-même à l'heure ;
  - `privacy_status` `unlisted` ou `private` → `publishAt` retiré, même à moins de 2 min de l'heure, la vidéo reste
    privée et prend sa visibilité à l'heure ;
  - « Publier maintenant » → publique tout de suite, `published_at` = maintenant ;
  - textes et réglages → seuls les champs changés dans cm, après lecture de la vidéo (un champ modifié dans YouTube
    Studio et pas dans cm est gardé).
- Une erreur de YouTube sur ces reports (quota…) est retentée 30 min plus tard, avec sa `notice` ; une chaîne qui a
  perdu `youtube.force-ssl` : `notice` « YouTube : reconnectez la chaîne pour que cm reporte vos changements sur la
  vidéo déjà envoyée. », retenté au passage suivant.
- `POST /targets/{id}/retry` d'une cible dont la vidéo est encore programmée chez YouTube, même notée en échec par cm
  (traitement trop long, vidéo introuvable à une lecture) : la vidéo est supprimée d'abord (déjà absente : rien à
  faire) ; déjà sortie → 409 « YouTube : la vidéo est déjà sortie sur la chaîne. Un nouvel essai la publierait une
  deuxième fois. » ; suppression impossible → 409 « YouTube : la vidéo déjà envoyée n'a pas pu être retirée de la
  chaîne. Reconnectez la chaîne puis relancez : un nouvel essai maintenant la publierait deux fois. ».
- Déconnexion de la chaîne (ou effacement RGPD du compte) : ses vidéos envoyées à l'avance et pas sorties sont
  supprimées de YouTube avant que cm efface ses jetons (les cibles, annulées par la déconnexion, sont renvoyées si la
  chaîne est reconnectée à temps). Suppression impossible → `notice` sur la cible « YouTube : la vidéo déjà envoyée n'a
  pas pu être retirée de la chaîne avant sa déconnexion. Supprimez-la dans YouTube Studio, sinon elle sortira à son
  heure. », et `warning` de la réponse de la déconnexion « Une vidéo déjà envoyée à YouTube n'a pas pu être retirée :
  supprimez-la dans YouTube Studio, sinon elle sortira à son heure. ».

### Vidéo YouTube : miniature, playlists, premier commentaire
- **Miniature** (vidéo longue, `format` `long` compris ; un Short garde l'image choisie par YouTube) : la couverture de
  `PUT /posts/{id}/cover` est posée par `thumbnails.set` dès que YouTube a l'id de la vidéo (envoi anticipé ou à
  l'heure). Image envoyée telle quelle jusqu'à 2 Mo, sinon réencodée en JPEG de 1280×720 au plus sous 2 Mo ; 16:9
  conseillé (1280×720). Une nouvelle couverture est reposée, avant comme après la sortie. Refus de YouTube (chaîne non
  vérifiée) → la vidéo part quand même avec la miniature de YouTube, `notice` « YouTube a refusé la miniature
  personnalisée (chaîne à vérifier sur youtube.com/verify) : la vidéo garde celle choisie par YouTube. », sauf si la
  cible a déjà une autre `notice` ; erreur passagère : retentée 30 min plus tard.
- **Playlists** (`playlists`, 5 au plus) : `{id}` d'une playlist de la chaîne, ou `{title}` : cherchée parmi les
  playlists de la chaîne (titre sans tenir compte des majuscules), sinon **créée publique**, une seule fois (deux
  vidéos qui demandent la même playlist absente n'en créent qu'une). La vidéo y est ajoutée dès que YouTube a son id
  (envoi anticipé compris) et retirée de celles qui sortent de la liste, avant comme après la sortie. cm ne relit pas
  l'appartenance chez YouTube. Refus de YouTube : état `failed` et son message, pas retenté tant que la playlist reste
  dans la liste ; erreur passagère : retentée 30 min plus tard.
- **Premier commentaire** (`first_comment`) : posté par la chaîne sous sa vidéo à la sortie (cible `PUBLISHED`), une
  seule fois. L'API ne permet pas de l'épingler : `notice` « Épinglez-le dans YouTube Studio : l'API ne permet pas
  d'épingler. ». Commentaires désactivés sur la vidéo → `notice` « YouTube : commentaires désactivés sur la vidéo, le
  premier commentaire n'a pas été posté. », la cible reste publiée. Il ne se change plus après la sortie (409).
- **Sous-titres** : section 3, « Sous-titres d'une cible YouTube ».

### Vidéo YouTube : réglages que l'API n'expose pas
À régler dans YouTube Studio (lien `options.youtube_upload.studio_url`), cm ne peut pas les écrire : restriction
d'âge (lue seulement : `options.youtube_upload.age_restricted`), réglage et tri des commentaires, Première, lieu
d'enregistrement, épinglage d'un commentaire. « Prévenir les abonnés » (`notify_subscribers`) n'existe qu'à l'envoi
de la vidéo. Les traductions du titre et de la description (`localizations`) ne sont pas prises par cm.

### Vidéo YouTube : quotas
- Envois (`videos.insert`) : 100 par jour pour tout le projet Google, hors des 10 000 unités quotidiennes ; cm en
  garde `GET /config` → `youtube_daily_posts` par 24 h et par espace (section 8, fin). Un envoi anticipé
  compte comme un envoi ; un remplacement ou un nouvel essai en refait un.
- Unités (10 000 par jour pour le projet) : `videos.list` 1 (lots de 50 vidéos), `playlists.list` 1 par page de 50,
  `videos.update`, `videos.delete`, `thumbnails.set`, `playlists.insert`, `playlistItems.insert`,
  `playlistItems.delete`, `commentThreads.insert`, `captions.delete` 50, `captions.insert` 400, `captions.update` 450.
- Quota épuisé : erreur passagère, retentée 30 min plus tard ; « Le quota quotidien de l'API YouTube est épuisé.
  Réessayez demain, après 9 h (minuit, heure du Pacifique). » à l'envoi.

### Vidéo YouTube : erreurs

| quand | réponse |
|---|---|
| `submit`, ajout d'une cible ou remplacement de la vidéo | 400 « YouTube : format non pris en charge (MP4, MOV ou WebM). » ; « YouTube : vidéo trop longue ({n} s pour 12 h maximum). » ; « YouTube : chaîne non vérifiée, 15 min au plus. » ; « YouTube : vidéo trop volumineuse. » |
| `POST /posts`, `POST /posts/{id}/targets` ou `PATCH /targets/{id}`, options | 400 « YouTube : indiquez si la vidéo est conçue pour les enfants. » ; « YouTube : visibilité inconnue. » ; « YouTube : licence inconnue. » ; « YouTube : langue invalide (code comme « fr », « en » ou « pt-BR »). » ; « Catégorie YouTube invalide. » ; « YouTube : date d'enregistrement invalide (AAAA-MM-JJ). » ; « YouTube : date de sortie invalide. » ; « YouTube : playlist invalide (son id ou son titre). » ; « YouTube : titre de playlist trop long (150 caractères au plus). » ; « YouTube : 5 playlists au plus. » ; « YouTube : premier commentaire trop long (10 000 caractères au plus). » ; « Titre refusé par YouTube (100 caractères au plus, sans < ni >). » ; « Description refusée par YouTube (5 000 octets au plus, sans < ni >). » ; « Mots-clés refusés par YouTube (500 caractères au plus en tout). » |
| `PATCH /targets/{id}` après l'envoi de la vidéo (anticipé ou publiée) | 400 « YouTube : “Prévenir les abonnés” ne se change plus après l'envoi. » |
| `PATCH /targets/{id}`, cible YouTube publiée | 409 « La vidéo est déjà sortie : sa date ne peut plus changer. » (`scheduled_at` ou `publish_at` différents) ; « YouTube : le premier commentaire part à la sortie de la vidéo, il ne se change plus ensuite. » ; « Cette publication est déjà partie : elle ne peut plus être modifiée. » (publiée à la main, sans envoi par cm) ; « YouTube : reconnectez la chaîne pour modifier une vidéo publiée. » |
| `PATCH /targets/{id}`, `playlists` ou `first_comment` sans `youtube.force-ssl` | 409 « YouTube : reconnectez la chaîne pour ajouter la vidéo à une playlist ou poster un commentaire. » |
| `POST /targets/{id}/retry`, vidéo envoyée à l'avance | 409 « YouTube : la vidéo est déjà sortie sur la chaîne. … » ; « YouTube : la vidéo déjà envoyée n'a pas pu être retirée de la chaîne. … » |
| `PUT /posts/{id}/video` avec `replace` | 409 `already_released` ; « YouTube : la vidéo est en cours d'envoi. Recommencez le remplacement dans quelques minutes. » ; « YouTube : la vidéo déjà envoyée n'a pas pu être retirée de la chaîne. Reconnectez la chaîne puis recommencez le remplacement. » (section 3, « Renvoyer la vidéo d'un post ») |
| sous-titres | section 3, « Sous-titres d'une cible YouTube » |
| vidéo supprimée dans YouTube Studio | avant la sortie : cible `FAILED`, « Vidéo supprimée dans YouTube Studio. » (relecture), ou « La vidéo a été supprimée de YouTube. » (vue en reportant un changement ou à l'heure) ; après : la cible reste `PUBLISHED`, `notice` « Vidéo supprimée dans YouTube Studio. », plus suivie |

## 2 bis. Photo, carrousel, story (Instagram, Page Facebook), son (podcast), sondage, texte long ou fil (Threads), document et profil LinkedIn (`kind`)
`POST /posts` prend `kind` : `"video"` (défaut, tout ce qui précède), `"image"`, `"carousel"`, `"story"`, `"audio"`,
`"text"` (Threads, Facebook et LinkedIn), `"poll"`, `"long_text"`, `"thread"` (Threads seulement), et `"document"`
(LinkedIn seulement). **Lire `GET /config` → `post_kinds`** (`{nature: [plateformes]}`) : une plateforme absente de la
liste d'une nature la refuse (400 « Instagram : impossible de publier … »). Relire `post_kinds` avant de choisir une
nature : il dit quelles natures sont publiables sur quelle plateforme (exemple de réponse : `image: [instagram, threads,
facebook, linkedin]`, `carousel: [instagram, threads, facebook, linkedin]`, `text: [threads, facebook, linkedin]`,
`story: [instagram, facebook]`, `audio: [podcast]`, `document: [linkedin]`, `poll: [threads]`, `long_text: [threads]`,
`thread: [threads]`). Une app qui ne connaît pas une nature l'ignore. `post_kinds` est propre à la personne du jeton :
une nature à `[]` est fermée pour elle (Administration → Utilisateurs, fonctionnalités `kind_image`, `kind_carousel`,
`kind_story`, `kind_text` pour texte, sondage, texte long et fil, `kind_audio`, `kind_document`), et `POST /posts` comme
`POST /posts/{id}/targets` la refusent (403 `{"code": "feature_off", "kind": …}`). La vidéo n'est jamais fermée. Quotas
par compte (table `cm_quotas`, nombre de publications par 24 h glissantes sur un compte cible, pour une plateforme et
une nature ou toutes) : dépassé, 429 `{"code": "quota_reached", "platform", "kind", "limit", "message"}`, sur les deux
mêmes routes et sur les blocs de Chain. Les quotas tiennent les limites des API des réseaux : les règles globales visent
tout le monde, superadmins et compte des routines compris ; une règle personnelle ne peut que baisser la limite (limite
effective = la plus petite de la règle personnelle et de la règle globale qui s'appliquent). Une nature « désactivée
pour tous » l'est aussi pour le compte des routines.
Réseaux ouverts à la personne du jeton : `GET /config` → `platform_access: {tiktok, youtube, instagram, threads,
facebook, podcast, linkedin, twitch}` (fonctionnalités `platform_<réseau>`, docs/CM.md « Accès par réseau »). Une cible sur un
réseau fermé pour elle est refusée par `POST /posts`, `POST /posts/{id}/targets`, la programmation d'un brouillon et
les blocs de Chain (403 `{"code": "platform_off", "platform", "message"}`, rien n'est écrit), comme modifier, publier
maintenant ou relancer une cible. Une cible déjà programmée d'un compte dont le propriétaire perd le réseau ou la
nature passe `PAUSED`, `fail_reason` `platform_off` ou `kind_off` : jamais envoyée, pas finale, ni `retry` (409) ni
nouvelle publication à faire ; elle reprend seule (`SCHEDULED`) si le droit revient avant son heure, sinon passe
`DRAFT` (`fail_reason: "pause_expired"`, à reprogrammer par `POST /posts/{id}/schedule`). `GET /accounts` →
`can_post` (faux : `blocked_reason: "platform_off"`) dit si un compte peut recevoir une cible.
Limites Instagram dans `GET /config` : `instagram_image_max_bytes` (8 Mo), `instagram_carousel_max` (20),
`instagram_story_max_sec` (60) ; Facebook : `facebook_image_max_bytes` (10 Mo) ; Threads : `threads_text_max` (500),
`threads_poll_choices_max` (4), `threads_long_text_max` (10000), `threads_thread_max` (10) ; LinkedIn : `linkedin`
(connexion ouverte : faux sans `LINKEDIN_CLIENT_ID` et `LINKEDIN_CLIENT_SECRET`), `linkedin_text_max` (3000),
`linkedin_max_duration_sec` (1800), `linkedin_image_max_bytes` (10 Mo), `linkedin_carousel_max` (20),
`linkedin_document_max_bytes` (100 Mo) ; découpage : `part_size` (8 Mio).

| nature | envoi | règles Instagram |
|---|---|---|
| `image` (photo du fil) | comme une vidéo : `file_name`, `video_size` (taille de l'image), `PUT /posts/{id}/parts/{n}`, `submit` | JPEG, PNG ou WebP, 8 Mo au plus (PNG et WebP convertis en JPEG par cm avant l'envoi ; transparence → fond blanc). Proportions 4:5 à 1.91:1 (sinon Instagram refuse : cible `FAILED`). Options : `caption`, `hashtags`, `collaborators` (`share_to_feed`, `thumb_offset_ms`, `PUT /cover` ignorés). |
| `carousel` | `items: [{file_name, size}, …]` (pas de `video_size`) → réponse `{post_id, part_size, part_count: 0, items: [{index, part_count}]}` ; chaque élément par `PUT /posts/{id}/items/{index}/parts/{n}` ; puis `submit` | 2 à **10** éléments pour Instagram (Threads : 20), photos et vidéos mélangées, dans l'ordre d'affichage ; photos comme ci-dessus ; vidéos MP4/MOV de 3 s à 15 min, 300 Mo. Une seule publication pour la limite de 100 par 24 h. Instagram recadre toutes les images comme la première. Options : `caption`, `hashtags`, `collaborators`. |
| `story` | comme `image` : un seul fichier, photo **ou** vidéo (reconnue à ses premiers octets) | photo : 8 Mo ; vidéo MP4/MOV de **3 à 60 s**, 100 Mo. **Pas de légende ni de sticker** (lien, sondage, lieu, mention) : l'API ne le permet pas, `caption` est ignorée. Pas de `collaborators` (400). Visible 24 h. |
| `audio` (podcast seulement) | comme `image` : un seul fichier son, `file_name`, `video_size` (taille du son), `PUT /posts/{id}/parts/{n}`, `submit` | ne s'applique pas : seule une cible `podcast` l'accepte (les autres plateformes : 400 « Instagram : impossible de publier un son seul. »). MP3, ou AAC dans un M4A, **gardé tel quel** dans le flux (tags ID3 posés sur le MP3) ; autre format ou fichier sans son → 400 au `submit` (« Son refusé : MP3 ou M4A attendu. », « Ce fichier n'a pas de son. »), post annulé. Sans fichier : 400 « Choisissez un son (MP3 ou M4A). ». |

- **Page Facebook** : `carousel` = post à **plusieurs photos** (2 à 10 photos JPEG ou PNG de 10 Mo, **pas de vidéo** :
  400 « Facebook : photos seulement dans un carrousel (pas de vidéo). » au `submit`, ou à l'ajout de la Page par
  `POST /posts/{id}/targets` : les fichiers déjà reçus sont revérifiés pour la cible ajoutée), texte dans `description` (sinon la
  `caption` commune) ; envoyées sans être publiées puis un post avec `attached_media`, publié tout de suite.
  `story` = photo (JPEG ou PNG, 10 Mo) ou vidéo MP4/MOV de **3 à 60 s**, sans texte (Page Stories API) ; la photo part
  tout de suite, la vidéo est suivie comme un Reel (`options.published_as: "story"`). WebP refusé par Facebook (et
  Threads).
- **Profil LinkedIn** (profil personnel de la personne qui l'a connecté) : `video`, `image`, `text`, `carousel`,
  `document` ; `story`, `audio`, `poll`, `long_text` et `thread` refusés (400). Texte dans `options.text` (sinon la
  `caption` commune, `hashtags` ajoutés), 3 000 caractères au plus (400 « LinkedIn : texte trop long (3000 caractères
  maximum). »), publié tel quel : cm échappe lui-même les caractères réservés de LinkedIn
  (`| { } @ [ ] ( ) < > # \ * _ ~`). `options.visibility` : `PUBLIC` (défaut) ou `CONNECTIONS` (relations seulement) ;
  `options.alt_text` sur une image. Image : JPEG, PNG ou GIF, 10 Mo, WebP refusé (une image de plus de 36 152 320
  pixels, non vérifiée par cm, est refusée par LinkedIn : cible `FAILED`) ; `carousel` : 2 à 20 images, pas de vidéo ;
  vidéo : MP4 de 3 s à 30 min, de 75 Ko à 500 Mo. Le post part en un seul passage à l'heure
  (fichiers envoyés à LinkedIn, puis post créé) → `PUBLISHED`, `external_id` = URN du post, `url` =
  `https://www.linkedin.com/feed/update/<urn>` ; vidéo encore en traitement chez LinkedIn : nouvel essai automatique
  plus tard. Ni statistiques (`stats_metrics.linkedin` = `[]`), ni commentaires, ni messages privés : LinkedIn ne
  donne pas leur lecture à l'app. Jeton refusé ou expiré (60 jours) : compte « à reconnecter », cible `FAILED`.
- **`document` (LinkedIn seulement)** : un PDF, envoyé comme une photo : `file_name`, `video_size` (taille du PDF),
  `PUT /posts/{id}/parts/{n}`, `submit`. Le titre du document est le `title` de la publication, obligatoire. Le texte
  du post reste l'option `text` (sinon `caption`, puis `title`), avec `visibility`. Limites : PDF seulement, 100 Mo
  (`linkedin_document_max_bytes`) et 300 pages. Taille annoncée trop grande : 400 « LinkedIn : document trop lourd
  (100 Mo maximum). » dès `POST /posts`. Au `submit` : 400 et post annulé pour un fichier non PDF, un PDF illisible ou
  protégé, plus de 300 pages. Sans fichier : 400 « Choisissez un document PDF. ». Les autres plateformes refusent la
  nature (400 « Threads : impossible de publier un document. »). Fonctionnalité `kind_document`. Pas de document dans
  un carrousel ni depuis la bibliothèque Drive. Pas de miniature. Le site le propose ; l'app ne le propose pas.
- Comptes Instagram en mode « routine » (sans connexion officielle) : photo, carrousel et story refusés (400 « …
  demandent un compte connecté officiellement (pas la routine) ») ; seul le Reel part par la routine.
- Reel d'essai (`trial`) : vidéo seulement (400 « Instagram : seul un Reel peut être un Reel d'essai. »).
- Après publication : la photo et le carrousel ont leur carte dans le planning (`GET /videos`, chiffres de la carte non
  relevés : seuls les Reels ont des statistiques) ; la story n'en a pas (24 h, absente de la liste des publications
  d'Instagram) : sa cible reste `PUBLISHED` avec son `url`. Ni archivage Drive ni `infos.json` pour ces natures (vidéo
  seulement).

### Désigner le compte d'une cible
`account` = le `slug` de `GET /accounts` (section 1), jamais l'identifiant de la plateforme :
- Instagram : `instagram:@<pseudo>` (ex. `instagram:@ghosthands.music`) ;
- Page Facebook : `facebook:@<nom d'utilisateur de la Page>` (celui de `facebook.com/<nom>`) ; une Page sans nom
  d'utilisateur prend son nom simplifié : minuscules, accents retirés ; tout autre caractère non ASCII supprimé ; toute
  suite de caractères autres que a-z, 0-9, `.`, `_` ou `-` remplacée par un seul `-` ; pas de `-` en début ni en fin ;
  nom vide → `compte`. Exemples : « Ghost Hands Music » → `facebook:@ghost-hands-music`, « Cœur & Âme » →
  `facebook:@cur-ame`. L'identifiant de Page Meta (`page_id`) n'est **pas** accepté ici ;
- Threads : `threads:@<pseudo>` (sans pseudo : nom simplifié, même règle) ;
- LinkedIn : `linkedin:@<nom simplifié>` du nom du profil, même règle (« Jeanne Dupont » → `linkedin:@jeanne-dupont`) :
  LinkedIn ne donne pas l'adresse publique du profil ;
- le préfixe `<plateforme>:` et le `@` sont facultatifs (`"@ghost-hands-music"` sur une cible `facebook` suffit), la
  casse est ignorée ;
- ou `account_id` = l'`id` cm du compte dans `GET /accounts` (pas le `page_id`).
Slug inconnu → 404 « Compte « facebook:@… » introuvable parmi vos comptes (voir GET /api/cm/accounts → slug). » ; deux
comptes visibles de même slug → 409 (section 0).

### Créer : `POST /posts`
Champs : `kind`, `title` (obligatoire, 200 car. ; repris comme titre de la carte), `caption` (texte commun, 5 000 car.),
`ref` (recommandé, refus des doublons comme en section 2), `targets` : `[{platform, account, scheduled_at, options}]`
(`scheduled_at` UTC, `null` = dès le `submit`), et selon la nature :
- `image`, `story` : `file_name` + `video_size` (taille du fichier en octets) ;
- `carousel` : `items: [{file_name, size}, …]` dans l'ordre d'affichage (pas de `video_size`) ;
- `text`, `poll`, `long_text`, `thread` : aucun fichier (ni morceaux ni `submit`).

Instagram, photo du fil, `POST /api/cm/posts` :
```json
{"kind": "image", "title": "Clair de lune — partition", "caption": "La partition est en ligne",
 "file_name": "clair-de-lune.jpg", "video_size": 734512, "ref": "ghost-hands/cdl-photo",
 "targets": [{"platform": "instagram", "account": "instagram:@ghosthands.music",
              "scheduled_at": "2026-12-24T17:30:00Z",
              "options": {"caption": "La partition est en ligne", "hashtags": ["piano"],
                          "collaborators": ["pseudo"]}}]}
```
Réponse :
```json
{"post_id": 512, "part_size": 8388608, "part_count": 1}
```
Instagram, carrousel (et la même publication sur une Page Facebook, photos seulement), `POST /api/cm/posts` :
```json
{"kind": "carousel", "title": "Clair de lune — 3 pages", "caption": "Les trois pages",
 "items": [{"file_name": "p1.jpg", "size": 734512}, {"file_name": "p2.png", "size": 912004},
           {"file_name": "p3.jpg", "size": 655360}],
 "ref": "ghost-hands/cdl-pages",
 "targets": [{"platform": "instagram", "account": "instagram:@ghosthands.music", "scheduled_at": null,
              "options": {"caption": "Les trois pages", "hashtags": ["piano"]}},
             {"platform": "facebook", "account": "facebook:@ghost-hands-music", "scheduled_at": null,
              "options": {"description": "Les trois pages"}}]}
```
Réponse :
```json
{"post_id": 513, "part_size": 8388608, "part_count": 0,
 "items": [{"index": 0, "part_count": 1}, {"index": 1, "part_count": 1}, {"index": 2, "part_count": 1}]}
```
Story (Instagram ou Page Facebook ; aucun texte n'est envoyé, `caption` peut rester vide), `POST /api/cm/posts` :
```json
{"kind": "story", "title": "Story — Clair de lune", "file_name": "story.mp4", "video_size": 18874368,
 "ref": "ghost-hands/cdl-story",
 "targets": [{"platform": "instagram", "account": "instagram:@ghosthands.music",
              "scheduled_at": "2026-12-24T17:30:00Z", "options": {}},
             {"platform": "facebook", "account": "facebook:@ghost-hands-music",
              "scheduled_at": "2026-12-24T17:30:00Z", "options": {}}]}
```
Réponse :
```json
{"post_id": 514, "part_size": 8388608, "part_count": 3}
```
Texte seul (Threads, Facebook, LinkedIn) : `{"kind": "text", "title": …, "caption": "…", "targets": […]}`, sans
fichier ; texte de la cible dans `options.text` (Threads, LinkedIn) ou `options.description` et `options.link`
(Facebook), sinon la `caption` commune. Réponse `{post_id, ready: true, post}` : programmé tout de suite, ni morceaux ni `submit`.

### Sondage, texte long, fil (Threads)
Trois natures sans fichier, comme `text` : pas de `file_name`, `video_size` ni `items`, pas de morceaux ni de
`submit` ; réponse `{post_id, ready: true, post}` (programmé tout de suite, ou à `scheduled_at`). Cibles `threads`
seulement : toute autre plateforme → 400 « <Libellé> : impossible de publier un sondage. » (« … un texte long. »,
« … un fil. » ; ex. « Instagram : impossible de publier un sondage. » ; TikTok et YouTube ajoutent « (vidéo
seulement) »). Le texte affiché (question, texte au-dessus du texte long, premier post) est, dans cet ordre,
`options.text` de la cible, sinon `options.caption`, sinon la `caption` commune, sinon le `title` ; une clé `text` ou
`caption` présente dans `options`, même vide, est prise telle quelle (500 caractères comptés comme Threads : un emoji
compte pour sa longueur en UTF-8, soit 4 le plus souvent). `hashtags`, `topic_tag` et `reply_control` s'y appliquent
comme pour `text` ; sur un fil, `hashtags` et `topic_tag` ne vont que sur le premier post, `reply_control` vaut pour
tout le fil. Pas de `link` ni
d'`alt_text` (400). `options.poll_choices`, `options.long_text` et `options.thread` ne vont chacune que sur leur nature
(400 sinon).

| nature | texte (`caption` ou `options.text`) | option propre |
|---|---|---|
| `poll` (sondage) | la question, 500 caractères | `poll_choices` : 2 à 4 choix de 1 à 25 octets UTF-8 chacun, comme les compte Threads (é, à : 2 ; ’ : 3 ; emoji : 4 ou plus) |
| `long_text` (texte long) | le texte affiché au-dessus, 500 caractères | `long_text` : 1 à 10 000 caractères (comptés comme Threads) |
| `thread` (fil) | le premier post, 500 caractères | `thread` : 1 à 10 suites de 500 caractères, chacune publiée en réponse à la précédente |

Liens : 5 au plus. Ceux du texte et du texte long sont **comptés ensemble** (5 pour la publication) ; dans un fil, la
limite vaut pour chaque post (le premier, puis chaque suite). Aucun lien joint (`link`) sur ces natures : seul le
texte seul en prend un.

Sondage, `POST /api/cm/posts` :
```json
{"kind": "poll", "title": "Sondage — prochain morceau", "caption": "Quel morceau ensuite ?",
 "ref": "ghost-hands/sondage-01",
 "targets": [{"platform": "threads", "account": "threads:@ghosthands.music",
              "scheduled_at": "2026-12-24T17:30:00Z",
              "options": {"poll_choices": ["Clair de lune", "Gymnopédie", "Nocturne"]}}]}
```
Texte long, `POST /api/cm/posts` :
```json
{"kind": "long_text", "title": "Chronique — Clair de lune", "caption": "Pourquoi ce morceau me suit partout",
 "ref": "ghost-hands/chronique-01",
 "targets": [{"platform": "threads", "account": "threads:@ghosthands.music", "scheduled_at": null,
              "options": {"long_text": "Le premier soir où je l'ai joué, le piano était désaccordé…"}}]}
```
Fil, `POST /api/cm/posts` :
```json
{"kind": "thread", "title": "Fil — apprendre Clair de lune", "caption": "Apprendre Clair de lune en 3 étapes 🧵",
 "ref": "ghost-hands/fil-01",
 "targets": [{"platform": "threads", "account": "threads:@ghosthands.music", "scheduled_at": null,
              "options": {"thread": ["1. Les huit premières mesures, main droite seule.",
                                     "2. Les arpèges de la main gauche, lentement.",
                                     "3. Les deux mains : la partition est sur https://music.chapote.fr"]}}]}
```
Réponse des trois :
```json
{"post_id": 515, "ready": true,
 "post": {"id": 515, "kind": "poll", "status": "READY", "ref": "ghost-hands/sondage-01",
          "targets": [{"id": 990, "platform": "threads", "status": "SCHEDULED",
                       "scheduled_at": "2026-12-24T17:30:00Z"}]}}
```
(`post` est la publication complète, comme `GET /posts/{id}` ; seuls quelques champs sont montrés.)

Fil : à l'heure, cm publie le premier post, puis chaque suite en réponse à la précédente (une par passage du suivi).
La cible reste `PUBLISHING` jusqu'à la dernière suite ; `url` et `external_id` sont ceux du **premier** post. Si une
suite échoue une fois le premier post en ligne (refus de Threads, délai dépassé, profil déconnecté), le fil s'arrête
là : la cible passe `PUBLISHED` avec la remarque `notice` « Threads : fil incomplet (n sur m) : les suites restantes
n'ont pas été publiées. … » (n posts en ligne sur m, premier post compris), jamais `FAILED`, et sans relance possible
(`retry` → 409 « Seule une publication en échec peut être relancée. » ; rejouer republierait le début). Un échec avant que le premier post soit en ligne met la cible
`FAILED`, relançable par `POST /targets/{id}/retry` comme un sondage ou un texte long en échec.

Options par plateforme : Instagram `caption`, `hashtags`, `collaborators` (photo et carrousel ; story : aucune) ; Page
Facebook `description`, `hashtags` (photo et carrousel ; story : aucune). Une option qui ne s'applique pas à la nature
est ignorée, sauf `collaborators` sur une story Instagram, `trial` hors vidéo et, sur Threads, les refus de
« Sondage, texte long, fil » (400).

### Envoyer les fichiers puis valider
1. Morceaux de `part_size` octets, bruts, dans l'ordre (le dernier plus court) ; renvoyer un morceau déjà reçu est sans
   effet, un morceau hors ordre → 409 « Morceaux reçus dans le désordre : relancez la publication. » :
   - `image`, `story` : `PUT /posts/{id}/parts/{n}` (n = 0 … `part_count` − 1) ;
   - `carousel` : `PUT /posts/{id}/items/{index}/parts/{n}` pour chaque élément (n = 0 … `items[index].part_count` − 1) ;
   - réponse des deux routes : `{ok: true, received_bytes}` ; erreurs d'envoi : tableau « Erreurs » ci-dessous.
2. `POST /posts/{id}/submit` : vérifie chaque fichier pour chaque compte (format, poids, durée), puis programme →
   la publication `{id, ref, kind, item_count, status: "READY", …, targets: [{id, platform, account_id, account_name,
   scheduled_at, options, status: "SCHEDULED", …}]}` (`item_count` : nombre d'éléments d'un carrousel, `null` sinon).
   Garder `targets[].id` pour le suivi. Fichier incomplet → 409 « Le fichier n'a pas été entièrement reçu. » (carrousel :
   « Les fichiers du carrousel n'ont pas tous été reçus. »), à compléter puis resoumettre.

### Suivre
`GET /posts/{id}` (section 3) → `targets[]` :
- Instagram : `SCHEDULED` → `DISPATCHING` (prise en charge à l'heure) → `PUBLISHING` (conteneur envoyé à Instagram ; carrousel : `options.children` = conteneurs
  des éléments, la cible y reste tant que chacun n'est pas prêt chez Instagram, puis cm crée le carrousel et le publie)
  → `PUBLISHED` avec `external_id` et `url`.
- Page Facebook : photo, plusieurs photos et story photo sont publiées en un seul passage à l'heure (`DISPATCHING` et
  `PUBLISHING` ne durent qu'un instant) → `PUBLISHED` (`external_id`, `url`) ; story vidéo : `DISPATCHING` →
  `PUBLISHING` (`options.published_as: "story"`, suivie comme un Reel) → `PUBLISHED`.
- Threads, sondage et texte long : `SCHEDULED` → `DISPATCHING` → `PUBLISHING` → `PUBLISHED` (`external_id`, `url`) ;
  fil : voir « Sondage, texte long, fil (Threads) » ci-dessus.
- LinkedIn : `SCHEDULED` → `DISPATCHING` (fichiers envoyés) → `PUBLISHING` (création du post) → `PUBLISHED`
  (`external_id` = URN, `url`). Une cible interrompue en `PUBLISHING` passe `FAILED` sans republier (le post est
  peut-être en ligne).
- Échec : `FAILED` avec `fail_reason` et `error_message` (texte à montrer). Relancer : `POST /targets/{id}/retry`
  (`{scheduled_at?}`, cible `FAILED` seulement, sinon 409) ; un carrousel renvoie ses éléments. Les fichiers d'une
  photo, d'un carrousel ou d'une story ne sont pas archivés dans le Drive : une fois effacés du serveur (48 h après
  l'échec), `retry` répond 409 « La vidéo n'est plus disponible : recréez la publication. ».

### Limites
Sources Meta : [Content Publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/) (CP),
[IG User Media](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media)
(MEDIA), [Pages API, posts](https://developers.facebook.com/docs/pages-api/posts) (PP),
[Page Stories API](https://developers.facebook.com/docs/page-stories-api) (PS),
[Threads, sondages](https://developers.facebook.com/docs/threads/create-posts/polls) (TP),
[Threads, texte long](https://developers.facebook.com/docs/threads/create-posts/text-attachments) (TT),
[Threads, réponses](https://developers.facebook.com/docs/threads/reply-management) (TR). Constantes de cm :
`api/src/services/instagram_service.py`, `api/src/services/facebook_service.py`, `api/src/services/threads_service.py`,
`api/src/cm/apps/content/posts/service.py` (`CAROUSEL_MIN`).

| plateforme | nature | limite appliquée par cm | source |
|---|---|---|---|
| Instagram | `image` | JPEG envoyé (PNG et WebP reçus, convertis en JPEG par cm) ; 8 Mo (`MAX_IMAGE_SIZE`) ; proportions 4:5 à 1.91:1 non vérifiées par cm (refus d'Instagram → `FAILED`) | MEDIA |
| Instagram | `carousel` | 2 à 20 éléments (`CAROUSEL_MIN`, `CAROUSEL_MAX`) ; photos et vidéos mélangées (vidéo : MP4/MOV, 3 s à 15 min, 300 Mo) ; compte pour **une** publication ; légende et collaborateurs sur le carrousel, pas sur les éléments | CP, MEDIA |
| Instagram | `story` | une photo (JPEG, PNG ou WebP, convertie en JPEG par cm ; 8 Mo) ou une vidéo MP4/MOV de 3 à 60 s (`STORY_MIN_SEC`, `STORY_MAX_SEC`), 100 Mo (`STORY_MAX_VIDEO_SIZE`) ; aucune légende envoyée ; ni collaborateurs ni stickers (lien, sondage) | MEDIA, CP |
| Instagram | toutes | 100 publications par compte sur 24 h glissantes, lues chez Instagram (`content_publishing_limit`) avant chaque envoi ; quota atteint → `FAILED`, « Ce compte a atteint la limite de 100 publications par 24 h. ». La section Carousel de la même page Meta dit 50 : contradiction de la documentation, le quota lu chez Instagram fait foi | CP |
| Facebook | `carousel` | photos seulement (JPEG ou PNG, 10 Mo chacune), 2 à 10 (`CAROUSEL_MAX`, limite de cm : la documentation de `attached_media` n'en donne pas) | PP |
| Threads | `poll` | question de 500 caractères (`TEXT_MAX`) ; 2 à 4 choix (`POLL_CHOICES_MIN`, `POLL_CHOICES_MAX`) de 1 à 25 octets UTF-8 (`POLL_CHOICE_MAX`, `threadsPollChoiceLength` dans shared : é, à comptent 2, ’ 3, un emoji 4 ou plus) ; ni lien joint ni texte alternatif | TP |
| Threads | `long_text` | texte de 500 caractères et texte long de 10 000 (`LONG_TEXT_MAX`), comptés comme Threads ; 5 liens au plus pour les deux ensemble (`LINKS_MAX`) ; ni lien joint ni texte alternatif | TT |
| Threads | `thread` | premier post et 1 à 10 suites (`THREAD_MAX`, limite de cm) de 500 caractères ; 5 liens au plus par post ; 1 000 réponses par 24 h (non contrôlée par cm) | TR |
| Facebook | `story` | une photo (JPEG ou PNG, 10 Mo) ou une vidéo MP4/MOV de 3 à 60 s (`STORY_MIN_SEC`, `STORY_MAX_SEC` ; le tableau de Meta dit 3 à 90 s, la durée effective est 60 s), 1 Go (`MAX_VIDEO_SIZE`, « Facebook : vidéo trop volumineuse (1 Go maximum). ») ; aucun texte | PS |

### Erreurs
Toute erreur a pour corps `{detail, code, message}` : le texte est dans `detail` (chaîne) et repris dans `message` ;
`code` vient du statut HTTP (`bad_request`, `conflict`, `not_found`, `validation_error`, `rate_limited`…). Pour
`duplicate_ref`, `detail` est un objet (`message` est alors le libellé générique « Conflit avec l'état actuel. ») :
lire `detail.code` ; pour une 422, `detail` est la liste des erreurs de validation.

| quand | réponse |
|---|---|
| `POST /posts`, `ref` déjà portée par une publication active | 409 `{"detail": {"code": "duplicate_ref", "post_id": …, "message": "Une publication active porte déjà la référence « … »."}, "code": "conflict", "message": "Conflit avec l'état actuel."}` : lire `detail.code`, puis réutiliser le post `detail.post_id`, ou lui ajouter une cible par `POST /posts/{id}/targets` |
| `POST /posts` ou `PUT /posts/{id}/video`, fichier qui ne tient pas dans le stockage chapote de l'espace, même après retrait des plus anciens fichiers publiés (section 8) | 409 `{"detail": {"code": "storage_full", "reason": "scheduled" (ou "file_too_large" : fichier plus grand que tout le stockage), "needed_bytes": …, "free_bytes": …, "message": "Quota de stockage atteint : ce qui reste est programmé, en cours, publié récemment ou encore relançable, rien ne peut être supprimé pour faire de la place. …"}}` |
| `POST /posts` ou `PUT /posts/{id}/video`, capacité totale du stockage chapote atteinte | 507 `{"detail": {"code": "storage_unavailable", "message": "Capacité de stockage temporairement atteinte : réessayez plus tard."}}` ; les publications déjà programmées partent |
| `POST /posts`, trop d'envois en cours dans le tiroir | 429 « Des vidéos sont déjà en cours d'envoi : attendez qu'elles se terminent. » |
| `POST /posts`, `kind` inconnu | 422 (validation du corps) |
| `POST /posts`, sans fichier | 400 « Choisissez une image. » (`image`) ; « Choisissez une photo ou une vidéo. » (`story`) |
| `POST /posts`, nombre d'éléments hors limites de la plateforme | 400 « Instagram : un carrousel compte de 2 à 20 images ou vidéos. » ; « Facebook : un carrousel compte de 2 à 10 images ou vidéos. » (moins de 2 éléments : 400 « Un carrousel compte de 2 à 20 images ou vidéos. » ; plus de 20 : 422) |
| `POST /posts`, photo du fil trop lourde (taille connue dès la création) | 400 « Instagram : image trop lourde (8 Mo maximum). » ; « Facebook : image trop lourde (10 Mo maximum). » |
| `POST /posts`, collaborateurs sur une story Instagram | 400 « Instagram : pas de collaborateurs sur une story. » |
| `POST /posts`, `poll`, `long_text` ou `thread` hors Threads | 400 « <Libellé> : impossible de publier un sondage. » (« … un texte long. », « … un fil. »), toute autre plateforme ; ex. « Instagram : impossible de publier un sondage. », « Facebook : impossible de publier un texte long. » ; TikTok et YouTube ajoutent « (vidéo seulement) » : « TikTok : impossible de publier un sondage (vidéo seulement). » |
| `POST /posts` ou `PATCH /targets/{id}`, sondage | 400 « Threads : un sondage compte de 2 à 4 choix. » ; « Threads : un choix du sondage est vide. » ; « Threads : choix du sondage trop long (25 octets maximum : é, à comptent 2, ’ 3, un emoji 4 ou plus). » ; « Threads : écrivez la question du sondage. » ; « Threads : pas de lien joint à un sondage. » ; « Threads : pas de texte alternatif sur un sondage. » ; « Threads : les choix du sondage sont une liste de textes. » ; « Threads : 5 liens au plus par publication. » |
| `POST /posts` ou `PATCH /targets/{id}`, texte long | 400 « Threads : écrivez le texte long. » ; « Threads : texte long trop long (10000 caractères maximum, un emoji compte pour plusieurs). » ; « Threads : écrivez le texte affiché au-dessus du texte long. » ; « Threads : pas de lien joint à un texte long. » ; « Threads : pas de texte alternatif sur un texte long. » ; « Threads : le texte long doit être un texte. » ; « Threads : 5 liens au plus par publication. » (texte et texte long ensemble) |
| `POST /posts` ou `PATCH /targets/{id}`, fil | 400 « Threads : un fil compte de 1 à 10 suites. » ; « Threads : une suite du fil est vide. » ; « Threads : suite du fil trop longue (500 caractères maximum, un emoji compte pour plusieurs). » ; « Threads : 5 liens au plus dans chaque suite du fil. » ; « Threads : écrivez le premier post du fil. » ; « Threads : pas de lien joint à un fil. » ; « Threads : pas de texte alternatif sur un fil. » ; « Threads : les suites du fil sont une liste de textes. » ; « Threads : 5 liens au plus par publication. » (premier post) |
| `POST /posts` ou `PATCH /targets/{id}`, option d'une autre nature | 400 « Threads : les choix de sondage ne vont que sur un sondage. » ; « Threads : le texte long ne va que sur une publication « texte long ». » ; « Threads : les suites ne vont que sur un fil. » |
| `PATCH /targets/{id}`, texte vidé d'une publication `text` (sans fichier) | 400 « Threads : écrivez le texte de la publication. » ; « Facebook : écrivez un texte ou donnez un lien. » (ni texte ni lien) ; la cible garde ses options |
| `POST /posts` ou `PATCH /targets/{id}`, texte Threads trop long | 400 « Threads : texte trop long (500 caractères maximum, un emoji compte pour plusieurs). » |
| `submit`, fichier refusé (format, poids, durée de story, vidéo dans un carrousel Facebook) | 400 avec le message, par ex. « Instagram : image trop lourde (8 Mo maximum). », « Instagram : une story vidéo dure de 3 à 60 s. », « Facebook : une story vidéo dure de 3 à 60 s. », « Facebook : photos seulement dans un carrousel (pas de vidéo). » ; le post passe `CANCELLED` et ses cibles `FAILED` (`fail_reason: "invalid_video"`) : le recréer (sa `ref` est libérée) |
| envoi d'un morceau (`PUT …/parts/{n}`) | 400 « Morceau hors limites. » (n au-delà du fichier) ; 400 « Taille du morceau {n} incorrecte ({x} octets, {y} attendus). » ; 409 « Morceaux reçus dans le désordre : relancez la publication. » |
| `submit` d'une publication déjà validée | 409 « Cette publication a déjà été validée. » |
| `POST /targets/{id}/retry` sur une cible qui n'est pas `FAILED` | 409 « Seule une publication en échec peut être relancée. » |
| après l'envoi, élément ou photo refusé par Instagram | cible `FAILED`, « Instagram n'a pas pu traiter le fichier (format, durée, dimensions ou proportions refusés). » |

## 3. Suivre
`GET /posts/{id}` → `targets[]` : `status` (`SCHEDULED`, `DISPATCHING`, `PUBLISHING`, `AWAITING_ROUTINE`,
`MANUAL`, `PAUSED`, `PUBLISHED`, `INBOX`, `FAILED`, `CANCELLED`), `url`, `external_id`, `error_message`. Après une erreur Instagram,
cm vérifie lui-même si le Reel est en ligne quand même (même légende) avant de conclure à l'échec.
Annuler : `POST /targets/{id}/cancel` (cible pas encore partie, en échec `FAILED` ou brouillon TikTok `INBOX` ; sinon 409 ;
la cible passe `CANCELLED`, sort du planning, et la même plateforme peut être rajoutée par `POST /posts/{id}/targets`) ; relancer un échec : `POST /targets/{id}/retry` (la vidéo est relue depuis
l'archive Drive si elle n'est plus sur le serveur).

### Vidéo YouTube : `options.youtube_upload`
Avancement tenu par cm dans les options d'une cible YouTube (section 2, parties « Vidéo YouTube »), absent tant qu'il n'y a
rien à dire ; clés présentes seulement quand elles servent :
- vidéo longue envoyée à l'avance : `state` (`uploading` : envoi en cours ; `sent` : reçue, en traitement chez
  YouTube ; `processed` : prête, attend sa sortie), `video_id`, `publish_at` (heure de sortie posée chez YouTube, ISO
  UTC), `studio_url` (`https://studio.youtube.com/video/<id>/edit`) ; retiré si l'envoi échoue ou si la vidéo est
  retirée de YouTube ;
- relecture de YouTube Studio : `checked_at` (dernière relecture), `age_restricted` (restriction d'âge posée dans
  Studio) ;
- report en attente : `notice` (le même texte que la `notice` de la cible), `retry_at` (pas de nouvel essai avant),
  `thumbnail_retry_at` (miniature) ;
- `captions` : `[{language, name, state: pending|sent|failed, error?}]` (section 3, « Sous-titres d'une cible
  YouTube ») ;
- `playlists` : `[{id?, title?, state: pending|added|failed, error?}]` (id retenu pour un titre une fois la playlist
  trouvée ou créée), `playlists_retry_at` ;
- `first_comment` : `{state: pending|posted|refused, notice?, error?, retry_at?}`, `first_comment_id` (id du fil chez
  YouTube).
Une cible encore `SCHEDULED` avec `state` = `processed` est prête chez YouTube : elle passe `PUBLISHED` à son heure,
sans nouvel envoi.

### Brouillon TikTok (`INBOX`)
Tant que l'application TikTok n'est pas validée, une vidéo peut arriver en **brouillon** dans l'app TikTok (`mode: "draft"`,
ou repli `fallback_draft`) : la cible passe `INBOX` et **y reste**, TikTok ne signale pas la publication faite depuis l'app.
Le brouillon arrive **sans légende** : `targets[].options.title` contient la légende complète (texte + hashtags) à coller.
- `POST /targets/{id}/published {url?, published_at?}` : publiée à la main dans l'app → `PUBLISHED` (`url` facultatif,
  `https://www.tiktok.com/@compte/video/<id>`, ou lien court de partage `https://vm.tiktok.com/…`, résolu par cm : `external_id`
  en est tiré ; `published_at` = maintenant par défaut).
  Cible `INBOX` seulement (sinon 409) ; lien qui n'est pas un lien TikTok → 400.
- `POST /targets/{id}/resend-draft` : brouillon supprimé dans l'app → renvoyé tout de suite, même vidéo, même légende
  (relue depuis l'archive Drive si elle n'est plus sur le serveur). Cible `INBOX` seulement (sinon 409).
- Dans cm (Planning → la vidéo → carte TikTok) : légende avec « Copier la légende », « Publié dans l'app » (lien facultatif),
  « Renvoyer le brouillon », « Retirer ».
- `POST /targets/{id}/cancel` sur une cible `INBOX` : elle passe `CANCELLED` et sort du planning. Le brouillon déjà dans
  l'app TikTok **n'est pas supprimé** (l'API ne le permet pas) : le supprimer à la main.

### À publier à la main (`MANUAL`, 02/12/2026)
Administration → Diffusion par plateforme (superadmin) : une case « publication programmée » par plateforme, pour tous
les utilisateurs. Décochée (TikTok depuis le 02/12/2026, tant que l'app n'est pas auditée), à l'heure prévue **rien n'est
envoyé** : la cible passe `MANUAL` (`notice` explique), la personne reçoit « C'est l'heure pour TikTok » (type
`manual_due`), et publie elle-même depuis la fiche (vidéo et miniature à télécharger, textes à copier).
- `GET /config` → `manual_platforms` : la liste des plateformes décochées (ex. `["tiktok"]`). Une cible TikTok n'a alors
  pas besoin de la couverture collée en fin de vidéo (`cover_timestamp_ms`).
- `POST /targets/{id}/published-by-hand {url?}` : faite à la main → `PUBLISHED` (lien facultatif, stats suivies).
- `POST /targets/{id}/cancel` : retirée du planning. Jamais d'échec, jamais de `retry` : `MANUAL` n'est pas final.

### Retrouver ses publications : `GET /posts?ref_prefix=<compte>/`
- Avec le jeton de service et sans `org_id` : recherche dans tous les tiroirs que voit le jeton (le mien et ceux
  partagés avec moi) ; avec `org_id` : ce tiroir seulement (section 0).
- `ref_prefix=kiwi/` : toutes les publications du compte kiwi ; `ref=kiwi/k12` : une seule. Sans `start`/`end`, **pas de
  fenêtre de dates** (avec : filtre sur l'heure des cibles).
- `status=upcoming|published|failed` (cibles pas encore parties / publiées / en échec), `q`, `order=asc|desc`,
  `limit` (≤ 500) et pages par curseur (en-tête `X-Next-Cursor`, paramètre `cursor`), comme le planning.
- Chaque post : `ref`, `org_id` (tiroir relatif au jeton : `null` = le mien), `rights`, `rights_note`, `rights_warning`, `status`, `archive {state: pending|ok|error, folder_url, error}`, `targets[]` avec `status`, `url`
  (lien de la publication), `external_id`, `published_at`, `error_message`.

### Poser une référence sur un post déjà créé : `PATCH /posts/{id}`
`{ref: "<compte>/<id>", archive?: {dossier, partie, id, titre}}` : pour un post créé sans `ref` (ou pour poser le bloc
`archive` d'un conte), **quel que soit son statut**, même déjà publié.
- `ref` déjà portée par une autre publication active → 409
  `{"detail": {"code": "duplicate_ref", "post_id": …, "message": "…"}, "code": "conflict", "message": "Conflit avec l'état actuel."}`
  (lire `detail.code`) ; format sans `/` → 400.
- Le post est ensuite rangé dans le Drive comme les autres (section 8), `infos.json` compris (statut et liens actuels).
- Si sa vidéo n'est plus sur le serveur, l'archivage s'arrête en erreur (`archive.error` le dit) : renvoyer la vidéo.
- Depuis le 03/12/2026, une vidéo publiée **sans** `ref` est archivée elle aussi (si l'espace a un Drive d'archivage) :
  gardée sur le serveur jusqu'à l'archivage, rangée dans le dossier du compte de ses publications à référence (sinon
  au nom du compte), `infos.json` → `id` = `post-<id>`. Sa `ref` reste vide (toujours posable ensuite).

### 3 bis. Références des publications (`url_music`…, 02/12/2026)
Une **référence** est une clé du tiroir qui prend une valeur par publication ; les mots-clés la citent dans leurs
messages (`{url_music}`) et chaque commentaire la porte (`video_refs`). Sonde : `GET /config` → `features.references`.
- Clés : `GET /references` → `[{id, key, label, kind: url|text, description, used_by_rules: [ids], missing_count}]` ;
  `POST /references` `{key, label?, kind?, description?}` (201 ; `key` : une lettre puis 1 à 39 lettres, chiffres ou
  `_`, jamais `pseudo` → 400 `invalid_key` | `reserved_key` ; 409 `key_taken`) ; `PATCH /references/{id}` `{label?,
  description?}` (la clé ne change jamais) ; `DELETE /references/{id}` (409 `reference_in_use {rules}` tant qu'un
  mot-clé la cite). Créer, modifier ou supprimer une clé : propriétaire du tiroir seulement (403 sinon ; une clé vaut
  pour tout le tiroir). Un commentaire ne lit que les clés de SON tiroir (compte transféré : les valeurs de l'ancien
  tiroir ne sont jamais lues).
- Valeurs en lot : `PUT /references/values` `{org_id?, items: [{key, value|null, post_id | ref | account + media_id}]}`
  (≤ 500). `ref` : toutes les publications actives (reçues, pas annulées) qui portent exactement cette référence de
  l'outil ; `account` : « instagram:@pseudo » ou « instagram:9 », avec `media_id` = id du média en ligne (anciens Reels
  sans publication cm). `value` null ou vide : effacée ; `url` : `https://` obligatoire, 1 000 caractères au plus. Une
  version d'essai (`variant_of`) hérite de la valeur de sa publication principale : inutile de la poser (ôter
  `~version` de la référence). Résultat par élément, dans l'ordre : `{index, key, ok, changed, posts?: [ids], error?:
  not_found | forbidden | invalid, message?}` (`changed: false` = valeur déjà là, rien de réécrit). Droits : « Peut
  publier » sur chaque compte de la publication (ou du média).
- Publications sans valeur : `GET /references/missing?key=url_music&ref_prefix=ghost-hands/&status=published|upcoming
  &limit=200[&cursor=]` → `[{post_id, ref, title, variant_of, targets: [{platform, account_id, external_id, url,
  status, published_at}]}]`, les plus récentes d'abord, pages par `X-Next-Cursor` (une version d'essai dont la
  principale a une valeur n'y figure pas).
- Posts : `references: {clé: valeur}` dans `POST /posts` (clé inconnue → 400 `unknown_reference`, valeur refusée →
  400 `invalid`) et dans `PATCH /posts/{id}` (fusion ; `null` efface ; à tout statut) ; chaque post rendu porte
  `references` (les siennes).
- **Code de suivi par personne** (02/12/2026) : quand une règle de mot-clé ENVOIE son message privé, chaque lien du
  site de partitions (hôte de `MUSIC_URL`, music.chapote.fr) reçoit un `b=<8 hex>` propre à la personne (le `b=` de la
  valeur posée, celui de la vidéo, est remplacé ; sinon ajouté ; `code=…`, `i=…` et le reste ne changent pas ; les
  autres liens et la réponse publique sont intacts). Le code est déclaré dans la boutique juste avant l'envoi, comme
  `POST /api/music/ingest/links` (même fonction, `music_service.register_track_link`, sans appel HTTP) : `instagram` =
  pseudo sans @, `source` = `cm_rule`, `sheet_ref` = `ref` de la publication du commentaire (de la principale pour une
  version d'essai ; aucune pour une valeur posée sur un média sans publication) ; même groupe A/B pour une personne
  déjà tirée. Il est gardé sur la ligne d'envoi (`cm_keyword_sends.tracking_code`, `tracking_code` dans
  `GET /inbox/keyword-rules/{id}/sends`) : un envoi repris réutilise son code. Déclaration impossible : le lien de la
  vidéo part tel quel (le message n'est jamais bloqué), noté dans les journaux ; de même si le code ferait dépasser
  1000 caractères au message privé (vérifié avant de déclarer). Seules les règles d'un tiroir de la boutique déclarent
  des codes : tiroir personnel d'un super-admin, ou organisation listée dans `MUSIC_CM_ORG_IDS` ; les autres tiroirs de
  cm envoient le lien tel quel et n'écrivent rien dans la boutique. « Supprimer les données » d'un compte efface le
  pseudo des liens que ses règles ont déclarés (code et groupe A/B gardés pour les statistiques). L'aperçu (`…/preview`) et la liste à
  contacter à la main montrent le lien de la vidéo : le code par personne n'existe qu'à l'envoi. La routine qui livre
  une réponse privée en file (`pending_action`) reçoit le texte avec ce lien : elle l'envoie tel quel, sans déclarer
  d'autre code.

### Renvoyer la vidéo d'un post : `PUT /posts/{id}/video`
Pour un post prêt dont la vidéo n'est plus sur le serveur (l'archiver, relancer un brouillon TikTok…). Même découpage
que la création :
1. `PUT /posts/{id}/video {video_size}` → `{part_size, part_count}` (409 si la vidéo est encore sur le serveur) ;
2. `PUT /posts/{id}/video/parts/{n}` (octets bruts, dans l'ordre ; renvoyer un morceau déjà reçu est sans effet) ;
3. `POST /posts/{id}/video/complete` → vidéo vérifiée et remise au post ; avec une `ref`, archivée au passage suivant
   (moins d'une minute), et gardée sur le serveur 7 jours au plus en attendant. Ensuite `POST /targets/{id}/resend-draft`
   ou `/retry` peuvent s'en servir.

**Remplacer la vidéo** d'un post programmé : `PUT /posts/{id}/video {video_size, replace: true}`, puis les morceaux et
`complete` comme ci-dessus (la vidéo encore sur le serveur n'est pas un refus).
- Accepté tant qu'aucune cible du post n'est partie (`DISPATCHING`, `PUBLISHING`, `ROUTINE_CLAIMED`, `PUBLISHED`,
  `INBOX`), toutes plateformes ; sinon 409
  `{"detail": {"code": "already_released", "message": "La vidéo est déjà sortie : elle ne peut plus être remplacée."}, "code": "conflict", …}`
  (au premier appel comme au `complete`).
- Au `complete`, la nouvelle vidéo est vérifiée pour chaque cible pas annulée (400 avec le message de la plateforme,
  par ex. « YouTube : chaîne non vérifiée, 15 min au plus. »), puis remplace l'ancienne, effacée du serveur.
- Vidéo YouTube envoyée à l'avance : supprimée de YouTube au `complete`, puis la nouvelle est envoyée avec la même
  date, les mêmes textes et réglages, la miniature, les sous-titres et les playlists (envoi anticipé si la sortie est
  encore à plus d'1 h, sinon à l'heure). Envoi anticipé encore en cours → 409 « YouTube : la vidéo est en cours
  d'envoi. Recommencez le remplacement dans quelques minutes. » ; déjà sortie → 409 `already_released` ; suppression
  refusée → 409 « YouTube : la vidéo déjà envoyée n'a pas pu être retirée de la chaîne. Reconnectez la chaîne puis
  recommencez le remplacement. ».
- Archive Drive (section 8) : vidéo déjà rangée → `archive.video_stale: true`, renvoyée au passage suivant ; le fichier
  rangé par cm reçoit le nouveau contenu (même fichier, même id), un fichier déposé par quelqu'un d'autre reste tel
  quel et la nouvelle vidéo est rangée à côté sous « Titre — nouvelle version.<ext> ».

### Fichiers d'un post
`GET /posts/{id}/video` et `GET /posts/{id}/cover` : la vidéo et la couverture envoyées. Elles restent sur le serveur
**au moins jusqu'à ce que toutes les cibles soient terminées** (et, en cas d'échec, 48 h de plus) et tant que la vidéo
n'est pas archivée dans le Drive (7 jours au plus). Ensuite, la vidéo est relue depuis l'archive Drive quand on la
demande ou qu'on relance une cible.

### Compléter un post déjà soumis : `POST /posts/{id}/targets`
Ajoute des plateformes à une publication existante, sans la recréer (une 2ᵉ `POST /posts` avec la même `ref` serait
refusée en 409 `duplicate_ref`). Exemple : le Reel est programmé, le jeton TikTok ou YouTube arrive ensuite.
```json
POST /api/cm/posts/412/targets
{"targets": [
  {"platform": "tiktok",  "account": "tiktok:@ghosthands.music",  "scheduled_at": "2026-11-24T19:10:00+01:00",
   "options": {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE", "hashtags": ["piano"]}},
  {"platform": "youtube", "account": "youtube:@ghosthandsmusic", "scheduled_at": "2026-11-24T19:10:00+01:00",
   "options": {"title": "Clair de lune — Beginner to Expert", "privacy_status": "public", "made_for_kids": false}}
]}
→ {"added": [{"id": 981, "platform": "tiktok", "status": "SCHEDULED", …}, …],
   "skipped": [{"platform": "instagram", "target_id": 977, "status": "SCHEDULED"}],
   "post": {…, "targets": [toutes les cibles]}}
```
- Mêmes règles que les cibles de `POST /posts` : compte par `account` (slug) ou `account_id`, options et limites du
  tableau de la section 2, textes par défaut tirés du titre et de la légende commune du post, vidéo vérifiée pour le
  compte, heure vide = tout de suite. Une seule cible invalide → erreur (400 / 404 / 409) et rien n'est ajouté.
- Une plateforme déjà présente sur le post (cible non annulée) est **ignorée** et listée dans `skipped`, sans erreur :
  l'appel peut être rejoué. Une plateforme annulée par la routine (jeton) peut être rajoutée.
- Une plateforme **retirée par une personne** dans le planning (« Supprimer », cible `removed_at`) n'est **jamais**
  rajoutée par le jeton : `skipped` avec `"status": "REMOVED"`. Ne pas insister ni recréer la publication : ce
  qu'une personne supprime ne revient pas. De même, une publication qu'une personne a entièrement retirée garde sa
  référence (`POST /posts` → 409 `duplicate_ref`), sauf une référence `proto-cut/…` (clip de Clip Maker, qu'aucune
  routine ne recrée) : un retrait ou une annulation la libère.
- Post encore en envoi (avant `submit`) : les cibles ajoutées attendent le `submit` (`DRAFT`), comme les autres.
- Post annulé, ou vidéo plus disponible : 409, recréer la publication.

### Modifier une cible : `PATCH /targets/{id}`
`{scheduled_at?, options?}` sur une cible `DRAFT`, `SCHEDULED` ou `PAUSED` (elle reste en pause), ou sur une cible
YouTube `PUBLISHED` (ci-dessous) ; sinon 409 « Cette publication est déjà partie : elle ne peut plus être modifiée. »
(déjà partie, ou prise par la routine). L'id de la cible se lit dans `GET /posts/{id}` → `targets[].id`.
- `scheduled_at` : nouvelle heure.
- `options` : **partielles**, fusionnées avec celles de la cible, puis revérifiées (mêmes limites que la section 2) ;
  une clé à `null` revient au texte commun du post ; les `hashtags` ne sont ajoutés que s'ils manquent (renvoyer la
  même liste ne les double pas).

  | plateforme | clés de texte | autres |
  |---|---|---|
  | Instagram | `caption`, `hashtags`, `collaborators` | `share_to_feed` |
  | TikTok | `title` (ou `caption`), `hashtags` | `privacy_level`, `allow_comment`, `allow_duet`, `allow_stitch`… |
  | YouTube | `title`, `description`, `tags`, `first_comment` | `category_id`, `privacy_status`, `made_for_kids`, `playlists`, réglages de Studio (section 2)… |
  | Threads | `text`, `hashtags` | `reply_control`, `topic_tag` ; sondage : `poll_choices` ; texte long : `long_text` ; fil : `thread` |
  | LinkedIn | `text`, `hashtags` | `visibility` (`PUBLIC`, `CONNECTIONS`), `alt_text` (image) |

  Exemple : `PATCH /api/cm/targets/981 {"options": {"title": "Clair de lune #piano", "hashtags": ["debussy"]}}`.
- Les options fusionnées sont contrôlées comme à `POST /posts`, nature comprise : un sondage, un texte long ou un fil
  dont les options deviennent invalides (un seul choix, texte long vide, onze suites, lien joint…) → 400 avec le même
  message (tableau « Erreurs » de la section 2 bis), et la cible garde ses options.

**Cible YouTube publiée** (`GET /config` → `features.youtube_edit`) : la vidéo envoyée par cm reste modifiable après
sa sortie, par le même `PATCH`. Les changements partent chez YouTube au passage suivant du planificateur (moins d'une
minute) : seuls les champs changés dans cm, après lecture de la vidéo (un réglage modifié dans YouTube Studio et pas
dans cm est gardé). Une vidéo sortie depuis plus de 30 jours est d'abord relue (voir « Relecture de YouTube Studio »).
`options.youtube_upload` est tenu par cm : envoyé dans un `PATCH`, il est ignoré.
- Textes, `category_id`, langues, `made_for_kids`, `synthetic_media`, réglages de Studio (`license`, `embeddable`,
  `public_stats_viewable`, `recording_date`, `paid_product_placement`), `playlists` (ajout et retrait) : reportés.
- `privacy_status` : appliqué tel quel ; `private` = dépublier, `public` = republier (`publishAt` n'est plus posé).
- Couverture remplacée par `PUT /posts/{id}/cover` : reposée en miniature (vidéo longue).
- Figés : `scheduled_at` ou `publish_at` différents → 409 « La vidéo est déjà sortie : sa date ne peut plus
  changer. » ; `first_comment` → 409 « YouTube : le premier commentaire part à la sortie de la vidéo, il ne se change
  plus ensuite. » ; `notify_subscribers` changé dès que la vidéo est chez YouTube (envoi anticipé compris) → 400
  « YouTube : “Prévenir les abonnés” ne se change plus après l'envoi. ».
- Cible publiée sans envoi par cm (lien saisi à la main) → 409 « Cette publication est déjà partie : elle ne peut plus
  être modifiée. » ; chaîne sans `youtube.force-ssl` → 409 « YouTube : reconnectez la chaîne pour modifier une vidéo
  publiée. ». Les autres plateformes refusent toujours une cible publiée (409).
- `synthetic_media` : YouTube ne le renvoie jamais ; quand il est vrai, cm le réenvoie avec chaque écriture du statut
  de la vidéo pour qu'il ne soit pas effacé.
- Une erreur de YouTube (quota…) laisse la `notice` de la cible et retente 30 min plus tard. Vidéo introuvable chez
  YouTube : la cible reste `PUBLISHED`, `notice` « Vidéo supprimée dans YouTube Studio. », plus suivie.

**Relecture de YouTube Studio** : toutes les 30 min, par lots de 50 (`videos.list`), cm relit les vidéos qu'il a
envoyées (à l'avance ou à l'heure, Shorts compris), pas encore sorties ou sorties depuis moins de 30 jours ; une vidéo
plus ancienne est relue juste avant que cm y reporte un changement (`PATCH`, nouvelle couverture). Un champ changé dans
Studio depuis la relecture précédente est repris dans `options` de la cible (titre, description, tags, catégorie,
langues, `made_for_kids`, réglages de Studio ; la visibilité seulement après la sortie, YouTube la gardant privée
jusque-là) ; changé des deux côtés, cm l'emporte et renvoie sa valeur. Ni la miniature, ni les playlists, ni
`synthetic_media` ne sont relus. Vidéo supprimée dans Studio (absente de la liste, puis confirmée par une seconde
lecture) : avant la sortie, cible `FAILED` « Vidéo supprimée dans YouTube Studio. » (`POST /targets/{id}/retry` la
renvoie) ; après, `notice`. Une chaîne sans `youtube.force-ssl` est relue, mais rien ne lui est écrit (409 au `PATCH`).

### Sous-titres d'une cible YouTube : `PUT /targets/{id}/captions`
Sonde : `GET /config` → `features.youtube_captions`. Un fichier par langue, Short comme vidéo longue ; exige
`youtube.force-ssl`.
- `PUT /targets/{id}/captions?language=<code>&name=<nom>` : corps = le fichier brut `.srt` ou `.vtt` (2 Mo au plus,
  au moins une ligne d'horodatage `00:00:01,000 -->`), `language` obligatoire (`fr`, `en`, `pt-BR`), `name` facultatif
  (nom de la piste chez YouTube, 150 caractères ; défaut : la langue). Un nouveau fichier pour la même langue remplace
  l'ancien. → la cible (`options.youtube_upload.captions`). Cible `DRAFT`, `SCHEDULED`, `PAUSED`, `DISPATCHING`,
  `PUBLISHING`, `FAILED` ou `PUBLISHED` par cm.
- `DELETE /targets/{id}/captions/{langue}` : piste supprimée chez YouTube si elle y est, puis le fichier. → la cible.
- Envoi par cm au passage du planificateur, dès que YouTube a l'id de la vidéo (envoi anticipé compris) :
  `captions.insert`, puis `captions.update` pour un nouveau fichier de la même langue ; une autre vidéo pour la cible
  (remplacement, nouvel essai) les reçoit toutes de nouveau. État par langue : `pending` (à envoyer ; `error` dit
  pourquoi il attend), `sent`, `failed` (refus de YouTube, `error` ; renvoyé au prochain fichier). Erreur passagère ou
  chaîne à reconnecter : retentée 30 min plus tard.
- Site : ajout et retrait ; app mobile : liste et retrait (pas de choix de fichier).

| quand | réponse |
|---|---|
| `PUT …/captions` | 400 « Sous-titres trop lourds (2 Mo au plus). » ; « Sous-titres refusés : fichier .srt ou .vtt sans horodatage. » ; « YouTube : langue invalide (code comme « fr », « en » ou « pt-BR »). » ; « Les sous-titres ne s'ajoutent qu'à une publication YouTube. » ; 409 « Cette publication n'accepte plus de sous-titres. » (cible annulée, à publier à la main, ou publiée sans envoi par cm) ; 409 « YouTube : reconnectez la chaîne pour ajouter ou retirer des sous-titres. » |
| `DELETE …/captions/{langue}` | 404 « Sous-titres introuvables. » ; 409 « YouTube : reconnectez la chaîne pour ajouter ou retirer des sous-titres. » ; 502 avec le message de YouTube (piste gardée) |
| à l'envoi | état `failed`, « Fichier de sous-titres introuvable : ajoutez-le de nouveau. » (fichier effacé du serveur) |

## 4. Instagram sans connexion officielle (mode « routine »)
Tant que le compte Instagram n'est pas connecté officiellement dans cm, sa cible passe en `AWAITING_ROUTINE` à
l'heure : la routine la publie elle-même (`GET /routine/due`, `GET /routine/targets/{id}/video` et `/cover`,
`POST /routine/targets/{id}/claim`, puis `/done {url, external_id, published_at}` ou `/failed {message}`).

## 5. Commentaires (comptes Instagram)
- Remonter : `POST /routine/comments` `{org_id?, username, items: [{id, media_id, parent_id?, username, user_id?, text,
  like_count, timestamp, video_title?, video_url?}]}` (n'importe quel compte Instagram du tiroir ; sans doublon ;
  `org_id` à omettre pour mon tiroir, section 0).
- Actions demandées dans cm (répondre, masquer, réponse privée) : `GET /routine/actions?org_id=` (même sens) →
  `[{id, account: "instagram:@…", username, comment_id, media_id, author, type: reply|hide|private_reply, text, via}]`,
  puis `POST /routine/actions/{id}/done?org_id=` `{ok: true}` ou `{ok: false, error}`. `via` : `null` (une personne
  dans cm), `"service"` (le jeton de service : statut inchangé une fois faite, « Traité MCP »), `"rule:<id>"` (une
  règle de mot-clé : faite, le commentaire passe « contacté » pour la réponse privée à un commentaire à traiter,
  « répondu » pour la réponse publique), `"chain:<règle>"` (une automatisation de Chain Maker,
  docs/CM_CHAIN_COMMUNITY.md §6 : faite, statut changé comme pour une personne (répondu, masqué, contacté), et
  « Traité MCP » à son nom ; `ok: false` retire ce « Traité MCP », le commentaire revient dans `agent=todo`) ou
  `"mcp:<personne>"` (un assistant du MCP utilisateur au nom de cette personne, docs/CM_MCP_UTILISATEUR.md
  « Outils Community » : même suite que `"chain:<règle>"`, « Traité MCP » à ce nom). Une
  réponse en file passée en « never » avant d'être livrée est annulée (`reply_blocked_by_flag`), quel que soit `via`
  sauf `null`, si la fonction étiquettes est ouverte pour le tiroir du commentaire.
- Tant que la permission « commentaires » n'est pas accordée à cm par Meta, les actions sur les commentaires
  remontés par la routine lui reviennent, même pour un compte connecté officiellement (mode api).

## 5 bis. Carnet des user stories (lecture seule)
`GET /routine/user-stories[?q=]` : les stories de l'administration (`/admin/user-stories`), dans le même ordre (priorité
haute d'abord, puis la plus récemment modifiée) → `[{id, title, story, details, area, status: idea|planned|in_progress|
done|dropped, priority: high|medium|low, created_at, updated_at}]` ; `q` cherche dans le titre, le récit, le détail et
le domaine. Lisible avec le jeton de service quel que soit son compte. Pour écrire, voir « User stories (routine) »
ci-dessous (compte du jeton superadmin).

## User stories (routine)
Le carnet `/admin/user-stories` est un tableau de tickets que la routine fait avancer pendant le développement :
créer la story, la passer `planned` → `in_progress` → `done`, commenter ce qui est fait, joindre un schéma. Toutes ces
routes demandent `Authorization: Bearer <CM_SERVICE_TOKEN>` (401 sans lui ou s'il est faux) **et** que le compte du
jeton (`CM_SERVICE_USER_EMAIL`) soit superadmin : sinon 403 `Réservé aux administrateurs`. Chaque écriture est notée
dans l'historique avec `actor.kind = "service"` et `actor.client` = `CM_SERVICE_CLIENT` (« claude-cloud » s'il est
vide) ; le site l'affiche « Claude (jeton de service · <client>) ». Les erreurs sont en français
(`X-Chapote-Lang: en` pour l'anglais). Une story ne se supprime pas par la routine (administration seulement).

États : `idea | planned | in_progress | done | dropped` ; priorités : `high | medium | low` (pas d'état `review`).

| Méthode et chemin | Corps | Réponse |
|---|---|---|
| `POST /routine/user-stories` | JSON `{title, story, details?, area?, status?, priority?}` (titre ≤ 200 et récit ≤ 2000 obligatoires, détails Markdown ≤ 20000, domaine ≤ 40 mis en minuscules ; défauts `idea`, `medium`) | 201, la story `{id, title, story, details, area, status, priority, created_at, updated_at}` |
| `PATCH /routine/user-stories/{id}` | JSON, champs donnés seulement (mêmes règles ; `details`/`area` vides ou `null` = effacés) | 200, la story |
| `GET /routine/user-stories/{id}` | — | 200, la story + `comments`, `media`, `history` (chacun du plus ancien au plus récent) |
| `POST /routine/user-stories/{id}/comments` | JSON `{body}` (Markdown, 1 à 10000 caractères) | 201, `{id, story_id, body, author, created_at, edited_at}` |
| `POST /routine/user-stories/{id}/media` | multipart : `file` (obligatoire), `caption` (≤ 500, facultatif), `comment_id` (facultatif : un commentaire de cette story) | 201, `{id, story_id, comment_id, filename, content_type, kind, size, caption, uploaded_by, url, created_at}` |
| `GET /routine/user-stories/{id}/media/{media_id}` | — | 200, le fichier |
| `DELETE /routine/user-stories/{id}/media/{media_id}` | — | 200, `{ok: true}` |
| `GET /routine/user-stories/history` | requête : `since` (ISO 8601, strictement après), `story_id`, `after_id`, `before_id`, `limit` (1-500, 100 par défaut) | 200, liste d'événements rendue le plus récent d'abord (sans curseur ou avec `before_id` : les `limit` plus récents ; avec `after_id` ou `since` : les `limit` **premiers** après le curseur) |

- Story, commentaire ou fichier inconnu (ou fichier d'une autre story) : 404. Champ invalide : 400 (texte vide ou trop
  long) ou 422 (état ou priorité hors liste, corps trop long).
- `author` / `uploaded_by` / `actor` : `{kind: human|service, client, user_id, name, label}`.
- **Fichiers** : PNG, JPEG, WebP, GIF, SVG, PDF, source Mermaid (`.mmd` ou `.txt`, UTF-8) ; 10 Mo au plus (413
  `Fichier trop lourd (10 Mo au plus).`). Le type est lu dans l'extension du nom ET vérifié dans le contenu
  (signature PNG/JPEG/WebP/GIF/PDF, balise `<svg`, texte UTF-8 sans octet nul) : sinon 415. Fichier vide : 400.
  `kind` = `image | svg | pdf | mermaid` (le site dessine le Mermaid). Le nom est nettoyé (sans chemin). Rangés dans le
  volume privé de cm (`CM_MEDIA_DIR/user_stories/<story>/`), jamais publics : servis seulement aux superadmins (session)
  et au jeton de service superadmin, `url` = la route de lecture du chemin qui a répondu (`/api/cm/routine/…` ici).
  En-têtes : `X-Content-Type-Options: nosniff` ; images, PDF et texte en ligne (`text/plain; charset=utf-8` pour le
  Mermaid) ; **SVG en pièce jointe** (`Content-Disposition: attachment`, CSP `sandbox`) : jamais exécuté dans cm.
- **Historique** : un événement par changement, écrit dans la même transaction que lui, quel que soit le chemin (routine
  ou administration) : `{id, story_id, story_ref, story_title, kind, field, old_value, new_value, actor, created_at}`.
  `kind` : `created` (`new_value` = titre) ; `status` / `priority` (`old_value` → `new_value`) ; `edited` (un par champ
  changé : `field` = `title | story | details | area`) ; `comment` (`new_value` = texte) ; `media` (`field` = `added`,
  `new_value` = nom, ou `removed`, `old_value` = nom) ; `deleted`. Valeurs tronquées à 2000 caractères. Un PATCH qui ne
  change rien n'écrit rien. Création avec un état ou une priorité autres que `idea` / `medium` : en plus du `created`,
  un `status` et/ou un `priority` avec `old_value: null` et `new_value` = la valeur de départ.
- **Story supprimée** (administration) : commentaires et fichiers partent avec elle ; ses événements restent avec
  `story_id: null` et `story_ref` = son ancien numéro, plus un dernier `deleted` dont `old_value` est son titre
  (`story_title` garde ce titre). `GET history?story_id=<n>` les retrouve.
- **Suivre en direct** : garder le plus grand `id` reçu (`last`) et redemander `?after_id=<last − 20>&limit=100` :
  la réponse contient les 100 **premiers** événements après ce numéro (jamais les 100 derniers) ; tant qu'une page est
  pleine (100 éléments), redemander avec `after_id` = son plus grand `id`. Écarter les `id` déjà reçus. Le recouvrement
  de 20 numéros rattrape un événement commité après un autre de numéro plus grand (deux écritures simultanées, par
  exemple l'administration et la routine : numéros et dates sont pris avant le commit). `since` (une date) suit la même
  règle de page ; prendre alors une marge de quelques secondes. Pages plus anciennes :
  `?before_id=<id du plus ancien reçu>` (les `limit` plus récents sous ce numéro).
- **Place des fichiers** : réserve propre aux fichiers des user stories (`CM_STORY_MEDIA_MAX_MB`, 1024 Mo par défaut,
  somme des tailles en base, à part des vidéos programmées) : 507 `L'espace réservé aux fichiers des user stories est
  plein : retirez des fichiers.` ; disque presque plein : 503. Un envoi dont le commit échoue n'en garde aucune trace
  (fichier effacé).

Exemple (curl) :
```
curl -sX POST -H "Authorization: Bearer $CM_SERVICE_TOKEN" -H 'Content-Type: application/json' \
  https://cm.chapote.fr/api/cm/routine/user-stories -d '{"title":"…","story":"En tant que…","status":"planned"}'
curl -sX PATCH -H "Authorization: Bearer $CM_SERVICE_TOKEN" -H 'Content-Type: application/json' \
  https://cm.chapote.fr/api/cm/routine/user-stories/42 -d '{"status":"in_progress"}'
curl -sX POST -H "Authorization: Bearer $CM_SERVICE_TOKEN" -F file=@flux.mmd -F caption='Flux des états' \
  https://cm.chapote.fr/api/cm/routine/user-stories/42/media
```

## Textes légaux (routine)
Les CGU (`terms`), la confidentialité (`privacy`) et les CGV (`sales`) de `/admin/legal` (docs/CM.md, « Administration
de la plateforme ») se lisent, se préparent et se publient avec `Authorization: Bearer <CM_SERVICE_TOKEN>` quand le
compte du jeton (`CM_SERVICE_USER_EMAIL`) est superadmin ou admin de cm, comme `/api/cm/admin/vision` et
`GET /api/cm/admin/analytics`. Jeton faux : 401 ; compte non admin : 403 `Réservé aux administrateurs` ; jeton non
configuré : 503. Un Bearer présent est toujours lu comme le jeton de service (jamais de repli sur le cookie). Les autres
routes `/api/cm/admin/*` ne prennent pas le jeton, sauf les nouveautés ci-dessous.

| Méthode et chemin | Corps | Réponse |
|---|---|---|
| `GET /api/cm/admin/legal` | — | 200, la liste des textes (versions publiées, brouillon) |
| `PUT /api/cm/admin/legal/{kind}/draft` | JSON, champs donnés seulement : `content`, `content_en`, `summary`, `summary_en`, `effective_at` (`"2027-01-01"`, jour à Paris), `requires_acceptance`, `notify` | 200, la liste |
| `DELETE /api/cm/admin/legal/{kind}/draft` | — | 200, la liste |
| `POST /api/cm/admin/legal/{kind}/publish` | — | 200, la liste |

- L'auteur noté du brouillon (`created_by`) et de la publication (`published_by`) est le compte du jeton.
- Publier envoie l'e-mail à tous les utilisateurs de cm si `notify` (par lots, tâche planifiée) et redemande
  l'acceptation si `requires_acceptance` : une publication est annoncée à Nathan avant d'être lancée.
- Erreurs : `kind` inconnu ou pas de brouillon : 404 ; texte vide, résumé manquant (e-mail ou acceptation demandés),
  date d'entrée en vigueur passée ou illisible : 400.

## Nouveautés (routine)
Le même jeton prépare les brouillons de « Quoi de neuf » (docs/CM.md, `/admin/nouveautes`). Il ne publie pas, ne supprime
pas et ne touche pas à une nouveauté publiée ou programmée : 403. Nathan relit et publie dans l'administration.

| Méthode et chemin | Corps | Réponse |
|---|---|---|
| `GET /api/cm/admin/changelog[?q=]` | — | 200, toutes les nouveautés |
| `POST /api/cm/admin/changelog` | JSON `{title, title_en, lead, lead_en, accent, cover, blocks, platform}` | 201, le brouillon |
| `PATCH /api/cm/admin/changelog/{id}` | JSON, champs donnés seulement | 200, le brouillon |
| `POST /api/cm/admin/changelog/media` | JSON `{filename, size}` | 201, `{id, chunk}` |
| `PUT /api/cm/admin/changelog/media/{id}?offset=N` | octets bruts, `chunk` au plus par appel | 200, `{id, received}`, puis le fichier `{id, kind, width, height, url, poster}` au dernier morceau |

- `accent` et couleurs : `violet | pink | red | orange | green | teal | blue`. Dans un texte : `**gras**`, `[lien](/partage)`,
  `[mot](#pink)`, puces `- `.
- `cover` et `media` d'un bloc : `{web, web_en, app, app_en}`, identifiants de fichiers. Un emplacement vide prend le même
  format dans l'autre langue, puis l'autre format.
- `blocks` (40 au plus), chaque texte a sa version `_en` facultative : `{type: "heading", text, color}`, `{type: "text", text}`,
  `{type: "steps", text}` (une étape par ligne), `{type: "callout", tone: info|success|warning, title, text}`,
  `{type: "media", media, size: full|center, playback: loop|player, alt, caption}`, `{type: "button", label, href}`.
- Fichiers : PNG, JPEG, WebP, GIF, MP4 H.264 ; 100 Mo au plus. Un fichier d'aucune nouveauté est effacé après un jour.

## 5 ter. Boîte de réception et étiquettes (docs/CM_FLAGS.md, lot 1)
Commentaires relevés par cm (Instagram, YouTube, Facebook… ; Instagram « routine » : remontés par la routine, section 5),
lus et traités par la routine dans la boîte de réception de cm (claude-cloud : `chapote_cm.py commentaires-cm`,
`cm-repond`, `cm-ignore`, `cm-masque`). Un commentaire est désigné par son id cm. Le jeton agit au nom de
`CM_SERVICE_USER_EMAIL`, sous sa responsabilité : cm n'envoie aucun commentaire à une IA.

**Relevé et rattrapage des commentaires** (02/12/2026 : des commentaires de vidéos anciennes, dont un « SHEET », ne
sont jamais arrivés dans la boîte : cm ne relisait que les 15 vidéos des 30 derniers jours) :
- la tâche planifiée de cm (15 min, 5 min pour un compte visé par une règle de mot-clé Auto) relit aussi, quel que
  soit leur âge, les vidéos dont le nombre de commentaires de la plateforme (`comments` du relevé des chiffres) dépasse
  les commentaires de cm pour ce média, ou a changé depuis leur dernière relecture complète ; 10 vidéos au plus par
  compte et par passage, toutes les pages de commentaires et de réponses. Rien à faire côté routine : les commentaires
  retrouvés arrivent dans `GET /inbox/comments` comme les autres (`status=new`, `agent` vide → file
  `status=todo&agent=todo`) ; leur `published_at` est la vraie date (ancienne). Ceux de plus de 7 jours ne déclenchent
  ni la règle de mot-clé (`keyword.state` ≠ `will_send` ; Instagram refuse la réponse privée après 7 jours) ni
  notification : à traiter par la routine (réponse publique, ou « traité »). Ceux de plus de 12 mois ne sont pas
  ajoutés. Les lignes déjà traitées (statut, « Traité MCP ») ne sont jamais modifiées par une relecture.
- **Relecture complète, une fois** : `POST /inbox/sync?full=1[&org_id=]` (jeton de service en `Authorization: Bearer`,
  corps vide ; 30 appels/h) relit entièrement les vidéos jamais relues de tous les comptes du tiroir (25 vidéos et
  ~40 s au plus par appel ; YouTube : seulement les vidéos où il manque des commentaires) →
  `{comments, videos, remaining, blocked, stopped: ["instagram:3"…], partial: [...], errors: [...]}`. Boucle :
  - `remaining` > 0 et `partial` non vide (durée de l'appel atteinte) : rappeler tout de suite ;
  - `remaining` > 0 et `stopped` non vide (limite de la plateforme, ou plusieurs vidéos en échec de suite) : rappeler
    au prochain passage de la routine ;
  - `remaining` = 0 : fini (une vidéo relue n'y repasse plus ; ensuite seules les nouvelles vidéos jamais relues) ;
  - `errors` (comptes en erreur d'accès : à reconnecter) : leurs vidéos sont dans `blocked`, pas dans `remaining` ;
    rappeler n'y change rien, prévenir Nathan ;
  - `remaining` qui ne baisse pas entre deux appels, ou réponse 429 : arrêter et reprendre au prochain passage.
- `POST /inbox/sync` (sans `full`, 12 appels/h) : relecture immédiate des vidéos récentes et en retard (~40 s au plus
  pour celles en retard) ; `{comments, notices, errors}` — un compte en échec est listé dans `errors`
  (« plateforme:id ») sans arrêter les autres (plus de HTTP 500).

**Lire** (routes existantes ; seuls les ajouts marqués sont nouveaux) :
- `GET /inbox/accounts[?scope=]` → `[{platform, id, name, new, read, reply, hide, private_reply, messages, source,
  notice, reconnect?}]` : capacités de la boîte par compte (`read` faux : rien à lire, `notice` dit pourquoi ; TikTok :
  pas d'API de commentaires) ; `new` = nombre de commentaires à traiter.
- `GET /inbox/comments?scope=acc:instagram:3,acc:youtube:2&status=todo&sort=recent&limit=100[&cursor=]` → une page ;
  la suivante est annoncée par l'en-tête `X-Next-Cursor` (pages keyset : le repasser en `cursor`). `status` : `todo`
  (défaut, à traiter) | `new` | `replied` | `hidden` | `ignored` (affiché « Lu ») | `contacted` | `all` ; `sort` :
  `recent` (défaut) | `likes` ; `order` : `desc` (défaut) | `asc` ; `limit` 1 à 100 (30) ; aussi `q`, `media`
  (« plateforme:compte:média »), `videos`, `org_id`, `group_id`, `account`.
  **Nouveau**, filtres d'étiquettes (cumulables) : `flags=a,b` (au moins une de ces étiquettes), `no_flags=c` (aucune
  de celles-ci), `unclassified=1` (« À classer » : pas classé, pas écrit par l'un de mes comptes, publié après le
  `classify_since` du compte ou du tiroir), `unconfirmed=1` (au moins une pose IA à confirmer). Keyset, liste simple et
  `X-Next-Cursor` inchangés. Mêmes filtres sur `GET /inbox/videos` et dans le corps de `POST /inbox/comments/read`.
  `flags` / `no_flags` : 20 clés au plus, clés invalides ignorées sans erreur (`flags=` sans aucune clé valide → liste
  vide, pas d'erreur).
- `GET /inbox/comments/{id}/thread` → le commentaire de départ puis toutes ses réponses, dans l'ordre (404 hors de
  mon périmètre).
- Chaque commentaire (`{id, platform, account_id, account_name, media_id, video_title, video_url, external_id,
  parent_id, author, text, like_count, published_at, status, reply_text, replied_at, private_replied_at, pending,
  error, profile_url, dm_url}`) gagne (**nouveau**) `flags: [{key, label, color, kind, source, client, confidence,
  value, confirmed, proposed}]` (poses actives), `reply_mode` (le plus strict de ses étiquettes, `never` > `suggest` >
  `auto` ; `null` sans étiquette), `classified_at` et `own` (écrit par l'un des comptes connectés du tiroir, toutes
  plateformes). Fonction fermée pour le tiroir : champs présents mais vides.
  Depuis le 02/12/2026, aussi : `agent` (« Traité MCP », voir **Agir**), `video_refs: {clé: valeur}` (références de la
  publication du commentaire, §3 bis) et `keyword: {rule_id, state} | null` : état de la règle de mot-clé qui le
  concerne. `state` : `will_send` (règle Auto : le message partira au prochain tour — ne pas répondre à sa place) |
  `queued` (en file pour la routine) | `sent` | `failed:<erreur>` | `missing_reference:<clé>` (la publication n'a pas
  encore cette référence : la règle enverra dès qu'elle sera posée, dans les 7 jours) | `reply_never` | `already_sent`
  (déjà envoyé à cette personne, pour cette publication si la règle est par publication) | `manual` (règle sans Auto) |
  `no_public_reply` (la plateforme du commentaire n'accepte que la réponse publique et la règle n'en a pas : rien ne
  part, rien n'est noté).

**Deux statuts (02/12/2026)** : `status` = « Traité interface », changé SEULEMENT par une personne (site, app) ou par
cm lui-même (règle de mot-clé → `contacted`, puis `replied` si elle répond aussi en public ; automatisation de
Chain Maker → comme une personne, docs/CM_CHAIN_COMMUNITY.md §6) ; `agent` = « Traité MCP »
(`{processed_at, by, action: flagged | replied | private_replied | hidden | skipped, note} | null`), posé par toute
action faite avec le jeton de service ou par un client MCP. Une automatisation de Chain Maker le pose aussi
(`by: "chain:<règle>"`) quand elle répond, répond en privé ou masque (dès la mise en file pour la routine), et
`skipped` (note `unhidden`) quand elle réaffiche ; elle ne le pose pas quand elle marque « Lu » ou « Contacté » (seul
`status` change) ni quand elle étiquette (docs/CM_CHAIN_COMMUNITY.md §6). Sonde : `GET /config` →
`features.agent_status`. Une routine choisit ses commentaires par **`agent=todo`**
(`GET /inbox/comments?status=all&agent=todo`, pas encore traités par un agent ; `agent=done` : déjà traités ; aussi sur
`GET /inbox/videos` et dans le corps de `POST /inbox/comments/read`), plus par `status`. Les commentaires traités
avant le changement (statut autre que « new ») ont été notés « Traité MCP » par la migration (`by: "migration"`).
Une action du jeton ou d'une automatisation mise en file pour la routine puis jamais faite
(`POST /routine/actions/{id}/done` avec `ok=false`, étiquette « never », compte déplacé) retire le « Traité MCP » : le
commentaire revient dans `agent=todo`.

**Agir** : `POST /comments/{id}/reply` `{text}` (≤ 2 200 caractères), `/private-reply` `{text}`, `/hide`, `/ignore`
(« Lu ») ; aussi `/contacted`, `/reopen` → le commentaire. **Avec le jeton de service, `reply`, `private-reply`, `hide`
et `ignore` ne changent plus `status`** : l'action est faite sur la plateforme (ou mise en file pour la routine) et notée
dans `agent` (`replied`, `private_replied`, `hidden` ; `ignore` = `skipped`, rien n'est envoyé ; « Lu » en lot avec le
jeton : `skipped` aussi). Étiqueter avec le jeton note `flagged` si aucune action plus forte n'est déjà notée.
« Traité » sans action : `POST /inbox/comments/{id}/agent-done` `{action?: "skipped", note?: ≤ 200}` → le commentaire
(409 `own_comment` ; jeton ou cookie) ; en lot : `POST /inbox/comments/agent-done` `{items: [{id, note?}]}` (≤ 200) →
`[{id, ok, error?: not_found | forbidden | own_comment}]`. Commentaire de mon tiroir : sans `org_id` (`org_id=-N` pour
celui d'une personne qui m'a partagé un groupe, section 0). Il faut « Peut publier » ou Admin sur le compte (403
sinon) ; `429` au-delà de 300 réponses, masquages ou réponses privées par heure et par tiroir (`/ignore`,
`/contacted`, `/reopen` ne sont pas limités). Instagram « routine » : l'action est mise en file et
revient par `GET /routine/actions` (section 5). **Garde (nouveau)** : avec le jeton de service, `reply` et
`private-reply` sur un commentaire dont le `reply_mode` est `never` → `409 {"code": "reply_blocked_by_flag",
"message"}`. Une personne peut toujours répondre depuis le site.

**Catalogue des étiquettes** (nouveau) :
- `GET /flags?account=instagram:3&status=active|proposed|archived|all` → `[{id, key, label, color, kind, description,
  value_label, reply_mode, accounts, groups, position, status, created_by, client, system, can_edit}]`. Avec
  `account` : les étiquettes qui s'appliquent à ce compte (système + tiroir, pour tous les comptes ou visant ce compte
  ou l'un de ses groupes) ; sans : tout le catalogue du tiroir. Défaut `active` (une étiquette proposée y figure
  aussi pour un administrateur du tiroir, jeton compris : elle peut être posée ; `all` n'inclut les refusées que pour
  lui). `description` = consigne pour classer ;
  `value_label` non nul = l'étiquette prend une valeur (« Morceau », « Sujet ») ; `can_edit` toujours faux avec le jeton.
  Étiquettes système (pour tous) : `remerciement`, `question`, `demande_contenu` (Sujet), `retour_constructif` (Sur
  quoi), `correction` (Sur quoi), `tag_ami`, `vide_emoji`, `hors_sujet`, `moquerie`, `question_ia`, `partenariat`,
  `spam`, `arnaque`, `insulte`, `haine`, `harcelement`, `menace`, `contenu_sexuel`, `a_signaler` (Raison), et, neutres
  (02/12/2026), `avis` (avis ou remarque sans compliment, question ni demande) et `reponse_video` (répond à la question
  posée dans la vidéo) ; modes de réponse : docs/CM_FLAGS.md §2.
- Proposer : `POST /flags` `{label, key?, color?, kind?: intent|tone|moderation|other, description?, value_label?,
  reply_mode?: never|suggest|auto, accounts?: ["instagram:3"], groups?: [ids]}`. Avec le jeton, l'étiquette est
  **proposée** (`201`, `status: "proposed"`, `created_by: "ai"`, `client: "routine"`), à valider par une personne sur
  le site. cm replie d'abord le libellé (minuscules, sans accents, `_`) et le compare aux clés et libellés existants
  (système, actifs, proposés, refusés) : s'il correspond, ou si la clé demandée en est une, il renvoie l'existante
  (`200`, `"existing": true`). Réponse `existing: true` : lire `status` et `system` ; `active` ou `proposed` (ou
  `system: true`) = posable (si elle s'applique au compte du commentaire) ; `rejected` = ne pas la poser (`422
  unknown_flag`) ni la reproposer (une étiquette refusée n'est jamais reproposée). `key` absente = dérivée du libellé.
  Erreurs avec le jeton : `409` clé d'une étiquette archivée du tiroir ; `429` au-delà de 10 propositions en attente
  par tiroir ; `400` 60 étiquettes au plus par tiroir ; `422` clé invalide (`[a-z0-9_]`, 40 caractères au plus) ; `403`
  sans « Peut publier » sur le tiroir. Corps de ces erreurs : `{"detail": "message"}` (texte simple, pas de `code`).
  Comme `GET /flags` et `GET /flags/settings`, cette route prend `org_id` (section 0) : sans lui, c'est mon tiroir ;
  pour un commentaire du tiroir d'une personne qui m'a partagé un groupe, passer son `org_id=-N` (sinon
  `GET /flags?account=` répond 404 « Compte introuvable » et `POST /flags` propose dans mon tiroir).
- Modifier, archiver, valider, refuser, régler (`PATCH /flags/{id}`, `POST /flags/{id}/approve|reject`,
  `PUT /flags/settings`) : site seulement (403 avec le jeton). `GET /flags/settings` → `{default: {classify_since},
  accounts: [{account: "instagram:3", classify_since}]}`.

**Étiqueter** (nouveau ; pas d'`org_id` : le tiroir est résolu à partir du commentaire). L'origine est décidée par le
serveur : avec le jeton, toute pose est `source: "ai"`, `client: "routine"`, quoi que dise le corps.
- `POST /inbox/comments/{id}/flags` `{flags: [{key, value?, confidence?}], none?: bool}` → le commentaire.
  `none: true` = « rien à signaler » (classé sans étiquette : il sort de `unclassified`). Limites : 30 étiquettes au
  plus par commentaire (et par élément du lot) ; `confidence` de 0 à 1 (`422` au-delà) ; `value` (1 000 caractères
  acceptés) coupée à 200, ignorée sans erreur si l'étiquette n'a pas de `value_label`. Une pose de la routine est
  active tout de suite (tri, filtres, compteurs, `reply_mode`) et s'affiche « à confirmer » jusqu'à ce qu'une personne
  la confirme ou la retire. Une étiquette retirée par une personne n'est **jamais reposée** (elle reste retirée).
  Rejouer l'appel ne fait rien de plus (seuls `value` / `confidence` d'une pose de la routine encore non confirmée sont
  mis à jour). `replace` : personnes seulement (403 avec le jeton). Erreurs : `422 unknown_flag` (clé inconnue,
  archivée, refusée ou hors du compte : la proposer d'abord par `POST /flags` ; une étiquette proposée peut être
  posée), `409 own_comment` (écrit par l'un de mes comptes), `403` (pas le droit d'agir sur ce compte, ou
  `feature_off`), `404` (commentaire introuvable ou invisible). Corps : `{"detail": {"code", "message"}}`.
- `DELETE /inbox/comments/{id}/flags/{key}` → le commentaire. La routine ne retire que ses propres poses non
  confirmées (ligne supprimée, sans pierre tombale) ; une pose humaine ou confirmée → `409 flag_locked` ; clé
  inconnue → `422 unknown_flag` ; pose absente → `200` sans effet.
- `POST /inbox/comments/flags/batch` `{items: [{id, flags: [{key, value?, confidence?}], none?}]}` (≤ 200) →
  `[{id, ok: true, flags: [...]} | {id, ok: false, error: "not_found"|"forbidden"|"own_comment"|"unknown_flag:<clé>"|
  "feature_off"|"rate_limited"}]` : chaque commentaire est jugé à part, dans son tiroir. Rejouable sans effet de bord.
  Limite : 600 commentaires / 10 min par tiroir (`rl:cmflags:`).
- `POST /inbox/comments/{id}/flags/{key}/confirm` : personnes seulement (403 avec le jeton).
- `GET /inbox/flags/summary?days=30[&account=&scope=]` → `{unclassified, proposed, by_flag: [{key, label, color,
  count}], top_values: [{key, value, count}]}` (`top_values` : valeurs les plus fréquentes, ex. morceaux ou sujets
  demandés).

**Déroulé d'un passage** (un compte) :
1. `GET /flags?account=instagram:3` : le catalogue qui s'applique au compte (clés, `description` = consigne,
   `value_label`, `reply_mode`) ;
2. `GET /inbox/comments?scope=acc:instagram:3&unclassified=1&limit=100` (pages par `X-Next-Cursor`) : les
   commentaires à classer ;
3. si une notion manque au catalogue : `POST /flags` (proposée, ou l'existante : voir plus haut), puis
   `POST /inbox/comments/flags/batch` ; exemple :
   ```json
   {"items": [
     {"id": 81234, "flags": [{"key": "demande_contenu", "value": "Clair de lune", "confidence": 0.92}]},
     {"id": 81235, "flags": [], "none": true},
     {"id": 81236, "flags": [{"key": "spam", "confidence": 0.99}]}
   ]}
   ```
   →
   ```json
   [
     {"id": 81234, "ok": true, "flags": [{"key": "demande_contenu", "label": "Demande de contenu", "color": "violet",
       "kind": "intent", "source": "ai", "client": "routine", "confidence": 0.92, "value": "Clair de lune",
       "confirmed": false, "proposed": false}]},
     {"id": 81235, "ok": true, "flags": []},
     {"id": 81236, "ok": false, "error": "own_comment"}
   ]
   ```
4. répondre seulement si le `reply_mode` du commentaire n'est pas `never` (sinon `409 reply_blocked_by_flag`) : le
   lot ne le renvoie pas, le relire par `GET /inbox/comments` (ou dans la réponse de
   `POST /inbox/comments/{id}/flags`, qui renvoie le commentaire) ;
5. finir chaque commentaire « Traité MCP » : réponse (`reply`), masquage (`hide`) ou `agent-done` ; un commentaire dont
   `keyword.state` est `will_send` ou `queued` (ou `missing_reference` récent) : étiquette + `agent-done` seulement, la
   règle envoie elle-même.

**Mots-clés pour une routine** (`/inbox/keyword-rules`, jeton accepté, mêmes droits qu'une personne) : `{words, match:
word|exact, flags: [clés d'étiquettes], per_post, triggers?, messages?, public_replies?, public_replies_new?, accounts,
groups, auto}` ; messages avec `{pseudo}` et les références (§3 bis ; référence inconnue → `400 unknown_reference`) ;
`GET /inbox/keyword-rules/{id}/preview` → `{will_send, skipped}` avant d'activer `auto`.
- `accounts` : « plateforme:id » d'une plateforme à mots-clés (sinon 400). `GET /inbox/keyword-targets` → `{accounts,
  groups, platforms}` : comptes et groupes que je peux viser, et par plateforme à mots-clés
  `{triggers: ["comment", "dm"?], replies: {comment: [...], dm: [...]}}`, canaux dans l'ordre `dm` (texte de
  `messages`), `public` (texte de `public_replies`). Exemples : `instagram` →
  `{triggers: ["comment", "dm"], replies: {comment: ["dm", "public"], dm: ["dm"]}}` ; `youtube` →
  `{triggers: ["comment"], replies: {comment: ["public"]}}`. Une plateforme absente de `platforms` n'a pas de mot-clé.
- `triggers` : `comment` (commentaire qui contient le mot) et/ou `dm` (message privé reçu qui le contient, règle « Auto »
  seulement, réponse en message privé dans la fenêtre de la plateforme) ; défaut `["comment"]`. Chaque déclencheur doit
  être offert par au moins un compte visé (`400 {code: "unsupported_trigger", trigger}` ; un groupe sans compte
  compatible pour l'instant est accepté) ; déclencheur inconnu ou liste vide : `400 {code: "unknown_trigger"}`. Un PATCH
  sans `triggers` garde ceux de la règle. Choisir `dm` sans « Auto » : `400 {code: "dm_needs_auto"}` (couper « Auto »
  ensuite reste permis : la règle est en pause) ; `dm` dont chaque message privé cite `{pseudo}` ou une référence :
  `400 {code: "dm_plain_missing"}` (un message privé reçu ne donne ni le pseudo ni la publication).
- `messages` facultatif : au moins un message privé ou une réponse publique (400 sinon), et pour chaque déclencheur un
  texte qu'un compte visé peut envoyer (`400 {code: "public_missing" | "dm_missing", trigger}` : règle sur YouTube seul
  sans réponse publique, déclencheur `dm` sans message privé). Commentaire : message privé si la plateforme et la règle
  le permettent, puis réponse publique si la règle en a une ; sinon réponse publique seule ; ni l'un ni l'autre : état
  `no_public_reply`.
- Message privé reçu hors de la fenêtre de la plateforme ou au-delà du débit : rien n'est envoyé ni noté, la personne
  aura sa réponse à son prochain message. `GET /inbox/keyword-rules/{id}/sends` → `trigger` ("comment" | "dm") ; un
  envoi `dm` n'a ni `author` ni `comment_id`. Liste à contacter (`GET /inbox/keyword?rule_id=`) : `message` = le message
  privé si la plateforme et la règle le permettent, sinon la réponse publique ; règle sans `comment` : liste vide.
- Message privé reçu sur un compte dont la plateforme émet `community.dm.received` (docs/CM_CHAIN.md) : une
  automatisation de Chain Maker sur cet événement (« Réponse automatique aux messages privés ») et une règle de mot-clé
  « Auto » avec `dm` répondent chacune au même message, la personne reçoit alors deux messages privés. Garder l'une ou
  l'autre pour un même compte.

Porte : fonctionnalité « flags » fermée pour le propriétaire du tiroir (Administration → Utilisateurs) → `403 {"code":
"feature_off"}` sur les routes d'étiquettes (la porte teste le propriétaire du tiroir, jamais la personne du jeton) ;
le reste de la boîte marche comme avant. Un périmètre combiné (`?scope=`) est en lecture seule : étiqueter avec
`scope` → 403.

## 5 quater. Messages privés et commentaire d'appel (routine)
Pour la routine des partitions (commentaire « SHEET » → message privé), sans jeton Instagram côté claude-cloud : tout
passe par la connexion officielle du compte dans cm (mode api, permissions `instagram_business_manage_messages` et
`instagram_business_manage_comments`). Instagram seulement. Routes sous `https://cm.chapote.fr/api/cm`, même
authentification que le reste (cookie, ou `Authorization: Bearer <CM_SERVICE_TOKEN>` au nom de
`CM_SERVICE_USER_EMAIL`) ; `org_id` facultatif comme ailleurs (section 0). Droits : lire = voir le compte ; écrire
(B et C en envoi, D) = « Peut publier » ou Admin sur le compte (`require_account(edit)`), sinon 403 (partage en Lecture
seule). Compte inconnu, déconnecté ou hors de mon périmètre : 404. Code : `cm/apps/community/inbox/router.py` (routes),
`cm/apps/community/inbox/messages.py` (gardes), `cm/platforms/instagram.py` (`dm_lookup`, `dm_send_to`,
`comment_own_media`), `services/instagram_service.py` (appels Graph) ; tests `api/tests/cm/apps/community/inbox/test_cm_dm_routine.py`.

**Sonde de déploiement (E)** : `GET /config` → `features.dm_routine: true` (toujours vrai une fois déployé ; absent =
version d'avant, ne pas appeler les routes ci-dessous).

**A. Auteur d'un commentaire** : chaque commentaire rendu par `GET /inbox/comments` et `GET /inbox/comments/{id}/thread`
porte `author_id` : l'id Instagram de la personne qui a écrit (IGSID, `from.id` de l'API ou `user_id` remonté par la
routine), `null` s'il est inconnu. C'est l'id à passer en `user_id` / `recipient_id` ci-dessous.

**B. Lire la conversation avec une personne** :
`GET /inbox/dm/lookup?platform=instagram&account_id=<id cm du compte>&user_id=<id Instagram>` →
```json
{"conversation_id": "aWdfZA…", "messages": [
   {"id": "m_1", "text": "SHEET please", "at": "2026-12-02T09:14:00Z", "from_id": "1784…555", "mine": false,
    "attachments": []},
   {"id": "m_2", "text": "", "at": "2026-12-02T09:20:00Z", "from_id": "1784…001", "mine": true,
    "attachments": [{"type": "file", "url": "https://…"}]}],
 "can_write": true, "follows": true}
```
- `user_id` : chiffres seulement (IGSID), sans espace → `422` sinon. Seule une conversation dont `user_id` est
  participant est rendue (jamais le fil d'une autre personne).
- `messages` : du plus ancien au plus récent, 50 au plus ; `at` en ISO 8601 UTC (« Z », comme les autres dates de cm) ;
  `mine` = écrit par le compte ; `attachments` :
  `[{type: image|video|file|<type Instagram>, url|null}]`. Personne qui n'a jamais écrit au compte :
  `{"conversation_id": null, "messages": [], "can_write": false, …}`.
- `can_write` : fenêtre de 24 h ouverte (dernier message de la personne il y a moins de 24 h ; les messages du compte,
  sous son id ou son id app-scoped, ne comptent jamais).
- `follows` : `is_user_follow_business` de l'API Instagram (la personne suit-elle le compte ?) ; `null` quand Instagram
  refuse de le dire (pas encore de consentement : la personne n'a pas écrit au compte, erreur 230 ; ou toute autre
  erreur de l'API) — jamais une erreur de la route.
- Erreurs : `platform` autre qu'`instagram` → `400 {"detail": {"code": "platform_unsupported", "message"}}` ; compte
  géré par la routine ou sans la permission « messages » → `403 {"detail": {"code": "permission_pending", "message"}}` ;
  compte à reconnecter → `409 {"detail": {"code": "reconnect_required", "message"}}` (jeton absent ou expiré, **ou
  refusé par Meta** : code 190, mot de passe changé, « session invalidée » ; cm marque alors le compte « à
  reconnecter » et efface le jeton, comme au relevé : ne pas réessayer avant la reconnexion) ; Instagram en échec →
  `502 {"detail": {"code": "platform_error", "message"}}` (transitoire : réessayer plus tard).

**C. Envoyer un message privé par l'id de la personne** :
`POST /inbox/dm/send?platform=instagram&account_id=<id>` `{"recipient_id": "<id Instagram>", "text": "…"}` (≤ 1000
caractères) **ou** `{"recipient_id": "…", "attachment": {"type": "image"|"file", "url": "https://…"}}` (`file` = PDF ;
Instagram télécharge le fichier au lien donné, qui doit être public) → `200 {"message_id": "…"}`.
- Exactement l'un des deux, `text` (non vide) ou `attachment` : sinon `422` (aussi : lien non `https://`, autre type,
  `recipient_id` autre que des chiffres).
- Pas besoin d'id de conversation : cm lit la conversation du compte avec la personne pour la fenêtre de 24 h. Fenêtre
  fermée (dernier message de la personne il y a 24 h ou plus, ou elle n'a jamais écrit) →
  `409 {"detail": {"code": "dm_window_closed", "message": "Instagram n'autorise une réponse que dans les 24 h …"}}`.
- Même limite de débit que les réponses de la boîte (300 envois par heure et par tiroir, `rl:cmreply:`) → `429`.
- Instagram refuse l'envoi (demande de message pas acceptée, personne indisponible, quota…) →
  `502 {"detail": {"code": "platform_error", "message"}}` ; mêmes `400` / `403` / `404` / `409 reconnect_required` que B.
- `POST /inbox/conversations/{conversation_id}/send?account_id=` (envoi depuis une conversation, site et app) accepte le
  même `attachment` : `text` est facultatif, exactement l'un des deux (`422` sinon) ; pièce jointe sur Messenger
  (`platform=facebook`) → `400 attachment_unsupported`. Sur cette route Instagram aussi, la fenêtre fermée donne
  `409 {"detail": {"code": "dm_window_closed", "message"}}` et un refus d'Instagram
  `502 {"detail": {"code": "platform_error", "message"}}` ; « Compte à reconnecter » est un `409` en texte ; le site
  et l'app acceptent aussi un `detail` en simple texte.

**D. Commentaire d'appel sous sa propre publication** :
`POST /inbox/media/comment?platform=instagram&account_id=<id>` `{"media_id": "<id Instagram du Reel>", "text": "…"
(≤ 2200), "pin": true}` → `200 {"id": "<id Instagram du commentaire>", "pinned": false}`. `media_id` : lettres,
chiffres et `_` seulement (les ids Instagram sont numériques) → `422` sinon.
- Commentaire de premier niveau écrit par le compte sous l'une de ses publications (Instagram refuse une publication
  d'un autre compte → `502 platform_error`).
- `pin: true` : cm essaie de l'épingler ; l'API Instagram ne documente pas l'épinglage, Instagram le refuse le plus
  souvent → `pinned: false`, ce n'est pas une erreur (épingler à la main dans l'app si besoin).
- Le commentaire est enregistré aussitôt dans la boîte comme écrit par le compte (statut `ignored`, `own: true`, auteur
  = le compte) : jamais « à traiter », jamais « À classer », jamais d'étiquette (`own_comment`), jamais de réponse ; il
  le reste quand cm le relit sous la publication.
- Compte géré par la routine (pas d'accès API) ou sans la permission « commentaires » → `403 permission_pending` ;
  jeton absent, expiré ou refusé par Meta → `409 reconnect_required` (comme B) ; texte vide → `422` ; même limite de
  débit que C (`429`).
- Un commentaire d'appel peut aussi venir d'une automatisation de Chain Maker (`community.media.comment`, modèle
  « Commentaire d'appel » : [CM_CHAIN_COMMUNITY.md](CM_CHAIN_COMMUNITY.md) §6 et §7), un seul par publication, toutes
  automatisations confondues, réservé dans `cm_events` (`content.target.call_comment`). Cette route ne lit ni ne pose
  cette réservation : elle commente même si une automatisation l'a déjà fait. Une automatisation qui passe après elle
  voit son commentaire (enregistré comme écrit par le compte) et ne poste rien (`already_present`). Si les deux partent
  en même temps, la publication porte deux commentaires d'appel : course acceptée. Ne pas activer le modèle sur un
  compte où la routine commente déjà ses publications.

**Déroulé type (partitions)** : `GET /inbox/comments?…` → commentaire « SHEET » avec `author_id` ;
`GET /inbox/dm/lookup?…&user_id=<author_id>` → `can_write` et `follows` ; si `can_write` : `POST /inbox/dm/send` (texte,
puis `attachment` `file` du PDF) ; sinon réponse privée au commentaire (`POST /comments/{id}/private-reply`, 7 jours,
une seule fois) ou réponse publique. Après publication d'un Reel : `POST /inbox/media/comment` avec l'appel « Comment
SHEET… ».

## 6. Vidéos rangées dans le Drive (`infos.json`)
Un dossier de vidéo peut contenir `infos.json` (`compte`, `id`, `titre`, `heure`, `statut`, `reserve`, `publie_le`,
`plateformes: {instagram|tiktok|youtube: {lien|permalink|url|media_id|video_id, …}}`). À chaque relecture du dossier :
À chaque relecture du dossier (toutes les 5 min, ou « Relire maintenant »), chaque vidéo est classée :

| `statut` (de la vidéo ou de sa partie) | dans cm | « à valider » ? |
|---|---|---|
| `publiee`, ou un lien / id de publication présent | **Publiée** (archive, avec ses liens) | jamais |
| `prete` (ou `programmee`), avec ou sans `heure` | **Programmée par l'outil** : rien n'est créé, la publication arrive par l'API (`ref` = `compte/id`, pour une partie l'`id` de la partie, ex. `contes/khm-040-p2`) et est rattachée à la vidéo ; une 2ᵉ publication avec la même `ref` → 409 `duplicate_ref` | jamais |
| `null`, absent ou inconnu, avec `compte` + `id` | **En attente** de planification par l'outil (bibliothèque, ex. partie pas encore planifiée, version longue jamais publiée) | jamais |
| dossier `réserves/` ou `reserve: true` | **Réserve** (bibliothèque, « À publier ») | jamais |
| pas d'`infos.json` | vidéo ordinaire | oui, si les brouillons automatiques sont activés |

Ordre quand plusieurs règles jouent : Publiée > Programmée > Réserve > En attente.

Un conte (plusieurs vidéos dans un dossier `contes/<KHM-NNN — Titre>/`) : `infos.json` décrit chaque vidéo dans
`parties: {"1": {statut, heure, publie_le, plateformes, id}, "2": {…}, "longue": {…}}`. La vidéo est reliée à sa partie
par son nom de fichier (« partie N » → `"N"`, « version longue » → `"longue"`) ; les champs de la partie remplacent ceux
du conte. Quand l'outil met à jour `infos.json`, cm relit le fichier et reclasse la vidéo.

Brouillons « à valider » déjà créés pour une vidéo qui passe Publiée, Programmée, Réserve ou En attente : rangés en
archive automatiquement à la relecture, rien n'est publié. Sinon `POST /proposals/archive {source_id?}` (avec
`?group_id=` / `?account=` pour la sélection) range tout en archive, sans rien publier.

## 10. Périmètre (plus d'« espaces » visibles)
On ne montre plus d'« espaces » : seulement **mes comptes** et des **groupes de comptes**, dont ceux partagés avec moi.
Les équipes (organisations) ne servent plus qu'à chapote.fr (facturation, membres, chatbots) ; mon tiroir « existe »
dès le premier compte connecté et peut être renommé.
- **Lecture sur un périmètre combiné** : `?scope=` sur `accounts`, `calendar`, `posts`, `overview`, `stats`, `videos`,
  `inbox/accounts`, `inbox/comments` (filtres d'étiquettes compris, section 5 ter), `inbox/flags/summary`, `assets`,
  `proposals`, `proposals/count` (sans `org_id`). Valeurs, séparées par
  des virgules : `all` (mes comptes + groupes partagés avec moi) | `perso` | `-N` | `user:N` | `org:12` (traduit
  comme un `org_id`) | `org:12/group:3`
  (ou `group:3`) | `acc:tiktok:7`. Chaque élément est vérifié (404 s'il n'est pas visible, 400 s'il est mal écrit).
  Un périmètre combiné est **en lecture seule** : une écriture se fait avec l'`org_id` du compte (403 sinon).
  Sans `scope`, rien ne change (`org_id`, `group_id`, `account` comme avant).
- Chaque compte (`GET /accounts`) porte `org_id`, `owner` (nom du propriétaire), `mine`, `groups` et `role` (le mien).
  Chaque publication, chaque groupe (`GET /groups?scope=all` : tous mes groupes et ceux partagés avec moi) et chaque
  brouillon « à valider » porte `org_id` : c'est l'`org_id` à passer pour agir dessus.
- **Rôle par compte** : `GET /me/capabilities` → `{can_publish_any, accounts: [{key: "tiktok:7", platform, id, org_id,
  role: "admin"|"editor"|"viewer", owner, mine}]}` (où afficher « + », quels comptes proposer à la publication).
  Le rôle d'un compte vient du partage de son groupe (le plus haut s'il est dans plusieurs groupes) ; il est vérifié
  à chaque écriture (création, ajout de cible, modification, annulation…) → `403` en « Lecture seule ».
- **Partage par groupe** (rôles : `admin` « Admin », `editor` « Peut publier », `viewer` « Lecture seule ») :
  `GET /groups/{id}/shares`, `POST /groups/{id}/shares {email, role}` (en attente jusqu'à acceptation ; déjà acceptée :
  rôle mis à jour), `DELETE /groups/{id}/shares/{share_id}`. L'ancienne route `POST /shares` (un compte ou « tout »)
  reste pour la compatibilité : elle range les comptes dans un groupe « Accès de <e-mail> » partagé, jamais plus. Les
  routes `/team…` (équipes de cm) n'existent plus.
- **Invitations reçues** : `GET /invitations` → `[{id, group_id, group_name, group_color, role, role_label, owner,
  invited_by, accounts, created_at}]`, `POST /invitations/{id}/accept` (→ `org_id`), `POST /invitations/{id}/decline`.
- **Profil et apparence** : `GET /profile` → `{perso_name, palette: "warm"|"ocean"|"forest", theme: "system"|"light"|"dark",
  prefs_rev}` ; `PATCH /profile` avec seulement les champs à changer (`perso_name` vide = « Espace perso », repris par
  `/spaces`). L'apparence est commune au site et à l'app : `prefs_rev` augmente à chaque changement de couleur ou de
  thème. Chaque appareil garde une copie locale (affichage immédiat) et ne réapplique que si `prefs_rev` a changé
  (l'app propose alors l'icône assortie à la couleur).
- **« À valider »** : `GET /proposals/count` → `{open, by_group: {"<group_id>": n}}` (cacher l'onglet d'un groupe à 0).
- **Stockage** : les fichiers d'une publication comptent dans le stockage Chapote du tiroir du compte, donc chez son
  propriétaire (section 9) ; aucun Drive n'est demandé.

## 9. Stockage (Chapote, Drive facultatif)
Les fichiers des publications vont dans le stockage Chapote du tiroir (docs/STOCKAGE_MEDIAS.md : quota, rotation,
plafond global). Publier ne demande aucun Drive.
- `GET /spaces` → chaque espace porte `storage` ; `GET /drive/storage?org_id=` et `GET /drive/storages?org_id=` rendent
  le même résumé : `provider` (`drive` si un Drive est relié, sinon `chapote`), `state` (`ok` | `almost_full` | `full`,
  jamais `missing`), `used_bytes`, `quota_bytes` (null = sans quota), `unlimited`, `rotation_next` (5 premiers médias
  que la rotation retirerait : `{post_id, title, at, bytes}`, rempli seulement à l'état `almost_full` ou `full` et pour
  le propriétaire du tiroir, `[]` sinon), `rotation_after` (date ISO du début de la rotation d'un tiroir au-delà de son quota, 30 jours après son
  passage à plein ; null sinon), `retention_days` (durée de conservation choisie : 7, 30 ou 90 jours, null = jamais) :
  valeurs du stockage Chapote ;
  `drive_available` (le tiroir a déjà relié un Drive, même retiré, ou un dossier de bibliothèque).
- Fichier qui ne tient qu'en retirant des médias déjà publiés : avec le jeton de service, la rotation est
  automatique (personne pour confirmer), comme pour les automatisations et Clip Maker ; `confirm_rotation` est
  accepté, sans effet, avec le jeton. Le site et l'app à jour envoient d'abord `confirm_rotation: false` et reçoivent
  `409 {"code": "rotation_required", "needed_bytes", "free_bytes", "freed_bytes", "candidates", "candidates_count",
  "candidate_ids", "message"}` (`candidates` : les 20 premières publications du plan ; `candidates_count` : leur
  nombre total ; `candidate_ids` : tous leurs identifiants), puis renvoient la demande avec `confirm_rotation:
  [candidate_ids]` ; la rotation se limite à ces publications, et un plan qui en sort donne un nouveau 409
  rotation_required, rien retiré. Une session sans le champ (version plus ancienne) garde la rotation automatique.
- Stockage Chapote plein, même après rotation : `POST /posts` et `PUT /posts/{id}/video` → `409 {"code":
  "storage_full", "reason", "message", "needed_bytes", "free_bytes"}`, rien n'est retiré (`reason` :
  `file_too_large` si le fichier dépasse à lui seul le quota entier, `owner_only` pour une session qui dépose dans le
  tiroir d'une autre personne, partagé avec elle (seul le propriétaire fait de la place), sinon `scheduled`) ; plafond global atteint :
  `507 {"code": "storage_unavailable", "message"}`.
- Conservation choisie : `PUT /storage/retention?org_id= {"retention_days": 7 | 30 | 90 | null}` (le propriétaire
  pour son tiroir, un administrateur pour une équipe, 403 pour un tiroir partagé avec moi ; autre valeur → 422) rend
  le résumé ; au ménage horaire, les médias des publications publiées depuis plus longtemps (dernier `published_at`)
  sont retirés comme par la rotation (`media_removed.reason = "retention"`).
- Média retiré par la rotation : `GET /posts/{id}` → `media_removed: {at, reason}` (sinon null), `can_retry`,
  `can_add_targets`, `can_download` à false et `blocked_reason: "media_removed"` ; les éléments `target` de
  `GET /calendar` portent `media_removed`. `POST /targets/{id}/retry`, `POST /posts/{id}/targets`,
  `POST /targets/{id}/publish-now` et `POST /posts/{id}/download-link` (sauf `kind=thumbnail`) →
  `409 {"code": "media_removed", "message"}` ; message « Média supprimé : redéposez la vidéo pour la réutiliser. »
  pour une vidéo (nature absente ou `video`), « Média supprimé : recréez la publication pour la réutiliser. » pour
  les autres natures (story vidéo comprise). Le redépôt de la vidéo (`PUT /posts/{id}/video`, puis parties et
  `complete`, publication vidéo seulement : 409 sinon) efface `media_removed`.
- Tiroir sans Drive (`drive_available` false) : `POST /drive/oauth/start`, `POST /drive/storages`, `PUT /drive/storage`
  et `POST /sources` → `403 {"code": "drive_closed", "message"}`.
  Tiroir qui a déjà relié un Drive mais sans lien actif : `PUT /drive/storage` → `409 {"code": "drive_reconnect",
  "message"}` (« Aucun Drive relié : reconnectez votre Drive pour régler son stockage. »).

**Drive** (tiroirs qui en ont déjà un). Chaque personne (son tiroir) range aussi ses vidéos dans **son** Google Drive, par la même connexion que l'archivage
(« Connecter Google Drive », droit `drive.file` : Chapote ne voit et ne supprime que ce qu'il a créé).
Dossier : automatique. À la connexion, Chapote crée « cm.chapote.fr » à la racine du Drive (le nom peut être
changé, le dossier déplacé : il est suivi par son identifiant, `storage.folder_url`) et y range
`<compte>/<AAAA-MM>/<AAAA-MM-JJ HHhMM — Titre>/` (section 8). Pas de dossier au choix : avec `drive.file`, Chapote
n'écrit que dans un dossier qu'il a créé (sauf dossier de compte déjà relié à la bibliothèque, section 8).
Plusieurs stockages par espace : un autre compte Google (« Connecter Google Drive » à nouveau, avec un nom), ou un
autre dossier du même Drive (« cm.chapote.fr — nom », créé par Chapote). Règles : une vidéo va dans le stockage
**attribué** à l'un de ses comptes (ou à l'un de leurs groupes) ; sinon dans le premier stockage non attribué qui a la
place, **dans l'ordre** (`position`). Le stockage retenu est gardé pour la publication (`archive.link_id`).
- `GET /drive/storages?org_id=` → résumé ci-dessus + `drive_state`, `drive_used_bytes`, `drive_free_bytes` (tous les
  stockages Drive) + `storages: [{id, name, position, email, folder_url, assign,
  quota_gb, used_bytes, drive_free_bytes, room_bytes, retention, delete_after_days, state, max_quota_gb, error}]`.
- `POST /drive/storages?org_id= {from_id, name}` (admin) : nouveau dossier dans le Drive du stockage `from_id`.
- `PATCH /drive/storages/{id}?org_id= {name?, quota_gb? | clear_quota, retention?, delete_after_days?, position?,
  assign: {accounts: [["instagram", 3]], groups: [12]}, set_assign: true}` (admin ; `assign` vide = tous les comptes).
- `DELETE /drive/storages/{id}?org_id=` (admin) : retire le stockage (fichiers gardés dans le Drive ; l'accès Google
  n'est révoqué que si aucun autre stockage n'utilise ce compte Google).
- `POST /drive/oauth/start {org_id, name?}` : `name` = nom du nouveau stockage (autre compte Google).
- `GET`/`PUT /drive/storage` restent valables (résumé ; réglages du **premier** stockage).
- Un Drive plein ne bloque pas la publication : il est signalé par `drive_state` (`ok` | `almost_full` (≥ 90 %) |
  `full`, null sans Drive) et par l'archivage.
- `GET /spaces` → `storage` porte aussi `count`, `connected`, `email`, `folder_url`, `quota_gb`, `drive_free_bytes`,
  `retention`, `delete_after_days`, `drive_state` (valeurs connues, sans appel à Google) ; un tiroir partagé avec moi
  porte `not_needed: true`.
- `GET /drive/storage?org_id=` → même objet, relu chez Google (≤ 10 min), plus `max_quota_gb`.
- `PUT /drive/storage?org_id= {quota_gb, retention, delete_after_days}` (administrateur) : `quota_gb` = Go réservés à
  Chapote (null = tout l'espace libre ; au plus `max_quota_gb`, sinon 400) ; `retention` : `keep` |
  `delete_after_publish` | `delete_after_days` (avec `delete_after_days` 1 à 365).
- Conservation : quand toutes les cibles d'une publication sont terminées (au moins une publiée), selon `retention`,
  les fichiers **créés par Chapote** (vidéo, image, son, chaque diapo d'un carrousel, couverture, légende) vont à la
  corbeille du Drive (tout de suite, ou N jours après la dernière publication) ; `infos.json` reste et continue d'être
  mis à jour (`archive.purged_at`).
- `drive_used_bytes` (et `storages[].used_bytes`) : octets des fichiers rangés par Chapote dans le Drive et pas encore
  supprimés (diapos comprises).
- Notification de l'app mobile : type `storage` (préférence `storage`), `data: {type: "storage", state, org_id}`,
  une fois à chaque passage de 90 % (`almost_full`) puis de 100 % (`full`).
- Sur le site : carte « Stockage » (Bibliothèque), bandeau presque plein / plein.

## 7. Mode validation
Si une vidéo ne doit plus partir (validation, retour en réserve), annuler ses cibles : `POST /targets/{id}/cancel`.
cm publie tout ce qui est programmé.

## 8. Archivage dans le Drive par cm
Chaque publication créée par l'API avec une `ref` est rangée par cm dans le Drive de l'espace, avec l'arborescence
qu'utilisait le PC ; une publication envoyée sans `ref` l'est aussi une fois publiée, sous le dossier du compte de
ses publications à référence (sinon le nom de son compte) et l'id `post-<id>` :

```
<compte>/<AAAA-MM>/<AAAA-MM-JJ HHhMM — Titre>/   Titre.<ext>, Titre.txt (légende), couverture.jpg, infos.json
                                                 carrousel : Titre — 01.<ext>, Titre — 02.<ext>… (une par diapo)
contes/<KHM-NNN — Titre>/                        Titre — partie N.mp4 (et .txt, couverture — partie N.jpg), infos.json
```
(heure de Paris de la 1ʳᵉ cible ; caractères `/ \ : * ? " < > |` retirés des noms ; `<ext>` d'après le type du
fichier : `mp4`, `mov`, `jpg`, `png`, `webp`, `mp3`, `m4a`.) Tous les fichiers d'une publication sont rangés :
vidéo, image, story, son, chaque diapo d'un carrousel. Une publication texte, sondage, texte long ou fil n'a que sa
légende et `infos.json`. Côté cm, `archive.video_id` reste l'identifiant du fichier principal quelle que soit sa
nature, et `archive.items` liste les diapos dans l'ordre (`[{id, ours, bytes}]`). Vidéo remplacée après son
rangement (`PUT /posts/{id}/video` avec `replace`, section 3) : `archive.video_stale: true` et `archive.state`
`pending` jusqu'au renvoi, au passage suivant ; le fichier rangé par cm garde son id et reçoit le nouveau contenu,
sinon la nouvelle vidéo est rangée sous « Titre — nouvelle version.<ext> ».

`infos.json` (réécrit à chaque changement de statut d'une cible, liens compris, en moins d'une minute) :
```json
{"compte": "kiwi", "id": "k12", "titre": "…", "heure": "2026-12-02T18:30:00+01:00", "statut": "prete",
 "publie_le": null, "plateformes": {"instagram": {"statut": "publiee", "url": "https://www.instagram.com/reel/…", "publie_le": "…"},
                                   "tiktok": {"statut": "prete", "url": null, "publie_le": null}}}
```
`statut` : `prete` (au moins une cible à venir), `en_cours` (par plateforme), `publiee` (toutes publiées), `ratee`
(échec, plus rien à venir), `annulee`. Contes : un seul `infos.json` par conte, `{"compte": "contes", "id": "khm-040",
"titre": …, "parties": {"2": {statut, heure, publie_le, plateformes, id: "khm-040-p2", titre}}}`.

Où cm écrit :
1. dans le dossier du compte déjà relié à la bibliothèque (son nom = `<compte>`, partagé par l'espace lui-même), **si Google laisse le robot y déposer
   des fichiers** : cm l'essaie une fois par dossier Éditeur (carte du dossier : « archivage direct » ou « dépôt de
   fichiers refusé par Google ») ; un compte de service n'a pas d'espace de stockage hors Drive partagé ;
2. sinon dans le Drive connecté dans la Bibliothèque (« Connecter Google Drive », droit `drive.file` : cm ne voit que les
   fichiers qu'il crée), sous « cm.chapote.fr » / `<compte>` / … Ce dossier est partagé en lecture avec le
   robot et relié à la bibliothèque.

Quand : **dès la création** du post (la vidéo est envoyée tout de suite, sans attendre la publication ; image,
story, carrousel ou son : au passage d'archivage qui suit, dans la minute ; sans `ref` : une fois publiée), puis
`infos.json` à chaque changement de statut. `archive.state` ne passe à `ok` que quand tous les fichiers sont rangés ;
d'ici là ils restent sur le serveur, 7 jours au plus. Un passage relancé ne crée jamais de doublon (fichier déjà
rangé retrouvé par son nom). Un post en erreur est repris tout seul **30 min** après son dernier essai
(`archive.last_try`) ; toute erreur est écrite dans `archive.error`. Relancer tout de suite :
- `POST /posts/{id}/archive/retry` : une publication (avec une `ref`) ;
- `POST /archive/retry {org_id?}` → `{relaunched: n}` : toutes celles en erreur de l'espace (reprises par lots de 5
  par minute ; un envoi qui dépasse 25 min est repris au passage suivant).

Ces dossiers ne donnent **jamais** de brouillon « à valider » (infos.json avec `compte` + `id`, section 6). Sans Drive
d'archivage, le post l'indique (`archive.error`) et cm réessaie toutes les 30 min ; rien n'empêche la publication.

Le rangement dans le Drive n'a lieu que si l'espace a un Drive relié. Les fichiers d'une publication (vidéo, image,
son, diapos, couverture) sont d'abord dans le stockage de chapote (docs/STOCKAGE_MEDIAS.md) :
- espace **avec** Drive : retirés du stockage de chapote une fois rangés dans le Drive et toutes les cibles terminées
  (48 h après un échec, 7 jours au plus en attente d'archivage) ;
- espace **sans** Drive : gardés dans le stockage de chapote après la publication ; quand le quota de l'espace est
  atteint, les plus anciens fichiers publiés sont retirés pour faire de la place (jamais un brouillon, une cible
  programmée, une cible en échec depuis moins de 30 jours, ni une publication de moins de 72 h ; couverture, légende,
  chiffres et liens restent ; retrait automatique avec le jeton de service, section 9). Rien ne peut partir :
  `POST /posts` → `409 {"code": "storage_full", "reason", "needed_bytes", "free_bytes", "message"}`. Capacité totale atteinte : `507 {"code": "storage_unavailable", "message"}`, à
  réessayer plus tard (les publications déjà programmées partent).

Limites : `CM_MAX_UPLOAD_MB` par vidéo, nombre de publications par jour et par espace (`post_limiter`), quota
YouTube : `YOUTUBE_DAILY_POSTS` envois par 24 h et par espace (50 par défaut), et 100 envois par jour pour tout le projet Google
(une vidéo longue envoyée à l'avance compte le jour de son envoi ; autres coûts : section 2, « Vidéo YouTube : quotas »).
Création de publications : `CM_DAILY_POSTS` par espace et par 24 h glissantes (150 par défaut ; seules les publications
réellement créées comptent, pas les tentatives refusées) → au-delà, `429`.

## 11. Chiffres des bilans, audience et droits musicaux (routines, 02/12/2026)
Pour les bilans de claude-cloud (`instagram.py insights / bilan / media / boutique-stats / droits`,
`analyse_compte.py`) sans jeton Instagram direct : cm relève les chiffres avec la connexion officielle de chaque
compte (mode api) et les rend par les routes ci-dessous. Même authentification que le reste (cookie, ou
`Authorization: Bearer <CM_SERVICE_TOKEN>`) ; `org_id` facultatif (section 0). Lecture seule : le rôle « Lecture
seule » suffit ; compte inconnu, déconnecté ou hors de mon périmètre : `404` (rien n'est demandé à Instagram). Code :
`cm/apps/content/calendar/router.py` (`list_videos`), `cm/apps/espace/accounts/router.py` (`instagram_audience`, `instagram_copyright`), `services/instagram_service.py`
(`media_insights`, `_extra_insights`, `online_followers`, `copyright_recent`, `copyright_view`),
`cm/platforms/instagram.py` (`sync_stats`) ; tests `api/tests/test_cm_stats_v2.py`.

**Sondes** : `GET /config` → `features.stats_v2: true` (A, B, C) et `features.copyright_check: true` (D). Absentes :
cm d'avant, garder l'ancien chemin.

**A. Chiffres de chaque Reel** : `GET /videos?platform=instagram&account_id=<id cm>&days=&sort=&limit≤200&cursor=`
(pages : en-tête `X-Next-Cursor`). Chaque vidéo : `id`, `external_id` (id du média Instagram), `url` (permalink),
`published_at` (ISO UTC), `duration_sec`, `views`, `likes`, `comments`, `shares`, `saves`, et depuis `stats_v2` :
- `reach` (comptes touchés), `avg_watch_ms` (temps moyen regardé d'un Reel, `ig_reels_avg_watch_time`, en
  millisecondes), `interactions` (`total_interactions`) ; `null` = pas encore relevé ou refusé par Instagram pour ce
  média (anciens Reels) ; toujours `null` hors Instagram ;
- `ref` : référence du post cm qui a publié la vidéo (`"<compte>/<id>"`), `null` pour un Reel publié hors de cm ou par
  un post d'un autre tiroir ;
- `stats_updated_at` : dernier relevé. Relevé : chaque heure (`CM_STATS_EVERY_HOURS`), j'aime et commentaires de tous
  les Reels (500 au plus), vues / portée / temps regardé pour 60 Reels par relevé (d'abord ceux jamais mesurés, puis
  les 15 plus récents, puis les plus anciennement relevés) ; `POST /accounts/instagram/{id}/sync` force un relevé
  (droit « Peut publier », 6 par heure, relevé complet 1 par heure).

Filtre `external_id` : un ou plusieurs ids de médias (répété `?external_id=a&external_id=b` ou séparés par des
virgules), 200 au plus (`400` au-delà) : les chiffres d'un Reel précis sans tout parcourir (remplace `instagram.py
media --media-id`). `GET /videos/{id}/sheet` rend les mêmes champs par plateforme (`ref` compris, même règle du
tiroir), et `totals.reach` / `totals.interactions`.

Les chiffres en plus partent dans une requête Instagram à part (la requête principale `views,shares,saved,reach` ne
change pas ; refusée, chaque chiffre est redemandé seul, portée comprise). `avg_watch_ms` n'est demandé que pour un
Reel (`media_product_type` REELS) : `null` pour une vidéo du fil. Seul un refus du chiffre lui-même (erreur #100)
compte : un chiffre refusé 20 fois de suite **pour un compte** n'est plus demandé pour ce compte pendant 24 h (les
autres comptes ne sont pas touchés) ; trop de requêtes, panne, réseau ou permission absente ne comptent jamais (et
pendant une limite de requêtes d'Instagram, le relevé s'arrête de demander des chiffres jusqu'au suivant).

**B. Abonnés** : `GET /accounts` → compte `instagram` (et `tiktok`, `youtube`) : `stats.followers`, `stats.views`,
`stats.likes`, `stats.videos`, `stats.updated_at`, `stats.error`, `stats.delta_followers` ; état de la connexion :
`status` (`connected` | `expired` | `update_permissions` | `disconnected`), `needs_reconnect`, `missing_scopes`. cm
renouvelle lui-même les jetons : plus de date d'expiration à suivre côté routine.

**C. Audience (abonnés en ligne par heure)** : `GET /accounts/instagram/{id}/audience[?refresh=1]` →
```json
{"available": true, "account_id": 3, "metric": "online_followers", "timezone": "America/Los_Angeles",
 "hours": {"0": 12, "1": 8, "…": 0, "23": 30}, "end_time": "2026-12-01T08:00:00+0000",
 "days": [{"end_time": "2026-11-30T08:00:00+0000", "hours": null}, {"end_time": "…", "hours": {"0": 12}}],
 "updated_at": "2026-12-02T10:00:00Z"}
```
- `hours` : dernier jour non vide rendu par Instagram (`online_followers`, période `lifetime`), heures **dans le
  fuseau du Pacifique** (`timezone`), à convertir côté routine ; `days` : tous les jours rendus.
- Gardé 24 h par cm ; `refresh=1` relit, pas plus d'une fois par 15 min.
- `available: false` + `reason` : `routine` (compte sans jeton), `scope` (permission des statistiques pas donnée :
  reconnecter), `no_data` (rien rendu : moins de 100 abonnés, compte trop récent), `unavailable` (+ `message` :
  refusé par Instagram). `409 {code: "reconnect_required"}` : jeton refusé (compte marqué à reconnecter) ; `502
  {code: "platform_error"}` : trop de requêtes ou panne d'Instagram.

**D. Droits musicaux** : `GET /accounts/instagram/{id}/copyright?days=7` (1 à 30 ; vidéos publiées pendant ces jours,
100 vidéos au plus, photos et carrousels non comptés ; plus que ça : les plus récentes et `truncated: true`)
ou `?media_id=<id du média>` (une vidéo du compte, quel que soit son âge) →
```json
{"available": true, "account_id": 3, "days": 7, "field_refused": false, "truncated": false,
 "checked_at": "2026-12-02T10:00:00Z",
 "items": [{"media_id": "1801…", "permalink": "https://www.instagram.com/reel/…/", "published_at": "2026-12-01T…+0000",
            "media_type": "VIDEO", "media_product_type": "REELS", "field_present": true, "field_refused": false,
            "check_status": "completed", "matches_found": true,
            "matches": [{"title": "Song", "author": "Label", "actions": ["MUTE"]}],
            "titles": ["Song"], "actions": ["MUTE"], "muted": true, "blocked": false}]}
```
- Lu par cm avec son jeton : champ `copyright_check_information` de l'objet IG Media (statut du contrôle, ayants droit
  trouvés, politique de chaque ayant droit : `MUTE` = son coupé, `BLOCK` = vidéo bloquée). `titles` = `content_title`,
  sinon `author`, sinon « ? ».
- `field_present: false` / `check_status: null` : Instagram ne rend pas le champ pour ce média : **pas une alerte**.
- `field_refused: true` sur une vidéo : Instagram a refusé le champ pour elle (rendue sans : **inconnu**, ni alerte
  ni « propre »). Sur la réponse : Instagram a refusé la liste avec ce champ ; cm l'a relue sans, puis chaque vidéo
  seule ; refusé pour la liste ET pour chaque vidéo : plus redemandé pour ce compte pendant 24 h (liste sans le champ
  seulement, `field_off_until`). Une panne, une limite de requêtes ou une permission absente n'est jamais présentée
  comme « champ absent » : la route répond en erreur.
- Gardé 10 min ; au plus 6 lectures chez Instagram par compte et par 10 min, toutes requêtes confondues (au-delà :
  `429 {code: "too_many_requests", retry_after}` + en-tête `Retry-After`). `media_id` : chiffres seulement (`422`
  sinon) ; média introuvable pour ce compte : `404 {code: "media_not_found"}` ; permission absente : `403
  {code: "permission_pending"}`. Compte sans jeton : `available: false`, `reason: "routine"`. `409
  reconnect_required`, `502 platform_error` comme en C.
- Archiver ou supprimer la musique d'une vidéo reste impossible par l'API : à faire à la main dans l'app.
- Correspondance avec `instagram.py droits` : `controle` ← `check_status` (`"inconnu (champ absent)"` si
  `field_present` est faux), `correspondances` ← `matches_found`, `titres` ← `titles`, `actions`, `sourdine` ← `muted`,
  `bloquee` ← `blocked`, `publie_le` ← `published_at`.

**E. Versions d'essai d'un Reel côte à côte** : `GET /posts/{id}/variants/stats`, `id` étant la publication
principale ou l'une de ses versions d'essai (`variant_of`) : même réponse dans les deux cas. Pas d'autre paramètre
(l'espace est celui de la publication, `org_id` inutile). Code : `cm/apps/content/posts/router.py` (`post_variants_stats`),
`cm/apps/content/posts/trials.py` ; type de la réponse et règle de la meilleure valeur : `shared/cm-core/apps/content/composer/trial-compare.ts` ;
tests `api/tests/test_cm_trials.py`. La fiche de publication du site et de l'app lit la même route.
```json
{"main_id": 812, "versions": [
  {"n": 1, "post_id": 812, "target_id": 1530, "is_main": true, "account_id": 3, "account_name": "@ghosthands.music",
   "status": "PUBLISHED", "scheduled_at": "2026-12-04T17:00:00Z", "published_at": "2026-12-04T17:00:41Z",
   "url": "https://www.instagram.com/reel/…/", "external_id": "1801…", "video_id": 4402,
   "thumbnail_url": "https://scontent…", "stats_updated_at": "2026-12-06T09:02:10Z",
   "stats": {"views": 1840, "reach": 1502, "avg_watch_ms": 4300, "likes": 61, "shares": 4, "saves": 9, "comments": 3}},
  {"n": 2, "post_id": 815, "target_id": 1533, "is_main": false, "status": "SCHEDULED", "published_at": null,
   "video_id": null, "stats_updated_at": null, "stats": null, "…": "…"}]}
```
- Colonnes : une par cible Instagram en Reel d'essai (option `trial`) : V1 = la principale, puis les versions par id
  de publication. Les autres cibles de la principale (TikTok, YouTube, Instagram sans essai) ne sont pas listées.
  Publication sans Reel d'essai : `versions` vide ; principale seule : une version (rien à comparer, l'encart ne
  s'affiche qu'à partir de deux).
- `status` : statut de la cible Instagram de la version, celui du planning : `DRAFT`, `SCHEDULED`, `DISPATCHING`,
  `PUBLISHING`, `AWAITING_ROUTINE`, `ROUTINE_CLAIMED`, `MANUAL`, `PAUSED`, `PUBLISHED`, `FAILED`. Une version annulée
  (publication ou cible `CANCELLED`) n'est pas rendue.
- `stats` : derniers chiffres de la carte `cm_videos` de la version (trouvée par `target_id`, sinon par compte et
  `external_id`), les mêmes qu'en A. `stats: null` : version pas encore partie, ou publiée sans chiffres relevés.
  Dans `stats`, `null` = Instagram n'a pas donné ce chiffre (pas encore relevé, ou jeu vide d'Instagram), à ne pas
  lire comme 0 ; un 0 est un vrai 0. `video_id` renvoie à `GET /videos/{id}/sheet`.
- Délai : Instagram prévient que les chiffres d'un média peuvent être retardés jusqu'à 48 h
  ([insights d'un média](https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights)) ;
  la portée est estimée par Instagram.
- Pas de « vues jusqu'au bout » : Meta ne donne aucune métrique de complétion pour un Reel ; `avg_watch_ms` (temps
  moyen regardé) en tient lieu.
- Pas d'abonnés gagnés : `follows` n'existe que pour le fil et les stories, pas pour un Reel, et la variation
  d'abonnés du compte ne se répartit pas entre des versions publiées à la même heure.
- Fraîcheur : `stats_updated_at` est remis à jour à chaque relevé horaire (j'aime et commentaires de tous les Reels),
  alors que vues, portée et temps regardé ne sont relus qu'à leur tour (60 Reels par relevé, voir A) : sur un compte
  de plusieurs centaines de Reels, ils peuvent dater de quelques heures de plus. Comparer des versions publiées à la
  même heure, au même moment.
- Droits : publication d'un autre tiroir ou inconnue : `404`. Tiroir partagé : seules les versions sur des comptes que
  la personne voit sont rendues ; publication demandée dont aucun compte ne lui est visible : `404`. Lecture seule :
  le rôle « Lecture seule » suffit. Rien n'est demandé à Instagram.

Bilan d'un test (curl) :
```
curl -s -H "Authorization: Bearer $CM_SERVICE_TOKEN" https://cm.chapote.fr/api/cm/posts/812/variants/stats \
  | jq -r '.versions[] | [("V" + (.n|tostring)), .status, .stats.views, .stats.reach, .stats.avg_watch_ms,
           .stats.likes, .stats.shares, .stats.saves, .stats.comments, .stats_updated_at] | @tsv'
```

## 12. KPI prédictifs des publications (04/12/2026, user story 55)
Sonde : `GET /config` → `features.predictions`. Code : `cm/apps/content/stats/predictions.py`, `cm/apps/content/stats/router.py` ;
tests `api/tests/cm/apps/content/stats/test_cm_predictions.py`. Une **prévision** = une mesure (`views`, `likes`, `comments`, `shares`,
`saves`, `reach`, `followers` = abonnés gagnés par le COMPTE) à un horizon (`24`, `72`, `168` h) en fourchette `low ≤
mid ≤ high`. Écrite **seulement** par le jeton de service (ici) ou l'assistant MCP (actions `predictions` /
`add_prediction`, docs/CM_MCP.md) ; jamais par une page du site ou de l'appli (session → `403 read_only`). Jamais
réécrite ni effacée : chaque envoi **ajoute** des lignes, la plus récente d'une étape fait foi (l'historique sert à
noter les prévisions). Effacée seulement avec sa publication ou sa vidéo.
- **Étapes** (`stage`) : `pre` avant la sortie (refusée une fois sortie : `too_late`) ; `early` après la sortie, avec
  les premiers chiffres (refusée avant : `not_published`) ; `backtest` calculée après coup pour une vidéo passée, avec
  `as_of` = dernière donnée utilisée, **au plus tard à la date de publication** (sinon `leak` : aucune donnée
  postérieure à la sortie).
- **Écrire** : `POST /predictions` `{org_id?, items: [{cible, stage, as_of?, model?, note? (300), basis? (objet, 4 000
  car.), kpis: [{horizon_h, metric, low, mid, high, observed?: {value, age_h, source: cm|historique|instagram|export|autre}}]}]}`
  (≤ 200 éléments, ≤ 30 mesures). Cible : `target_id`, OU `post_id` / `ref` (+ `platform` : toutes les cibles actives
  sinon), OU `video_id`, OU `account` (« instagram:@pseudo ») + `external_id` (vidéo relevée sans publication cm).
  Résultat par élément : `{index, ok, rows, targets?, videos?, error?: invalid | not_found | forbidden | too_late |
  not_published | leak, message?}`. Droits : « Peut publier » sur le compte. `source` = `routine:<CM_SERVICE_CLIENT>`.
- **Réel** : cm garde des relevés datés de chaque vidéo de moins de 31 jours (`cm_video_snapshots`, à chaque relevé :
  au plus 1 par heure les 2 premiers jours, toutes les 6 h jusqu'à 8 jours, puis 1 par jour ; gardés 180 jours). Le
  chiffre à l'horizon est interpolé entre les deux relevés qui l'encadrent (tolérance 6 h à 24 h, 12 h à 72 h, 24 h à
  7 j), sinon le plus proche dans la tolérance, sinon inconnu (jamais inventé). Abonnés : évolution du compte entre
  la veille de la sortie et le jour de l'horizon (relevé quotidien, tous posts confondus). Sans relevé : `observed`
  envoyé avec un backtest (chiffre historique et son âge).
- **Lire** : `GET /predictions?ref_prefix=&platform=&account_id=&days=60&limit=&cursor=` → `[{target_id, video_id,
  platform, account_id, published_at, scheduled_at, ref, title, forecast}]` ; `forecast` = `{stage (pre, sinon
  backtest, sinon early), made_at, as_of, source, model, note, kpis: [{horizon_h, metric, low, mid, high, revised
  (dernière « early ») | null, actual: {value, age_h, source: cm | cm_compte | <observed>} | null, hit}]}`.
  `GET /predictions/history?target_id=|video_id=` : toutes les lignes. `GET /calendar?…&predictions=1` : `forecast`
  sur chaque élément qui en a une (planning, vue Jour : bouton « Prévisions », éteint par défaut, retenu sur
  l'appareil). `GET /videos/snapshots?video_id=|external_id=|platform=&account_id=&days=10` : relevés datés.
  `GET /predictions/followers?platform=&account_id=&days=365` : abonnés du compte jour par jour (`[{day, followers}]`, le jour J
  n'est complet qu'à la fin de J : un modèle « à l'instant T » ne lit que les jours d'avant).
- Côté claude-cloud : `scripts/predictions.py` (modèle statistique, backtest sans fuite, prévisions des vidéos
  programmées, révision après la sortie).

## 13. Podcast : l'émission est un compte (flux RSS servi par cm)
Sonde : `GET /config` → `podcast: true`, `post_kinds.video` contient `podcast`, `post_kinds.audio` = `["podcast"]`,
`stats_metrics.podcast` = `["views"]`. Code : adaptateur `cm/platforms/podcast.py` (registre des plateformes),
`models/cm_podcast.py`, `services/cm_podcast.py` (règles, son), `services/cm_podcast_feed.py` (flux),
`services/cm_podcast_stats.py` (écoutes), `routers/cm_podcast.py` (émission, épisodes, flux public) ; tests
`api/tests/test_cm_podcast*.py`.

**Principe.** La plateforme `podcast` a pour compte une **émission** : un flux RSS public servi par cm,
`https://cm.chapote.fr/podcast/<slug>.xml` (RSS 2.0 + `itunes` + `podcast` (Podcasting 2.0) + `content`). Pas d'OAuth
ni de jeton : la « connexion » est la création de l'émission. On inscrit le flux **une fois, à la main**, sur Spotify
for Creators, Apple Podcasts Connect, Deezer for Podcasters, Amazon Music for Podcasters, YouTube Studio (Créer →
Nouveau podcast → flux RSS) et Podcast Index (liens et étapes dans `shared/cm-core/apps/content/composer/podcast.ts`) ; elles relèvent
ensuite d'elles-mêmes chaque épisode qui entre dans le flux. Un épisode naît d'une **cible podcast** d'une
publication, comme un Reel naît d'une cible Instagram.

- **Émission (compte)** : `POST /podcasts` `{org_id?, title, description, author, owner_email, categories,
  language?="fr", subtitle?, owner_name?, show_type?=episodic|serial, explicit?=false, website?, copyright?,
  locked?=true, slug?}` → 201. Créée dans son propre tiroir seulement (403 dans un tiroir partagé ou une vue
  combinée). `owner_email` obligatoire (code de vérification de Spotify, Apple, Amazon, YouTube) : une **adresse dédiée
  à l'émission**, jamais une adresse personnelle (elle est publique dans le flux). `categories` : 1 à 3 `[catégorie,
  sous-catégorie|null]` de la liste officielle d'Apple (`APPLE_CATEGORIES`). `slug` : tiré du titre par défaut (3 à 60
  lettres minuscules, chiffres, tirets ; 409 `detail.code` = `slug_taken`) ; **figé dès qu'un épisode est publié**
  (409 `detail.code` = `slug_locked`).
  `podcast:guid` = UUID v5 de l'adresse du flux (stable). Image : `PUT /podcasts/{id}/image` (octets bruts, JPEG ou PNG
  carré de 1 400 à 3 000 px, 8 Mo ; transparence posée sur du blanc, RVB). Réglages : `PATCH /podcasts/{id}` (mêmes
  champs, + `listings: {spotify|apple|deezer|amazon|youtube|podcastindex: "https://…" | null}` = adresse de
  l'émission sur la plateforme une fois acceptée), `GET /podcasts`, `GET /podcasts/{id}` (+ `episodes` ; `can_edit` :
  publier, modifier ou retirer les épisodes ; `can_manage` : réglages, image, suppression). Réglages, image et
  suppression : **propriétaire seulement** (403 pour un membre d'un groupe partagé, même « Peut publier »).
  - Dans `GET /accounts` : `platform: "podcast"`, slug `podcast:@<slug>`, `status`, `can_publish` ; dans les groupes
    et le partage comme tout compte (`POST /groups` `{accounts: [{platform: "podcast", account_id}]}`) : un membre du
    groupe la voit, « Peut publier » publie dessus et modifie ou retire ses épisodes (pas les réglages de l'émission),
    « Lecture seule » la voit seulement ; hors groupe : 404.
  - **Déconnexion** (propriétaire seulement) : `DELETE /podcast/accounts/{id}` → `status: "disconnected"`, cibles à
    venir `CANCELLED` (`fail_reason: account_disconnected`). Le flux, les épisodes publiés et leurs fichiers restent
    servis **aux mêmes adresses** (comme un Reel reste sur Instagram). **Reconnexion** : `POST
    /podcast/accounts/{id}/reconnect` → `connected`, cibles annulées par la déconnexion reprises.
  - **Supprimer les données** (après déconnexion, route commune : `POST /accounts/podcast/{id}/erase` avec le code
    reçu par e-mail) : émission, épisodes, fichiers, écoutes et chiffres effacés ; le flux répond 404. L'aperçu
    (`GET /accounts/podcast/{id}/erase`) donne en plus `hosted: {episodes, files}`. `DELETE /podcasts/{id}`
    (propriétaire, sans code) déconnecte l'émission puis supprime ses données de la même façon (`posts: "future"`).
- **Publier un épisode** : `POST /posts` (section 2) avec une cible `{platform: "podcast", account: "podcast:@<slug>",
  scheduled_at, options}` (options et replis : section 2). Nature `video` (MP4, MOV ou WebM : son extrait par ffmpeg en
  **MP3 128 kb/s, 44,1 kHz, stéréo, −16 LUFS**, tags ID3 v2.3) ou `audio` (MP3 ou M4A gardé tel quel, section 2 bis) ;
  `image`, `text`, `carousel`, `story` → 400 « Podcast : … ». `POST /posts/{id}/targets` ajoute l'émission à une
  publication existante, `PATCH /targets/{id}` change ses options avant l'heure, une annulation avant l'heure ne crée
  aucun épisode.
  - À l'heure : l'épisode est créé (un seul par cible, guid neuf), le son se prépare, la cible est `PUBLISHING` ; son
    prêt → `PUBLISHED`, `external_id` = guid de l'épisode, `url` = l'émission sur la première plateforme inscrite
    (`listings`), sinon le flux (jamais le fichier : l'ouvrir compterait une écoute). L'épisode entre alors dans le
    flux.
  - Échec (fichier sans son, format illisible) → `FAILED` avec le message ; `POST /targets/{id}/retry` re-prépare le
    **même** épisode (même guid, jamais un deuxième). Préparation interrompue par un redémarrage : reprise seule tant
    qu'il reste des essais, sinon `FAILED` « Préparation du son interrompue : relancez la publication. ».
  - Émission déconnectée à l'heure → `FAILED` « Cette émission a été déconnectée. », aucun épisode.
- **Épisodes** (réglages de l'émission) : `GET /podcasts/{id}/episodes[?ref=<ref>]`, `GET|PATCH|DELETE
  /podcasts/episodes/{eid}` (textes, numéros, `publish_at`, `ref`, `description_html` : HTML court nettoyé (`p`, `br`,
  `b`, `strong`, `i`, `em`, `ul`, `ol`, `li`, `a` http/https) ; le son ne change pas). `DELETE` = retiré du flux, guid
  jamais réutilisé : un épisode publié disparaît de `GET /videos` et des chiffres comme une vidéo retirée, un épisode
  encore en préparation fait échouer sa cible. Image d'épisode : `PUT|DELETE /podcasts/episodes/{eid}/image` (mêmes
  règles que l'émission). Transcription : `PUT /podcasts/episodes/{eid}/transcript?format=vtt|srt|txt|json` (2 Mo ;
  `podcast:transcript`), `DELETE …/transcript`. Écoute avant publication : `GET /podcasts/episodes/{eid}/audio`.
  Un épisode ne se crée que par une publication : `POST /podcasts/{id}/episodes` → 410 `{"detail": {"code":
  "episode_from_post", "message"}}`. `POST /podcasts/episodes/{eid}/retry-audio` ne vaut que pour un épisode sans
  cible ; celui d'une publication → 409 `detail.code` = `retry_target` (relancer la cible).
- **Flux et fichiers** (publics, sans connexion, relayés par le nginx de cm) : `GET|HEAD /podcast/<slug>.xml`
  (`Cache-Control: public, max-age=300`, `ETag`, `Last-Modified`, 304) ; `/podcast/<slug>/<guid>.mp3|m4a` (épisode
  publié seulement ; `HEAD`, `Range` une plage, 206 + `Content-Range`, 416, `Content-Length` exact = `enclosure length`),
  `/podcast/<slug>/cover-<n>.jpg|png`, `/podcast/<slug>/<guid>-<n>.jpg|png`, `/podcast/<slug>/<guid>.vtt|srt|txt|json`.
  `GET /podcasts/{id}/feed-preview` → `{feed_url, xml, missing, published, scheduled}` (`missing` : ce qui empêche
  l'inscription : image, aucun épisode publié).
- **Écoutes = `views`** : comptées par cm au téléchargement du son (`GET`, fichier demandé jusqu'au bout ou ≥ ~1 min ;
  la sonde `bytes=0-1` et `HEAD` ne comptent pas) ; une par personne (empreinte SHA-256 de l'IP + user-agent avec un sel
  aléatoire du jour, jamais l'IP en clair ; empreinte effacée au bout de 48 h) et par épisode sur 24 h glissantes ;
  robots, validateurs et outils exclus. Le relevé range ces écoutes comme les chiffres des autres comptes : une ligne
  par épisode publié dans `GET /videos` (`platform: "podcast"`, `external_id` = guid, `views`), le total de l'émission
  dans `GET /stats` (`metrics: ["views"]`). Un épisode dépublié (`publish_at: null`) garde sa ligne et son historique
  mais sort du total ; un épisode retiré du flux perd sa ligne. Détail par appli : `GET /podcasts/{id}/stats?days=30` → `{by_day,
  episodes: [{id, title, publish_at, total, last_7d, period}], clients: {spotify, apple, deezer, amazon, youtube, …,
  browser, other}, total, period}`, `GET /podcasts/stats?days=30` (toutes les émissions).
- **Planning** : `GET /calendar` montre la cible, puis l'épisode publié, comme pour les autres comptes (filtres par
  compte et par groupe compris).
- **Clients** : le site et le jeton de service voient le podcast partout. L'app mobile annonce les plateformes qu'elle
  sait afficher par l'en-tête `X-Chapote-Platforms` (noms séparés par des virgules, ex.
  `tiktok,youtube,instagram,threads,facebook,podcast,linkedin`) ; un client `X-Chapote-App: cm-mobile` sans cet en-tête
  ne reçoit que les cinq réseaux d'origine : aucune donnée `podcast` ni `linkedin` (comptes, `/config`, planning, publications et cibles, y
  compris dans la réponse des actions sur une publication, vidéos, chiffres, groupes, `/me/capabilities`, Partage,
  notifications et leurs réglages) ; une publication dont toutes les cibles sont cachées répond 404. Un en-tête vide
  vaut un en-tête absent. Notifications du téléphone : l'app annonce ses plateformes à l'enregistrement
  (`PUT /mobile/push`, même en-tête) ; un téléphone qui n'a pas annoncé `podcast` ne reçoit aucune notification d'une
  cible podcast (sinon : « Épisode publié »).
- **Côté claude-cloud (contes)** : une émission par compte (ex. `contes`, créée une fois à la main dans cm), puis pour
  chaque conte une publication avec la cible `podcast:@<slug>` (`ref` du conte, `scheduled_at`,
  `options.episode_number`) par `chapote_cm.py programme`, suivie comme les autres (`GET /posts?ref_prefix=…`, `retry`
  une fois si `FAILED`).

## 14. Automatisations (routine)

Les automatisations de Chain Maker (docs/CM_CHAIN.md, « API ») avec `Authorization: Bearer <CM_SERVICE_TOKEN>` : 401
sans jeton ou s'il est faux ; 403 `chain_forbidden` si le compte du jeton (`CM_SERVICE_USER_EMAIL`) n'est pas admin de
CM avec le droit `app_chain`. Mêmes réponses que le site (`Rule`, `Run`, `Catalog` de `shared/cm-core/apps/chain/rules/chain.ts`),
dans le tiroir du compte du jeton seulement : un `org_id` qui désigne un autre tiroir rend 403 `chain_forbidden`
(liste, catalogue, création) ou 404 `rule_not_found`.

| méthode et chemin | corps | réponse |
|---|---|---|
| `GET /routine/automations/catalog` | — | briques ouvertes au compte du jeton, choix, modèles |
| `GET /routine/automations` | — | automatisations du tiroir |
| `POST /routine/automations` | `{title, definition}` | 201, l'automatisation, **toujours inactive** (`enabled: false`, `created_via: "routine"`) ; la personne l'active sur le site ou l'app |
| `GET /routine/automations/{id}` | — | l'automatisation |
| `PATCH /routine/automations/{id}` | `{title?, definition?}` | l'automatisation ; une définition changée passe à la version suivante et **repasse inactive** (`enabled: false`) jusqu'à ce que la personne la réactive |
| `GET /routine/automations/{id}/runs?before=` | — | exécutions, 50 par page, la plus récente d'abord ; `before` : id de la dernière reçue |

- Une définition est vérifiée contre le catalogue du compte du jeton : 422 `{code, message, path}` en français
  (`variable_type`, `unknown_variable`, `brick_unavailable`…).
- Un champ pilote (`platform`, `kind`, `source`, `when`, `tiktok_mode`, champ nommé dans un `x-show-if`…) n'accepte
  aucune variable : 422 `variable_type` (docs/CM_CHAIN.md, « Variables »). Une définition enregistrée qui ne passe
  plus ces contrôles est refusée au prochain `PATCH` de sa définition et à l'activation.
- `content.post.publish` (docs/CM_CHAIN_PLATFORMS.md §7) : `tiktok_mode` n'accepte que `draft` (422 `enum` pour
  `direct`) ; un compte d'une autre plateforme que `platform` : 422 `invalid`, `path` `steps.N.params.account` ;
  `source` = `url` avec `kind` `text` ou `carousel` : 422 `invalid`, `path` `steps.N.params.kind`.
- La routine n'active, ne désactive, ne supprime ni n'essaie une automatisation : ces gestes restent au site et à l'app
  (`POST /chain/rules/{id}/enabled`, `/reactivate`, `/trial` et `DELETE /chain/rules/{id}` avec le jeton : 403
  `chain_forbidden`).

