# Chain : publication par une automatisation et options des plateformes

Suite de [CM_CHAIN.md](CM_CHAIN.md) (« Briques des plateformes »). Code : `options_schema` de chaque adaptateur
(`api/src/cm/platforms/<plateforme>.py`, constructeurs dans `api/src/cm/platforms/options.py`), mise à
plat dans `api/src/services/bricks/_platform_made.py`, brique `content.post.publish` produite dans
`api/src/services/bricks/content.py`, paramètres communs et exécution dans `api/src/services/bricks/content_publish.py`
(§ 7).

## 1. Schéma d'une plateforme : `options_schema(kind)`

`PlatformAdapter.options_schema(kind) -> dict` décrit les options d'une cible (celles que lit `normalize_options`)
pour une nature :

- `{"type": "object", "properties": {…}, "required": […]}`, dans le sous-ensemble des paramètres de brique contrôlé
  par `cm_bricks_check` : `type`, `enum`, `minimum`, `maxLength`, `items`, `default`, `title` et `title_en` sur chaque
  option, `x-labels` et `x-labels_en` pour chaque `enum` ;
- seulement les options que la publication lit pour cette nature ;
- `x-show-if` entre options d'une même plateforme, noms non préfixés (TikTok : `{"mode": "direct"}`) ;
- nature hors de `kinds` : `ValueError` ;
- statique : ne dépend pas du compte.

Repli de `base.PlatformAdapter` (adaptateur sans schéma propre) : `{"type": "object", "properties": {}, "required": []}`.
La plateforme reste offerte par la brique, sans aucune option à plat : la publication prend ses textes communs.

`normalize_options` reste la seule validation : le schéma décrit, il ne remplace aucun contrôle.

### Exécution automatique : `unattended_options`

`PlatformAdapter.unattended_options` (`{clé: (valeurs permises, …)}`, repli : `{}`) restreint les valeurs d'une option
`enum` quand une automatisation publie sans personne devant l'écran. TikTok : `{"mode": ("draft",)}` (la publication
directe veut que le créateur choisisse la visibilité au moment de publier). La brique, `options_from_params` et
`content.post.add_platforms` (§ 6) le lisent : `options_schema` et `normalize_options` du Composer n'en tiennent pas
compte. Une restriction qui ne retient aucune valeur de l'`enum` lève `ValueError`.

## 2. Mise à plat dans `content.post.publish`

Pour chaque adaptateur de `platforms.ALL`, l'union des options de toutes ses natures (`options_schema(k)` pour chaque
`k` de `kinds`) est ajoutée aux paramètres de la brique :

- nom `<plateforme>_<clé>` (`tiktok_title`, `youtube_made_for_kids`) ;
- schéma de l'option tel quel, plus un `x-show-if` :
  - `{"platform": "<plateforme>"}` toujours ;
  - `"kind": [natures]` quand l'option n'existe pas pour toutes les natures de la plateforme ;
  - les conditions internes, préfixées : `facebook_title` →
    `{"platform": "facebook", "kind": ["video"], "facebook_format": ["auto", "video"]}` ; une condition qui vise un
    booléen mis en Non/Oui (ci-dessous) compare `"yes"` / `"no"`, pas `true` / `false` ;
