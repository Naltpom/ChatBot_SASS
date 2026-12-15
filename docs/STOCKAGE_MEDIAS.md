# Stockage des médias de cm

Les fichiers des publications de cm (vidéo, image, son, diapos d'un carrousel, couverture) sont rangés dans un
magasin de médias : un bucket privé OVH Object Storage en production, un dossier local en développement et en CI.
Code : `api/src/services/cm_media_store.py` (magasin, registre, journal), `api/src/cm/apps/content/posts/store.py`
(fichiers des publications : versement, retrait, conversion, lecture), `api/src/services/cm_media_quota.py`
(quota, rotation, plafond global, ménage), modèles `api/src/models/cm_media.py`.

Restent sur le volume `cm_media` (`CM_MEDIA_DIR`) : la zone de transit des envois, les épisodes de podcasts
(`podcasts/`), les pièces jointes des user stories, les avatars de groupes, les miniatures et aperçus, la zone des
comptes provisoires pendant le parcours d'inscription (versée dans le magasin à la finalisation).

## Fonctionnement

- **Envoi** : protocole inchangé pour le site, l'app, les routines et les automatisations (`POST /posts`, morceaux,
  `submit` ; carrousel, couverture). Le fichier est assemblé dans `CM_MEDIA_DIR`, contrôlé (taille réelle, type,
  ffprobe, conversion JPEG), puis versé dans le magasin ; la copie locale est effacée après le commit.
