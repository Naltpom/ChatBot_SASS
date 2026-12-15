# Étiquettes des commentaires et modération — cm.chapote.fr

**Statut (02/12/2026)** : lot 1 « Étiquettes » codé sur la branche `claude/cm-etiquettes` (humains + routines par le jeton de
service). Lots 2 (modération) et 3 (IA intégrée, MCP) : conception ci-dessous, rien de codé.

S'appuie sur la boîte de réception (`cm/apps/community/inbox/router.py`, `cm/apps/community/inbox/service.py`, `CmComment`), les droits (`cm_access`),
le jeton de service des routines (docs/CM_ROUTINES.md) et, pour le lot 3, l'assistant et le MCP cm (docs/CM_MCP.md).

## 0. En une page

- Un commentaire porte **une ou plusieurs étiquettes**, chacune avec une **valeur** facultative : « trop bien continue, tu
  pourrais jouer Vivaldi les 4 saisons » → `remerciement` + `demande_morceau` (valeur « Vivaldi – Les Quatre Saisons »).
- Trois portées : **système** (fournies par Chapote, pour tous), **tiroir** (créées par l'utilisateur, tous ses comptes),
  **comptes / groupes** (ex. `demande_morceau` pour les comptes ghost-hands Instagram + YouTube, comme les règles de mots-clés).
- Qui pose une étiquette : **un humain** (cartes de la page Commentaires, vue « Trier » au clavier), **une routine** par le
  jeton de service (claude-cloud), **une automatisation** de Chain Maker (source `rule`, §2), plus tard **l'IA intégrée**
  de cm (option) et **une IA externe par le MCP** (lot 3).
- Deux sens de « proposé », à ne pas confondre :
  1. une IA **invente une nouvelle étiquette** → la définition est `proposed` jusqu'à validation humaine (valider ou refuser) ;
  2. une IA **pose une étiquette existante** → la pose est active tout de suite (tri, filtres, compteurs), affichée en
     pointillés « à confirmer » jusqu'à ce qu'un humain la confirme (✓) ou la retire.
- Une étiquette retirée par un humain n'est **jamais reposée** par une IA (pierre tombale).
- Chaque étiquette porte un **mode de réponse** : `never` (personne ne répond), `suggest`, `auto`. Le mode d'un commentaire
  est le plus strict de ses étiquettes ; le serveur refuse à une routine de répondre à un commentaire en `never`.
- **Jamais d'étiquette sur un commentaire écrit par l'un des comptes connectés du tiroir** (toutes plateformes, pas seulement
  le compte qui reçoit). Un compte perso non connecté est un auteur comme un autre.
- Lot 2 : fiche par auteur et **échelle de modération** (`à surveiller` → `masquage auto` → `à signaler` → `à bannir`), seuils
  réglables par compte, page « Avertissements ».

## 1. Décisions (Nathan, 01/12/2026) et corrections (02/12/2026)

1. Classement des deux façons : IA de l'utilisateur (externe) et IA intégrée de cm (option payante, lot 3).
2. Une étiquette inventée par une IA est **proposée à valider** ; l'utilisateur crée les siennes ; le classement à la main
   marche sans aucune IA (« Tinder sans swipe » = vue Trier).
3. Classement de l'historique, au choix et **par compte** : tout, ou à partir d'une date (`classify_since`).
4. Seuils de modération réglables par compte (lot 2).

Corrections après lecture du code (02/12/2026) :
- **Le MCP cm n'accepte pas les routines** : `/api/cm/mcp` ne prend que le jeton assistant de 5 min du bot chapote.fr
  (`cm_mcp.py`, `cm_assistant.verify_token`), sans OAuth, et `CM_MCP_ENABLED` est éteint. L'IA externe du lot 1 = les
  routines par **REST + `CM_SERVICE_TOKEN`**. Le MCP pour les commentaires demande une couche OAuth (calquée sur
  `emails_oauth.py`) : lot 3.
- **La politique IA publiée exclut les commentaires et les pseudos** (`cm_assistant.py` en tête, CM_MCP.md, WIDGET_CM.md
  §6). Avant que cm envoie un commentaire à une IA (IA intégrée, outils MCP), il faut une nouvelle catégorie d'accord
  `comments` (`KINDS`, `CmAiConsent`, `CmAccountAiPermission`, défaut faux), un passage de `CM_AI_POLICY_VERSION` (tous les
  accords « à revoir »), la politique IA et le DPA, et des **alias d'auteur** (HMAC stable, jamais `author` / `author_id`).
  Lot 3. Le lot 1 n'envoie rien à aucune IA : la routine est l'outil de l'utilisateur, avec son propre jeton.
- **Origine décidée par le serveur** : le jeton de service agit comme un utilisateur complet (`get_cm_user`). Toute écriture
  avec un Bearer est donc `source = "ai"`, `client = settings.CM_SERVICE_CLIENT` (« routine »), quoi que dise le corps ;
  avec le cookie : `source = "human"`.
- **Routes** : `POST /api/cm/comments/{id}/flags` serait capturé par `POST /comments/{comment_id}/{action}` (422). Tout passe
  sous `/api/cm/inbox/…` et `/api/cm/flags`, dans `cm/apps/community/flags/router.py` inclus **avant** `cm_inbox` dans `main.py`.
- **Étiquettes système** : `_tenant_check` interdit une ligne sans tiroir → contrainte propre `ck_cm_flags_owner`
  (système = sans tiroir, sinon un seul des deux). Les tests vident les tables à chaque test (`real_db` : TRUNCATE) et
  créent le schéma par `create_all` : les étiquettes système sont donc posées par le code (`ensure_system_flags`,
  idempotent, `ON CONFLICT DO NOTHING`), pas par une migration de données.
- **Portée compte** : comme `CmKeywordRule`, une étiquette de tiroir vise des `accounts` (`["instagram:1", "youtube:2"]`)
  et des `groups` (ids) ; vide = tous les comptes. Une marque sur plusieurs plateformes n'a qu'une étiquette.
- **Mes comptes** : `upsert` ne repère que le compte qui reçoit (`is_own_comment`) et range ce cas en `ignored`, comme un
  « Lu ». Le lot 1 calcule donc, à la demande, l'ensemble des identités du tiroir (`author_id` et pseudo en minuscules de
  chaque compte connecté, par plateforme). Il refuse toute étiquette sur un commentaire qui correspond, et l'exclut de la
  file « À classer ».