- `unattended_options` appliqué : l'`enum` (et ses `x-labels`, `x-labels_en`) ne garde que les valeurs permises, le
  défaut passe à la première d'entre elles s'il n'en fait pas partie ; une option dont une condition interne ne peut
  plus être vraie disparaît, comme celles qui dépendent d'une option disparue. TikTok : `tiktok_mode` n'offre que
  `draft` (« Brouillon dans l'app TikTok »), défaut `draft`, et aucune option du mode direct n'est mise à plat ;
- une option booléenne requise sans défaut devient une liste `["no", "yes"]` (`x-labels` Non/Oui, `x-labels_en`
  No/Yes), requise, sans défaut : une case à cocher vaudrait « non » sans que personne l'ait choisi
  (`youtube_made_for_kids`) ;
- une option requise pour chaque nature où elle existe passe dans le `required` de la brique ;
- une option visée par une condition interne (option de pilotage : `facebook_format`) est requise aussi :
  `cm_chain_vars` compare la valeur posée, pas le défaut, et un bloc sans elle masquerait les options qu'elle commande.
  Une option restreinte par `unattended_options` est requise pour la même raison : absente, elle prendrait le défaut
  de l'adaptateur (TikTok : `direct`). L'éditeur pose les défauts à la création d'un bloc.

Ces options de pilotage, `tiktok_mode` réduit à une valeur, `platform`, `kind`, `source` et `when` sont des pilotes :
aucune variable ([CM_CHAIN.md](CM_CHAIN.md), « Variables »).

Un champ requis masqué par `x-show-if` n'est pas vérifié (`cm_chain_vars.check_params`) : `facebook_title` n'est lu
qu'avec `platform` = `facebook`, `kind` = `video` et `facebook_format` = `auto` ou `video`, et les options des autres
plateformes ne sont jamais vérifiées. Le formulaire commun retire les champs masqués avant l'envoi.

Formulaire commun (`shared/cm-core/apps/chain/rules/chain-form.ts`, site et app) :

- `"x-filter": "platform"` sur `account` : seuls les choix `<plateforme>:…` de la plateforme choisie sont proposés
  (tous tant qu'elle n'a pas de valeur ou vaut une variable) ; une valeur hors de cette liste est refusée ;
- `changeParam(schema, params, name, value)` à chaque saisie : la valeur saisie dans le voisin d'un `x-filter` retire
  le compte qui n'est pas de cette plateforme (dans une liste, ces comptes seuls), celle d'un champ porteur d'`x-kinds`
  retire `kind` s'il n'y figure pas (une variable ou un champ à compléter reste) ; puis chaque champ qui redevient
  visible sans valeur reprend son défaut, jusqu'aux champs que ce défaut montre à son tour. Repasser d'Instagram à
  TikTok puis à Instagram recoche `instagram_share_to_feed`.

### Unicité des noms

`platform_options` lève `ValueError` quand deux noms à plat sont identiques une fois les `_` retirés, entre deux
plateformes ou avec un nom réservé aux paramètres communs de la brique (`COMMON_PARAMS` : `platform`, `kind`,
`account`, `source`, `asset`, `post`, `media_url`, `title`, `caption`, `when`, `delay_minutes`, `scheduled_at`) : une
plateforme `you` avec l'option `tube_title` se lirait comme `youtube_title`. Une collision retire
`content.post.publish` du catalogue ; l'erreur est journalisée à chaque lecture du catalogue (`cm_bricks.catalog`), et
le test du registre réel (`test_real_registry_names_are_unique`) la bloque en CI.

### `options_from_params(platform, params) -> dict`

L'inverse de la mise à plat, pour la nature `params["kind"]` :

1. garde les `<platform>_<clé>` du schéma de la plateforme encore offerts après `unattended_options`, sans le préfixe,
   et ignore le reste (autres plateformes, autres natures) ;
2. rend `"yes"` / `"no"` en `True` / `False` ; une autre valeur devient `None`, que `normalize_options` refuse ;
3. une option restreinte montrée et absente prend son défaut permis ; montrée avec une valeur hors de la restriction,
   elle lève `ValueError` (un gabarit `{{…}}`, accepté à l'enregistrement, peut valoir n'importe quel texte une fois
   rendu) ; masquée, elle n'est pas contrôlée ;
4. ne garde que les options que leurs conditions internes montrent, avec le calcul de `check_params` (`_shown` de
   `cm_chain_vars`), sur les booléens du 2 : pas de `title` Facebook quand `format` vaut `reel`.

Plateforme inconnue ou nature hors de ses `kinds` : `ValueError`. Le résultat va à `normalize_options`.

## 3. Options par plateforme et nature

Requises en **gras** (défaut entre parenthèses).

| plateforme | natures | options |
|---|---|---|
| TikTok | video | **`mode`** (`direct`), `title` ; si `mode` = `direct` : **`privacy_level`** (sans défaut), `allow_comment`, `allow_duet`, `allow_stitch`, `brand_organic`, `brand_content`, `fallback_draft`, `is_aigc` (`false`), `cover_timestamp_ms` |
| YouTube | video | `title`, `description`, `tags`, `privacy_status` (`public`), **`made_for_kids`** (sans défaut), `category_id` (`22`), `default_language`, `synthetic_media` (`false`), `notify_subscribers` (`true`) |
| Instagram | video | `caption`, `share_to_feed` (`true`), `thumb_offset_ms`, `collaborators`, `trial` |
| Instagram | image, carousel | `caption`, `collaborators` |
| Instagram | story | aucune |
| Threads | video, image | `text`, `reply_control` (`everyone`), `topic_tag`, `alt_text`, `crossreshare_to_ig` (`false`) |
| Threads | text | `text`, `reply_control`, `topic_tag`, `link`, `crossreshare_to_ig` |
| Threads | carousel | `text`, `reply_control`, `topic_tag`, `crossreshare_to_ig` |
| Facebook | video | `description`, **`format`** (`auto`) ; si `format` = `auto` ou `video` : `title` |
| Facebook | image, carousel | `description` |
| Facebook | text | `description`, `link` |
| Facebook | story | aucune |

TikTok n'a ni visibilité par défaut ni case précochée (consignes de partage de contenu de TikTok). Dans
`content.post.publish`, TikTok n'offre que `mode` = `draft` et `title` (`unattended_options`), et YouTube
`made_for_kids` en Non/Oui.

Catégorie YouTube : défaut `"22"` (Personnes et blogs, celui de `normalize_options`) ; le Composer du site part de
`"10"` (Musique). Écart connu.

## 4. Contraintes propres au compte ou hors du schéma

Absentes du schéma, refusées à l'exécution par `normalize_options` ou `kind_refused` avec le message de l'adaptateur :

- TikTok : visibilités offertes par `creator_info` du compte ; mode `direct` ou `draft` selon les autorisations
  (`video.publish`, `video.upload`) ; légende comptée en UTF-16 ;
- Instagram : photos, carrousels, stories et Reels d'essai réservés à un compte connecté officiellement (pas la
  routine) ; ni Reel d'essai hors vidéo, ni collaborateurs sur une story ; 3 collaborateurs au plus ;
