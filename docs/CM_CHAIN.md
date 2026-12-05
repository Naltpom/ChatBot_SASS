# Chain : registre des briques, contrat d'exécution et bus d'événements

Contrat pour brancher un module (Twitch, podcasts…) sur Chain Maker sans toucher Chain. Code :
`api/src/services/cm_bricks.py` (registre), `cm_bricks_check.py` (contrôle), `services/bricks/` (déclarations),
`cm_events.py` (bus), `safe_fetch.signed_post` (appel sortant signé).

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
`cm_bricks_check.check(brick)` (une erreur par écart) et par `tests/test_cm_bricks.py` pour chaque brique découverte :

| champ | règle |
|---|---|
| `key` | `<fournisseur>.<objet>.<verbe>`, minuscules, commence par `provider.`, unique dans le catalogue ; `brick.<clé>` tient dans la colonne `key` de `cm_feature_defaults` et `cm_user_features` (40 caractères : clé de 34 au plus, `cm_bricks_check.KEY_MAX`) |
| `kind` | `trigger`, `condition` ou `action` |
| `version` | entier ≥ 1 ; au-delà de 1, `migrate` obligatoire |
| `label`, `label_en`, `summary`, `summary_en` | non vides ; chaque `{x}` d'un résumé est un paramètre |
| `params` | schéma `type: object` limité à `type`, `enum`, `minimum`, `maximum`, `maxLength`, `items`, `required`, `properties`, `default`, `title` (libellé du champ), `format` (`date-time` : date ISO ; `duration` : entier en secondes), `x-source`, `x-show-if`, `x-kinds` ; noms de paramètres en `snake_case` ; `x-source` = source enregistrée par `b.source()` ou clé de `choices` ; `x-show-if` vise un paramètre voisin ; `x-kinds` = `{plateforme: [natures]}` |
| `outputs` | `{nom.pointé: type}`, type parmi `text`, `number`, `integer`, `bool`, `datetime`, `duration`, `url`, `platform`, `account`, `group`, `post`, `target`, `video`, `comment`, `clip_job`, `clip`, `file`, `json` |
| `cost` | `Cost({ressource: unités ≥ 0})`, ressources `youtube_upload`, `ig_publish`, `reply`, `dm`, `http_out`, `claude_eur`, `clip_job` |
| `effect` | `none`, `notify`, `write`, `publish`, `external` |
| `source` | déclencheur seulement, obligatoire : `Outbox()` (lignes de `cm_events` de même clé), `Poll(every, fn)` (`every` > 0), `Clock()`, `Hook()` |
| `evaluate` | obligatoire pour une condition |
| `run` | non exigé par `check` ; une action sans `run` n'est pas utilisable |
| `dry_run` | obligatoire pour une action qui a un `run` et dont `effect` n'est pas `none` |
| `choices` | `{source: résolveur}` ; aucune clé déjà enregistrée par `b.source()` |

Champs facultatifs : `needs` (sujets requis), `feature` (droit en plus d'`app_chain`), `auto` (règle automatique du
droit `brick.<clé>`, défaut : admins de CM), `available` (défaut : toujours), `subscribe`, `unsubscribe`, `history`.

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

- `ctx` : `RunContext(db, tenant, owner, rule_id, run_id, depth=0, vars={}, dry=False)`. `tenant` est le tiroir
  (`cm_tenant.Tenant`), `owner` la personne à qui l'automatisation appartient, `depth` le nombre d'automatisations
  enchaînées avant celle-ci, `vars` les variables du déclencheur et des étapes déjà jouées, `dry` vrai pendant un
  essai.
- `Outcome(status, reason=None, output={}, produced=())` : `status` parmi `ok`, `skipped`, `failed`, `waiting`
  (`ValueError` sinon) ; `output` porte les sorties déclarées ; `produced` les objets créés, `(type, id)`.
- Raisons nommées (`cm_bricks.Reason`) : `already_present`, `removed`, `access_removed`, `not_found`, `no_post`,
  `no_target`, `not_draft`, `nothing_to_schedule`, `schedule_passed`, `not_failed`, `already_retried`,
  `no_free_slot`, `options_missing`, `options_refused`, `cannot_publish`, `target_refused`, `invalid`,
  `unknown_reference`, `brick_cut`, `brick_missing`, `brick_outdated`, `quota`, `timeout`, `depth_max`,
  `hourly_cap`. `reason` reste un texte libre : un échec peut porter le code d'erreur de la plateforme.