- **Instagram n'a ni API de signalement ni API de blocage** : au lot 2, ces échelons sont des tâches (lien du profil,
  motif). YouTube permet de bannir un auteur (`comments.setModerationStatus`, `banAuthor`) ; une Page Facebook permet de
  bloquer un utilisateur. Le code actuel n'a ni l'un ni l'autre (`yt.hold_comment` seulement) : à ajouter au lot 2.
- **Droits du lot 1** : poser ou retirer une étiquette = le droit d'agir sur le commentaire (`edit` + `require_account`
  « edit », comme répondre ou « Lu »). Gérer le catalogue = administrateur du tiroir. Pas de nouvelle permission de partage
  au lot 1 (une case « Étiquettes » comme « Mots-clés » viendra avec l'IA intégrée, quand l'étiquetage automatique coûtera).
- **Données** : colonnes `JSON` (pas de JSONB dans le projet) : `GROUP BY payload` est impossible → colonne texte
  `value_norm` (valeur repliée) pour compter les valeurs.

## 2. Modèle de données (lot 1)

Migration `2026_12_07_c1a0de5e5529_cm_comment_flags.py` (down `c1a0de5e5528`), écrite à la main, parité stricte avec
`models/cm.py`.

### `cm_flags` — les étiquettes

| Colonne | Type | Rôle |
|---|---|---|
| `id` | Integer PK | |
| `organization_id`, `owner_user_id` | FK CASCADE, NULL | tiroir ; les deux NULL = étiquette système |
| `key` | String(40) | slug `[a-z0-9_]`, stable ; unique par tiroir, et parmi les étiquettes système ; jamais une clé système dans un tiroir |
| `label` | String(60) | libellé (système : français ; anglais dans `api/src/i18n` ou une table de traduction côté front) |
| `color` | String(20) | nom de couleur de la palette du front (`green`, `blue`, `amber`, `red`, `violet`, `slate`…) |
| `kind` | String(12) | `intent` · `tone` · `moderation` · `other` |
| `description` | Text NULL | consigne pour classer (lue par les routines, plus tard l'IA intégrée), ≤ 500 car. |
| `value_label` | String(40) NULL | si l'étiquette a une valeur : son nom (« Morceau », « Sujet ») ; NULL = pas de valeur |
| `reply_mode` | String(10) | `never` · `suggest` · `auto` (défaut `suggest`) |
| `moderation_weight` | SmallInteger | poids pour le lot 2 (stocké, pas utilisé au lot 1) |
| `accounts` | JSON | `["instagram:1", …]`, vide = tous les comptes (tiroir seulement) |
| `groups` | JSON | ids de groupes (tiroir seulement) |
| `position` | Integer | ordre d'affichage (touches 1-9 de la trieuse) |
| `status` | String(10) | `active` · `proposed` · `rejected` · `archived` |
| `created_by` | String(10) | `system` · `user` · `ai` |
| `client` | String(40) NULL | client qui l'a proposée (`routine`) |
| `created_by_user_id` | FK users SET NULL | |
| `created_at`, `updated_at` | DateTime (naïf UTC, `utcnow`) | |

Contraintes : `ck_cm_flags_owner` = `(created_by = 'system' AND owner_user_id IS NULL AND organization_id IS NULL) OR
(created_by <> 'system' AND (owner_user_id IS NULL) <> (organization_id IS NULL))`. Index uniques partiels :
`uq_cm_flags_system_key (key) WHERE owner_user_id IS NULL AND organization_id IS NULL`,
`uq_cm_flags_owner_key (owner_user_id, key) WHERE owner_user_id IS NOT NULL`,
`uq_cm_flags_org_key (organization_id, key) WHERE organization_id IS NOT NULL`.

Étiquettes système (posées par `ensure_system_flags`, mises à jour tant que leur définition change dans le code) :

| key | libellé | kind | valeur | mode |
|---|---|---|---|---|
| `remerciement` | Remerciement | intent | | auto |
| `question` | Question | intent | | suggest |
| `demande_contenu` | Demande de contenu | intent | Sujet | suggest |
| `retour_constructif` | Retour constructif | intent | Sur quoi | suggest |
| `correction` | Correction | intent | Sur quoi | suggest |
| `tag_ami` | Ami identifié | intent | | auto |
| `vide_emoji` | Émojis seuls | other | | never |
| `hors_sujet` | Hors sujet | other | | suggest |
| `moquerie` | Moquerie | tone | | suggest |
| `question_ia` | Question sur l'IA | other | | never |
| `partenariat` | Partenariat ou presse | other | | never |
| `spam` | Spam | moderation (1) | | never |
| `arnaque` | Arnaque ou lien douteux | moderation (2) | | never |
| `insulte` | Insulte | moderation (2) | | never |
| `haine` | Propos haineux | moderation (3) | | never |
| `harcelement` | Harcèlement | moderation (3) | | never |
| `menace` | Menace | moderation (5) | | never |
| `contenu_sexuel` | Contenu sexuel | moderation (3) | | never |
| `a_signaler` | À signaler | moderation (0) | Raison | never |
| `avis` | Avis ou remarque | intent | | suggest |
| `reponse_video` | Répond à la vidéo | intent | | auto |

(entre parenthèses : `moderation_weight`). `avis` et `reponse_video` (02/12/2026) sont neutres : avec elles, chaque
commentaire traité par une routine porte au moins une étiquette (plus de « none » côté claude-cloud).

### `cm_comment_flags` — une étiquette posée sur un commentaire

`id` ; `comment_id` FK `cm_comments.id` **ON DELETE CASCADE** (les purges de commentaires sont des `delete()` SQL en lot :
`cm_jobs.cleanup`, `cm_account_data`) ; `flag_id` FK `cm_flags.id` ON DELETE CASCADE ; `source` (`human` · `ai` · `rule`) ;
`client` String(40) NULL ; `confidence` Float NULL ; `value` String(200) NULL ; `value_norm` String(200) NULL (valeur repliée :
minuscules, sans accents ni espaces doubles) ; `by_user_id` FK SET NULL ; `created_at` ; `confirmed_at`,
`confirmed_by_user_id` ; `removed_at`, `removed_by_user_id`, `removed_source`.
Index : `uq_cm_comment_flags_pair (comment_id, flag_id)` unique, `ix_cm_comment_flags_flag (flag_id, comment_id)`.
Pas de colonnes de tiroir : le tiroir est celui du commentaire.

Règles d'écriture (une seule requête atomique `INSERT … ON CONFLICT (comment_id, flag_id) DO UPDATE … WHERE …`, sûre avec
plusieurs workers et des routines qui rejouent leurs appels) :
- pose humaine : (re)active la ligne (`removed_at` NULL), `source = human`, `confirmed_at = now` ;
- pose IA : crée la ligne ; sur une ligne existante, met à jour `confidence` / `value` **seulement si** elle est encore une
  pose IA non confirmée et non retirée. Une ligne retirée (`removed_at` non NULL) reste retirée ;
