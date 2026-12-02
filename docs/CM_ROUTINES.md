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
     publication non annulée porte cette référence, `409 {"code": "duplicate_ref", "post_id": …}` (réutiliser ce post).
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
   - options YouTube : `{title?, description?, tags: [], privacy_status: "public"|"unlisted"|"private",
     made_for_kids: false, synthetic_media: false, category_id: "10", notify_subscribers: true, default_language?: "fr"}`
   - options Instagram : `{caption?, hashtags?: [], collaborators?: ["pseudo"], share_to_feed: true, thumb_offset_ms?}` —
     `thumb_offset_ms` : couverture = l'image de la vidéo à cet instant, si aucune image n'est envoyée par `PUT /cover`
   - Champs propres à chaque plateforme, limites et replis (champ absent = repli) :

     | Plateforme | Champ | Limite | Si absent |
     |---|---|---|---|
     | TikTok | `caption` (ou `title`) | 2 200 caractères (UTF-16), hashtags compris | `caption` commune du post, sinon `title` du post |
     | TikTok | `hashtags` | ajoutés à la fin s'ils manquent | aucun |
     | YouTube | `title` | 100 caractères, sans `<` `>` | `title` du post |
     | YouTube | `description` | 5 000 octets, sans `<` `>` | `caption` commune |
     | YouTube | `tags` | 500 caractères au total, sans `,` | aucun |
     | YouTube | `category_id` | nombre (`"10"` = Musique) | `"22"` |
     | YouTube | `default_language` | code langue (`fr`, `en`, `pt-BR`) | non précisée |
     | YouTube | `made_for_kids` | obligatoire (règle YouTube) | — refusé (400) |
     | YouTube | `synthetic_media`, `notify_subscribers` | booléens | `false`, `true` |
     | Instagram | `caption` | 2 200 caractères, 30 hashtags au plus | `caption` commune |
     | Instagram | `hashtags` | ajoutés à la fin s'ils manquent (compte dans les 30) | aucun |
     | Instagram | `collaborators` | 3 pseudos au plus (invitation de collaboration) | aucun |
     | Instagram | `share_to_feed` | booléen | `true` |
2. `PUT /posts/{id}/parts/{n}` (octets bruts, morceaux de `part_size`, dans l'ordre ; renvoyer un morceau déjà reçu est sans effet)
3. `PUT /posts/{id}/cover` (facultatif ; JPEG/PNG ≤ 8 Mo) → couverture Instagram (`cover_url`) ; gardée sur le serveur jusqu'à la publication (`GET /posts/{id}` → `has_cover`), renvoyable tant que la cible Instagram n'est pas partie
4. `POST /posts/{id}/submit` → vérifie la vidéo pour chaque compte, puis programme.

## 3. Suivre
`GET /posts/{id}` → `targets[]` : `status` (`SCHEDULED`, `DISPATCHING`, `PUBLISHING`, `AWAITING_ROUTINE`,
`MANUAL`, `PUBLISHED`, `INBOX`, `FAILED`, `CANCELLED`), `url`, `external_id`, `error_message`. Après une erreur Instagram,
cm vérifie lui-même si le Reel est en ligne quand même (même légende) avant de conclure à l'échec.
Annuler : `POST /targets/{id}/cancel` (cible pas encore partie, en échec `FAILED` ou brouillon TikTok `INBOX` ; sinon 409 ;
la cible passe `CANCELLED`, sort du planning, et la même plateforme peut être rajoutée par `POST /posts/{id}/targets`) ; relancer un échec : `POST /targets/{id}/retry` (la vidéo est relue depuis
l'archive Drive si elle n'est plus sur le serveur).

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
- `ref` déjà portée par une autre publication active → `409 {"code": "duplicate_ref", "post_id": …}` ; format sans `/` → 400.
- Le post est ensuite rangé dans le Drive comme les autres (section 8), `infos.json` compris (statut et liens actuels).
- Si sa vidéo n'est plus sur le serveur, l'archivage s'arrête en erreur (`archive.error` le dit) : renvoyer la vidéo.

### Renvoyer la vidéo d'un post : `PUT /posts/{id}/video`
Pour un post prêt dont la vidéo n'est plus sur le serveur (l'archiver, relancer un brouillon TikTok…). Même découpage
que la création :
1. `PUT /posts/{id}/video {video_size}` → `{part_size, part_count}` (409 si la vidéo est encore sur le serveur) ;
2. `PUT /posts/{id}/video/parts/{n}` (octets bruts, dans l'ordre ; renvoyer un morceau déjà reçu est sans effet) ;
3. `POST /posts/{id}/video/complete` → vidéo vérifiée et remise au post ; avec une `ref`, archivée au passage suivant
   (moins d'une minute), et gardée sur le serveur 7 jours au plus en attendant. Ensuite `POST /targets/{id}/resend-draft`
   ou `/retry` peuvent s'en servir.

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
  référence (`POST /posts` → 409 `duplicate_ref`).
- Post encore en envoi (avant `submit`) : les cibles ajoutées attendent le `submit` (`DRAFT`), comme les autres.
- Post annulé, ou vidéo plus disponible : 409, recréer la publication.

### Modifier une cible pas encore partie : `PATCH /targets/{id}`
`{scheduled_at?, options?}` sur une cible `DRAFT` ou `SCHEDULED` (sinon 409 : déjà partie, ou prise par la routine).
L'id de la cible se lit dans `GET /posts/{id}` → `targets[].id`.
- `scheduled_at` : nouvelle heure.
- `options` : **partielles**, fusionnées avec celles de la cible, puis revérifiées (mêmes limites que la section 2) ;
  une clé à `null` revient au texte commun du post ; les `hashtags` ne sont ajoutés que s'ils manquent (renvoyer la
  même liste ne les double pas).

  | plateforme | clés de texte | autres |
  |---|---|---|
  | Instagram | `caption`, `hashtags`, `collaborators` | `share_to_feed` |
  | TikTok | `title` (ou `caption`), `hashtags` | `privacy_level`, `allow_comment`, `allow_duet`, `allow_stitch`… |
  | YouTube | `title`, `description`, `tags` | `category_id`, `privacy_status`, `made_for_kids`… |

  Exemple : `PATCH /api/cm/targets/981 {"options": {"title": "Clair de lune #piano", "hashtags": ["debussy"]}}`.

## 4. Instagram sans connexion officielle (mode « routine »)
Tant que le compte Instagram n'est pas connecté officiellement dans cm, sa cible passe en `AWAITING_ROUTINE` à
l'heure : la routine la publie elle-même (`GET /routine/due`, `GET /routine/targets/{id}/video` et `/cover`,
`POST /routine/targets/{id}/claim`, puis `/done {url, external_id, published_at}` ou `/failed {message}`).

