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
| `params` | schéma `type: object` limité à `type`, `enum`, `minimum`, `maximum`, `maxLength`, `items`, `required`, `properties`, `default`, `title` et `title_en` (libellé du champ en français et en anglais, textes non vides, l'un ne va pas sans l'autre), `format` (`date-time` : date ISO ; `duration` : entier en secondes), `x-source`, `x-show-if`, `x-kinds`, `x-labels` et `x-labels_en` (texte de chaque valeur d'`enum`, dans son ordre et de même longueur, textes non vides, l'un ne va pas sans l'autre) ; noms de paramètres en `snake_case` ; `x-source` = source enregistrée par `b.source()` ou clé de `choices` ; `x-show-if` vise un paramètre voisin ; `x-kinds` = `{plateforme: [natures]}` |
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
  couvrait son instant. Le moteur relit donc chaque fenêtre de `Poll.fn` à partir de `POLL_MARGIN` (10 min) avant le
  passage précédent, et `Poll.fn` doit rester idempotente : chaque `Emitted` d'un `Poll` porte un `dedup` stable (même
  occurrence, même `dedup`), que l'unicité de `cm_events` écarte à la relecture.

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
- Modèles déclarés : `content.catch_up` (« Rattrapage », métier `video_creator`) : `content.video.age` à 48 h sur
  Instagram, comptes à compléter ; si `content.video.metric` `likes` ≥ 100, `content.post.on_platform` `tiktok`
  absent et `chain.runs.daily_max` 2 ; alors `content.post.add_platforms` au prochain créneau libre, comptes TikTok et
  YouTube à compléter.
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
   reprend juste après le dernier événement lu (curseur `events:after`).
5. Reprise des exécutions en attente : événement attendu trouvé dans les lots, ou `resume_at` passé.

### Exécution unique et garde-fous

- Une exécution par (règle, `event:<id>`) : réservée par `INSERT … ON CONFLICT DO NOTHING`. Une reprise est réservée
  par `UPDATE … WHERE status = 'waiting'`. Deux ticks ou deux workers ne jouent jamais deux fois la même chose.
- `HOURLY_CAP` (60) exécutions jouées (`running`, `waiting`, `succeeded`, `failed`) par heure et par règle ; les
  exécutions `skipped` (conditions non remplies…) ne comptent pas ; au-delà : `skipped`, `hourly_cap`.
- Anti-boucle : un événement sur un objet produit par une règle (`cm_chain_produced`) ne la redéclenche pas ;
  profondeur = celle de l'exécution qui a produit l'objet + 1, refusée à `MAX_DEPTH` (3) : `depth_max`.
- `MAX_FAILURES` (5) échecs de suite : règle `stopped`, une notification ; une réussite remet le compte à zéro.
- Brique manquante ou changée sans `migrate` (y compris dans les sous-étapes) : règle `blocked`, une notification
  par blocage ; « Réactiver » seulement quand toutes ses briques sont revenues.
- Déclencheur coupé pour la personne : rien ne part, `muted_count` compte les événements. Action coupée : étape
  `skipped`, `brick_cut`, la suite n'est pas jouée.
- `MAX_FAILURES` compte aussi les exécutions interrompues (`internal`).
- Droits relus à chaque exécution et à chaque reprise : tiroir (`cm_tenant`), admin de CM et droit `app_chain` de la
  personne de la règle. Tiroir perdu : `access_removed`. Personne qui n'a plus Chain Maker : aucun déclenchement, et
  une exécution en attente reprend en `skipped`, `access_removed`.

### Statuts et raisons

| | statuts |
|---|---|
| règle | `active`, `paused`, `blocked`, `stopped` |
| exécution | `running`, `waiting`, `succeeded`, `failed`, `skipped`, `cancelled` (règle désactivée ou arrêtée avant de jouer ou de reprendre) |
| étape | `ok`, `skipped`, `failed`, `waiting` |

La raison d'une exécution est dans `error`, celle d'une étape dans `reason_code` : un code de `Reason`, plus
`condition_false` (conditions non remplies), `internal` (exécution interrompue), `state_lost` (état d'attente coupé,
voir « Attente et reprise »), le nom de l'exception d'une brique
qui lève, ou le texte rendu par la brique. Pour une brique en cause, l'exécution porte `<code>:<clé>`
(`brick_missing:chain.clock.daily`).

### Variables

`ctx.vars = {"trigger": {sortie: valeur}, "steps": [sorties de l'étape 1, …, de l'étape N]}`, à plat
(`{"trigger": {"post.id": 3}, "steps": [{"result": true}]}`). `steps` ne compte que les étapes de premier niveau ;
un bloc de contrôle y met ses propres sorties. Gabarits : `{{trigger.post.id}}`, `{{steps.1.result}}`. Pendant une
boucle, `steps.<n>.item` et `steps.<n>.index` (n : étape de premier niveau qui la contient) portent l'élément en
cours. Une sous-étape (`then`, `else`, `steps`) peut citer les sorties de son bloc de premier niveau, `item` et
`index` compris. `run.vars` garde `ctx.vars` borné à 20 000 caractères (textes et listes coupés, sinon
`{"truncated": true}`). Une variable `datetime` rendue par une brique `chain` est en ISO UTC avec « Z »
(`2026-07-14T20:00:00Z`).