- retrait humain : `removed_at = now`, `removed_source = human` (pierre tombale) ; retrait IA : seulement ses propres poses
  non confirmées, et sans pierre tombale (la ligne est supprimée).
- pose d'une automatisation (brique `community.comment.flag`, docs/CM_CHAIN_COMMUNITY.md §6) : `source = rule`,
  `client = chain:<règle>`, non confirmée. Comme une pose IA : crée la ligne ; sur une ligne existante, met à jour
  `client` / `confidence` / `value` **seulement si** elle est encore une pose `rule` non confirmée et non retirée (le
  `ON CONFLICT` ne touche que la même source) ; jamais une pose humaine, IA ou confirmée, jamais une pierre tombale.
  La brique n'envoie que les clés sans ligne sur le commentaire : une pose d'une autre règle garde son client.
  Retrait d'une automatisation (`community.comment.unflag`) : seulement les poses `rule` non confirmées (ligne
  supprimée) ; sinon `flag_locked`. Une personne qui pose ou confirme la même étiquette en fait une pose humaine ou
  confirmée, qu'une automatisation ne retire plus.
- toute pose humaine ou IA (ou « rien à signaler ») met `cm_comments.classified_at` (si NULL) et `classified_by` (`human` ·
  `ai:<client>`). Un humain qui classe un commentaire déjà classé par une IA écrase `classified_by`. Une pose `rule` ne
  classe pas et ne note pas « Traité MCP » (seule une pose `ai` note `flagged`). Elle n'est pas « à confirmer » : le filtre
  `unconfirmed` et les pointillés du front ne concernent que `ai`.

