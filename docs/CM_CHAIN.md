# Chain : registre des briques, contrat d'exécution et bus d'événements

Contrat pour brancher un module (Twitch, podcasts…) sur Chain Maker sans toucher Chain. Code :
`api/src/services/cm_bricks.py` (registre), `cm_bricks_check.py` (contrôle), `services/bricks/` (déclarations),
`cm_events.py` (bus), `services/safe_fetch/` (`signed_post`, appel sortant signé ; `download`, fichier distant,
[CM_CHAIN_HOOKS.md](CM_CHAIN_HOOKS.md) §2).

## 1. Briques

### Déclarer

Un fichier `api/src/services/bricks/<module>.py` déclare ses briques à l'import ; rien d'autre à modifier. Un fichier
dont le nom commence par `_` n'est pas importé par la découverte : il porte le code partagé entre modules.

```python
from src.services import cm_bricks as b

b.trigger("twitch.stream.online", version=1, provider="twitch",
    label="Mon live Twitch démarre", label_en="My Twitch stream goes live",
    summary="quand {channels} passe en live", summary_en="when {channels} goes live",
    params={"type": "object", "properties": {
        "channels": {"type": "array", "items": {"type": "integer"}, "x-source": "twitch.channels"}}},
    outputs={"channel.login": "text", "stream.url": "url", "started_at": "datetime"},
    source=b.Outbox(), available=twitch_service.is_enabled,
    choices={"twitch.channels": twitch_service.channels_of})
```

`b.condition(...)` et `b.action(...)` prennent les mêmes champs (`Brick`). Règles vérifiées par
`cm_bricks_check.check(brick)` (une erreur par écart) et par `tests/cm/apps/chain/test_cm_bricks.py` pour chaque brique découverte :

| champ | règle |
|---|---|
| `key` | `<fournisseur>.<objet>.<verbe>`, minuscules, commence par `provider.`, unique dans le catalogue ; `brick.<clé>` tient dans la colonne `key` de `cm_feature_defaults` et `cm_user_features` (40 caractères : clé de 34 au plus, `cm_bricks_check.KEY_MAX`) |
| `kind` | `trigger`, `condition` ou `action` |
| `version` | entier ≥ 1 ; au-delà de 1, `migrate` obligatoire |
| `label`, `label_en`, `summary`, `summary_en` | non vides ; chaque `{x}` d'un résumé est un paramètre |
| `params` | schéma `type: object` limité à `type`, `enum`, `minimum`, `maximum`, `maxLength`, `items`, `required`, `properties`, `default`, `title` et `title_en` (libellé du champ en français et en anglais, textes non vides, l'un ne va pas sans l'autre), `format` (`date-time` : date ISO ; `duration` : entier en secondes), `x-source`, `x-show-if`, `x-kinds`, `x-labels` et `x-labels_en` (texte de chaque valeur d'`enum`, dans son ordre et de même longueur, textes non vides, l'un ne va pas sans l'autre), `x-var` et `x-filter` (« Variables ») ; noms de paramètres en `snake_case` ; `x-source` = source enregistrée par `b.source()` ou clé de `choices` ; `x-show-if` vise un paramètre voisin ; `x-kinds` = `{plateforme: [natures]}` ; `x-var` = un type de variable (types d'`outputs`), sur un champ `integer` (pas dans `items`) ; `x-filter` vise un paramètre voisin, sur un champ `x-source: accounts` |
| `outputs` | `{nom.pointé: type}`, type parmi `text`, `number`, `integer`, `bool`, `datetime`, `duration`, `url`, `platform`, `account`, `group`, `post`, `target`, `video`, `comment`, `clip_job`, `clip`, `file`, `json` |
| `cost` | `Cost({ressource: unités ≥ 0})`, ressources `youtube_upload`, `ig_publish`, `reply`, `dm`, `http_out`, `claude_eur`, `clip_job` |
| `effect` | `none`, `notify`, `write`, `publish`, `external` |
| `source` | déclencheur seulement, obligatoire : `Outbox()` (lignes de `cm_events` de même clé), `Poll(every, fn)` (`every` > 0), `Clock()`, `Hook()` |
| `evaluate` | obligatoire pour une condition |
| `run` | non exigé par `check` ; une action sans `run` n'est pas utilisable |
| `dry_run` | obligatoire pour une action qui a un `run` et dont `effect` n'est pas `none` |
| `choices` | `{source: résolveur}` ; aucune clé déjà enregistrée par `b.source()` |

Champs facultatifs : `needs` (sujets requis), `feature` (droit en plus d'`app_chain`), `auto` (règle automatique du
droit `brick.<clé>`, défaut : admins de CM), `available` (défaut : toujours), `subscribe`, `unsubscribe`, `history`,
`validate` (contrôle propre à la brique à l'enregistrement : [CM_CHAIN_PLATFORMS.md](CM_CHAIN_PLATFORMS.md) §5).

### Utilisable

`cm_bricks.usable(b)` : `available()` vrai et, pour une action, `run` présent. Une brique déclarée mais inutilisable
reste au catalogue (administration, modèles) ; `check` n'appelle jamais `available()`.

### Exécution

Toutes les fonctions d'exécution sont des coroutines.

| type | fonctions |
|---|---|
| déclencheur | `evaluate(ctx, params, event) -> bool` (facultatif) filtre l'événement ; `run(ctx, params, event) -> dict` rend ses variables (`outputs`) |
| condition | `evaluate(ctx, params) -> bool` |
| action | `run(ctx, params) -> Outcome` ; `dry_run(ctx, params) -> Outcome` décrit ce que `run` ferait, sans rien écrire ni envoyer |

- `ctx` : `RunContext(db, tenant, owner, rule_id, run_id, depth=0, vars={}, dry=False, deadline=None, again=None,
  path=())`. `tenant` est le tiroir (`cm_tenant.Tenant`), `owner` la personne à qui l'automatisation appartient,
  `depth` le nombre d'automatisations enchaînées avant celle-ci, `vars` les variables du déclencheur et des étapes
  déjà jouées, `dry` vrai pendant un essai, `deadline` l'échéance du budget du tick (`time.monotonic()` ; déjà passée
  pour un webhook reçu, None en essai), `again` l'état rendu par l'action rejouée (« Attente et reprise »), `path` le
  chemin de l'action jouée (`(0,)`, `(2, "then", 0)`, `(1, "steps", 3, 0)`), vide hors d'un appel.