Webhook reçu (déclencheur `chain.hook.received`) : ses paramètres `text_vars`, `number_vars` et `url_vars`
déclarent les variables `hook.<nom>` (types `text`, `number`, `url`), citées comme les autres (`{{hook.titre}}`) dans
les conditions et les étapes. À l'enregistrement, une variable `hook.<nom>` non déclarée est refusée (422
`unknown_variable`), comme une variable d'un type que le paramètre n'accepte pas (422 `variable_type`). À
l'exécution, leurs valeurs viennent de `data.vars` de l'événement, déclarées seulement, et sont gardées dans
`ctx.vars["hook"]` ; relues de l'événement à la reprise (de `run.vars` si ses données ont été coupées) et pendant
l'essai.

### Attente et reprise

- Une brique qui rend `Outcome("waiting", output={"until": <ISO>})` met l'exécution en `waiting`, `resume_at` = `until`.
- `resume_on` garde le chemin du bloc qui attend (`[2]`, `[1, "then", 0]`, `[0, "steps", <élément>, 1]`), le numéro
  de la dernière étape du journal, les listes des boucles, l'événement déclencheur et, pour `chain.flow.wait_event`,
  l'attente : `{"key", "since", "subjects"}`. Seules les listes des boucles et les données de l'événement sont
  bornées à 20 000 caractères ; le chemin, le numéro et l'attente jamais.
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
refusée à l'enregistrement : 422 `type`, `path` sur le paramètre (une variable `{{…}}` n'est vérifiée qu'à
l'exécution).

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

Routeur `api/src/routers/cm_chain.py`, préfixe `/api/cm`. Toutes les routes passent par `cm_launch.gate`, puis
`cm_chain.require_access` : admin de CM et droit `app_chain`, sinon 403 `{code: "chain_forbidden"}`. Le tiroir est
celui de `org_id` (paramètre de requête facultatif, comme les autres routes de cm), et seulement le tiroir entier de
la personne : un tiroir partagé avec elle (`org_id=-N`, restreint à des groupes) n'ouvre aucune automatisation,
puisqu'une automatisation et son journal couvrent tout le tiroir. Un autre tiroir rend 403 `chain_forbidden` au
catalogue, à la liste et à la création, et 404 `rule_not_found` (ou `run_not_found`) aux routes d'une
automatisation ou d'une exécution. Les dates des réponses (`created_at`, `started_at`, `at`…) sont en ISO UTC avec
« Z ». Types des réponses :
`shared/cm-core/chain.ts` (`Catalog`, `Rule`, `RuleVersion`, `Trial`, `Run`, `Step`).

| méthode et chemin | corps | réponse |
|---|---|---|
| `GET /chain/catalog` | — | `Catalog` : `{bricks, templates, choices}`, dans la langue de `X-Chapote-Lang` ; dans `params`, `title` et `x-labels` sont dans cette langue, sans `title_en` ni `x-labels_en` |
| `GET /chain/rules` | — | `Rule[]`, par id croissant |
| `POST /chain/rules` | `{title, definition, enabled?}` | 201, `Rule` |
| `GET /chain/rules/{id}` | — | `Rule` |
| `PATCH /chain/rules/{id}` | `{title?, definition?}` | `Rule` ; une définition changée passe à la version suivante |
| `DELETE /chain/rules/{id}` | — | `{ok: true}` |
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

## 7. Webhooks entrants

Une automatisation dont le déclencheur est `chain.hook.received` peut avoir un webhook (un au plus) : une adresse
secrète qu'une autre application appelle en POST (bouton de Stream Deck, outil d'automatisation…). Code :
`api/src/services/cm_chain_hooks.py`, routeur `api/src/routers/cm_chain_hooks.py` ; tables `cm_chain_hooks` et
`cm_chain_hook_calls`. Types : `shared/cm-core/chain-hooks.ts` (`Hook`, `HookSecrets`, `HookCall`).

### Gestion

Mêmes gardes que les routes de l'automatisation (§6 : `cm_launch.gate`, admin de CM et droit `app_chain`, tiroir
entier de la personne, écriture réservée au rôle admin) ; jamais avec le jeton de service : 403 `chain_forbidden`, y
compris en lecture. Hors du tiroir : 404 `rule_not_found`.

| méthode et chemin | corps | réponse |
|---|---|---|
| `GET /chain/rules/{id}/hook` | — | `Hook` ; 404 `hook_not_found` s'il n'y en a pas |
| `POST /chain/rules/{id}/hook` | `{mode}` (`token` par défaut) | 201, `Hook` + `HookSecrets` |
| `PATCH /chain/rules/{id}/hook` | `{enabled?, mode?}` | `Hook` |
| `DELETE /chain/rules/{id}/hook` | — | `{ok: true}` ; ses appels sont supprimés avec lui |
| `POST /chain/rules/{id}/hook/rotate` | — | `Hook` + `HookSecrets` |
| `GET /chain/rules/{id}/hook/calls?before=` | — | `HookCall[]`, 50 par page, par id décroissant ; `before` : id du dernier reçu |