### `cm_comments` (colonnes ajoutées)

`classified_at` DateTime NULL, `classified_by` String(48) NULL ; index partiel
`ix_cm_comments_unclassified (platform, account_id, published_at) WHERE classified_at IS NULL`.

### `cm_flag_settings` — réglages de classement

`id` ; tiroir (`organization_id` / `owner_user_id`, `_tenant_check`) ; `platform` String(20) NULL, `account_id` Integer NULL
(NULL/NULL = défaut du tiroir) ; `classify_since` DateTime NULL (NULL = tout l'historique) ; `updated_by_user_id` ; `updated_at`.
Index uniques partiels par tiroir et par (tiroir, plateforme, compte). Effacé avec le compte (`cm_account_data`).

### Compte déplacé, groupe supprimé

- `cm_access.move_account` (transfert, reprise) passe aussi les commentaires du compte dans le nouveau tiroir, puis
  `cm_flags.on_account_moved` (même transaction) : poses des étiquettes d'un autre tiroir supprimées (système gardées),
  commentaire sans pose active de nouveau « À classer », compte retiré des étiquettes de l'ancien tiroir (archivée si elle
  ne vise plus rien), réglages `classify_since` de ce compte dans l'ancien tiroir supprimés. Par sécurité, une pose ne
  compte que si son étiquette est système ou du tiroir du commentaire (affichage, filtres, compteurs, mode de réponse).
  La migration rattache les commentaires des comptes déjà déplacés au tiroir actuel de leur compte.