- `Outcome(status, reason=None, output={}, produced=(), again=None, attempts=1)` : `status` parmi `ok`, `skipped`,
  `failed`, `waiting` (`ValueError` sinon) ; `output` porte les sorties déclarées ; `produced` les objets créés,
  `(type, id)` ; `again`, avec `waiting`, l'état à rendre à l'action quand elle sera rejouée ; `attempts` les essais
  faits pendant cet appel (une action qui réessaie sur place), comptés au journal.
- Raisons nommées (`cm_bricks.Reason`) : `already_present`, `removed`, `access_removed`, `not_found`, `no_post`,
  `no_target`, `not_draft`, `nothing_to_schedule`, `schedule_passed`, `not_failed`, `already_retried`,
  `no_free_slot`, `storage_required` (aucune brique ne la rend : lisible dans les exécutions enregistrées),
  `options_missing`, `options_refused`, `cannot_publish`, `target_refused`,
  `invalid`, `unknown_reference`, `brick_cut`, `brick_missing`, `brick_outdated`, `quota`, `timeout`, `depth_max`,
  `hourly_cap`, `plan_limit`, et celles de Community ([CM_CHAIN_COMMUNITY.md](CM_CHAIN_COMMUNITY.md) §3), chacune avec
  son texte dans `REASON_TEXT` (`shared/cm-core/apps/chain/rules/chain.ts`). `reason` reste un texte libre (code d'erreur de la
  plateforme, message de l'adaptateur, que `reasonLabel` affiche en entier).
- `event` : `Emitted(key, drawer, subject=None, data={}, dedup=None)`, mêmes champs que `cm_events.emit` ;
  `Emitted.from_row(row)` le tire d'une ligne `cm_events`.
- **Tiroir** : chaque `evaluate` de déclencheur commence par `cm_bricks.in_drawer(ctx.tenant, event)` (même
  organisation, sinon même personne hors organisation) ; un événement d'un autre tiroir est refusé. Toute lecture par
  id (cible, publication, vidéo, Drive) dans `run` ou une condition filtre le tiroir de `ctx.tenant`.
- `Poll.fn(db, since, until)` et `history(db, since, until)` rendent la liste des `Emitted` de la fenêtre
  `since < t <= until` ; `history` sert à l'essai.
- **Fenêtres qui se chevauchent** : une ligne horodatée avant son commit peut être validée après le passage qui
  couvrait son instant. Le moteur relit donc chaque fenêtre de `Poll.fn` à partir de `POLL_MARGIN` (10 min) avant le
  passage précédent, et `Poll.fn` doit rester idempotente : chaque `Emitted` d'un `Poll` porte un `dedup` stable (même
  occurrence, même `dedup`), que l'unicité de `cm_events` écarte à la relecture.

### Sources de choix

Un paramètre `x-source` est une liste de choix calculée pour la personne. Une source servie à plusieurs briques est
enregistrée à l'import par le module qui possède la donnée (la brique de l'exemple ci-dessus perd alors ses `choices`) :

```python
b.source("twitch.channels", twitch_service.channels_of)   # fn(db, tenant), fonction ou coroutine
```

- Le résolveur rend `[{"value": …, "label": …}]` pour le tiroir `tenant`.
- Un nom enregistré deux fois lève `ValueError` (le module est alors rejeté par la découverte).
- `choices` d'une brique déclare une source propre à cette brique.
- `await cm_bricks.choices_for(name, db, tenant)` : résolveur enregistré, sinon `choices` de la première brique qui
  déclare ce nom ; `KeyError` pour un nom inconnu. `cm_bricks.sources()` rend les résolveurs enregistrés.

### Découverte

`cm_bricks.discover()` importe chaque module de `services/bricks/` (au démarrage de l'API, et au premier `catalog()`,
`templates()`, `announced()` ou `sources()`). Un module n'est importé qu'une fois. **Tout ou rien** : un module qui
lève à l'import est journalisé, ne garde aucune de ses briques, modèles, annonces, sources ni producteurs, et n'est
plus réimporté ; un module de briques qu'il a importé est oublié avec lui et réimporté à son tour. L'API démarre quand
même.

### Producteur

Pour des briques calculées (registre externe), `@b.producer` sur une fonction sans argument qui rend des `Brick` :
rappelée à chaque `catalog()`. Elle doit rendre les mêmes objets tant que sa source ne change pas (`check` compare
les briques par identité pour les doublons, et les fonctionnalités `brick.<clé>` ne sont refaites que si le catalogue
change), par exemple avec `functools.lru_cache` sur l'état de la source. Un producteur qui lève est journalisé et
`catalog()` continue sans ses briques.

### Briques des plateformes

`services/bricks/content.py` et `services/bricks/community.py` (code commun dans `services/bricks/_platform_made.py`)
produisent, d'après `platforms.ALL` à chaque lecture (une plateforme ajoutée, même par
`platforms.registered()` dans un test, apparaît seule ; une brique qu'aucune plateforme n'offre n'est pas produite) :

| clé | plateformes | paramètres |
|---|---|---|
| `content.post.publish` | toutes | `platform` (enum, `x-kinds` = natures de chaque plateforme), `kind` (natures offertes), compte, contenu, heure, options de chaque plateforme à plat (`<plateforme>_<clé>`) : [CM_CHAIN_PLATFORMS.md](CM_CHAIN_PLATFORMS.md) §7 |
| `community.comment.*`, `community.dm.send`, `community.media.comment` | `has_inbox`, `supports_private_reply`, `supports_dm_by_id`, `supports_media_comment` (Instagram pour ces deux-là) | [CM_CHAIN_COMMUNITY.md](CM_CHAIN_COMMUNITY.md) §1 (actions), §4 (déclencheurs), §5 (conditions), §6 (exécution) |