- YouTube : chaîne « domaine public seulement » (`rights_refused`) ; longueurs de description et de mots-clés en
  octets et en cumul ; code de catégorie et de langue ;
- Threads : longueur comptée par `threads_len`, sujet de 50 caractères sans « # » de tête, nombre de liens.

## 5. Contrôle propre à une brique : `validate`

`Brick.validate(params) -> (champ, message) | None`, fonction ordinaire facultative, pour une règle que le schéma ne
peut pas dire (cohérence entre deux paramètres, par exemple). `cm_chain.check_definition` l'appelle pour chaque bloc,
à chaque enregistrement d'une règle, après `check_params` et `bricks.chain.bad_param` (heures, webhooks), sur
les paramètres mis à la version de la brique. Un refus rend 422
`{"code": "invalid", "message": <message>, "path": "steps.N.params.<champ>"}` (même forme pour le déclencheur et les
conditions : `trigger.params.<champ>`, `conditions.N.params.<champ>`). Une brique sans `validate` ne change rien. Les
valeurs peuvent encore être des gabarits `{{…}}` ou des champs à compléter (`{"x-fill": true}`) : `validate` ne refuse
que ce qui est faux quelle que soit leur valeur à l'exécution.

## 6. Réglages repris par `content.post.add_platforms` : `reusable_options`