- Même transaction : les réponses / masquages / réponses privées en file pour la routine (`pending_action`) sur les
  commentaires du compte sont annulés (`pending_action` NULL, `action_error` = `"account_moved"` ; un commentaire sans
  action en file garde son `action_error`). Écrits par l'ancien tiroir, ils ne sont jamais livrés par
  `GET /routine/actions` du nouveau ; un `POST /routine/actions/{id}/done` tardif de l'ancienne routine reçoit 404 et rien
  n'est republié. Déplacement vers le même tiroir : la file n'est pas touchée.
- Choix assumé : un commentaire classé « rien à signaler » (`none`) ou qui garde une pose système reste classé ; les
  étiquettes personnalisées du nouveau tiroir ne s'appliquent qu'aux commentaires « À classer ».
- Groupe supprimé (`DELETE /groups/{id}`, effacement d'un compte) : il sort des `groups` des étiquettes ; une étiquette
  active ou proposée qui ne vise plus rien est archivée. `PATCH` ignore un id de groupe déjà sur l'étiquette mais supprimé.

## 3. API du lot 1

Toutes les routes : `cm_launch_gate`, `capture_account_scope` (services/cm_deps.py), puis la porte de la fonction (§6). Erreurs en français, comme
le reste de cm. Cookie de session **ou** jeton de service (Bearer).

### Catalogue

- `GET /api/cm/flags?account=<plateforme:id>&status=active|proposed|archived|all` → `[Flag]`. Sans `account` : tout le
  catalogue du tiroir (système + tiroir). Avec `account` : les étiquettes qui s'appliquent à ce compte (système + tiroir dont
  `accounts`/`groups` sont vides ou le visent). Défaut `status=active`, et `proposed` toujours inclus pour un admin (badge).
  `Flag` = `{id, key, label, color, kind, description, value_label, reply_mode, accounts, groups, position, status, created_by,
  client, system: bool, can_edit: bool}`.
- `POST /api/cm/flags` `{key?, label, color?, kind?, description?, value_label?, reply_mode?, accounts?, groups?}` :
  - cookie, admin du tiroir → `active` ;
  - Bearer (routine) → `proposed` (`created_by = ai`). Avant de créer, cm replie le libellé (minuscules, sans accents,
    `_`) et le compare aux clés et libellés existants (actifs, proposés, refusés). S'il y a correspondance, il renvoie
    l'existante (`200`, `"existing": true`) au lieu d'en créer une. Une étiquette refusée n'est jamais reproposée.
    Plafond : 10 propositions en attente par tiroir (`429`). L'existante n'est rendue qu'à un accès qui la voit (accès
    partagé : celles pour tous les comptes ou qui visent ses comptes / groupes), et une refusée seulement à un accès à tout
    le tiroir ; sinon `409` `{"code": "key_taken"}`, sans la définition. Même `409 key_taken` pour une clé déjà prise.
  - accès partagé (groupes, `allowed`) : `accounts` et `groups` vides (= tout le tiroir) refusés (`400`).
  - `key` absente = dérivée du libellé ; refus d'une clé système ou déjà prise (`409`) ; plafond `MAX_FLAGS = 60` par tiroir.
- `PATCH /api/cm/flags/{id}` (admin, cookie seulement) : `label, color, kind, description, value_label, reply_mode, accounts,
  groups, position, status (active|archived)`. Les étiquettes système ne se modifient pas (`403`).
- `POST /api/cm/flags/{id}/approve` (proposée → active) ; `POST /api/cm/flags/{id}/reject` (proposée → refusée, ses poses
  supprimées). Admin, cookie seulement.
- `GET /api/cm/flags/settings` → `{default: {classify_since}, accounts: [{account: "instagram:1", classify_since}]}` ;
  `PUT /api/cm/flags/settings` `{account?: "plateforme:id", classify_since: ISO|null}` (admin).

### Étiquettes d'un commentaire

