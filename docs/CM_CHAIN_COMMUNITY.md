# Chain : briques de Community

Suite de [CM_CHAIN.md](CM_CHAIN.md) (registre des briques, moteur, bus d'événements). Code :
`api/src/services/bricks/community.py` (briques et source de choix), `api/src/services/bricks/_platform_made.py`
(code commun aux briques tirées du registre des plateformes), `api/src/services/ig_live.py` (événement des messages
privés), `api/src/services/cm_bricks.py` (`Reason`) ; textes des raisons : `shared/cm-core/chain.ts`.

## 1. Actions

Briques produites d'après `platforms.ALL` à chaque `catalog()` ; une brique qu'aucune plateforme n'offre n'est pas
produite. Toutes en version 1, fournisseur `community`.

### Disponibilité

Les briques de Community sont déclarées sans `run`, avec `available` qui rend faux : `cm_bricks.usable` est faux,
elles ne figurent pas dans les briques ouvertes de la personne (`cm_chain.open_bricks`, donc pas dans
`GET /chain/catalog`), un modèle qui en contient une les compte manquantes (`absent`), et une automatisation qui en
contient une est refusée à l'enregistrement (422 `brick_unavailable`). Tant qu'elles n'ont pas de `run`, leurs
paramètres peuvent changer sans changer de version ([CM_CHAIN.md](CM_CHAIN.md) §1, « Versionnage »).

### Actions sur un commentaire

Elles visent le commentaire du déclencheur : `needs = ("comment",)`, aucun paramètre `platform`.

| clé | offerte si | paramètres | sorties | effet | coût |
|---|---|---|---|---|---|
| `community.comment.reply` | `has_inbox` | `text` (requis), `platforms` | `comment.id`, `queued` | `publish` | `reply: 1` |
| `community.comment.hide` | `has_inbox` | `platforms` | `comment.id`, `queued` | `external` | — |
| `community.comment.unhide` | `has_inbox` | `platforms` | `comment.id`, `queued` | `external` | — |
| `community.comment.private_reply` | `supports_private_reply` | `text` (requis), `platforms` | `comment.id`, `queued` | `publish` | `dm: 1` |
| `community.comment.flag` | une plateforme `has_inbox` | `flags` (requis), `value` | `comment.id` | `write` | — |
| `community.comment.unflag` | une plateforme `has_inbox` | `flags` (requis) | `comment.id` | `write` | — |
| `community.comment.mark` | une plateforme `has_inbox` | `status` (requis) | `comment.id` | `write` | — |

- `has_inbox` : l'adaptateur a un rang dans la boîte de réception (`inbox_rank`) : Instagram, YouTube, Threads,
  Facebook. `supports_private_reply` : Instagram et Facebook. TikTok n'offre aucune de ces actions.
- `platforms` (facultatif, titre « Seulement sur », « Only on ») : liste dont les éléments sont une énumération des
  plateformes qui offrent l'action (plateformes à boîte de réception pour `reply`, `hide`, `unhide` ; plateformes à
  réponse privée pour `private_reply`), libellés de l'adaptateur dans `x-labels` et `x-labels_en`. Vide ou absent :
  toutes ces plateformes.
- `text` : chaîne de `TEXT_MAX` = 2200 caractères au plus (plafond des réponses écrites depuis la boîte de
  réception).