- `event` : `Emitted(key, drawer, subject=None, data={}, dedup=None)`, mêmes champs que `cm_events.emit` ;
  `Emitted.from_row(row)` le tire d'une ligne `cm_events`.
- **Tiroir** : chaque `evaluate` de déclencheur commence par `cm_bricks.in_drawer(ctx.tenant, event)` (même
  organisation, sinon même personne hors organisation) ; un événement d'un autre tiroir est refusé. Toute lecture par
  id (cible, publication, vidéo, Drive) dans `run` ou une condition filtre le tiroir de `ctx.tenant`.
- `Poll.fn(db, since, until)` et `history(db, since, until)` rendent la liste des `Emitted` de la fenêtre
  `since < t <= until` ; `history` sert à l'essai.
- **Fenêtres qui se chevauchent** : une ligne horodatée avant son commit peut être validée après le passage qui
  couvrait son instant. Le moteur relit donc `since - marge` à chaque passage, et `Poll.fn` doit rester idempotente :
  chaque `Emitted` d'un `Poll` porte un `dedup` stable (même occurrence, même `dedup`), que l'unicité de `cm_events`
  écarte à la relecture.

### Sources de choix

Un paramètre `x-source` est une liste de choix calculée pour la personne. Une source servie à plusieurs briques est
enregistrée à l'import par le module qui possède la donnée (la brique de l'exemple ci-dessus perd alors ses
`choices`) :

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
| `content.post.publish` | toutes | `platform` (enum, `x-kinds` = natures de chaque plateforme), `kind` (natures offertes) |
| `community.comment.reply` | `has_inbox` | `platform`, `text` |
| `community.comment.hide`, `community.comment.unhide` | `has_inbox` | `platform` |
| `community.comment.private_reply` | `supports_private_reply` | `platform`, `text` |
| `community.dm.send` | `supports_dm` | `platform`, `text` |

Toutes en version 1, sans `run`, `available` faux : inutilisables tant que leur service n'est pas branché.
`platform` est une énumération tirée du registre, pas une `x-source`.