- `POST /api/cm/inbox/comments/{id}/flags` `{flags: [{key, value?, confidence?}], none?: bool, replace?: bool}` → le
  commentaire (`comment_out` + étiquettes). `none: true` = « rien à signaler » (classé sans étiquette). `replace: true`
  (humain seulement) retire les étiquettes actives absentes de la liste. Une clé inconnue, archivée ou refusée → `422`
  `unknown_flag` (une routine propose d'abord par `POST /api/cm/flags`). Une étiquette proposée peut être posée.
  Commentaire d'un de mes comptes → `409` `own_comment`. Le tiroir est celui du **compte** du commentaire (tiroir actuel,
  `_tenant_of`), donc pas besoin d'`org_id` ; un commentaire resté dans un autre tiroir que son compte → `404`. Il faut le droit d'agir sur ce compte (sinon `403`), et le commentaire doit
  être visible (sinon `404`).
- `DELETE /api/cm/inbox/comments/{id}/flags/{key}` → le commentaire (routine : une pose humaine ou confirmée → `409`
  `flag_locked` ; pose absente : sans effet).
- Erreurs d'une règle d'étiquette : `{"detail": {"code", "message"}}` (`own_comment`, `unknown_flag`, `flag_locked`,
  `flag_absent`, `feature_off`, `reply_blocked_by_flag`, `key_taken`).
- `POST /api/cm/inbox/comments/{id}/flags/{key}/confirm` (humain) → le commentaire.
- `POST /api/cm/inbox/comments/flags/batch` `{items: [{id, flags: [...], none?}]}` (≤ 200) →
  `[{id, ok: true, flags: [...]} | {id, ok: false, error: "not_found"|"forbidden"|"own_comment"|"unknown_flag:<key>"|
  "feature_off"|"rate_limited"}]` (`flags` : poses actives, mêmes champs que dans `comment_out`). Rejouable sans effet de
  bord. Limiteur `rl:cmflags:` (600 commentaires / 10 min par tiroir ; au-delà : `rate_limited` pour ce commentaire).
- `GET /api/cm/inbox/flags/summary?days=30&account=&scope=` → `{unclassified, proposed, by_flag: [{key, label, color, count}],
  top_values: [{key, value, count}]}` (valeurs les plus fréquentes : morceaux demandés, sujets…).

### Routes existantes enrichies (ajouts seulement : les routines et l'app installée continuent de marcher)

- `comment_out` gagne `flags: [{key, label, color, kind, source, client, confidence, value, confirmed, proposed}]` (poses
  actives seulement, une requête par page via `_with_flags`, à côté de `_with_videos` : liste, fil, mot-clé, réponse
  d'action), `reply_mode` (le plus strict, `null` sans étiquette), `classified_at`, `own` (écrit par l'un de mes comptes).
- `GET /inbox/comments` gagne `flags=a,b` (au moins une), `no_flags=c` (aucune de celles-ci), `unclassified=1` (pas classé,
  pas écrit par l'un de mes comptes, publié après `classify_since` du compte ou du tiroir), `unconfirmed=1` (au moins une pose
  IA à confirmer), en `EXISTS` / `NOT EXISTS`. Le keyset, la liste simple et `X-Next-Cursor` ne changent pas.
- Mêmes filtres dans `POST /inbox/comments/read` (« Tout marquer comme lu » sur un filtre) et `GET /inbox/videos`.
- **Garde** : `POST /comments/{id}/reply|private-reply` avec un Bearer sur un commentaire dont le `reply_mode` est `never`
  → `409` `reply_blocked_by_flag`, seulement si le tiroir du commentaire a la fonction ouverte (§6 ; fermée, la routine ne
  voit ni ne retire les étiquettes). Un humain peut toujours répondre.
- Même garde, sans Bearer, pour une réponse demandée par un assistant du MCP utilisateur (canal mcp) : `409`
  `reply_blocked_by_flag`, sans moyen de passer outre ([CM_MCP_UTILISATEUR.md](CM_MCP_UTILISATEUR.md)
  « Outils Community »).
- Réponse **mise en file** pour la routine avec un Bearer, par une règle de mot-clé, par une automatisation ou par un
  assistant du MCP utilisateur (`pending_action.via` = `"service"`, `"rule:<id>"`, `"chain:<règle>"` ou
  `"mcp:<personne>"`) : si le commentaire passe en `never` (pose
  unique ou en lot, pose d'une automatisation, ou étiquette passée en `never`), elle est annulée (`pending_action` vidé,
  erreur `reply_blocked_by_flag` dans `error` du commentaire) et `GET /routine/actions` ne la rend plus. Une réponse
  demandée par une personne n'est pas touchée.
