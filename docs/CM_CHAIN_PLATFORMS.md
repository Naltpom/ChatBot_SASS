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

## 2. Mise à plat dans `content.post.publish`

Pour chaque adaptateur de `platforms.ALL`, l'union des options de toutes ses natures (`options_schema(k)` pour chaque
`k` de `kinds`) est ajoutée aux paramètres de la brique :

- nom `<plateforme>_<clé>` (`tiktok_privacy_level`, `youtube_made_for_kids`) ;
- schéma de l'option tel quel, plus un `x-show-if` :
  - `{"platform": "<plateforme>"}` toujours ;
  - `"kind": [natures]` quand l'option n'existe pas pour toutes les natures de la plateforme ;
  - les conditions internes, préfixées : `tiktok_privacy_level` → `{"platform": "tiktok", "tiktok_mode": "direct"}`,
    `facebook_title` → `{"platform": "facebook", "kind": ["video"], "facebook_format": ["auto", "video"]}` ;
- une option requise pour chaque nature où elle existe passe dans le `required` de la brique ;
- une option visée par une condition interne (option de pilotage : `tiktok_mode`, `facebook_format`) est requise
  aussi : `cm_chain_vars` compare la valeur posée, pas le défaut, et un bloc sans elle masquerait les options qu'elle
  commande (une publication TikTok directe passerait sans visibilité). L'éditeur pose les défauts à la création d'un
  bloc.

Un champ requis masqué par `x-show-if` n'est pas vérifié (`cm_chain_vars.check_params`) : `tiktok_privacy_level` n'est
exigé qu'avec `platform` = `tiktok` et `tiktok_mode` = `direct`, et les options des autres plateformes ne sont jamais
vérifiées. Le formulaire commun retire les champs masqués avant l'envoi.

`options_from_params(platform, params) -> dict` fait l'inverse : il garde les `<platform>_<clé>` connus du schéma de la
plateforme pour la nature `params["kind"]`, sans le préfixe, et ignore le reste (autres plateformes, autres natures).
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

TikTok n'a ni visibilité par défaut ni case précochée (consignes de partage de contenu de TikTok).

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