Toutes en version 1, utilisables ; options et réglages repris : [CM_CHAIN_PLATFORMS.md](CM_CHAIN_PLATFORMS.md).

### Briques de Content, des comptes et du stockage

| clé | type | source | sujet | ce qu'elle fait |
|---|---|---|---|---|
| `content.target.scheduled`, `.published`, `.failed`, `.cancelled`, `.removed` | déclencheur | `Outbox` | `target` | événement de cible de `cm_events` |
| `content.target.time` | déclencheur | `Poll` 1 min | `target` | `minutes` avant ou après l'heure prévue d'une cible |
| `content.video.age` | déclencheur | `Poll` 5 min | `video` | vidéo qui atteint `hours` h, chiffres du dernier relevé |
| `content.video.threshold` | déclencheur | `Poll` 15 min | `video` | palier franchi au-dessus du plus haut chiffre déjà relevé |
| `account.followers.threshold` | déclencheur | `Poll` 1 h | `<plateforme>_account` | palier d'abonnés au-dessus du plus haut des jours précédents |
| `account.reconnect.needed` | déclencheur | `Poll` 15 min | `<plateforme>_account` | compte à reconnecter, une fois par jour au plus |
| `storage.drive.almost_full` | déclencheur | `Outbox` | `drive` | Drive presque plein ou plein |
| `library.asset.added` | déclencheur | `Outbox` | `asset` | nouvelle vidéo ordinaire d'un dossier relié, hors dossier d'archives d'un Drive (`CmDriveLink.source_id` : il reçoit la vidéo avant son `infos.json`) (`CmAsset.kind` vide : pas une vidéo qu'`infos.json` dit déjà publiée, programmée par l'outil, en réserve ou en attente), encore visible par la personne ; `source` : un dossier (source `library_sources` : dossiers reliés du tiroir, non révoqués, hors archives, d'un groupe visible par la personne ; sans variable), absent : tous ; sorties `asset.id` (`file`), `asset.name`, `source.id` |
| `content.post.on_platform`, `content.target.status`, `content.video.metric` | condition | | | publication sur une plateforme, état d'une cible, chiffre d'une vidéo |
| `content.post.add_platforms` | action `publish` | | `post` | ajoute des comptes ; réglages (`reusable_options` de la plateforme) repris de la dernière cible non annulée du compte, ramenés à `unattended_options` (TikTok : brouillon) ; compte refusé ignoré avec son message (`options_missing`, `options_refused`, `cannot_publish`, `target_refused` : refus de `cm_posts.target_refusal`, mêmes contrôles qu'`add_targets`, ou nombre de comptes de la publication atteint), à l'essai comme à l'exécution |
| `content.post.schedule_draft`, `content.target.retry` | action `publish` | | `post`, `target` | programme un brouillon, relance une fois une cible en échec |
| `content.post.set_reference`, `content.post.clear_reference` | action `write` | | `post` | pose ou efface une référence |

Les actions `publish` déclarent le majorant `Cost({"ig_publish": 1, "youtube_upload": 1})`. Sujet `post` : `post.id`
de la dernière action qui en rend un, même vide, à tout niveau (`last_post`), sinon du déclencheur. Compte :
`<plateforme>:<id>` (sorties `account`). Filtres communs des déclencheurs : `platforms`, `accounts`, `groups`.

Sources enregistrées (`services/bricks/content_sources.py`) : `platforms`, `accounts` (comptes du tiroir), `groups`
(groupes visibles par la personne), `ref_keys` (clés de référence du tiroir) ; `library_sources` dans `library.py`.

### Versionnage

Une automatisation garde `key` et `version` de chaque bloc. Paramètre facultatif ou sortie ajoutés : même version.
Paramètre retiré, sortie retirée ou retypée : version + 1 et `migrate(params, ancienne_version) -> params`. Un bloc
d'une version plus haute que celle de la brique est refusé.

Une brique sans `run` (inutilisable) peut changer ses paramètres sans changer de version : aucune règle ne peut
l'enregistrer (422 `brick_unavailable`).

### Droit `brick.<clé>`

Chaque brique du catalogue est une fonctionnalité dynamique `brick.<clé>` de `cm_features` : libellé, résumé, textes
anglais, `group` = fournisseur, règle `auto` de la brique ; la description est le résumé, chaque `{x}` remplacé par
« … ». `await cm_features.has(db, user, "brick.<clé>")` décide dans l'ordre : exception de la personne, réglage global
« désactivée », plan de la personne, réglage global « activée », `auto` ([CM_CHAIN_PLANS.md](CM_CHAIN_PLANS.md) §2).
Administration : `GET /api/cm/admin/features` et `GET /api/cm/admin/users` la rendent dans `bricks` (`features` ne
contient que le registre fixe), `PUT /api/cm/admin/features/brick.<clé>` règle le défaut global.

## 2. Modèles et annonces

```python
b.announce("content.video.trending", "trigger", "content", "tendance à brancher")
b.template("content.trend_repost", provider="content", jobs=("video_creator",),
    title="Reprise des tendances", title_en="Trend repost", description="…", description_en="…", gain="…", gain_en="…",
    definition={
        "trigger": {"key": "content.video.trending", "version": 1, "params": {}},
        "steps": [{"key": "content.post.publish", "version": 1, "params": {"platform": b.to_fill()}}]})
```

- Bloc : `{"key", "version", "params"}`. Les blocs sont sous `trigger` (un déclencheur), `conditions` (blocs ou nœuds
  `{"all": […]}`, `{"any": […]}`, `{"not": nœud}`), `steps`, et dans les blocs de contrôle sous `then`, `else`,
  `steps`. Rien sous `params` n'est un bloc.
- `to_fill()` (`{"x-fill": true}`) marque un paramètre à compléter par la personne.
- `check_template` : clé `<fournisseur>.<nom>` unique, métiers parmi `video_creator`, `streamer`, `podcaster`,
  `community_manager`, `social_media_manager`, `clipper`, `agency`, textes FR et EN non vides, chaque bloc d'une
  brique déclarée ou annoncée, version ≤ celle de la brique, paramètres connus de la brique.
- Chaque module déclare ses modèles avec ses briques, dans `services/bricks/<module>_templates.py` ; un modèle ne
  cite que des briques déclarées et utilisables, pour que `check_template` vérifie ses paramètres. Les textes des
  notifications des modèles sont en français, modifiables dans l'éditeur. Champs à compléter entre crochets.
- Modèles déclarés (ceux de Community : [CM_CHAIN_COMMUNITY.md](CM_CHAIN_COMMUNITY.md) §7, de Clip Maker : [CM_CHAIN_CLIP.md](CM_CHAIN_CLIP.md) §5) :

  | clé | titre | métiers | définition |
  |---|---|---|---|
  | `content.catch_up` | Rattrapage | `video_creator` | `content.video.age` 48 h sur Instagram, [comptes] ; si `content.video.metric` `likes` ≥ 100, `content.post.on_platform` `tiktok` absent et `chain.runs.daily_max` 2 : `content.post.add_platforms` [comptes] au prochain créneau libre |
  | `content.cross_post` | Cross-post | `video_creator`, `social_media_manager` | `content.target.published` [comptes] ; si `content.post.on_platform` [plateforme] absente : `content.post.add_platforms` [comptes] 120 min plus tard |
  | `content.retry_then_notify` | Relancer puis prévenir | `video_creator`, `agency` | `content.target.failed` : `content.target.retry`, `chain.flow.wait` 30 min, `chain.flow.if` `{{trigger.target.status}}` = `failed` alors `chain.notify.me` |
  | `content.views_alert` | Vidéo qui décolle | `video_creator` | `content.video.threshold` vues, [palier], 24 h : `chain.notify.me`, puis `content.post.add_platforms` [comptes] au prochain créneau libre |
  | `content.low_alert` | Vidéo en dessous | `social_media_manager` | `content.video.age` 24 h ; si `chain.value.compare` `{{trigger.video.views}}` < [seuil] : `chain.notify.me` |
  | `account.milestone` | Palier d'abonnés | `video_creator`, `agency` | `account.followers.threshold` [palier] : `chain.notify.me` |
  | `account.reconnect_me` | Compte à reconnecter | `video_creator` | `account.reconnect.needed` : `chain.notify.me` |
  | `account.reconnect_member` | Compte à reconnecter : prévenir le chargé de compte | `agency` | `account.reconnect.needed` : `chain.notify.member` [membre] |
  | `account.storage_full` | Drive presque plein | `agency` | `storage.drive.almost_full` : `chain.notify.me` |
  | `content.library_autopost` | Nouvelle vidéo dans un dossier Drive → brouillon | `video_creator`, `social_media_manager` | `library.asset.added` [dossier] : `content.post.publish` [plateforme], vidéo, [compte], `source` = `asset` `{{trigger.asset.id}}`, [titre], `when` = `draft`, `tiktok_mode` = `draft` |
  | `content.call_comment` | Commentaire d'appel | `community_manager`, `social_media_manager` | `content.target.published` sur Instagram, [comptes] : `community.media.comment` [texte], `pin` faux |

- `announce(key, kind, provider, reason)` : brique prévue que les modèles peuvent citer ; `check_announcement` refuse
  une clé déjà déclarée.
- `template_missing(t, keys_open)` : briques qui manquent à une personne, raison `cut` (utilisable mais pas ouverte
  pour elle), `announced`, ou `absent` (inconnue ou inutilisable). Liste vide : modèle utilisable.

## 3. Bus d'événements

### Émettre

```python
await cm_events.emit(db, "twitch.stream.online", drawer=(org_id, owner_id),
                     subject=("twitch_channel", channel_id), data={…}, dedup="twitch:<message_id>")
cm_events.emit_sync(obj, "library.asset.added", kind="asset", drawer=source, data={…}, dedup="asset:{id}:added")
cm_events.emit_target(t, "failed", fail_reason=code)        # content.target.<what> d'une cible
```

- **File puis écriture** : `emit` (session ORM asynchrone obligatoire, `TypeError` sinon) et `emit_sync` (code
  synchrone qui n'a que l'objet ORM ; rien sans session) mettent l'événement en file dans la session ; il est écrit au
  flush suivant, au plus tard au commit.
- **Transaction** : le bus ne commite jamais. Un rollback efface les événements de la transaction ; un savepoint annulé
  efface ceux émis pendant le savepoint.
- **Tiroir** : `drawer` = `(organization_id, owner_user_id)` ou objet qui porte ces deux colonnes (`ValueError`
  sinon) ; pour `emit_sync`, l'objet lui-même par défaut ; pour `emit_target`, la publication de la cible, dont la
  `ref` complète `data`.
- **Sujet** : `(type, id ou objet)`, type en minuscules (`[a-z][a-z_]{0,19}`) ; un objet neuf prend son id au flush,
  et `{id}` dans `dedup` est remplacé par cet id.
- **Dédoublonnage** : `dedup` unique (`INSERT … ON CONFLICT DO NOTHING`) ; `None` = aucun.
- Ligne `cm_events` : `id`, `key`, `version`, `occurred_at`, `organization_id`, `owner_user_id`, `subject_kind`,
  `subject_id`, `data` (JSON), `dedup`.

### Événements émis

Données communes aux cibles : `platform`, `account_id`, `post_id`, `ref`.

| clé | quand | sujet | données en plus | dedup |
|---|---|---|---|---|
| `content.target.scheduled` | chaque passage à programmée : envoi, création, ajout de plateformes, programmation d'un brouillon, relance | `target` | | aucun |
| `content.target.published` | cible publiée (planificateur ou routine) | `target` | `url`, `external_id` | `target:<id>:published` |
| `content.target.failed` | chaque passage en échec, relance comprise | `target` | `fail_reason` | aucun |
| `content.target.cancelled` | annulation d'une cible, suppression d'une publication | `target` | | `target:<id>:cancelled` |
| `content.target.removed` | retrait d'une cible en ligne | `target` | | `target:<id>:removed` |
| `community.comment.received` | commentaire créé, publié depuis moins de `FRESH_DAYS`, ni du compte ni d'un rattrapage | `comment` | `platform`, `account_id`, `media_id`, `external_id` | `comment:<id>:received` |
| `community.comment.flagged` | étiquettes nouvellement posées | `comment` | `platform`, `account_id`, `source`, `flags` (clés posées) | aucun |
| `community.keyword.sent` | réponse d'une règle de mot-clé envoyée | `comment` | `rule_id`, `platform`, `account_id` | `keyword:<envoi>:sent` |
| `community.dm.received` | message privé Instagram reçu par un compte en mode API (webhook signé), une ligne par tiroir : [CM_CHAIN_COMMUNITY.md](CM_CHAIN_COMMUNITY.md) §2 | `instagram_account` | `platform`, `account_id`, `sender_id`, `mid`, `at` (heure du message : horodatage Meta, sinon réception ; jamais le texte) | `dm:<compte>:<empreinte du mid>:received` |
| `community.dm.sent` | réservation d'un message privé d'une automatisation ([CM_CHAIN_COMMUNITY.md](CM_CHAIN_COMMUNITY.md) §6) | `instagram_account` | `platform`, `account_id`, `recipient_id`, `rule_id`, `run_id` (jamais le texte) | `dm:<règle>:instagram:<compte>:<personne>:<n° du jour UTC>` |
| `content.target.call_comment` | réservation du commentaire d'appel d'une automatisation sous une cible, une par cible, mêmes règles que `community.dm.sent` | `target` | `platform`, `account_id`, `media_id`, `rule_id`, `run_id` (jamais le texte) | `target:<id>:call_comment` |
| `library.asset.added` | fichier nouveau d'une source déjà scannée (rien au premier scan) | `asset` | `source_id`, `file_id`, `name` | `asset:<id>:added` |
| `library.proposal.created` | brouillon proposé pour une date à venir | `proposal` | `source_id`, `asset_id` | `proposal:<id>:created` |
| `storage.drive.almost_full` | Drive qui passe à 90 % (`almost_full`) ou plein (`full`) | `drive` | `state` | `drive:<lien>:<storage_alert_seq>` |
| `storage.media.almost_full`, `storage.media.full` | espace de stockage chapote d'un tiroir qui passe à 90 % de son quota, puis au quota ([STOCKAGE_MEDIAS.md](STOCKAGE_MEDIAS.md)) ; une fois par passage, remis à zéro sous 90 % | aucun | `state`, `used_bytes`, `quota_bytes`, `rotation_after` (début de la rotation d'un tiroir au-delà de son quota, 30 jours après le passage à plein ; null sinon) | `media:<ligne cm_media_storage>:<état>:<instant en secondes>` |