- `GET /api/cm/config` gagne `features.flags` (bool, pour l'utilisateur connecté).

## 4. Front cm (lot 1)

- **Cartes** (`CommentCard`) : une ligne de puces après le texte. Une puce « Libellé · valeur » à la couleur de l'étiquette ;
  une pose IA non confirmée en pointillés, avec ✓ pour confirmer et × pour retirer quand on a le droit ; une étiquette
  proposée porte la mention « proposée ». Le menu « … » gagne « Étiquettes… » : une fenêtre avec le catalogue du compte, une
  recherche, un champ pour la valeur, et « Créer une étiquette » pour un admin.
- **Filtre** dans la barre de la liste : Toutes · À classer · À confirmer · une étiquette · sans étiquette.
- **Vue « Trier »** (4ᵉ vue de la page Commentaires, à côté de Fil, Par vidéo, Un par un). Source : `unclassified=1`, du plus
  récent au plus ancien, toutes vidéos confondues, avec un compteur. Un commentaire à la fois, avec sa vidéo et son fil.
  - Les 9 premières étiquettes du compte sont en boutons ; les touches **1-9** les basculent.
  - Une étiquette avec valeur ouvre un champ (Entrée valide).
  - **0** = « Rien à signaler ».
  - **Entrée** = classer et passer au suivant ; **S** = passer sans classer ; **←** = revenir au précédent ; **R** = répondre.
  - Il n'y a pas de glissement : boutons et clavier seulement.
  - En lecture seule, la vue est consultable sans boutons. Liste vide : « Tout est classé ».
- **Page `/commentaires/etiquettes`** :
  - Système (lecture seule), Tous mes comptes, Comptes et groupes (création et modification avec le même formulaire de
    portée que les mots-clés) ; archivage.
  - Section « Proposées » avec Valider et Refuser.
  - Réglage « Classer à partir du » par compte et par défaut (tout l'historique, ou une date).
- Logique pure partagée dans `shared/cm-core/socle/flags.ts` (+ tests) : mode le plus strict, repli des libellés, texte d'une puce,
  correspondance touche → étiquette. Recopiée par `node shared/sync.mjs`.
- Traductions anglaises (`cm/src/lib/i18n/en/…`), `npm run i18n:check`.
- App mobile : rien au lot 1 (champ `flags` optionnel ignoré) ; consignes pour la conversation de l'app quand on voudra
  afficher les puces.

## 5. Côté claude-cloud (lot 1)

- `scripts/chapote_cm.py commentaires-cm` sort les étiquettes (`etiquettes` : `flags` résumés) et `reply_mode` de chaque
  commentaire, et en tête le catalogue des comptes (`GET /api/cm/flags?account=`), « à classer » et `top_values`
  (`GET /api/cm/inbox/flags/summary`).
- `cm-etiquette --id <id> --flag cle[=valeur] … [--rien]` et `cm-etiquettes --lot <fichier.json>` (`/inbox/comments/flags/batch`) ;
  `cm-propose --label … [--valeur …] [--comptes …]` (`POST /api/cm/flags`, en attente de validation).
- `cm-repond` refuse localement un commentaire en `never` (le serveur le refuse aussi).
- Skill `commentaires` : chaque commentaire traité reçoit ses étiquettes (la table de décision correspond aux clés système),
  `reply_mode` est lu avant de répondre, `demandes.md` est alimenté par `top_values`.

## 6. Ouverture et droits

- Porte : fonctionnalité « flags » du propriétaire du tiroir, réglée dans Administration → Utilisateurs
  (`cm/core/features.py` : exception de la personne, sinon réglage global, sinon équipe Chapote `cm_launch.is_staff`).
  `CM_FLAGS_OPEN` et `CM_FLAGS_EMAILS` sont supprimées (03/12/2026). La porte teste le **propriétaire du tiroir**, jamais l'utilisateur du jeton de service. Fermée →
  `403` `feature_off` sur les routes d'étiquettes. Les champs ajoutés aux commentaires restent présents, mais vides.
- Voir une étiquette = voir le commentaire (`account_allowed`). Poser, retirer, confirmer = `require(tenant, "edit")` et
  `require_account(…, "edit")`. Catalogue et réglages = `require(tenant, "admin")` (étiquettes de tiroir), cookie
  seulement, sauf la proposition par Bearer. Un périmètre combiné (`?scope=`) reste en lecture seule.

## 7. Lot 2 — Modération (conception)

- `cm_authors` par (tiroir, plateforme, `author_id`, sinon pseudo) : premier et dernier passage, nombre de commentaires,
  nombre par étiquette (cache), `score`, `level` (`none` · `watch` · `auto_hide` · `report` · `ban`), raison, `level_set_by`,
  notes. Une ligne `cm_author_accounts` par compte où l'auteur a écrit : c'est elle qui permet de purger à la déconnexion
  d'un compte et à une demande de suppression Meta. Pas de rapprochement entre plateformes.
- Score = somme des `moderation_weight` des poses actives sur la fenêtre de temps (×2 pour une pose humaine, confirmée ou
  issue d'une règle), ×1,5 si l'auteur a écrit sur plusieurs comptes.
  - **Seules les poses humaines, confirmées ou issues d'une règle font monter au-delà de `watch`.** Une pose IA non confirmée
    mène au plus à `watch`, et le commentaire entre dans la file « À confirmer ».
  - `menace` posée par une IA → niveau proposé, jamais appliqué.
  - Transitions atomiques (`UPDATE … WHERE level = :ancien`).
- Seuils par compte (défaut du tiroir, puis surcharge) : `watch` ≥ 1 / 30 j ; `auto_hide` ≥ 3 / 30 j ; `report` ≥ 5 / 30 j ou
  ≥ 3 sur au moins 2 comptes ; `ban` ≥ 8, ou une étiquette `menace` confirmée.
- Actions : masquage automatique des commentaires suivants (`hide` : Instagram, YouTube, Facebook, Threads) ; bannissement
  YouTube et blocage d'une Page Facebook, à ajouter dans les adaptateurs ; signalement et blocage Instagram = tâche manuelle
  avec lien. `ban` et `report` ne partent jamais sans un clic humain.
- Page `/commentaires/avertissements` ; permission de partage « Modération ». **Fait le 02/12/2026** : le serveur
  applique `reply_mode = never` aux réponses automatiques par mot-clé (`cm_keywords.scan` : commentaire écarté,
  raison `reply_never` dans l'aperçu ; une réponse de règle déjà en file pour la routine est annulée si une étiquette
  `never` arrive ensuite : `block_queued_reply`, envoi noté `reply_blocked_by_flag`).
- Données personnelles : profilage de tiers → politique de confidentialité (art. 13/14), conservation alignée sur celle des
  commentaires (purge 365 j, effacement avec le compte), jamais montré à l'auteur, jamais partagé entre tiroirs.

## 8. Lot 3 — IA (conception)

- Préalable : catégorie d'accord `comments` + nouvelle version de la politique IA + DPA + alias d'auteur (§1).
- IA intégrée (option payante) : table `cm_user_features` (option par utilisateur, posée par le superadmin en attendant une
  facturation cm), quota mensuel propre (`cm_ai_usage`, pas `ai_quota_*` du bot, qui compte les messages du widget), jobs de
  classement et de reprise d'historique (table `cm_flag_jobs`, avancement), sortie JSON validée contre le catalogue du compte.
- MCP : couche OAuth 2.1 calquée sur emails.chapote.fr, actions `comments_list`, `comment_thread`, `flags_list`,
  `comment_flag`, `flag_propose`, `flags_summary` derrière `search_actions` / `execute_action`. Les droits sont
  l'intersection de l'option de l'utilisateur, des permissions IA du compte et des catégories permises au client (page
  d'admin).
- Politique de réponse complète : ton, modèles, plafond par fil ; réponse suggérée dans la carte.
- Tableau de bord « Ce que demande votre public » (`top_values`) ; puces dans l'app mobile.