Chaque adaptateur déclare aussi `reusable_options`, les clés de `normalize_options` que `content.post.add_platforms`
reprend d'une cible à l'autre du même compte (vide par défaut : rien n'est repris). Ce sont des réglages, jamais les
textes, la miniature ni ce qui ne vaut que pour une publication :

| plateforme | `reusable_options` |
|---|---|
| TikTok | `mode`, `privacy_level`, `allow_comment`, `allow_duet`, `allow_stitch`, `fallback_draft` |
| YouTube | `privacy_status`, `made_for_kids`, `category_id`, `default_language`, `notify_subscribers` |
| Instagram | `share_to_feed` |
| Threads | `reply_control`, `crossreshare_to_ig` |
| Facebook | `format` |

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
| `content.post.on_platform`, `content.target.status`, `content.video.metric` | condition | | | publication sur une plateforme, état d'une cible, chiffre d'une vidéo |
| `content.post.add_platforms` | action `publish` | | `post` | ajoute des comptes ; réglages (`reusable_options` de la plateforme) repris de la dernière cible non annulée du compte ; compte refusé ignoré avec son message (`options_missing`, `options_refused`, `cannot_publish`, `target_refused` : refus de `cm_posts.target_refusal`, mêmes contrôles qu'`add_targets`, ou nombre de comptes de la publication atteint), à l'essai comme à l'exécution |
| `content.post.schedule_draft`, `content.target.retry` | action `publish` | | `post`, `target` | programme un brouillon, relance une fois une cible en échec |
| `content.post.set_reference`, `content.post.clear_reference` | action `write` | | `post` | pose ou efface une référence |

Les trois actions `publish` déclarent le majorant `Cost({"ig_publish": 1, "youtube_upload": 1})`. Un compte est
désigné par `<plateforme>:<id>` (sorties de type `account`). Filtres communs des déclencheurs : `platforms`,
`accounts`, `groups`.

Sources enregistrées (`services/bricks/content_sources.py`) : `platforms`, `accounts` (comptes du tiroir), `groups`
(groupes visibles par la personne), `ref_keys` (clés de référence du tiroir).

### Versionnage

Une automatisation garde `key` et `version` de chaque bloc. Paramètre facultatif ou sortie ajoutés : même version.
Paramètre retiré, sortie retirée ou retypée : version + 1 et `migrate(params, ancienne_version) -> params`. Un bloc
d'une version plus haute que celle de la brique est refusé.

Une brique sans `run` (inutilisable) peut changer ses paramètres sans changer de version : aucune règle ne peut
l'enregistrer. Quand le moteur des règles existera, il refusera d'enregistrer une brique inutilisable.

### Droit `brick.<clé>`

Chaque brique du catalogue est une fonctionnalité dynamique `brick.<clé>` de `cm_features` : libellé, résumé, textes
anglais, `group` = fournisseur, règle `auto` de la brique ; la description est le résumé, chaque `{x}` remplacé par
« … ». Elle se règle globalement seulement (réglage global, puis `auto`) : `await cm_features.has(db, user,
"brick.<clé>")`. Administration : `GET /api/cm/admin/features` et `GET /api/cm/admin/users` la rendent dans `bricks`
(`features` ne contient que le registre fixe), `PUT /api/cm/admin/features/brick.<clé>` règle le défaut global ;
`PUT /api/cm/admin/users/{id}/features/brick.<clé>` répond 404 (« Fonctionnalité inconnue. »), comme une clé inconnue.

## 2. Modèles et annonces

```python
b.announce("content.video.trending", "trigger", "content", "tendance à brancher")
b.template("content.catch_up", provider="content", jobs=("video_creator",),
    title="Rattrapage", title_en="Catch-up", description="…", description_en="…", gain="…", gain_en="…",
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
| `library.asset.added` | fichier nouveau d'une source déjà scannée (rien au premier scan) | `asset` | `source_id`, `file_id`, `name` | `asset:<id>:added` |
| `library.proposal.created` | brouillon proposé pour une date à venir | `proposal` | `source_id`, `asset_id` | `proposal:<id>:created` |
| `storage.drive.almost_full` | Drive qui passe à 90 % (`almost_full`) ou plein (`full`) | `drive` | `state` | `drive:<lien>:<storage_alert_seq>` |

Un module ajoute ses clés `<fournisseur>.<objet>.<verbe>` ; un webhook externe est reçu par la route du module, qui
vérifie sa signature puis émet.

### Lire

Les ids ne sont pas visibles dans l'ordre des commits : un consommateur ne lit pas par curseur d'id. Il relit une
fenêtre glissante de `occurred_at` et s'appuie sur l'unicité (règle, événement) pour ne rien exécuter deux fois.

### Conservation

`cm_events.purge` (ménage horaire de `cm_jobs`) supprime les lignes de plus de `RETENTION` = 8 jours.
`cm_events.erase_for_account(db, platform, account_id)` : l'effacement d'un compte supprime les événements dont
`data` porte ce `platform` et cet `account_id`.

## 4. Appel sortant signé

`await safe_fetch.signed_post(url, body, secret, *, timestamped=True, delivery=None, ip=None, max_chars=2000, headers=None)` :

- `https://` seulement, IP publique résolue puis épinglée (SNI conservé), ou `ip` fournie et vérifiée publique ;
- aucune redirection (`RedirectRefused`), 10 s au total ; `FetchError` sinon ;
- horodaté : `X-Chapote-Timestamp: <ts>`, `X-Chapote-Delivery: <delivery>` (fourni par l'appelant, stable entre les
  essais), `X-Chapote-Signature: sha256=HMAC-SHA256(secret, "<ts>." + corps)` ;
- corps seul (`timestamped=False`) : `X-Chapote-Signature: sha256=HMAC-SHA256(secret, corps)` ;
- sans secret, aucune signature ;
- `headers` : en-têtes ajoutés tels quels (ex. `X-Chapote-Chain-Depth`, `Authorization`) ; ceux nommés `Host`,
  `Content-Type`, `Content-Length`, `Transfer-Encoding`, `X-Chapote-Timestamp`, `X-Chapote-Signature` ou `X-Chapote-Delivery` (casse indifférente) sont
  ignorés, jamais remplacés ; sans `headers`, seuls les en-têtes ci-dessus partent ;
- rend `SignedResponse(status, text coupé à max_chars, is_json, data)`.