Un module ajoute ses clés `<fournisseur>.<objet>.<verbe>` ; un webhook externe est reçu par la route du module, qui
vérifie sa signature puis émet.

### Lire

Les ids ne sont pas visibles dans l'ordre des commits : un consommateur ne lit pas par curseur d'id. Il relit une
fenêtre glissante de `occurred_at` et s'appuie sur l'unicité (règle, événement) pour ne rien exécuter deux fois.

### Conservation

`cm_events.purge` (ménage horaire de `cm_jobs`) supprime les lignes de plus de 8 jours, 40 pour `clip.job.reserved`.
`cm_events.erase_for_account(db, platform, account_id)` : l'effacement d'un compte supprime les événements dont
`data` porte ce `platform` et cet `account_id`. Seule autre suppression : `cm_events.withdraw(db, dedup)`, dans la
transaction de l'appelant et sans commit, retire une réservation refusée à coup sûr (`community.dm.sent`,
`content.target.call_comment`) ; une issue incertaine la garde. Aucun déclencheur ne lit ces réservations.

## 4. Appel sortant signé

`await safe_fetch.signed_post(url, body, secret, *, timestamped=True, delivery=None, ip=None, max_chars=2000, headers=None,
max_bytes=None)` :

- `https://` seulement, IP publique résolue puis épinglée (SNI conservé), ou `ip` fournie et vérifiée publique ;
- aucune redirection (`RedirectRefused`), 10 s au total ; `FetchError` sinon ;
- horodaté : `X-Chapote-Timestamp: <ts>`, `X-Chapote-Delivery: <delivery>` (fourni par l'appelant, stable entre les
  essais), `X-Chapote-Signature: sha256=HMAC-SHA256(secret, "<ts>." + corps)` ;