- **Liens d'envoi signés** (agent sans session, par le MCP de cm) : `POST /posts/{id}/upload-links` rend
  `part_size` (8 Mio), `part_count`, `parts_url` (`{index}` = numéro du morceau, à partir de 0) pendant la réception
  d'un fichier unique, `items` (un `parts_url` par élément) pour un carrousel en réception, `cover_url` tant que la
  publication n'est pas annulée, et `expires_at` (2 h). Chaque morceau part en `PUT` sur
  `/api/cm/uploads/{id}/main|item-<i>/parts/{n}?uid=…&exp=…&sig=…` (corps brut, par exemple
  `curl -X PUT --data-binary @morceau`), la couverture sur `/api/cm/uploads/{id}/cover?…` ; ensuite `POST
  /posts/{id}/submit` comme le site. Mêmes règles que les morceaux et la couverture du site : `200`
  `received_bytes`, taille fausse `400`, morceaux dans le désordre ou publication sortie de réception `409`,
  couverture JPEG ou PNG de 8 Mo au plus. Signature HMAC sur la personne, la publication, la cible (`main`,
  `item-<i>`, `cover`) et l'expiration, avec un préfixe distinct de celui des liens `/dl/` : signature fausse,
  expirée, d'une autre publication, d'une autre cible ou d'un lien `/dl/` → `403 upload_link_invalid` sans
  écriture. Liens délivrés et acceptés seulement si la personne peut utiliser le MCP de cm (compte actif, accès
  « MCP disponible » allumé, interrupteur global, ni liste d'attente ni maintenance) et modifier la publication :
  sinon `403` avec la raison (`inactive`, `mcp_off`…). Les liens ne sont pas liés à la connexion de l'assistant : une connexion
  révoquée laisse au plus 2 h aux liens déjà délivrés. Personne, expiration et signature sont des paramètres d'URL : les
  journaux d'accès d'uvicorn et du nginx de cm n'écrivent pas les paramètres. `GET /posts/{id}` rend
  `received_bytes` (octets reçus, tous éléments d'un carrousel confondus).
- **Import depuis une adresse** (`POST /posts` avec `media_url`, vidéo, image ou story ; pas de carrousel ; ni
  `video_size`, ni `items`, ni `asset_id`, ni `variant_of`, ni `archive`) : adresse jugée sans connexion (https://
  seulement, pas d'identifiants, pas d'IP privée ou réservée écrite dans l'adresse) → sinon `400
  url_refused:<raison>` et rien n'est créé. La publication est créée en réception (même limite de 3 envois
  simultanés, place réservée = plus gros fichier accepté) et la réponse rend `post_id` et `download`
  (`{state: "running", reason_code: null}`). cm télécharge le fichier en tâche de fond avec `safe_fetch` (IP
  publiques à la résolution, redirections refusées, types et taille bornés, 15 min au plus), le vérifie comme un
  fichier du Composer, le verse dans le magasin et programme les cibles. Tout échec annule la publication : cibles
  `FAILED` avec `fail_reason` = la raison (`url_refused:redirect`, `url_refused:content_type`,
  `url_refused:not_public`, `download_failed:too_large`, `download_failed:http_<code>`, `download_failed:timeout`…)
  ou le message du contrôle du fichier, aucun fichier gardé. `GET /posts/{id}` rend `download {state, reason_code}`
  (null pour un fichier envoyé). Ménage chaque minute (`cm_jobs.direct_downloads`) : un import dont la tâche s'est
  arrêtée (signe de vie figé depuis 2 min, ou départ il y a plus de 17 min) est annulé en
  `download_failed:timeout` ; un fichier reçu mais pas encore programmé l'est ; une fin qui lève une erreur imprévue
  est retentée chaque minute puis annulée en `download_failed:unreachable` passé `SETTLE_MAX` (environ 32 min). Le ménage des étapes Chain
  (`drop_orphans`) ne touche que les téléchargements d'origine `chain` (`cm_post_downloads.origin`). L'adresse
  n'est ni gardée ni journalisée.
- **Clé** : `media/<tiroir>/<publication>/<rôle>-<uuid>.<ext>` (tiroir `o<équipe>` ou `u<personne>`, rôle `main`,
  `item<n>` ou `cover`). En base, `media_path`, `cover_path` et `items[].path` valent `s3:<clé>` ; un chemin local
  reste lisible. Le bucket n'a pas de versions : un objet n'est jamais écrasé (HEAD avant l'envoi, uuid dans la clé).
- **Effacement** : la ligne du registre est marquée effacée et son événement écrit, puis la transaction est
  commitée ; l'objet ne quitte le bucket qu'ensuite. Une transaction annulée ne retire rien ; un effacement en échec
  laisse un objet sans ligne vivante, que le contrôle quotidien du bucket efface.
- **Lecture** : Instagram, Threads et Facebook reçoivent un lien présigné du bucket (2 h, type de contenu imposé) ;
  TikTok, YouTube, l'archivage Drive et les conversions travaillent sur une copie temporaire ; miniatures et aperçus
  lisent le lien présigné avec ffmpeg. Aucun lien présigné ni clé dans les journaux.
- **Lecture depuis le site et l'app** (`GET /posts/{id}/video`, `/items/{i}`, `/cover`, `/thumbnail`, session ou
  en-tête `Authorization`) : droits contrôlés par l'API, puis objet relayé en flux par l'API, sans redirection :
  la session et l'en-tête `Authorization` ne partent jamais vers le bucket, et le bucket n'a besoin d'aucune règle
  CORS. Le relais honore `Range` (une seule plage) : `206` avec `Content-Range`, `Content-Length` de la plage et
  `Accept-Ranges: bytes`, lecture partielle demandée au bucket ; début au-delà du fichier → `416` ; plage inversée
  (`bytes=500-100`) ignorée ; sans `Range`, `200` avec `Content-Length` et `Accept-Ranges: bytes`.
- **Lien de téléchargement signé** (`POST /posts/{id}/download-link` → `/dl/…`, signature HMAC dans l'adresse, sans
  en-tête d'authentification) : `302` vers un lien présigné de l'objet (2 h, type de contenu imposé,
  `Content-Disposition: attachment` avec le nom du fichier) ; le navigateur suit en téléchargement direct, sans
  CORS.
- Un fichier encore local (magasin `local`, ou publication d'avant la migration) est toujours servi par l'API.
- **Repli `CM_MEDIA_PROXY=1`** : si un service refuse le lien du bucket, l'API relaie aussi le contenu des liens
  signés `/api/cm/media/…`, `/api/cm/cover/…` et `/dl/…`, avec la même prise en charge de `Range`.
- **ffmpeg et lien présigné** : miniatures et aperçus passent le lien présigné à ffmpeg en argument de commande,
  pour qu'il ne lise que les octets utiles. Le lien est donc visible dans la liste des processus du conteneur de
  l'API pendant l'extraction : accepté, ce conteneur n'exécute que l'API et n'est ouvert à personne d'autre ; le
  lien ne donne accès qu'à cet objet, en lecture, pour 2 h.

| Variable | Rôle |
|---|---|
| `CM_MEDIA_STORE` | `local` (défaut : dossier `CM_MEDIA_DIR/objects`, aucune ligne de registre) ou `s3` (production) |
| `S3_ENDPOINT`, `S3_REGION`, `S3_BUCKET_MEDIA` | bucket privé des médias |
| `S3_MEDIA_ACCESS_KEY_ID`, `S3_MEDIA_SECRET_ACCESS_KEY` | clés de l'utilisateur du bucket (`.env` du serveur seulement, jamais en CI ni dans le dépôt) |
| `CM_MEDIA_PROXY` | repli : lecture relayée par l'API |
| `CM_MEDIA_GLOBAL_MAX_GB` | plafond de tout le magasin, garde-fou de coût (0 = sans plafond ; 100 conseillé au départ) |

Le quota des tiroirs n'est pas une variable d'environnement : il est en base (section suivante).

## Quota d'un tiroir

- **Quota par défaut** : `cm_media_settings.default_quota_bytes` (une seule ligne, 20 Go à la mise en place ; vide ou
  0 = sans limite).
- **Exception par personne** : `cm_media_user_quotas.quota_bytes` (plus ou moins que le défaut, 0 = sans limite) ;
  un tiroir d'équipe suit l'exception de son propriétaire.
- Relu en base à chaque contrôle : un changement s'applique sans redémarrage. Réglés par les routes
  d'administration (section « Administration »).
- Compté : les octets des objets encore présents du tiroir (`cm_media_objects`, `deleted_at` vide). Un membre d'un
  groupe partagé qui publie sur un compte du propriétaire remplit le tiroir du propriétaire.
- État du tiroir (`cm_media_storage`) : `ok`, `almost_full` (90 % du quota), `full` (quota atteint). À chaque
  passage de seuil, une fois : événement `storage.media.almost_full` ou `storage.media.full` (docs/CM_CHAIN.md),
  notification « Stockage Chapote presque plein » ou « Stockage Chapote plein » (type `storage`) à la personne qui
  détient le tiroir. Remis à zéro sous 90 %. L'événement `storage.media.full` porte aussi `rotation_after` (ISO, ou
  null) : début de la rotation passive d'un tiroir au-delà de son quota (section suivante).

## Dépôt et rotation

Avant de créer une publication (`POST /posts`, renvoi `PUT /posts/{id}/video`, Clip Maker, automatisations), avec
`CM_MEDIA_STORE=s3` :
1. plafond global : utilisé + fichier au-delà de `CM_MEDIA_GLOBAL_MAX_GB` → `507 {"code": "storage_unavailable"}`
   (« Capacité de stockage temporairement atteinte : réessayez plus tard. ») ; les publications déjà programmées
   partent ;
2. quota du tiroir, si le fichier ne tient pas :
   - le fichier dépasse à lui seul le quota entier → `409 storage_full`, `reason: "file_too_large"` (point 3) ;
   - dépôt d'une personne (session du site ou de l'app) dans le tiroir d'une autre, partagé avec elle → `409
     storage_full`, `reason: "owner_only"` (point 3) : aucune liste ni rotation, faire de la place revient au
     propriétaire ; un jeton de service n'est pas concerné ;
   - la rotation ne suffirait pas, même en retirant tout ce qui est éligible (somme calculée en une requête avant
     toute liste) → `409 storage_full`, `reason: "scheduled"` (point 3) ;
   - sinon plan de rotation (`cm_media_quota.rotation_plan` : les publications qu'elle retirerait, dans son ordre,
     jusqu'à la place), selon `confirm_rotation` (corps de `POST /posts` et de `PUT /posts/{id}/video`) :
     - champ absent (version plus ancienne du site ou de l'app), jeton de service (`Authorization: Bearer`,
       routines), automatisations et Clip Maker : rotation automatique, puis dépôt ;
     - `false` (premier envoi du site et de l'app à jour), ou `true` → rien n'est retiré, réponse
       `409 {"code": "rotation_required", "needed_bytes", "free_bytes", "freed_bytes", "candidates",
       "candidates_count", "candidate_ids", "message"}` ; `candidates` : les 20 premières publications du plan,
       `[{"post_id", "title", "kind", "size_bytes", "published_at"}]` (ISO ou null), dans l'ordre de la rotation ;
       `candidates_count` : nombre total de publications du plan (le client affiche « … et N autres » au-delà de la
       liste) ; `candidate_ids` : tous leurs identifiants ; `freed_bytes` : leur somme ;
     - liste d'identifiants (les `candidate_ids` renvoyés une fois l'accord donné) → rotation limitée à ces
       publications, puis dépôt. Si le plan du moment en sort (quota changé, publication relancée, fichier plus
       gros), nouveau `409 rotation_required` avec le plan à jour, rien n'est retiré ;
3. rien n'est retiré, `409 {"code": "storage_full", "reason", "needed_bytes", "free_bytes", "message"}` sans
   candidats (plus `quota_bytes` pour `file_too_large`) :
   - `reason: "file_too_large"` : message « Ce fichier fait X, plus que tout votre espace de stockage (Y) :
     réduisez-le ou demandez plus d'espace. » ;
   - `reason: "owner_only"` : message « Le stockage de ce tiroir est plein : seul son propriétaire peut libérer de la
     place, depuis la page Stockage de cm.chapote.fr. » ;
   - `reason: "scheduled"` : message « Quota de stockage atteint : ce qui reste est programmé, en cours, publié
     récemment ou encore relançable, rien ne peut être supprimé pour faire de la place. Supprimez des publications
     dont vous n'avez plus besoin, ou demandez plus d'espace. »

Le contrôle porte sur la taille annoncée, à la création (`POST /posts` avec `video_size`, ou renvoi), avant l'envoi
des morceaux : un refus arrive avant tout transfert. Le versement dans le magasin à la fin de l'envoi ne refait pas
le contrôle ; deux envois simultanés du même tiroir peuvent donc dépasser son quota de la taille d'un fichier,
jusqu'au dépôt suivant.

Rotation (seulement quand un quota existe) :
- éligible : publication dont toutes les cibles sont terminées, sans cible en échec depuis moins de 30 jours
  (relançable), publiée il y a plus de 72 h ; jamais un brouillon, une cible programmée ou en cours ;
- plus anciennes d'abord (dernière publication) ; chaque publication relue sous verrou ;
- retirés : fichier principal et diapos ; gardés : couverture, légende, chiffres, liens, planning ;
- la publication reçoit `media_removed_at` et `media_removed_reason = "rotation"`.

La rotation au dépôt est immédiate une fois confirmée (ou automatique, voir plus haut) : c'est la personne qui dépose qui la provoque. Un tiroir qui dépasse son quota
sans dépôt (quota baissé par l'administration) ne tourne au ménage horaire qu'après **30 jours** à l'état `full`
(`cm_media_storage.state_changed_at`) : le préavis est la notification « Stockage Chapote plein » ; pendant ce
temps, un dépôt qui ne trouve pas de place est refusé (`409 storage_full`). Chaque baisse effective de quota (quota
par défaut pour les tiroirs sans exception, exception d'une personne pour ses tiroirs, exception retirée vers un
défaut plus bas) reprend ce préavis à zéro pour les tiroirs déjà pleins qu'elle touche, et la notification « plein »
repart avec la nouvelle date ; une hausse ne change rien. Le résumé du stockage rendu au site et
à l'app (`GET /spaces` → `storage`, `GET /drive/storage`, `GET /drive/storages`) porte `rotation_after` : date ISO
du début de cette rotation (passage à `full` + 30 jours), null si le tiroir ne dépasse pas son quota ou n'en a pas.
`rotation_next` y est vide pour le tiroir d'une autre personne partagé avec moi.
Avant de baisser un quota, l'administration du site et de l'app en mesure l'effet
(`GET /api/cm/admin/storage/quota-impact`) et fait confirmer la baisse quand des tiroirs passeraient au-delà.

## Conservation choisie

- Chaque tiroir peut choisir une durée de conservation de ses médias : `cm_media_storage.retention_days`, 7, 30 ou
  90 jours, null (défaut) = jamais (gardés jusqu'à leur rotation). Elle s'applique que le tiroir ait un Drive ou non.
- `PUT /api/cm/storage/retention` (`?org_id=` de l'espace, comme `GET /drive/storage`), corps
  `{"retention_days": 7 | 30 | 90 | null}` (champ obligatoire ; autre valeur → 422) ; le propriétaire pour son
  tiroir, un administrateur pour celui d'une équipe ; 403 pour le tiroir d'une autre personne partagé avec moi. Rend
  le résumé du stockage, comme `GET /drive/storage`.
- Le résumé du stockage (`GET /spaces` → `storage`, `GET /drive/storage`, `GET /drive/storages`) porte
  `retention_days`.
- Au ménage horaire, les publications publiées (au moins une cible avec `published_at`) et éligibles à la rotation
  (mêmes garde-fous : toutes les cibles terminées, aucune cible en échec depuis moins de 30 jours, jamais un
  brouillon, une cible programmée ou en cours) dont la dernière publication (`published_at` le plus récent) date de
  plus de `retention_days` jours perdent leur fichier principal et leurs diapos, comme par la
  rotation : `media_removed_reason = "retention"`, lignes du registre `deleted_reason = "retention"`, événement
  `rotate` au journal.

## Conservation selon le Drive

- Tiroir **avec** un Drive relié : conservation inchangée, le média quitte le magasin une fois archivé dans le Drive
  et les cibles terminées (48 h après un échec, 7 jours au plus en attente d'archivage).
- Tiroir **sans** Drive : le magasin est la seule copie, gardée après la publication jusqu'à sa rotation.

## Journal `cm_media_events`

Ajout seul, écrit dans la même transaction que le registre (`store_file`, `delete_object`, `move_object`) : une
ligne par mouvement, octets signés (positif à l'ajout, négatif au retrait), type de média (`video`, `image`,
`audio`, `other`), source, personne à l'origine (vide pour une tâche de fond), horodatage UTC à la seconde.

| `kind` | quand |
|---|---|
| `upload` | fichier versé (Composer, URL, Clip Maker, bibliothèque, conversion, parcours) |
| `delete` | fichier retiré (fin de conservation, remplacement, annulation, refus) |
| `rotate` | rotation pour faire de la place, ou conservation choisie dépassée (`deleted_reason = "retention"`) |
| `orphan_cleanup` | ménage d'un objet dont la publication n'existe plus |
| `migrate` | fichier existant versé par le script de migration |
| `move` | compte déplacé vers un autre tiroir : un retrait dans l'ancien, un ajout dans le nouveau |

La somme du journal d'un tiroir, totaux par jour compris, égale les octets de son registre.

Conservation (politique de confidentialité : 24 mois en détail, puis des totaux par jour gardés 5 ans ; anonymisé
à la suppression du compte) : une ligne n'est modifiée que pour l'anonymiser. Une fois par jour, les lignes antérieures au jour de Paris d'il y a 24 mois (même jour, ou dernier jour du
mois s'il est plus court) sont résumées dans `cm_media_daily` puis supprimées
(`cm_media_quota.compact_journal`, repère `cm_media_settings.journal_compacted_at`) :

- une ligne par jour de Paris, tiroir (`organization_id` ou `owner_user_id`), personne à l'origine (`user_id`),
  type de média, `kind` et sens : `bytes` (somme signée ; ajouts et retraits sur des lignes séparées) et
  `events_count` (lignes résumées) ;
- par lots de 5 000 lignes, chaque lot dans une transaction (totaux ajoutés, lignes supprimées) ; un total déjà
  présent pour la même clé et le même sens est complété, jamais doublé ;
- les totaux de plus de 5 ans (même jour, 60 mois plus tôt) sont supprimés dans la même passe, leur somme reprise
  par tiroir dans un report (`kind = carry_over`, sans personne, type `other`, au premier jour gardé ; un report
  plus ancien y est repris aussi) : la somme d'un tiroir ne change pas ;
- les courbes et moyennes de l'administration lisent le journal et ces totaux : cumul et dépôts inchangés ; le
  report ne compte que dans l'espace occupé (jamais en ajout, retrait ni dépôt d'un jour).

Suppression d'un compte (`cm_media_store.forget_person`, dans la transaction de la purge,
`services/account_purge.py`) :

- `user_id` vidé partout dans le journal et les totaux ;
- son tiroir et ceux de ses équipes (supprimées avec lui) perdent `owner_user_id` et `organization_id` dans le
  registre, le journal et les totaux : ces lignes forment un tiroir anonyme (contrainte « au plus un des deux »
  sur ces trois tables) ; états et alertes de ces tiroirs (`cm_media_storage`) supprimés ;
- les objets restés au registre, sans publication, sont effacés par le ménage dans les 24 h ; la clé d'un objet
  effacé sans tiroir (elle contient l'identifiant du tiroir) devient `forgotten/<id>` ;
- un tiroir anonyme n'a ni quota, ni état, ni alerte, et ne compte que dans les chiffres globaux : courbes
  globales, espace total, moyenne mensuelle (les tiroirs anonymes y comptent pour une personne).

## Administration

Routes réservées aux admins de cm (même garde que `/api/cm/admin` : second facteur en production) :
`api/src/cm/apps/admin/storage/router.py`, règles dans `api/src/cm/apps/admin/storage/service.py`, types de réponse
`AdminStorage…` dans `shared/cm-core/socle/types.ts`. Octets partout.

| Route | Rôle |
|---|---|
| `GET /api/cm/admin/storage` | état global : `store` (`local` \| `s3`), `default_quota_bytes` (null = sans limite), `default_updated_at`, `default_updated_by`, `used_bytes` et `objects` (objets présents), `ceiling_bytes` et `percent` (plafond `CM_MEDIA_GLOBAL_MAX_GB`, null = sans plafond), `drawers_almost_full`, `drawers_full` (`cm_media_storage`), `exceptions` |
| `PUT /api/cm/admin/storage/default-quota {quota_bytes}` | quota par défaut ; null ou 0 = sans limite ; rend l'état global |
| `GET /api/cm/admin/storage/quota-impact?quota_bytes=[&user_id=]` | effet d'un quota avant de le poser (`quota_bytes` 0 = sans limite) : sans `user_id`, tiroirs qui suivent le quota par défaut (personnes sans exception, tiroirs anonymes exclus) ; avec, les tiroirs de cette personne. Rend `quota_bytes` (null = sans limite), `user_id`, `drawers` (tiroirs qui ont des objets), `drawers_over` (au-delà de ce quota), `bytes_over` (octets en trop, somme), `notice_days` (préavis avant la rotation passive, 30) ; 422 sans `quota_bytes` |
| `GET /api/cm/admin/storage/quotas[?q=&offset=]` | exceptions, 50 par page, triées par adresse, `q` cherche dans l'adresse et le nom : `{items, total, offset, limit}` ; chaque ligne : `user_id`, `email`, `name`, `quota_bytes`, `unlimited`, `note`, `used_bytes` (son tiroir), `set_by`, `updated_at` |
| `PUT /api/cm/admin/storage/quotas/{user_id} {quota_bytes, note}` | pose ou change l'exception (0 = sans limite ; note de 300 caractères au plus) ; 404 compte inconnu |
| `DELETE /api/cm/admin/storage/quotas/{user_id}` | retire l'exception : la personne revient au défaut ; 404 sans exception |
| `GET /api/cm/admin/storage/series[?days=\|start=&end=][&user_id=]` | journal par jour de Paris, 90 derniers jours par défaut (`days` 1 à 731, ou `start`/`end` en AAAA-MM-JJ ; fin dans le futur, début après la fin ou plus de 731 jours → 400) : `start_total_bytes` (espace occupé avant le premier jour), puis par jour `added_bytes`, `removed_bytes`, `net_bytes`, `total_bytes` (espace occupé en fin de jour) ; jours sans mouvement compris |
| `GET /api/cm/admin/storage/monthly[?months=&user_id=]` | dépôts (`upload` seulement : ni migration ni déplacement) par mois de Paris et par type de média, sur `months` mois (12 par défaut, 36 au plus, mois en cours compris) : `bytes`, `persons` (personnes qui ont déposé), `average_bytes` (par personne) |

- Personne (`user_id`) : ses tiroirs, le sien et ceux des équipes dont elle est propriétaire (comme le quota) ;
  les lignes anonymes n'entrent que dans les chiffres globaux.
- Agrégation en SQL sur `cm_media_events` et `cm_media_daily`, jours et mois de Paris (`date_trunc` sur l'heure de Paris) ; le cumul
  part de la somme du journal avant la période.
- cm n'a pas de journal d'administration : un changement de quota garde son auteur (`updated_by_id`, `set_by_id`)
  et passe dans le journal applicatif, identifiants seulement.

## Ménage (une fois par heure, `cm_jobs.housekeeping`)

- Objet dont la ligne n'a plus de publication depuis 24 h (publication supprimée) : effacé, ligne marquée
  `deleted_reason = "orphan"`, événement `orphan_cleanup` ; par lots de 200 commités l'un après l'autre jusqu'à
  épuisement, 5 minutes au plus par passage (la suite au passage suivant).
- Publication de plus de 12 mois (historique, `cm_jobs.cleanup`) : ses objets sont retirés (`deleted_reason =
  "history"`, événement `delete`) avant la suppression de sa ligne.
- Conservation choisie (section « Conservation choisie ») : par lots de 200 publications commitées l'une après
  l'autre, dans le même budget de 5 minutes par passage.
- Rotation des tiroirs au-delà de leur quota depuis plus de 30 jours à l'état `full`, puis état et alerte de chaque
  tiroir.
- Plafond global : e-mail aux admins de cm au passage à 80 %, puis à 100 % (une fois chacun, remis à zéro sous
  80 %).
- Une fois par jour : listage du bucket ; un objet de plus de 24 h sans ligne vivante au registre est effacé (pas
  de ligne, donc pas d'événement : journal applicatif seulement).
- Une fois par jour : journal de plus de 24 mois résumé par jour, totaux de plus de 5 ans repris dans le report
  (section « Journal `cm_media_events` »).

Le cycle de vie du bucket supprime les envois multipart inachevés au bout d'un jour.

## Bilan d'audience

`GET /api/cm/admin/analytics` contient `media_storage` `{used_bytes, objects, ceiling_bytes, percent}`
(docs/ANALYTICS.md).

## Migration des fichiers existants

Script `api/scripts/cm_media_to_s3.py`, sur le serveur, après le déploiement (`CM_MEDIA_STORE=s3`) :

```
docker compose -f docker-compose.prod.yml exec api python -m scripts.cm_media_to_s3 --dry-run
docker compose -f docker-compose.prod.yml exec api python -m scripts.cm_media_to_s3 --apply [--limit N]
docker compose -f docker-compose.prod.yml exec api python -m scripts.cm_media_to_s3 --delete-local
```

- Concerne le fichier principal, les diapos et la couverture des publications rangés à la racine de `CM_MEDIA_DIR` ;
  laisse les envois en cours et la zone des comptes provisoires.
- `--dry-run` compte sans rien écrire. `--apply` traite une publication à la fois, sous verrou de ligne
  (`FOR UPDATE SKIP LOCKED` : une publication en cours de publication ou de modification est reprise au passage
  suivant), verse ses fichiers (événement `migrate`) et écrit ses chemins `s3:` dans la même transaction ; un échec
  retire les objets déjà versés.
- Idempotent : relancer ne verse rien de plus et ne crée aucune ligne en double.
- `--delete-local` efface une copie locale seulement quand aucune publication ne la cite plus et que le HEAD de son
  objet rend la même taille ; la correspondance est gardée dans `CM_MEDIA_DIR/migration_s3/journal.jsonl`.
  Le nettoyage de `cm_jobs.cleanup` efface lui aussi, au bout d'une heure, les fichiers à la racine du volume
  qu'aucune publication ne cite : une copie versée (objet présent, chemin `s3:` commité) peut donc disparaître avant
  `--delete-local`.
- Sortie : un résumé chiffré (`posts`, `files`, `bytes`, `missing`, `skipped`, `failed`, `deleted`, `kept`) ;
  code de sortie 1 si une publication a échoué.
- Une publication programmée migrée part ensuite normalement, depuis le magasin.