Chaque adaptateur déclare `reusable_options`, les clés de `normalize_options` que `content.post.add_platforms` reprend
de la dernière cible non annulée du même compte (vide par défaut : rien n'est repris). Ce sont des réglages, jamais les
textes, la miniature ni ce qui ne vaut que pour une publication :

| plateforme | `reusable_options` |
|---|---|
| TikTok | `mode` ; `privacy_level`, `allow_comment`, `allow_duet`, `allow_stitch`, `fallback_draft` repris seulement si `unattended_options` permet `mode` = `direct` (retirés tant qu'il le restreint à `draft`) |
| YouTube | `privacy_status`, `made_for_kids`, `category_id`, `default_language`, `notify_subscribers` |
| Instagram | `share_to_feed` |
| Threads | `reply_control`, `crossreshare_to_ig` |
| Facebook | `format` |

L'action publie sans personne devant l'écran : `unattended_reused(platform, kind, options)` (`_platform_made.py`)
ramène ces réglages à `unattended_options` avec la logique de la brique. Une option restreinte montrée, absente ou hors
de la restriction, prend sa valeur permise par défaut ; les options que la restriction rend impossibles, que leurs
conditions internes masquent ou que la nature de la publication n'a pas sont retirées (Instagram : `share_to_feed`
n'est pas repris pour une image ou une story, sans effet puisque `normalize_options` remet sa valeur). TikTok : la cible ajoutée est toujours un brouillon (`mode` = `draft`),
sans `privacy_level`, `allow_*` ni `fallback_draft`, même après une cible en publication directe ; un compte sans
`video.upload` est ignoré (`options_refused`). Nature de la publication hors des `kinds` de la plateforme : options de
toutes ses natures, la cible étant refusée ensuite par `add_targets`.

## 7. La brique `content.post.publish`

Une cible par bloc, sur un compte de la plateforme du bloc : dans une nouvelle publication créée par `cm_post_ready`
avec les règles de `POST /posts` (`source` = `asset` ou `text`), depuis l'adresse d'un fichier téléchargé en tâche de
fond (`source` = `url`, « Source `url` »), ou ajoutée à une publication existante par
`cm_posts.add_targets` avec celles de `POST /posts/{id}/targets` (`source` = `post`). Plusieurs plateformes : un bloc
par plateforme, le premier crée la publication, les suivants la complètent (`source` = `post`,
`post` = `{{steps.1.post.id}}`). Brique `publish`, version 1, coût `Cost({"ig_publish": 1, "youtube_upload": 1})`.

Exemple, le modèle `webhook.publish_from_url` (« Vidéo reçue par webhook → Instagram, TikTok, YouTube »,
`api/src/services/bricks/webhook.py`) : déclencheur `chain.hook.received` (`url_vars` `["video_url"]`, `text_vars`
`["title", "caption"]`), puis trois blocs, tous en `when` = `draft`, comptes à compléter :

| bloc | `platform`, `kind` | `source` | autres paramètres |
|---|---|---|---|
| 1 | `instagram`, `video` (Reel) | `url` | `media_url` `{{hook.video_url}}`, `title` `{{hook.title}}`, `caption` `{{hook.caption}}` |
| 2 | `tiktok`, `video` | `post` (`{{steps.1.post.id}}`) | `tiktok_mode` `draft` |
| 3 | `youtube`, `video` | `post` (`{{steps.1.post.id}}`) | `youtube_made_for_kids` à compléter |

La règle publie : son webhook n'accepte que le mode signé (docs/CM_CHAIN_HOOKS.md ; 422 `signed_required` en mode
jeton, à la création comme au changement de mode).

### Paramètres

Requis en **gras** (vérifiés seulement quand ils sont montrés).

| paramètre | valeur | montré si |
|---|---|---|
| **`platform`**, **`kind`** | plateforme du registre, nature qu'elle offre (`x-kinds`) | toujours |
| **`account`** | `<plateforme>:<id>` de la plateforme du bloc (source `accounts`, `"x-filter": "platform"`) ou variable `account` | toujours |
| **`source`** | `asset` (vidéo de la bibliothèque, défaut), `text`, `post` (publication existante), `url` (adresse d'un fichier) | toujours |
| **`asset`** | id d'une vidéo de la bibliothèque ou variable `file` (`"x-var": "file"`, `{{trigger.asset.id}}`) | `source` = `asset` |
| **`post`** | id d'une publication ou variable `post` (`"x-var": "post"`, `{{steps.1.post.id}}`, `{{trigger.post.id}}`) | `source` = `post` |
| **`media_url`** | adresse `https://` du fichier, 2 000 caractères au plus, ou variable (`{{hook.video_url}}`) | `source` = `url` |
| **`title`** | 200 caractères au plus | `source` = `asset`, `text` ou `url` |
| `caption` | 5 000 caractères au plus | `source` = `asset`, `text` ou `url` |
| **`when`** | `draft` (défaut), `next_slot`, `delay`, `at` | toujours |
| `delay_minutes` | 0 à 43 200 (30 jours), défaut 0 | `when` = `delay` |
| **`scheduled_at`** | date ISO (`format: date-time`) | `when` = `at` |
| `<plateforme>_<clé>` | options à plat (§ 2) | selon `platform`, `kind` et leurs conditions |

`validate` (§ 5) refuse à l'enregistrement, 422 `invalid` : un compte d'une autre plateforme que `platform` ou une
valeur qui n'est pas un compte (`path` `….params.account`), `source` = `text` avec `kind` autre que `text`
(`….params.kind`), `source` = `url` avec `kind` `text` ou `carousel` (`….params.kind`, « Une adresse de fichier se
publie en vidéo, en image ou en story. »). Une variable ou un champ à compléter n'y est pas contrôlé. Avec le jeton de service
(docs/CM_ROUTINES.md, « Automatisations (routine) »), mêmes refus ; `tiktok_mode` = `direct` : 422 `enum`.

Sorties : `post.id` (`post`), `post.ref` (`text`), `target.id` (`target`), `target.platform` (`platform`),
`target.account` (`account`), `target.scheduled_at` (`datetime`), `target.options` (`json`, options normalisées).
Un refus porte aussi `message`, le texte entier du service ou de l'adaptateur (journal seulement, pas une variable).

### Heure : `when`

- `draft` : publication en brouillon à valider (page Brouillons, cibles `DRAFT`), à l'heure du prochain créneau libre
  du compte (maintenant s'il n'y en a pas), pour que `content.post.schedule_draft` puisse la programmer à cette heure ;
- `next_slot` : `cm_posts.next_free_slot` du compte, à une heure au moins de ses cibles ni annulées ni retirées,
  brouillons compris ; aucun créneau : `skipped`, `no_free_slot` ;
- `delay` : maintenant + `delay_minutes` ;
- `at` : `scheduled_at` ; date illisible : `failed`, `invalid`.

L'heure passe ensuite par `check_schedule`, comme pour `POST /posts` : passée de plus d'une minute ou à plus de 6 mois,
`failed` avec son message. Une cible ajoutée (`source` = `post`) suit l'état de sa publication : en brouillon si elle
l'est, programmée sinon (à la fin de sa réception pour une publication en réception) ; `draft` sur une publication
qui n'est pas un brouillon (`draft_at` vide, quel que soit son statut, réception comprise) : `failed`, `not_draft`.

### Référence, reprise et anti-boucle

- `ref` de la publication créée : `chain/<règle>/<exécution>/<chemin>`, chemin = `RunContext.path` joint par « . »
  (`0`, `2.then.0`) ; sans règle, exécution ni chemin (appel direct), aucune.
- Étape rejouée (reprise, tick interrompu) : la référence déjà prise (409 `duplicate_ref` de `check_ref_free`) rend
  la publication existante, jamais une 2ᵉ, si elle est encore à la personne de la règle et garde une cible non
  annulée sur la plateforme du bloc, sur un compte qu'elle peut encore modifier : `ok`, mêmes sorties. Sans cible
  active sur la plateforme : `failed`, `no_target` ; autre personne ou compte en lecture seule : `skipped`,
  `access_removed`.
- `source` = `post` : la publication garde sa référence ; la cible ajoutée est notée dans les objets produits de
  l'exécution par `add_targets` (`on_added`), dans la transaction de l'ajout. Une étape rejouée ne reprend que la
  cible de sa plateforme et de son compte notée pour l'exécution et rendue par aucune étape de son journal, quelle
  que soit sa brique (`target.id`, `added[].target_id` de `content.post.add_platforms`) ; annulée entre temps :
  `failed`, `no_target`. Une cible ajoutée par une personne pendant l'exécution (attente de plusieurs jours) ou rendue
  par une autre étape n'est jamais reprise : `skipped`, `already_present`, rien n'est noté.
- La publication est verrouillée juste avant `add_targets` et relue : ce qui a changé depuis les contrôles est refusé
  comme dans « Raisons ».
- Les objets produits d'une publication créée (`post`, `target`) sont rendus tant qu'ils ne sont pas notés pour
  l'exécution, puis commités aussitôt par le moteur : une cible publiée par la règle R ne redéclenche pas R.

### Source `url`

Code : `api/src/services/bricks/content_publish_url.py`, aiguillé par `content.py` ; téléchargement :
`cm_post_download` (docs/CM_CHAIN_HOOKS.md §2, `safe_fetch.download`), publication en réception : `cm_post_receive`.

- Natures : vidéo (types `video/*`), image (`image/*`), story (les deux) ; `application/octet-stream` et
  `binary/octet-stream` acceptés pour chacune. Pas de texte ni de carrousel. Une page HTML (lien YouTube, page de
  partage) est refusée : `url_refused:content_type`.
- Premier passage, avant toute création : adresse jugée sans réseau (`safe_fetch.check_download_url`), puis la
  publication de l'étape retrouvée par sa référence (en réception : suivie ; déjà programmée : reprise comme une étape
  rejouée), puis compte, cible, heure et `cm_post_ready.plan` de la nature du bloc : stockage Chapote plein (message du
  service) ou nature refusée par l'adaptateur (story d'un compte en mode routine) arrêtent l'étape avant tout
  téléchargement.