- corps seul (`timestamped=False`) : `X-Chapote-Signature: sha256=HMAC-SHA256(secret, corps)` ; sans secret, aucune ;
- `headers` : en-têtes ajoutés tels quels (ex. `X-Chapote-Chain-Depth`) ; `Host`, `Content-Type`, `Content-Length`,
  `Transfer-Encoding`, les trois `X-Chapote-…` ci-dessus et `Accept-Encoding` (casse indifférente) sont ignorés ;
- `Accept-Encoding` toujours à `gzip, deflate` ; réponse lue en flux, décodée avec une limite de mémoire, arrêtée à
  `max_bytes` octets (1 Mio sans `max_bytes`) ; texte et JSON ne portent que sur ce début ;
- rend `SignedResponse(status, text coupé à max_chars, is_json, data)` ; corps illisible (codage non décodé, flux
  compressé illisible) : statut rendu, texte vide, `is_json` faux.

## 5. Moteur

Code : `cm_chain_engine.py` (tick, appelé chaque minute par `cm_jobs.tick`), `cm_chain_runner.py` (exécution),
`services/bricks/chain.py` (horloge, webhook reçu, conditions générales, blocs de contrôle, notifications).

### Tick

1. Exécutions `running` depuis plus de `STALE` (1 h ; pour une reprise, depuis son début) : `failed`, `internal`
   (processus arrêté en route).
2. Sources `Poll` des déclencheurs utilisés, chacune toutes les `every` (curseur `poll:<clé>`), fenêtre ouverte
   `POLL_MARGIN` avant le passage précédent : leurs événements sont émis dans `cm_events`.
