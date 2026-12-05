# Chain : options de publication des plateformes

Suite de [CM_CHAIN.md](CM_CHAIN.md) (« Briques des plateformes »). Code : `options_schema` de chaque adaptateur
(`api/src/services/platforms/<plateforme>.py`, constructeurs dans `api/src/services/platforms/options.py`), mise à
plat dans `api/src/services/bricks/_platform_made.py`, brique `content.post.publish` dans
`api/src/services/bricks/content.py`.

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

Un champ requis masqué par `x-show-if` n'est pas vérifié (`cm_chain_vars.check_params`) : `facebook_title` n'est lu
qu'avec `platform` = `facebook`, `kind` = `video` et `facebook_format` = `auto` ou `video`, et les options des autres
plateformes ne sont jamais vérifiées. Le formulaire commun retire les champs masqués avant l'envoi.

### Unicité des noms

`platform_options` lève `ValueError` quand deux noms à plat sont identiques une fois les `_` retirés, entre deux
plateformes ou avec un nom réservé aux paramètres communs de la brique (`COMMON_PARAMS` : `platform`, `kind`,
`account`, `source`, `asset`, `post`, `media_url`, `title`, `caption`, `when`) : une plateforme `you` avec l'option
`tube_title` se lirait comme `youtube_title`. Une collision retire `content.post.publish` du catalogue ; l'erreur est
journalisée à chaque lecture du catalogue (`cm_bricks.catalog`), et le test du registre réel
(`test_real_registry_names_are_unique`) la bloque en CI.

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
