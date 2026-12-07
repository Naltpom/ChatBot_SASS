# Chain : briques de Community

Suite de [CM_CHAIN.md](CM_CHAIN.md) (registre des briques, moteur, bus d'événements). Code :
`api/src/services/bricks/community.py` (actions et source de choix), `api/src/services/bricks/_community_run.py`
(exécution des actions sur un commentaire), `api/src/services/bricks/community_triggers.py` (déclencheurs),
`api/src/services/bricks/community_conditions.py` (conditions), `api/src/services/bricks/community_templates.py`
(modèles), `api/src/services/bricks/_platform_made.py` (code commun aux briques tirées du registre des plateformes),
`api/src/services/cm_inbox_actions.py` (gardes et envoi unique), `api/src/services/cm_inbox_waiting.py` (commentaires
sans réponse), `api/src/services/ig_live.py` (événement des messages privés), `api/src/services/cm_bricks.py`
(`Reason`) ; textes des raisons : `shared/cm-core/chain.ts`.

## 1. Actions

Briques produites d'après `platforms.ALL` à chaque `catalog()` ; une brique qu'aucune plateforme n'offre n'est pas
produite. Toutes en version 1, fournisseur `community`.

### Disponibilité

Les sept actions sur un commentaire ont un `run` et un `dry_run` : elles sont utilisables et figurent dans
`GET /chain/catalog` pour une personne qui y a droit (`brick.<clé>`, défaut : admins de CM). `flag` et `unflag`
demandent en plus la fonctionnalité `flags`. Leurs paramètres sont figés : un changement passe par une nouvelle
version ([CM_CHAIN.md](CM_CHAIN.md) §1, « Versionnage »).

`community.dm.send` est déclarée sans `run`, avec `available` qui rend faux : `cm_bricks.usable` est faux, elle ne
figure pas dans les briques ouvertes de la personne (`cm_chain.open_bricks`), un modèle qui la contient la compte
manquante (`absent`), et une automatisation qui la contient est refusée à l'enregistrement (422
`brick_unavailable`).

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
- `text` : chaîne de `cm_inbox_actions.MAX_TEXT` = 2200 caractères au plus (plafond des réponses écrites depuis la
  boîte de réception). Les variables (`{{trigger.comment.author}}`…) sont rendues avant le contrôle. Une plateforme
  peut avoir une limite plus courte (`reply_max` de l'adaptateur, mesurée par `reply_len`) : Threads, 500 (`TEXT_MAX`
  de `threads_service`, un emoji compte pour sa longueur en UTF-8) ; contrôlée à l'envoi (§6).