3. Horloge : la dernière occurrence d'un déclencheur `Clock` d'une règle active depuis le tick précédent (curseur
   `clock`), jamais avant la dernière modification de la règle, est émise dans `cm_events` (dedup
   `clock:<règle>:<instant>`, `data.rule_id` : seule cette règle la prend, `data.at` : l'instant). Après une panne,
   une seule exécution rattrape les occurrences manquées.
4. Événements : fenêtre glissante d'`occurred_at`, relue à partir de `LAG` (10 min) avant la borne du tick précédent
   (curseur `events`), car un événement peut être validé après un plus récent ; seules les clés d'un déclencheur
   actif ou d'une attente sont lues. Lots de `BATCH` (500), budget `BUDGET` (40 s) ; budget atteint, le tick suivant
   reprend juste après le dernier événement lu (curseur `events:after`). Une action à effet `external` qui
   commencerait après l'échéance du budget attend le tick suivant (« Attente et reprise »).
5. Reprise des exécutions en attente : événement attendu trouvé dans les lots, ou `resume_at` passé.

### Exécution unique et garde-fous

- Une exécution par (règle, `event:<id>`) : réservée par `INSERT … ON CONFLICT DO NOTHING`. Une reprise est réservée
  par `UPDATE … WHERE status = 'waiting'`. Deux ticks ou deux workers ne jouent jamais deux fois la même chose.
- `HOURLY_CAP` (60) exécutions jouées (`running`, `waiting`, `succeeded`, `failed`) par heure et par règle ; les
  exécutions `skipped` (conditions non remplies…) ne comptent pas ; au-delà : `skipped`, `hourly_cap`. Plafonds du
  plan (règles, exécutions et projets Clip Maker du mois) : `plan_limit` ([CM_CHAIN_PLANS.md](CM_CHAIN_PLANS.md) §3).
- Anti-boucle : un événement sur un objet produit par une règle (`cm_chain_produced`) ne la redéclenche pas ;
  profondeur = celle de l'exécution qui a produit l'objet + 1, refusée à `MAX_DEPTH` (3) : `depth_max`. Les objets
  produits par une action `publish` sont commités dès son retour, même si la suite échoue ou est annulée.
- `MAX_FAILURES` (5) échecs de suite, `internal` compris : règle `stopped`, une notification ; une réussite remet à zéro.
- Brique manquante ou changée sans `migrate` (y compris dans les sous-étapes) : règle `blocked`, une notification
  par blocage ; « Réactiver » seulement quand toutes ses briques sont revenues.
- Déclencheur coupé pour la personne : rien ne part, `muted_count` compte les événements. Action coupée : étape
  `skipped`, `brick_cut`, la suite n'est pas jouée.
- Droits relus à chaque exécution et à chaque reprise : tiroir (`cm_tenant`), admin de CM et droit `app_chain` de la
  personne de la règle. Tiroir perdu : `access_removed`. Personne qui n'a plus Chain Maker : aucun déclenchement, et
  une exécution en attente reprend en `skipped`, `access_removed`.

### Statuts et raisons

| | statuts |
|---|---|
| règle | `active`, `paused`, `blocked`, `stopped` |
| exécution | `running`, `waiting`, `succeeded`, `failed`, `skipped`, `cancelled` (règle désactivée, arrêtée ou supprimée avant de jouer ou de reprendre) |
| étape | `ok`, `skipped`, `failed`, `waiting` |

La raison d'une exécution est dans `error`, celle d'une étape dans `reason_code` : un code de `Reason`, plus
`condition_false` (conditions non remplies), `internal` (exécution interrompue), `state_lost` (état d'attente coupé,
voir « Attente et reprise »), le nom de l'exception d'une brique qui lève, ou le texte rendu par la brique. Pour une
brique en cause, l'exécution porte `<code>:<clé>` (`brick_missing:chain.clock.daily`).

### Variables

`ctx.vars = {"trigger": {sortie: valeur}, "steps": [sorties de l'étape 1, …, de l'étape N]}`, à plat
(`{"trigger": {"post.id": 3}, "steps": [{"result": true}]}`), et `last_post`, `post.id` de la dernière action qui en
rend un, à tout niveau. `steps` : étapes de premier niveau, un bloc de contrôle y met ses sorties. Gabarits :
`{{trigger.post.id}}`, `{{steps.1.result}}`. Une sous-étape (`then`, `else`, `steps`) cite les sorties de son bloc de
premier niveau, et dans une boucle `steps.<n>.item` et `steps.<n>.index` (élément en cours). `run.vars` garde
`ctx.vars` borné à 20 000 caractères (textes et listes coupés, sinon `{"truncated": true}`). Une variable `datetime`
rendue par une brique `chain` est en ISO UTC avec « Z » (`2026-07-14T20:00:00Z`).

Webhook reçu (déclencheur `chain.hook.received`) : ses paramètres `text_vars`, `number_vars` et `url_vars`
déclarent les variables `hook.<nom>` (types `text`, `number`, `url`), citées comme les autres (`{{hook.titre}}`) dans
les conditions et les étapes. À l'enregistrement, une variable `hook.<nom>` non déclarée est refusée (422
`unknown_variable`), comme une variable d'un type que le paramètre n'accepte pas (422 `variable_type`). À
l'exécution, leurs valeurs viennent de `data.vars` de l'événement, déclarées seulement, et sont gardées dans
`ctx.vars["hook"]` ; relues de l'événement à la reprise (de `run.vars` si ses données ont été coupées) et pendant
l'essai.

Pilotes (`cm_chain_vars.pilots`) : `kind`, un champ porteur d'`x-kinds`, un champ nommé dans le `x-show-if` d'un
autre, une `enum` à une seule valeur. Leur valeur décide des champs montrés ou des valeurs permises : ils refusent
toute variable (422 `variable_type`). Un champ `"x-var": "<type>"` accepte une variable de ce type ou un entier.
Le formulaire commun (`shared/cm-core/apps/chain/rules/chain-form.ts`) suit ces règles ; `x-filter` et `changeParam` :
[CM_CHAIN_PLATFORMS.md](CM_CHAIN_PLATFORMS.md) §2.