- Puis publication en réception (`RECEIVING`, cibles en brouillon, `archive_state` `pending` pour une vidéo), ligne
  `cm_post_downloads` et départ du téléchargement en tâche de fond ; l'étape rend `waiting` (`until` dans 60 s,
  `post.id`, `post.ref`) avec `again` = `{post_id, started_at}`. Envois en cours au plafond de l'espace
  (`MAX_RECEIVING`, partagé avec le Composer, sans effet pour un admin de cm) : `waiting`, nouvel essai au tick suivant, puis `skipped`, `quota`
  après `DOWNLOAD_MAX_MIN` (15 min) ; limite par 24 h : `skipped`, `quota` ; dossier des médias plein : le message.
- Reprise, toutes les 60 s : fichier reçu, `cm_post_receive.finish` vérifie le fichier pour le compte et programme
  la cible (brouillon si `when` = `draft`) ; publication et cibles sont notées dans les objets produits dans la même
  transaction (anti-boucle), sorties habituelles. Fichier refusé par l'adaptateur : publication annulée comme par le
  Composer, `failed` avec le message. Plus aucune cible en brouillon (cible annulée pendant le téléchargement) :
  publication supprimée avec son fichier, `failed`, `removed`.
- Transfert en échec : publication supprimée avec ses cibles et son fichier, `failed` avec la raison de la ligne.
  Signe de vie (`heartbeat_at`) figé depuis 2 min : un seul nouveau départ (réservé par un `UPDATE` conditionnel :
  deux reprises simultanées ne relancent qu'une fois), seulement si le premier départ date de moins de
  `DOWNLOAD_MAX_MIN` - 2 min ; sinon, figé de nouveau, ou plus de `DOWNLOAD_MAX_MIN` + 2 min depuis le premier
  départ : publication supprimée, `failed`, `download_failed:timeout`.
- Publication annulée pendant l'attente (`DELETE /posts/{id}`, ménage des envois : les deux effacent son
  fichier) : `failed`, `removed`, sans attendre la fin du transfert ; l'étape ne la supprime pas, elle reste
  annulée. Publication supprimée : `failed`, `removed`.