- `flags` : liste de clés d'étiquettes, choix tirés de la source `community.flags` (`x-source`).
- `value` : chaîne de `cm_flags.MAX_VALUE` = 200 caractères au plus (valeur de l'étiquette posée).
- `status` : `ignored` (« Lu », « Read ») ou `contacted` (« Contacté », « Contacted »).
- Sorties : `comment.id` (type `comment`) ; `queued` (booléen) pour les quatre actions envoyées à la plateforme.
- `flag` et `unflag` demandent en plus la fonctionnalité `flags` (`feature` de la brique) : sans elle, la brique
  n'est pas ouverte à la personne ([CM_FLAGS.md](CM_FLAGS.md)). `mark` ne la demande pas.

Résumés affichés : `répondre « {text} »`, `masquer le commentaire`, `réafficher le commentaire`,
`répondre en privé « {text} »`, `étiqueter {flags}`, `retirer {flags}`, `marquer {status}`.

### Source `community.flags`

Enregistrée par `b.source("community.flags", …)` : `[{value, label}]`, étiquettes système et étiquettes actives du
tiroir (`cm_flags.catalog`), dans l'ordre d'affichage, une fois par clé (une vue combinée de plusieurs tiroirs peut
répéter une clé : le premier libellé est gardé).

### Message privé

`community.dm.send`, offerte si `supports_dm` (Instagram, Facebook) : paramètres `platform` (énumération des
plateformes qui l'offrent) et `text` (requis, sans plafond déclaré) ; aucune sortie, effet `publish`, coût `dm: 1`,
pas de sujet requis. Même disponibilité que les actions sur un commentaire.

## 2. Événement `community.dm.received`

Émis par `ig_live.record_dm_received`, tâche de fond du webhook Instagram (`POST /api/cm/instagram/webhook`) une fois
la signature `X-Hub-Signature-256` vérifiée (403 sinon, rien n'est émis).

- **Messages retenus** (`ig_live.dm_events`) : `object` = `instagram`, chaque `entry[].messaging[].message` qui a un
  `mid` ; l'écho d'un message envoyé par le compte (`is_echo`) et la suppression (`is_deleted`) sont ignorés. Compte
  destinataire : `recipient.id`, sinon `entry.id`.
- **Une ligne par compte qui reçoit** : chaque `InstagramAccount` non révoqué, en mode API (`IG_MODE_API`), dont
  `ig_user_id` ou `ig_app_user_id` est le destinataire. Un compte en mode routine ou révoqué ne donne rien. Un même
  compte Instagram connecté dans deux tiroirs (deux lignes `InstagramAccount`) donne une ligne par tiroir.
- **Tiroir** : celui du compte. **Sujet** : `("instagram_account", <id du compte cm>)`.
- **Données** : `platform` = `instagram`, `account_id` (id du compte dans cm), `sender_id` (id de l'expéditeur envoyé
  par Meta, `null` s'il manque), `mid`. Jamais le texte ni les pièces jointes.
- **Dedup** : `dm:<id du compte cm>:<empreinte>:received`, empreinte = 40 premiers caractères hexadécimaux du SHA-256
  du `mid` (le `mid` entier ne tient pas dans la colonne `dedup`, 160 caractères). Un message renvoyé par Meta ne
  donne pas de deuxième ligne.
- **Ordre** : les tâches de fond du webhook tournent l'une après l'autre ; l'événement est enregistré avant la
  notification push du message (`cm_push.direct_messages`). Une erreur de base est journalisée (nombre de messages,
  ids des comptes, type de l'erreur, jamais le message), la transaction est annulée et la notification part quand
  même.
- **Conservation** : celle du bus (8 jours) ; `cm_events.erase_for_account(db, "instagram", id)` l'efface avec le
  compte ([CM_CHAIN.md](CM_CHAIN.md) §3).

Aucune brique déclencheur ne lit cet événement.

## 3. Raisons des actions de Community

Les actions de Community, sans `run` (§1), ne rendent aucun de ces codes ; le tableau donne le sens de chaque code.

Codes de `cm_bricks.Reason`, mêmes valeurs que `ReasonCode` de `shared/cm-core/chain.ts`, qui donne leur texte
(`REASON_TEXT`, anglais dans `cm/src/i18n/en/chain.ts` et `mobile/src/i18n/en/chain.ts`). Une raison `<code>:<détail>`
s'affiche « texte (détail) » (`parseReason`, `reasonText`).

| code | texte affiché | sens |
|---|---|---|
| `own_comment` | commentaire écrit par l’un de vos comptes | commentaire écrit par l'un des comptes connectés du tiroir (`cm_flags.own_identities`, `cm_flags.is_own` ; même code que le refus de `cm_flags.check_own`) |
| `already_replied` | commentaire déjà répondu | le commentaire a déjà une réponse |
| `reply_blocked_by_flag` | réponse bloquée par une étiquette | une étiquette du commentaire a le `reply_mode` `never` ([CM_FLAGS.md](CM_FLAGS.md)) |
| `keyword_rule` | réponse laissée à une règle de mot-clé | une règle de mot-clé répond à ce commentaire |
| `not_supported` | action indisponible sur cette plateforme | la plateforme du commentaire n'offre pas l'action |
| `flag_locked` | étiquette posée à la main ou par l’IA | étiquette que l'action ne peut pas retirer (même code que le refus de `cm_flags.remove_flag`) |
| `flags_off` | étiquettes non activées sur ce compte | fonctionnalité `flags` fermée pour le tiroir du commentaire |
| `dm_window_closed` | fenêtre de 24 h du message privé fermée | plus de 24 h depuis le dernier message de la personne |
| `private_reply_expired` | commentaire trop ancien pour une réponse privée | commentaire publié il y a plus de `cm_inbox.PRIVATE_REPLY_DAYS` = 7 jours |
| `platform_refused:<code>` | action refusée par la plateforme | refus de la plateforme, `<code>` = son code d'erreur brut (`platform_refused:10` → « action refusée par la plateforme (10) ») |
| `send_uncertain` | envoi non confirmé, il a pu partir | envoi parti sans réponse de la plateforme : il a pu aboutir |