### Attente et reprise

- Une brique qui rend `Outcome("waiting", output={"until": <ISO>})` met l'exécution en `waiting`, `resume_at` = `until`.
- Avec `again` (`Outcome("waiting", …, again={…})`), la reprise rejoue l'action au lieu de passer à la suivante :
  `ctx.again` lui rend cet état, et sa ligne du journal est mise à jour (`attempts` augmenté des essais de l'appel,
  `Outcome.attempts`) au lieu d'une nouvelle.
- Pendant un tick, une action à effet `external` qui commencerait après l'échéance du budget n'est pas jouée :
  l'exécution passe `waiting`, `resume_at` = maintenant, et l'action est rejouée à la reprise (au tick suivant), avec
  son état `again` s'il y en avait un. Dans une boucle, les éléments restants partent à la reprise.
- `resume_on` garde le chemin du bloc qui attend (`[2]`, `[1, "then", 0]`, `[0, "steps", <élément>, 1]`), le numéro
  de la dernière étape du journal, les listes des boucles, l'événement déclencheur et, pour `chain.flow.wait_event`,
  l'attente : `{"key", "since", "subjects"}`, ou pour une action à rejouer son état `again`. Seules les listes des
  boucles et les données de l'événement sont bornées à 20 000 caractères ; le chemin, le numéro, l'attente et
  `again` jamais.
- Reprise : définition de la version qui a commencé (`rule_version`), variables du déclencheur relues par son `run`
  (une cible « toujours en échec » se lit après l'attente ; données de l'événement coupées : celles gardées dans
  `run.vars`), puis le bloc qui suit celui qui attendait.
- État inutilisable (chemin absent, `run.vars` coupé, ou liste coupée de la boucle où l'on attend) : exécution
  `failed`, `state_lost`, sans rien rejouer.
- `chain.flow.wait_event` reprend au premier événement de la clé attendue, du même tiroir, postérieur au début de
  l'attente et dont le sujet est accepté ; sa sortie porte `subject.id` et `data`. Délai passé : exécution `skipped`,
  `timeout`.

### Blocs et briques `chain`

Heures et jours à l'heure de Paris, `HH:MM`. Une heure (`time`, `start`, `end`) ou une date (`at`) mal formée est
refusée à l'enregistrement : 422 `type`, `path` sur le paramètre (une variable `{{…}}` n'est vérifiée qu'à l'exécution).