## 5. Commentaires (comptes Instagram)
- Remonter : `POST /routine/comments` `{org_id?, username, items: [{id, media_id, parent_id?, username, user_id?, text,
  like_count, timestamp, video_title?, video_url?}]}` (n'importe quel compte Instagram du tiroir ; sans doublon ;
  `org_id` à omettre pour mon tiroir, section 0).
- Actions demandées dans cm (répondre, masquer, réponse privée) : `GET /routine/actions?org_id=` (même sens) →
  `[{id, account: "instagram:@…", username, comment_id, media_id, author, type: reply|hide|private_reply, text}]`,
  puis `POST /routine/actions/{id}/done?org_id=` `{ok: true}` ou `{ok: false, error}`.
- Tant que la permission « commentaires » n'est pas accordée à cm par Meta, les actions sur les commentaires
  remontés par la routine lui reviennent, même pour un compte connecté officiellement (mode api).

## 5 bis. Carnet des user stories (lecture seule)
`GET /routine/user-stories[?q=]` : les stories de l'administration (`/admin/user-stories`), dans le même ordre (priorité
haute d'abord, puis la plus récemment modifiée) → `[{id, title, story, details, area, status: idea|planned|in_progress|
done|dropped, priority: high|medium|low, created_at, updated_at}]` ; `q` cherche dans le titre, le récit, le détail et
le domaine. La routine ne peut ni créer, ni modifier, ni supprimer une story : cela reste à l'administration
(superadmin, second facteur), ou passe par une migration de données (exemple : `c1a0de5e5524`).

## 5 ter. Boîte de réception et étiquettes (docs/CM_FLAGS.md, lot 1)
Commentaires relevés par cm (Instagram, YouTube, Facebook… ; Instagram « routine » : remontés par la routine, section 5),
lus et traités par la routine dans la boîte de réception de cm (claude-cloud : `chapote_cm.py commentaires-cm`,
`cm-repond`, `cm-ignore`, `cm-masque`). Un commentaire est désigné par son id cm. Le jeton agit au nom de
`CM_SERVICE_USER_EMAIL`, sous sa responsabilité : cm n'envoie aucun commentaire à une IA.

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

**Agir** : `POST /comments/{id}/reply` `{text}` (≤ 2 200 caractères), `/private-reply` `{text}`, `/hide`, `/ignore`
(« Lu ») ; aussi `/contacted`, `/reopen` → le commentaire. Commentaire de mon tiroir : sans `org_id` (`org_id=-N` pour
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
  `spam`, `arnaque`, `insulte`, `haine`, `harcelement`, `menace`, `contenu_sexuel`, `a_signaler` (Raison) ; modes de
  réponse : docs/CM_FLAGS.md §2.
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
   `POST /inbox/comments/{id}/flags`, qui renvoie le commentaire).

Porte : `CM_FLAGS_OPEN` faux et propriétaire du tiroir ni « staff » ni dans `CM_FLAGS_EMAILS` → `403 {"code":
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
seule). Compte inconnu, déconnecté ou hors de mon périmètre : 404. Code : `routers/cm_inbox.py` (routes),
`services/platforms/instagram.py` (`dm_lookup`, `dm_send_to`, `comment_own_media`), `services/instagram_service.py`
(appels Graph) ; tests `api/tests/test_cm_dm_routine.py`.