- `flags` : liste de clés d'étiquettes, choix tirés de la source `community.flags` (`x-source`).
- `value` : chaîne de `cm_flags.MAX_VALUE` = 200 caractères au plus (valeur de l'étiquette posée).
- `status` : `ignored` (« Lu », « Read ») ou `contacted` (« Contacté », « Contacted »).
- Sorties : `comment.id` (type `comment`) ; `queued` (booléen) pour les quatre actions envoyées à la plateforme, vrai
  quand l'action est mise en file pour la routine (§6). Une étape peut porter `message`.
- `flag` et `unflag` demandent la fonctionnalité `flags` (`feature` de la brique) : sans elle, la brique n'est pas
  ouverte à la personne ([CM_FLAGS.md](CM_FLAGS.md)). `mark` ne la demande pas.

Résumés affichés : `répondre « {text} »`, `masquer le commentaire`, `réafficher le commentaire`,
`répondre en privé « {text} »`, `étiqueter {flags}`, `retirer {flags}`, `marquer {status}`.

### Source `community.flags`

Enregistrée par `b.source("community.flags", …)` : `[{value, label}]`, étiquettes système et étiquettes actives du
tiroir (`cm_flags.catalog`), dans l'ordre d'affichage, une fois par clé (une vue combinée de plusieurs tiroirs peut
répéter une clé : le premier libellé est gardé).

### Message privé

`community.dm.send`, offerte si `supports_dm` (Instagram, Facebook) : paramètres `platform` (énumération des
plateformes qui l'offrent) et `text` (requis, sans plafond déclaré) ; aucune sortie, effet `publish`, coût `dm: 1`,
pas de sujet requis. Indisponible (« Disponibilité »).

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

Codes de `cm_bricks.Reason`, mêmes valeurs que `ReasonCode` de `shared/cm-core/chain.ts`, qui donne leur texte
(`REASON_TEXT`, anglais dans `cm/src/i18n/en/chain.ts` et `mobile/src/i18n/en/chain.ts`). Une raison `<code>:<détail>`
s'affiche « texte (détail) » (`parseReason`, `reasonText`). Quand chaque action les rend : §6. `dm_window_closed`
n'est rendu par aucune action (`community.dm.send` n'a pas de `run`).

| code | texte affiché | sens |
|---|---|---|
| `own_comment` | commentaire écrit par l’un de vos comptes | commentaire écrit par l'un des comptes connectés du tiroir (`cm_flags.own_identities`, `cm_flags.is_own` ; même code que le refus de `cm_flags.check_own`) |
| `already_replied` | commentaire déjà répondu | le commentaire a déjà une réponse |
| `reply_blocked_by_flag` | réponse bloquée par une étiquette | une étiquette du commentaire a le `reply_mode` `never` ([CM_FLAGS.md](CM_FLAGS.md)) |
| `keyword_rule` | réponse laissée à une règle de mot-clé | une règle de mot-clé répond à ce commentaire |
| `not_supported` | action indisponible sur cette plateforme | action impossible pour ce commentaire : plateforme qui ne l'offre pas, plateforme hors du filtre `platforms`, étiquette réservée à d'autres comptes, compte en mode routine (réafficher), réponse plus longue que la limite de la plateforme (Threads : 500) |
| `flag_locked` | étiquette posée à la main ou par l’IA | étiquette que l'action ne peut pas retirer (même code que le refus de `cm_flags.remove_flag`) |
| `flags_off` | étiquettes non activées sur ce compte | fonctionnalité `flags` fermée pour le tiroir du commentaire |
| `dm_window_closed` | fenêtre de 24 h du message privé fermée | plus de 24 h depuis le dernier message de la personne |
| `private_reply_expired` | commentaire trop ancien pour une réponse privée | commentaire publié il y a plus de `cm_inbox.PRIVATE_REPLY_DAYS` = 7 jours |
| `platform_refused:<code>` | action refusée par la plateforme | refus de la plateforme, `<code>` = son code d'erreur brut (`platform_refused:10` → « action refusée par la plateforme (10) ») ; `platform_refused:permission_pending` : permission de la plateforme pas accordée, étape sautée sans appel (§6) |
| `send_uncertain` | envoi non confirmé, il a pu partir | envoi parti sans réponse de la plateforme : il a pu aboutir |

Les actions rendent aussi des raisons communes ([CM_CHAIN.md](CM_CHAIN.md) §1) : `not_found`, `access_removed`,
`invalid`, `quota`, `already_present`, `removed`.

## 4. Déclencheurs

Tirés du registre des plateformes (`_platform_made.producer`), fournisseur `community`, version 1, sujet `comment`
(`needs = ("comment",)`). Filtres communs, tous facultatifs : `platforms` (plateformes à boîte de réception
seulement : Instagram, YouTube, Threads, Facebook), `accounts` (source `accounts`, `x-filter` sur `platforms`),
`groups`. Un événement d'une plateforme sans boîte, ou d'un compte que la personne ne voit pas, ne déclenche rien.

| clé | source | événement | paramètres en plus | sorties en plus |
|---|---|---|---|---|
| `community.comment.received` | `Outbox` | `community.comment.received` | — | — |
| `community.comment.flagged` | `Outbox` | `community.comment.flagged` | `flags` (source `community.flags`), `sources` (`human`, `ai`, `rule`) | `flags` (json), `flag.source` (text) |
| `community.keyword.sent` | `Outbox` | `community.keyword.sent` | `keyword_rule` (source `community.keyword_rules`) | `keyword.rule_id` (integer) |
| `community.comment.unanswered` | `Poll` 5 min, `history` | `community.comment.unanswered` | `hours` (requis) | `comment.waiting_hours` (number) |

- Événements des trois premiers : [CM_CHAIN.md](CM_CHAIN.md) §3, « Événements émis ». Un commentaire écrit par le
  compte lui-même (sa réponse, relue au relevé suivant : `cm_inbox._is_own`) ne donne pas
  `community.comment.received`. Un commentaire écrit par un autre compte du tiroir le donne, et les actions le
  sautent (`own_comment`, §6).
- `community.comment.flagged` demande la fonctionnalité `flags`. `flags` vide : toute étiquette nouvellement posée ;
  sinon seulement celles de la liste, et la sortie `flags` ne garde que celles-là. `sources` vide : toute source
  (`human` : une personne, `ai` : l'IA, `rule` : une automatisation).
- `community.keyword.sent` : `keyword_rule` absent, toute règle de mot-clé du tiroir. Libellé d'une règle dans la
  source : ses 5 premiers mots, puis « … » (`#<id>` si elle n'en a pas).
- Sorties communes, relues sur le commentaire au moment de l'exécution (l'événement ne porte ni le texte ni
  l'auteur) : `comment.id` (comment), `comment.text`, `comment.author`, `comment.author_id` (text),
  `comment.platform` (platform), `comment.account` (account), `comment.published_at` (datetime), `comment.is_reply`
  (bool), `video.title` (text), `video.url` (url). Commentaire disparu : plateforme et compte de l'événement, le reste
  vide.
- Une règle qui vient d'être activée prend aussi les événements relus par le premier tick, jusqu'à `LAG` (10 min)
  avant le tick précédent ([CM_CHAIN.md](CM_CHAIN.md) §5, « Tick ») : une règle « nouveau commentaire → répondre »
  peut répondre aux commentaires arrivés dans les minutes qui précèdent.

### Sans réponse depuis X h

`community.comment.unanswered`, scruté par `cm_inbox_waiting.unanswered_events` (source `Poll` toutes les 5 min, et
`history` pour l'essai).

- `hours` : un palier de `UNANSWERED_HOURS` = 1, 2, 6, 24, 72 h (libellés « 1 h »… ; résumé « quand un commentaire
  attend une réponse depuis {hours} h »).
- Point de départ : la plus tardive de la publication et de l'arrivée dans cm (`max(published_at, created_at)`). Un
  commentaire relu en retard atteint son palier compté depuis son arrivée, pas aussitôt. Des commentaires arrivés
  ensemble (relecture complète d'un compte) atteignent leurs paliers ensemble.
- Un commentaire compte s'il est encore `new` (« à traiter » : ni répondu, Lu, masqué ni contacté), publié moins de
  `FRESH_DAYS` (7 jours) avant l'instant du palier, pas écrit par un compte du tiroir, et sans réponse : ni réponse
  notée, ni action en file pour la routine, ni « Traité MCP » fort (répondu, réponse privée, masqué), ni réponse dans
  son fil écrite par un compte du tiroir (`cm_inbox_actions.answered_sql`). Les comptes révoqués comptent (leurs
  commentaires restent).
- Une ligne par palier atteint : `data` = `platform`, `account_id`, `hours`, `at` (instant du palier, ISO) ;
  `dedup` = `comment:<id>:unanswered:<h>`. La fenêtre relue à chaque passage commence `POLL_MARGIN` avant le passage
  précédent ; le `dedup` empêche une deuxième ligne.
- Le déclencheur ne prend que les lignes de son palier (`hours`). Les conditions sont évaluées à l'exécution,
  quelques minutes après le palier (passage toutes les 5 min, puis tick), pas ensuite.
- Si aucune règle active n'utilise ce déclencheur pendant un temps, le passage suivant relit toute la période depuis
  le dernier passage : les paliers atteints entre-temps partent ensemble.
- L'essai sur 7 jours relit l'état actuel des commentaires : un commentaire répondu entre-temps n'y figure plus.

## 5. Conditions

Elles lisent le commentaire du déclencheur (`comment.id`, `needs = ("comment",)`), relu dans le tiroir de
l'exécution : un commentaire disparu ou d'un autre tiroir ne remplit aucune condition. Version 1, fournisseur
`community`.

| clé | paramètres | vraie si |
|---|---|---|
| `community.comment.contains` | `words` (requis, mots de 40 caractères au plus), `match` = `word` (défaut) \| `exact` | `word` : le commentaire contient l'un des mots, en mot entier (`cm_keywords.matches`) ; `exact` : le commentaire n'est que l'un des mots (`cm_keywords.matches_exact`) |
| `community.comment.has_flag` | `flags` (requis, source `community.flags`) | le commentaire porte une pose active de l'une de ces étiquettes, quelle que soit sa source |

- `words` est nettoyé comme les mots d'une règle de mot-clé (`cm_keywords.clean_words` : espaces réduits, mots de
  moins de 2 caractères et doublons écartés) ; aucun mot restant : la condition est fausse.
- `has_flag` demande la fonctionnalité `flags`.

## 6. Exécution des actions sur un commentaire

### Qui agit

Une action agit comme cm lui-même, au nom de la personne de la règle (son tiroir et ses droits, relus à chaque
exécution), avec `via = "chain:<règle>"` (`cm_inbox_actions`). Le statut du commentaire change comme pour une règle
de mot-clé ; une action forte note aussi « Traité MCP » (`agent`) avec `by = "chain:<règle>"`, pour que la file des
routines (`agent=todo`) ne réponde pas après une automatisation ([CM_ROUTINES.md](CM_ROUTINES.md) §5 ter).

| action | statut une fois faite | « Traité MCP » |
|---|---|---|
| `reply` | `replied` (réponse notée) | `replied` |
| `private_reply` | `contacted` s'il était `new` | `private_replied` |
| `hide` | `hidden` | `hidden` |
| `unhide` | `new` s'il était `hidden` | `skipped`, note `unhidden`, s'il était noté `hidden` |
| `mark` `ignored` | `ignored` (« Lu ») | aucun |
| `mark` `contacted` | `contacted`, et aussi les autres commentaires `new` de la même personne sur ce compte | aucun |
| `flag`, `unflag` | inchangé | aucun |

Droit d'agir sur le compte du commentaire perdu (`edit` dans le tiroir et sur le compte), ou compte du commentaire
supprimé : `skipped`, `access_removed`. Commentaire disparu ou hors du tiroir : `skipped`, `not_found`.

### Répondre, répondre en privé, masquer

Contrôles dans cet ordre ; le premier qui refuse donne le résultat de l'étape :

1. `platforms` qui ne contient pas la plateforme du commentaire, ou plateforme qui n'offre pas l'action (réponse
   privée sur YouTube ou Threads) : `skipped`, `not_supported`.
2. Texte rendu vide ou de plus de 2 200 caractères : `failed`, `invalid`.
3. Gardes d'automatisation (`cm_inbox_actions.auto_guard`), toutes en `skipped` :
   - commentaire écrit par un compte du tiroir : `own_comment` ;
   - envoi réservé par une automatisation et pas conclu (« Envoi unique ») : pour répondre, `already_replied` si la
     réponse est déjà là ; sinon réservation de moins de 5 min (envoi en cours ailleurs) : `already_replied`
     (`already_present` pour masquer) ; plus ancienne : `send_uncertain` ;
   - masquer un commentaire déjà masqué, ou réaffiché par une personne (« Remettre à traiter ») : `already_present` ;
   - répondre à un commentaire déjà répondu (réponse notée, action en file, « Traité MCP » fort, réponse du compte
     dans le fil) : `already_replied` ; réponse privée déjà envoyée, notée par un agent ou action en file :
     `already_replied` ;
   - répondre ou répondre en privé quand une étiquette du commentaire a le `reply_mode` `never`, fonctionnalité
     `flags` ouverte pour son tiroir : `reply_blocked_by_flag` ;
   - répondre ou répondre en privé quand une règle de mot-clé envoie elle-même à ce commentaire (état
     `will_send`, `queued`, `sent` ou `missing_reference` de `cm_keywords.states`) : `keyword_rule`. L'état `manual`
     ne bloque pas : une personne décide, et voit la réponse de l'automatisation dans le fil.
4. Plafond YouTube (« Plafonds ») : `skipped`, `quota`. Il vient après les gardes : un commentaire déjà traité n'est
   pas compté en `quota`.
5. Droits relus, puis le commentaire est verrouillé (`FOR UPDATE`) ; gardes et contrôles suivants relus sous le verrou :
   compte absent : `skipped`, `access_removed` ; texte plus long que la limite de la plateforme (Threads : 500) :
   `skipped`, `not_supported`, `message` « Réponse trop longue pour Threads : 500 caractères au plus. » ; permission
   de la plateforme pas accordée : `skipped`, `platform_refused:permission_pending`, `message` de reconnexion
   (`cm_inbox.PENDING`). Ces deux refus sont connus avant l'appel : rien n'est appelé et l'étape ne compte pas dans
   `MAX_FAILURES`, la règle reste active pour les autres plateformes. Réponse privée à un commentaire publié il y a
   plus de 7 jours : `failed`, `private_reply_expired` (rien n'est appelé) ; `reply_limiter` plein : `skipped`,
   `quota`.

**Instagram dont l'action revient à la routine** (compte en mode routine, ou permission commentaires pas accordée par
Meta : `cm_inbox.effective_caps`) : l'action est mise en file (`pending_action`, `via = "chain:<règle>"`) et notée
« Traité MCP » fort au nom de la règle ; étape `ok`, `queued: true`. Le résultat final se lit sur le commentaire, pas
dans le journal Chain ([CM_ROUTINES.md](CM_ROUTINES.md) §5). Une seule action en file par commentaire : répondre et
répondre en privé rendent déjà `already_replied` aux gardes ; masquer quand une action est déjà en file : `skipped`,
`already_present`.

**Envoi unique** : sinon, l'envoi est réservé et validé avant l'appel (« Traité MCP » fort au nom de la règle, note
`chain_sending`), puis la plateforme est appelée une seule fois, jamais rejouée :

- faite : `ok` ; statut et « Traité MCP » comme au tableau, la note de réservation est effacée ;
- refusée (limite de requêtes, permission, compte à reconnecter, autre erreur 4xx) : `failed`,
  `platform_refused:<code de la plateforme>`, message de l'adaptateur dans `message` ; la réservation est rendue ;
- issue incertaine (HTTP 5xx, coupure réseau, délai, réponse illisible d'un appel réussi, erreur inattendue) :
  `failed`, `send_uncertain` ; la réservation reste : aucune automatisation ne refait cet envoi.

Une réservation de plus de 5 min jamais conclue (processus arrêté pendant l'appel) donne `skipped`, `send_uncertain`
aux exécutions suivantes.

### Réafficher

`unhide` ne réaffiche qu'un commentaire masqué par une automatisation ou par le jeton de service (« Traité MCP »
`hidden` à leur nom). Rien à réafficher : `skipped`, `already_present`. Masqué par une personne, action plus récente
notée, ou masquage d'une automatisation réservé et pas conclu : `skipped`, `already_present`, avec `message`. Puis le
plafond YouTube, et sous verrou : compte absent, `access_removed` ; compte en mode routine (`cm_inbox.capabilities`),
`skipped`, `not_supported` (la file ne connaît pas cette action) ; permission de masquer pas accordée, `skipped`,
`platform_refused:permission_pending` (rien n'est appelé). Une seule tentative, sans réservation (réafficher deux fois ne change rien) :
refus et issue incertaine comme ci-dessus.

### Étiqueter, retirer

Fonctionnalité `flags` fermée pour le tiroir du commentaire au moment de l'exécution : `skipped`, `flags_off`.
Fermée pour la personne avant le tick, la brique est coupée : le moteur rend `skipped`, `brick_cut:<clé>`
([CM_CHAIN.md](CM_CHAIN.md) §5). Même effet : rien n'est posé ni retiré.

- `flag` : commentaire écrit par un compte du tiroir : `skipped`, `own_comment`. Aucune clé : `failed`, `invalid`.
  Une clé ni dans le catalogue du compte du commentaire ni parmi les étiquettes actives ou proposées du tiroir
  (inconnue, archivée, refusée) : `failed`, `invalid`, rien n'est posé. Une étiquette active ou proposée du tiroir
  réservée à d'autres comptes est écartée (la source `community.flags` propose tout le tiroir) : si aucune clé ne
  reste, `skipped`, `not_supported` ; sinon les autres sont posées et `message` cite l'écartée (« Étiquette réservée
  à d'autres comptes (<clé>) »). Parmi les clés restantes, celles qui ont déjà une ligne sur le commentaire (pose
  active de toute source, ou pierre tombale) ne sont pas touchées : une pose d'une autre règle garde son client et sa
  valeur. Toutes déjà là : `skipped`, `already_present`, ou `removed` si l'une a été retirée par une personne
  (jamais reposée). Sinon les clés absentes sont posées en source `rule`, client `chain:<règle>`
  ([CM_FLAGS.md](CM_FLAGS.md) §2), `message` cite les clés retirées par une personne et les écartées. La pose émet
  `community.comment.flagged`, source `rule`.
- `unflag` : ne retire que les poses non confirmées de source `rule`. Aucune à retirer : `skipped`, `flag_locked`
  si l'une des étiquettes est posée autrement (personne, IA, ou confirmée), sinon `already_present`. Chaque clé est
  retirée à part : une pose confirmée entre la lecture et le retrait est gardée (`flag_locked`), une autre erreur est
  notée avec sa clé ; les retraits faits restent. Au moins un retrait : `ok`, `message` cite les clés gardées et les
  erreurs ; aucun : `skipped`, `flag_locked` ou `already_present`.
- L'essai d'étiqueter ou de retirer n'écrit rien, hors la mise à jour des étiquettes système que peut valider la
  lecture du catalogue (`cm_flags.ensure_system_flags`).

### Changer le statut

`mark` ne change que le statut d'un commentaire `new` sans action en file ; sinon `skipped`, `already_present`
(« Déjà traité : seul un commentaire à traiter change de statut. »). `status` absent ou inconnu : `failed`,
`invalid`. `ignored` donne « Lu » sans « Traité MCP » ; `contacted` change aussi les autres commentaires
`new` de la même personne sur ce compte, comme le bouton du site.

### Plafonds

- `reply_limiter` : 300 réponses, réponses privées et masquages par heure et par tiroir, partagé avec les personnes
  ([CM_ROUTINES.md](CM_ROUTINES.md) §5 ter) ; plein : `skipped`, `quota`.
- `CHAIN_YOUTUBE_WRITES_PER_DAY` = 40 écritures YouTube d'automatisation par tiroir sur 24 h glissantes (réponse,
  masquage, réaffichage : 50 unités du quota Google partagé par tout cm chacune). Comptées sur le
  journal des étapes : faites, ou en échec après l'appel (`send_uncertain`, `platform_refused:<code>` sauf
  `reconnect_required`). Au-delà : `skipped`, `quota`. Plafond souple : le compte est lu
  sans verrou, des exécutions simultanées peuvent le dépasser de peu.
- Ceux du moteur : `HOURLY_CAP`, `MAX_FAILURES` ([CM_CHAIN.md](CM_CHAIN.md) §5). Une étape qui n'est pas `ok`
  arrête l'exécution, qui finit avec son statut : `skipped` ne compte pas dans `MAX_FAILURES`, `failed` compte (un
  refus attendu, comme `private_reply_expired`, compris).

### Anti-boucle

Une action faite, mise en file ou à l'issue incertaine (`send_uncertain`) déclare le commentaire produit
(`produced = (("comment", id),)`) : aucun événement sur ce commentaire ne redéclenche la règle (une étiquette qu'elle
pose, par exemple). Une autre règle le prend avec la profondeur + 1, refusée à `MAX_DEPTH` (`depth_max`,
[CM_CHAIN.md](CM_CHAIN.md) §5). Une étape sautée, ou refusée par la plateforme, ne déclare rien.

### Essai

`dry_run` rend les mêmes refus, droits lus en premier (puis gardes, plafond YouTube, limite de la plateforme,
permission, délai de la réponse privée), sans rien verrouiller, écrire ni appeler ; `reply_limiter` n'est pas consommé. Pour un compte dont l'action
revient à la routine, `queued` est vrai.

## 7. Modèles

`community_templates.py`, métier `community_manager`. Textes en français, modifiables dans l'éditeur. Un modèle est
disponible quand toutes ses briques sont ouvertes à la personne : les deux modèles qui lisent des étiquettes
demandent la fonctionnalité `flags`.

| clé | titre | déclencheur | conditions | étapes |
|---|---|---|---|---|
| `community.unanswered_question` | Question sans réponse | `community.comment.unanswered`, `hours` = 2 | `community.comment.has_flag` `question` | `chain.notify.me` |
| `community.keyword_reply` | Réponse à un mot-clé | `community.comment.received` | `community.comment.contains` (`words` à compléter, `match` = `word`) | `community.comment.reply` (`text` à compléter) |
| `community.spam_hide` | Masquer le spam | `community.comment.flagged`, `flags` = `spam` | — | `community.comment.hide`, puis `chain.notify.me` |

- `community.unanswered_question` : prévient quand un commentaire étiqueté question attend une réponse depuis 2 h.
  L'étiquette est lue à l'exécution, quelques minutes après le palier : une question étiquetée plus tard n'est pas
  signalée. La notification reprend le pseudo, l'attente et le texte du commentaire.
- `community.keyword_reply` : répond aux nouveaux commentaires qui contiennent l'un des mots choisis, sur toutes les
  plateformes à boîte de réception, avec le même texte à chaque fois. Mots et texte sont à compléter : la règle ne
  s'active qu'une fois les deux choisis. Garde-fous : gardes de l'envoi (§6), `HOURLY_CAP` et `reply_limiter` ; le
  modèle ne pose pas de `chain.runs.daily_max`.
- `community.spam_hide` : masque le commentaire étiqueté spam, par une personne, par l'IA ou par une automatisation
  (`sources` vide : la personne peut la restreindre), puis prévient (« masquage demandé », pseudo et texte du
  commentaire). Un commentaire étiqueté spam à tort par l'IA est donc masqué : c'est réversible, la notification
  invite à le réafficher depuis la boîte de réception si c'est une erreur, et un réaffichage par une personne n'est
  jamais défait (`already_present`). Sur Instagram en mode routine, le masquage est mis en file et la notification
  part aussitôt. Masquage sauté (déjà masqué, réaffiché par une personne) : la notification ne part pas.