| clé | type | paramètres | effet |
|---|---|---|---|
| `chain.clock.at` | déclencheur `Clock` | `at` (`AAAA-MM-JJTHH:MM`) | une fois ; sortie `at` |
| `chain.clock.daily` | déclencheur `Clock` | `time` | chaque jour |
| `chain.clock.weekly` | déclencheur `Clock` | `days` (`mon` … `sun`), `time` | jours choisis |
| `chain.hook.received` | déclencheur `Hook` | `text_vars`, `number_vars`, `url_vars` : noms des variables `hook.<nom>` (`^[a-z][a-z0-9_]{0,39}$`, 20 au plus sur les trois listes ensemble, chacun déclaré une fois ; sinon 422 `type` ou `max_length`, le dépassement refusé sur la liste qui fait passer au-delà de 20) | événement `chain.hook.received` dont `data.rule_id` est la règle (`data` : `rule_id`, `hook_id`, `vars`, et `at`, l'instant de réception en ISO) ; sorties `hook.id`, `received_at` (`data.at`, sinon l'instant de l'exécution) |
| `chain.time.window` | condition | `start`, `end`, `days` | maintenant dans la plage (elle peut passer minuit) |
| `chain.runs.daily_max` | condition | `max` | moins de `max` exécutions jouées aujourd'hui (`running`, `waiting`, `succeeded`, `failed`) |
| `chain.value.compare` | condition | `value`, `op` (`=`, `!=`, `>`, `>=`, `<`, `<=`), `than` | seuil d'un chiffre |
| `chain.value.in` | condition | `of` (`account`, `group`, `platform`) ; selon `of` (`x-show-if`) : `account` et `accounts` (source `accounts`), `group` et `groups` (source `groups`), `platform` et `platforms` (source `platforms`) | valeur testée (choix ou variable `{{…}}` du même type), comparée comme texte, parmi la liste |
| `chain.flow.wait` | contrôle | `minutes` | attendre |
| `chain.flow.wait_event` | contrôle | `event` (source `chain.events` : déclencheurs `Outbox` ou `Poll` ouverts à la personne, libellés dans sa langue), `same` (`subject` : même sujet que le déclencheur, `produced` : un objet produit par l'exécution, `none`), `minutes` (délai maximal) | attendre un événement |
| `chain.flow.if` | contrôle | `value`, `op`, `than` | sous-étapes `then` si vrai, `else` sinon ; sortie `result` |
| `chain.flow.stop` | contrôle | aucun | fin de l'exécution, `succeeded` |
| `chain.flow.for_each` | contrôle | `items` (liste, 50 éléments au plus) | sous-étapes `steps` pour chaque élément ; sorties `count`, `items` |
| `chain.notify.me` | action | `text`, `title` | prévient la personne de la règle |
| `chain.notify.member` | action | `member` (source `members`), `text`, `title` | prévient une personne du tiroir ; sinon `skipped`, `access_removed` |

Comparaison : deux nombres se comparent comme nombres ; sinon comme textes, `=` et `!=` seulement. Les
notifications passent par `cm_push.notify_person(…, "chain", data={"rule_id", "run_id"}, group="chain:<règle>")` :
cloche, téléphone, navigateur selon les réglages de la personne, et un e-mail par règle dans la fenêtre du type
si elle l'a gardé. Chaque brique a son `dry_run` ; pendant un essai, une attente ne suspend rien.

### Journal

Chaque étape jouée est notée dans `cm_chain_steps` avec son entrée (paramètres rendus) et sa sortie, bornées à 20 000
caractères et expurgées : la valeur de toute clé dont le nom contient `token`, `secret`, `password`, `passwd`,
`authorization`, `bearer`, `api_key`, `signature`, `cookie`, `credential` ou `private_key` (sans tenir compte de la
casse, à toute profondeur) devient `"***"`.

### Essai sur 7 jours

Code : `cm_chain_trial.py`. L'essai rejoue la version enregistrée de la règle sur les 7 derniers jours, sans effet :

- événements : lignes `cm_events` du tiroir de la règle (déclencheur `Outbox`, `Hook`, ou `Poll` sans `history`),
  `history(db, since, until)` d'un déclencheur `Poll` (événements du tiroir seulement ; l'instant d'un événement est
  lu dans `data.at`, ISO, s'il y est), occurrences d'un déclencheur `Clock` ; 10 000 au plus ;
- pour chacun : filtre (`evaluate`) et variables (`run`) du déclencheur, puis conditions. `chain.runs.daily_max`
  compte les passages de l'essai du même jour (heure de Paris) et `chain.time.window` regarde l'heure de l'événement,
  quand elle est connue ;
- un passage est un événement dont les conditions sont remplies ; les étapes des 10 derniers passages sont jouées par
  `dry_run` (`ctx.dry` vrai ; une action d'effet `none` sans `dry_run` par son `run`) ;
- seule écriture : `rule.last_trial = {version, count, examples, at}` (`updated_at` inchangé). Un exemple :
  `{at, trigger: {variables}, steps: [{key, status, reason, input, output}]}`, du plus récent au plus ancien ;
  variables du déclencheur, entrées et sorties expurgées comme le journal (« Journal »).
- La définition doit pouvoir être activée (briques ouvertes, aucun champ à compléter) : sinon 422, comme à
  l'activation.

## 6. API

Routeur `api/src/cm/apps/chain/router.py`, préfixe `/api/cm`. Toutes les routes passent par `cm_launch.gate`, puis
`cm_chain.require_access` : admin de CM et droit `app_chain`, sinon 403 `{code: "chain_forbidden"}`. Le tiroir est
celui de `org_id` (paramètre de requête facultatif, comme les autres routes de cm), et seulement le tiroir entier de
la personne : un tiroir partagé avec elle (`org_id=-N`, restreint à des groupes) n'ouvre aucune automatisation,
puisqu'une automatisation et son journal couvrent tout le tiroir. Un autre tiroir rend 403 `chain_forbidden` au
catalogue, à la liste et à la création, et 404 `rule_not_found` (ou `run_not_found`) aux routes d'une
automatisation ou d'une exécution. Les dates des réponses (`created_at`, `started_at`, `at`…) sont en ISO UTC avec
« Z ». Types des réponses :
`shared/cm-core/apps/chain/rules/chain.ts` (`Catalog`, `Rule`, `RuleVersion`, `Trial`, `Run`, `Step`).

| méthode et chemin | corps | réponse |
|---|---|---|
| `GET /chain/catalog` | — | `Catalog` : `{bricks, templates, choices}`, dans la langue de `X-Chapote-Lang` ; dans `params`, `title` et `x-labels` sont dans cette langue, sans `title_en` ni `x-labels_en` |
| `GET /chain/rules` | — | `Rule[]`, par id croissant |
| `POST /chain/rules` | `{title, definition, enabled?}` | 201, `Rule` |
| `GET /chain/rules/{id}` | — | `Rule` |
| `PATCH /chain/rules/{id}` | `{title?, definition?}` | `Rule` ; une définition changée passe à la version suivante |
| `DELETE /chain/rules/{id}` | — | `{ok: true}` ; ses exécutions restent, sans règle (hors des routes), celles en attente passent `cancelled` |
| `POST /chain/rules/{id}/enabled` | `{enabled}` | `Rule` ; activer vérifie la définition |
| `POST /chain/rules/{id}/reactivate` | — | `Rule` ; seulement si toutes ses briques sont revenues |
| `POST /chain/rules/{id}/trial` | — | `Trial` (essai sur 7 jours) |
| `GET /chain/rules/{id}/versions` | — | `RuleVersion[]`, la plus récente d'abord |
| `GET /chain/rules/{id}/runs?before=` | — | `Run[]` sans `steps`, 50 par page, la plus récente d'abord ; `before` : id de la dernière reçue ; `[]` à la fin |
| `GET /chain/runs/{id}` | — | `Run` avec `steps` (journal, par `idx`) |

- `Rule` : `{id, title, enabled, status, blocked_reason, definition, version, failures_in_row, muted_count, muted_at,
  last_trial, created_via, created_at, updated_at}`. `created_via` : `routine` avec le jeton de service, `app` avec
  `X-Chapote-App: cm-mobile`, sinon `site`. Créée par la routine, une règle est toujours inactive ; une définition
  changée par la routine (`PATCH` avec le jeton de service) la repasse inactive.
- Activer ou désactiver, réactiver, essayer et supprimer restent aux personnes : avec le jeton de service, 403
  `chain_forbidden`.
- `Run` : `{id, rule_id, rule_version, trigger_key, parent_run_id, depth, status, reason_code, resume_at, error,
  started_at, finished_at}` ; `reason_code` est le code de `error`, avant « : ». `Step` : `{idx, brick_key,
  brick_version, status, reason_code, input, output, attempts, started_at, finished_at}`.
- Erreurs : 404 `rule_not_found` ou `run_not_found` (hors du tiroir compris) ; 422 de la validation
  `{code, message, path}` en français, `path` désignant le champ (`steps.1.params.account`) : `variable_type`,
  `unknown_variable`, `to_fill`, `brick_unavailable`, `brick_outdated`… ; 403 `chain_forbidden` aussi pour une
  écriture ou un essai quand le rôle de la personne dans le tiroir n'est pas admin.
- Routine : mêmes données par `/routine/automations` (docs/CM_ROUTINES.md, « Automatisations (routine) »).

## 7. Webhooks entrants, appels sortants et secrets

Voir [CM_CHAIN_HOOKS.md](CM_CHAIN_HOOKS.md).