**Sonde de déploiement (E)** : `GET /config` → `features.dm_routine: true` (toujours vrai une fois déployé ; absent =
version d'avant, ne pas appeler les routes ci-dessous).

**A. Auteur d'un commentaire** : chaque commentaire rendu par `GET /inbox/comments` et `GET /inbox/comments/{id}/thread`
gagne `author_id` : l'id Instagram de la personne qui a écrit (IGSID, `from.id` de l'API ou `user_id` remonté par la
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
  fermée (dernier message de la personne il y a plus de 24 h, ou elle n'a jamais écrit) →
  `409 {"detail": {"code": "dm_window_closed", "message": "Instagram n'autorise une réponse que dans les 24 h …"}}`.
- Même limite de débit que les réponses de la boîte (300 envois par heure et par tiroir, `rl:cmreply:`) → `429`.
- Instagram refuse l'envoi (demande de message pas acceptée, personne indisponible, quota…) →
  `502 {"detail": {"code": "platform_error", "message"}}` ; mêmes `400` / `403` / `404` / `409 reconnect_required` que B.
- `POST /inbox/conversations/{conversation_id}/send?account_id=` (envoi depuis une conversation, site et app) accepte le
  même `attachment` : `text` devient facultatif, exactement l'un des deux (`422` sinon) ; pièce jointe sur Messenger
  (`platform=facebook`) → `400 attachment_unsupported`. Sur cette route Instagram aussi, la fenêtre fermée est
  désormais `409 {"detail": {"code": "dm_window_closed", "message"}}` et un refus d'Instagram
  `502 {"detail": {"code": "platform_error", "message"}}` (avant : `detail` en simple texte, même message ; le site et
  l'app lisent les deux formes) ; « Compte à reconnecter » reste un `409` en texte sur cette route.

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
- **Stockage** : une publication est rangée dans le Drive du tiroir du compte, donc chez son propriétaire. S'il n'a
  pas de Drive : `409 {"code": "storage_required", "owner": "<nom>", "message"}`.

## 9. Stockage Drive (obligatoire pour publier)
Chaque personne (son tiroir) range ses vidéos dans **son** Google Drive, par la même connexion que l'archivage
(« Connecter Google Drive », droit `drive.file` : Chapote ne voit et ne supprime que ce qu'il a créé).
Dossier : automatique. À la connexion, Chapote crée « cm.chapote.fr » à la racine du Drive (le nom peut être
changé, le dossier déplacé : il est suivi par son identifiant, `storage.folder_url`) et y range
`<compte>/<AAAA-MM>/<AAAA-MM-JJ HHhMM — Titre>/` (section 8). Pas de dossier au choix : avec `drive.file`, Chapote
n'écrit que dans un dossier qu'il a créé (sauf dossier de compte déjà relié à la bibliothèque, section 8).
Plusieurs stockages par espace : un autre compte Google (« Connecter Google Drive » à nouveau, avec un nom), ou un
autre dossier du même Drive (« cm.chapote.fr — nom », créé par Chapote). Règles : une vidéo va dans le stockage
**attribué** à l'un de ses comptes (ou à l'un de leurs groupes) ; sinon dans le premier stockage non attribué qui a la
place, **dans l'ordre** (`position`). Le stockage retenu est gardé pour la publication (`archive.link_id`).
- `GET /drive/storages?org_id=` → résumé de l'espace + `storages: [{id, name, position, email, folder_url, assign,
  quota_gb, used_bytes, drive_free_bytes, room_bytes, retention, delete_after_days, state, max_quota_gb, error}]`.
- `POST /drive/storages?org_id= {from_id, name}` (admin) : nouveau dossier dans le Drive du stockage `from_id`.
- `PATCH /drive/storages/{id}?org_id= {name?, quota_gb? | clear_quota, retention?, delete_after_days?, position?,
  assign: {accounts: [["instagram", 3]], groups: [12]}, set_assign: true}` (admin ; `assign` vide = tous les comptes).
- `DELETE /drive/storages/{id}?org_id=` (admin) : retire le stockage (fichiers gardés dans le Drive ; l'accès Google
  n'est révoqué que si aucun autre stockage n'utilise ce compte Google).
- `POST /drive/oauth/start {org_id, name?}` : `name` = nom du nouveau stockage (autre compte Google).
- `GET`/`PUT /drive/storage` restent valables (résumé ; réglages du **premier** stockage).
- Sans Drive relié : `POST /posts` → `409 {"code": "storage_required", "message"}`.
- Vidéo qui ne tient pas (quota réservé ou espace libre du Drive) : `POST /posts` et `PUT /posts/{id}/video` →
  `409 {"code": "storage_full", "message", "needed_bytes", "free_bytes"}`.
- `GET /spaces` → chaque espace porte `storage: {count, connected, email, folder_url, quota_gb, used_bytes, drive_free_bytes, retention,
  delete_after_days, state}` (valeurs connues, sans appel à Google) ; `state` : `ok` | `almost_full` (≥ 90 %) | `full`
  | `missing` (pas de Drive).
- `GET /drive/storage?org_id=` → même objet, relu chez Google (≤ 10 min), plus `max_quota_gb`.
- `PUT /drive/storage?org_id= {quota_gb, retention, delete_after_days}` (administrateur) : `quota_gb` = Go réservés à
  Chapote (null = tout l'espace libre ; au plus `max_quota_gb`, sinon 400) ; `retention` : `keep` |
  `delete_after_publish` | `delete_after_days` (avec `delete_after_days` 1 à 365).
- Conservation : quand toutes les cibles d'une publication sont terminées (au moins une publiée), selon `retention`,
  la vidéo, la couverture et la légende **créées par Chapote** vont à la corbeille du Drive (tout de suite, ou N jours
  après la dernière publication) ; `infos.json` reste et continue d'être mis à jour (`archive.purged_at`).
- `used_bytes` : octets des fichiers rangés par Chapote et pas encore supprimés.
- Notification de l'app mobile : type `storage` (préférence `storage`), `data: {type: "storage", state, org_id}`,
  une fois à chaque passage de 90 % (`almost_full`) puis de 100 % (`full`).
- Sur le site : carte « Stockage » (Bibliothèque), bandeau presque plein / plein, écran « Connecter votre Google
  Drive » à la 1re ouverture d'un espace sans Drive. Réglage serveur : `CM_STORAGE_REQUIRED` (true par défaut).

## 7. Mode validation
Si une vidéo ne doit plus partir (validation, retour en réserve), annuler ses cibles : `POST /targets/{id}/cancel`.
cm publie tout ce qui est programmé.

## 8. Archivage dans le Drive par cm
Chaque publication créée par l'API avec une `ref` est rangée par cm dans le Drive de l'espace, avec l'arborescence
qu'utilisait le PC :

```
<compte>/<AAAA-MM>/<AAAA-MM-JJ HHhMM — Titre>/   Titre.mp4, Titre.txt (légende), couverture.jpg, infos.json
contes/<KHM-NNN — Titre>/                        Titre — partie N.mp4 (et .txt, couverture — partie N.jpg), infos.json
```
(heure de Paris de la 1ʳᵉ cible ; caractères `/ \ : * ? " < > |` retirés des noms.)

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

Quand : **dès la création** du post (la vidéo est envoyée tout de suite, sans attendre la publication), puis
`infos.json` à chaque changement de statut. Un post en erreur est repris tout seul **30 min** après son dernier essai
(`archive.last_try`) ; toute erreur est écrite dans `archive.error`. Relancer tout de suite :
- `POST /posts/{id}/archive/retry` : une publication (avec une `ref`) ;
- `POST /archive/retry {org_id?}` → `{relaunched: n}` : toutes celles en erreur de l'espace (reprises par lots de 5
  par minute ; un envoi qui dépasse 25 min est repris au passage suivant).

Ces dossiers ne donnent **jamais** de brouillon « à valider » (infos.json avec `compte` + `id`, section 6). Sans Drive
d'archivage, le post l'indique (`archive.error`) et cm réessaie toutes les 30 min ; rien n'empêche la publication.

Limites : `CM_MAX_UPLOAD_MB` par vidéo, nombre de publications par jour et par espace (`post_limiter`), quota
YouTube : `YOUTUBE_DAILY_POSTS` envois par 24 h et par espace (50 par défaut), et 100 envois par jour pour tout le projet Google.
Création de publications : `CM_DAILY_POSTS` par espace et par 24 h glissantes (150 par défaut ; seules les publications
réellement créées comptent, pas les tentatives refusées) → au-delà, `429`.