- Exécution close pendant l'attente sans rappeler l'étape (règle désactivée ou arrêtée, accès retiré, exécution
  passée `failed`…) : en fin de tick Chain, après les reprises dues, toute publication en réception dont la ligne
  `cm_post_downloads` n'a plus d'exécution, ou une exécution ni `waiting` ni `running`, ou une exécution `waiting`
  sans reprise due (`resume_at` vide ou à venir) avec un signe de vie de plus de `DOWNLOAD_MAX_MIN` + 2 min, est
  supprimée avec ses cibles et son fichier (`cm_post_receive.drop_orphans`) : elle libère sa place de `MAX_RECEIVING`.
  Une reprise due ou en cours (`running`) garde sa publication quel que soit le signe de vie : après un arrêt du
  tick, l'étape prend encore le fichier reçu ou note sa vraie raison d'échec, sans verrou sur la publication
  jusqu'à la fin ; une exécution restée `running` passe `failed` au bout de l'heure du moteur, puis sa publication
  est prise par son statut. Si le transfert tourne encore quand sa publication est supprimée, il n'est pas arrêté :
  il va au bout de son budget puis efface son fichier. Une publication annulée n'est jamais supprimée par l'étape ni
  par ce ménage.
- Le second départ ne télécharge que pendant le temps que l'étape attend encore (`DOWNLOAD_MAX_MIN` + 2 min depuis le
  premier départ).
- Création, fin, suppression et nouveau départ passent par une session à part : leur commit ou leur annulation ne
  touche pas à la transaction du moteur.