- `Hook` : `{public_id, url, mode, enabled, rotated_at, last_called_at}` ; `url` = `CM_URL` + `/api/cm/hooks/<public_id>`.
- `HookSecrets` : `{token, secret}`, rendus seulement par la création et la régénération. Le jeton est gardé haché
  (sha256), le secret chiffré (`crypto.encrypt_secret`). Un secret est tiré même en mode jeton.
- Régénérer (`rotate`) tire un nouveau jeton et un nouveau secret : l'ancien jeton est refusé aussitôt.
- `mode` : `token` ou `signed`, sinon 422 `mode`. Une automatisation dont une étape (sous-étapes comprises) a l'effet
  `publish` n'accepte que `signed` : 422 `signed_required` à la création et au passage en `token`.
- Création : 422 `hook_trigger` si le déclencheur n'est pas `chain.hook.received` ; 409 `hook_exists` s'il y a déjà
  un webhook.
- `ENCRYPTION_KEY` perdue : le secret est indéchiffrable, tout appel signé est refusé (401) ; régénérer.

### Réception `POST /api/cm/hooks/{public_id}`

Sans session ; POST seulement. Corps : objet JSON des variables déclarées par le déclencheur (`text_vars`,
`number_vars`, `url_vars`), 64 Ko au plus ; corps vide = `{}`.

- Mode jeton : `Authorization: Bearer <jeton>` ou `?token=<jeton>` (outil qui ne sait pas ajouter d'en-tête).
- Mode signé : `X-Chapote-Timestamp: <secondes>` à 300 s près, `X-Chapote-Signature: sha256=<HMAC-SHA256(secret,
  "<ts>." + corps)>` en hexadécimal, `X-Chapote-Event-Id` obligatoire (100 caractères au plus), comme l'appel sortant
  signé (§4). Comparaisons à temps constant.
- `X-Chapote-Event-Id` est aussi accepté en mode jeton : il sert alors d'anti-rejeu de la même façon.
- `X-Chapote-Chain-Depth` : profondeur de l'exécution (entier, ramené à `MAX_DEPTH` au plus ; absent ou invalide :
  0), soumise au garde-fou `depth_max` (§5).

| code | quand |
|---|---|
| 202 `{run_id}` | accepté ; `run_id` null si l'événement ne déclenche rien tout de suite (déclencheur coupé pour la personne, qui n'a plus Chain Maker : le tick le relit comme les autres) |
| 401 `bad_signature` | mode signé : signature, horodatage ou identifiant d'événement absent ou faux ; `X-Chapote-Event-Id` de plus de 100 caractères |
| 404 `hook_not_found` | webhook inconnu ou coupé, automatisation inactive ou dont le déclencheur n'est plus `chain.hook.received`, jeton absent ou faux : même corps |
| 409 `replayed` | `X-Chapote-Event-Id` déjà reçu pour ce webhook : rien n'est exécuté |
| 413 `body_too_large` | corps de plus de 64 Ko (`Content-Length`, puis taille lue) |
| 422 | `hook_body` (pas un objet JSON), `unknown_variable` (clé non déclarée), `variable_type` (type faux ; `number` : nombre JSON), `too_long` (texte de plus de 500 caractères), `url_https` (`url` qui n'est pas en `https://`, 2 000 caractères au plus), `signed_required` (mode jeton avec `video_url` ou automatisation qui publie) ; `path` : la clé |
| 429 `rate_limited` | plafond du webhook atteint : mode jeton 10 par minute et 500 par jour, mode signé 60 par minute et 5 000 par jour (appels authentifiés) |

Accepté : dans une seule transaction, émission de `chain.hook.received` (tiroir de l'automatisation, sujet
`chain_hook`, `data` = `{rule_id, hook_id, vars, at}`, dedup `hook:<id>:<identifiant d'événement ou tirage>`) et
réservation de l'exécution par `cm_chain_engine.admit` : filtre du déclencheur et garde-fous du tick (exécution
unique par (règle, `event:<id>`), `MAX_DEPTH`, `HOURLY_CAP`), que le tick saute ensuite. L'exécution est jouée en
tâche de fond (`cm_chain_engine.play`, session neuve) ; un processus arrêté avant la fin la laisse `running`, passée
`failed`, `internal` par le tick après `STALE`.

### Journal

`cm_chain_hook_calls` note chaque appel d'un webhook connu : instant, statut, taille du corps reçu, identifiant
d'événement (appels acceptés seulement), exécution, empreinte de l'IP (`auth_sessions.ip_hash`). Jamais le jeton, le
secret, la signature ni le corps. Au plus 60 appels refusés par minute et par webhook y sont notés. Le tick purge les
appels de plus de 30 jours (`HOOK_CALLS_KEPT`). Le journal d'accès d'uvicorn n'écrit pas les paramètres d'URL
(`?token=` compris).