- L'adresse est relue dans les paramètres rendus de l'étape à chaque reprise (`hook.*` relu de l'événement) : elle
  n'est gardée ni dans `again`, ni dans les sorties, ni dans `cm_post_downloads`, ni dans les journaux du serveur ;
  comme tout paramètre rendu, elle figure dans l'entrée de l'étape (CM_CHAIN.md, « Journal »).

### Raisons

| cas | statut | raison |
|---|---|---|
| compte retiré du tiroir ou du groupe, ou en lecture seule | `skipped` | `access_removed` |
| aucun créneau libre (`next_slot`) | `skipped` | `no_free_slot` |
| limite de publications du tiroir par 24 h (`CM_DAILY_POSTS`, HTTP 429) | `skipped` | `quota` |
| stockage Chapote plein ou plafond global atteint (HTTP 409 `storage_full`, 507 `storage_unavailable`) | `failed` | message du service |
| option hors d'`unattended_options` (définition en base avec `tiktok_mode` = `direct`) : rien n'est envoyé | `failed` | `options_refused` |
| cible active introuvable pour une étape rejouée | `failed` | `no_target` |
| `source` inconnue, compte illisible, date illisible, texte trop long, texte publié dans un autre format | `failed` | `invalid` (« Un texte se publie au format texte. » dans `message`) |
| `asset` vide | `failed` | `not_found` |
| `source` = `post` : `post` vide | `skipped` | `no_post` |
| `source` = `url` : adresse refusée avant ou pendant le téléchargement (`scheme`, `credentials`, `url`, `not_public`, `unresolvable`, `redirect`, `content_type`, `content_encoding`) : aucune publication laissée | `failed` | `url_refused:<raison>` |
| `source` = `url` : transfert en échec (`too_large` au-delà de `CM_MAX_UPLOAD_MB`, `timeout`, `unreachable`, `disk`, `http_<statut>`) : publication et fichier supprimés | `failed` | `download_failed:<raison>` |
| `source` = `url` : publication annulée (laissée annulée, pas supprimée) ou supprimée pendant le téléchargement | `failed` | `removed` |
| `source` = `url` : plus aucune cible en brouillon à la fin du téléchargement : publication et fichier supprimés | `failed` | `removed` |
| `source` = `url` : envois en cours au plafond pendant 15 min | `skipped` | `quota` |
| `source` = `post` : publication inconnue, d'un autre tiroir ou sans cible que la personne voit | `failed` | `not_found` |
| `source` = `post` : aucune cible sur un compte que la personne peut modifier | `skipped` | `access_removed` |
| `source` = `post` : plateforme déjà présente / retirée du planning par une personne | `skipped` | `already_present` (`target.id` de la cible présente) / `removed` |
| `source` = `post` : nature autre que celle de la publication | `failed` | `invalid` (« Choisissez le format de la publication à compléter. ») |
| `source` = `post` : `draft` sur une publication qui n'est pas un brouillon (programmée, ou en réception sans brouillon) | `failed` | `not_draft` (« Cette publication n'est pas un brouillon : choisissez quand publier sur cette plateforme. ») |
| `source` = `post` : publication annulée, à l'essai comme à l'exécution | `failed` | « Cette publication est annulée : recréez-la. » |
| autre refus du service ou de l'adaptateur : vidéo hors d'atteinte, nature refusée (« Une vidéo de la bibliothèque se publie en vidéo. », story d'un compte en mode routine), `normalize_options`, heure refusée, nombre de comptes atteint, `target_refusal` (TikTok sans `video.upload`) | `failed` | le message entier ; la publication d'une étape précédente reste |

La limite Instagram de 100 publications par 24 h et par compte est contrôlée à l'envoi de la cible par l'adaptateur,
pas par l'étape : l'étape réussit, la cible passe en échec avec le message de l'adaptateur.

### Essai sur 7 jours

`dry_run` fait les mêmes contrôles sans rien écrire (`cm_post_ready.verify` avec la nature du bloc, refus
d'`add_targets` pour `source` = `post`, adresse jugée sans résolution DNS ni téléchargement pour `source` = `url`) :
aucune publication ni cible. Ses sorties n'ont ni `post.id` ni `target.id`
pour une publication à créer, mais plateforme, compte, heure prévue et options normalisées, ou le refus. `source` =
`post` sans publication (créée par une étape précédente, que l'essai ne crée pas) : compte, options et heure seulement.
