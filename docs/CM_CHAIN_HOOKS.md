# Chain : webhooks entrants, appels sortants et secrets du tiroir

Suite de [CM_CHAIN.md](CM_CHAIN.md) (registre des briques, moteur, API des automatisations). Code :
`api/src/cm/apps/chain/hooks/service.py` (webhooks entrants), `api/src/services/bricks/webhook.py` (appels sortants),
`api/src/cm/apps/chain/secrets.py` (secrets), routeur `api/src/cm/apps/chain/hooks/router.py`.

## 1. Webhooks entrants

Une automatisation dont le déclencheur est `chain.hook.received` peut avoir un webhook (un au plus) : une adresse
secrète qu'une autre application appelle en POST (bouton de Stream Deck, outil d'automatisation…). Code :
`api/src/cm/apps/chain/hooks/service.py`, routeur `api/src/cm/apps/chain/hooks/router.py` ; tables `cm_chain_hooks` et
`cm_chain_hook_calls`. Types : `shared/cm-core/apps/chain/rules/chain-hooks.ts` (`Hook`, `HookSecrets`, `HookCall`).

### Gestion

Mêmes gardes que les routes de l'automatisation ([CM_CHAIN.md](CM_CHAIN.md) §6 : `cm_launch.gate`, admin de CM et droit `app_chain`, tiroir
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
  `publish` n'accepte que `signed` : 422 `signed_required` à la création et au passage en `token`. Il en va de même
  d'une étape dont le coût compte `clip_job` (lancement d'un projet Clip Maker, appels de Claude payants).
- Création : 422 `hook_trigger` si le déclencheur n'est pas `chain.hook.received` ; 409 `hook_exists` s'il y a déjà
  un webhook.
- `ENCRYPTION_KEY` perdue : le secret est indéchiffrable, tout appel signé est refusé (401) ; régénérer.

### Réception `POST /api/cm/hooks/{public_id}`

Sans session ; POST seulement. Corps : objet JSON des variables déclarées par le déclencheur (`text_vars`,
`number_vars`, `url_vars`), 64 Ko au plus ; corps vide = `{}`.

- Mode jeton : `Authorization: Bearer <jeton>` ou `?token=<jeton>` (outil qui ne sait pas ajouter d'en-tête).
- Mode signé : `X-Chapote-Timestamp: <secondes>` à 300 s près, `X-Chapote-Signature: sha256=<HMAC-SHA256(secret,
  "<ts>." + corps)>` en hexadécimal, `X-Chapote-Event-Id` obligatoire (100 caractères au plus), comme l'appel sortant
  signé (CM_CHAIN.md §4). Comparaisons à temps constant.
- `X-Chapote-Event-Id` est aussi accepté en mode jeton : il sert alors d'anti-rejeu de la même façon.
- `X-Chapote-Chain-Depth` : profondeur de l'exécution (entier, ramené à `MAX_DEPTH` au plus ; absent ou invalide :
  0), soumise au garde-fou `depth_max` (CM_CHAIN.md §5).

| code | quand |
|---|---|
| 202 `{run_id}` | accepté ; `run_id` null si l'événement ne déclenche rien tout de suite (déclencheur coupé pour la personne, qui n'a plus Chain Maker : le tick le relit comme les autres) |
| 401 `bad_signature` | mode signé : signature, horodatage ou identifiant d'événement absent ou faux ; dans les deux modes : `X-Chapote-Event-Id` vide ou de plus de 100 caractères |
| 404 `hook_not_found` | webhook inconnu ou coupé, automatisation inactive ou dont le déclencheur n'est plus `chain.hook.received`, jeton absent ou faux : même corps |
| 409 `replayed` | `X-Chapote-Event-Id` déjà reçu pour ce webhook : rien n'est exécuté |
| 413 `body_too_large` | corps de plus de 64 Ko (`Content-Length`, puis taille lue) |
| 422 | `hook_body` (pas un objet JSON), `unknown_variable` (clé non déclarée), `variable_type` (type faux ; `number` : nombre JSON fini, entier de 2^53 au plus en valeur absolue), `too_long` (texte de plus de 500 caractères), `url_https` (`url` qui n'est pas en `https://`, 2 000 caractères au plus), `signed_required` (mode jeton avec `video_url` ou automatisation qui publie) ; `path` : la clé |
| 429 `rate_limited` | plafond du webhook atteint : mode jeton 10 par minute et 500 par jour, mode signé 60 par minute et 5 000 par jour (appels authentifiés) |

Accepté : dans une seule transaction, émission de `chain.hook.received` (tiroir de l'automatisation, sujet
`chain_hook`, `data` = `{rule_id, hook_id, vars, at}`, dedup `hook:<id>:<identifiant d'événement ou tirage>`) et
réservation de l'exécution par `cm_chain_engine.admit` : filtre du déclencheur et garde-fous du tick (exécution
unique par (règle, `event:<id>`), `MAX_DEPTH`, `HOURLY_CAP`), que le tick saute ensuite. L'exécution est jouée en
tâche de fond (`cm_chain_engine.play`, session neuve) avec une échéance déjà passée : sa première action à effet
`external` (appel d'URL, publication…) la met `waiting` et part au tick suivant, sous le budget du tick ; un processus
arrêté avant la fin la laisse `running`, passée `failed`, `internal` par le tick après `STALE`.

### Journal

`cm_chain_hook_calls` note chaque appel d'un webhook connu : instant, statut, taille du corps reçu, identifiant
d'événement (appels acceptés seulement), exécution, empreinte de l'IP (`auth_sessions.ip_hash`). Jamais le jeton, le
secret, la signature ni le corps. Au plus 60 appels refusés par minute et par webhook y sont notés. Le tick purge les
appels de plus de 30 jours (`HOOK_CALLS_KEPT`). Le journal d'accès d'uvicorn n'écrit pas les paramètres d'URL
(`?token=` compris).

## 2. Appels sortants

Action `webhook.url.call` (version 1, fournisseur `webhook`, effet `external`, coût `{"http_out": 1}`) : POST JSON
vers l'adresse d'une autre application, par `safe_fetch.signed_post` (CM_CHAIN.md §4).

| paramètre | |
|---|---|
| `url` | adresse `https://`, 2 000 caractères au plus, vérifiée après rendu ; gabarits `{{…}}` acceptés dans le chemin et la requête seulement : un gabarit dans le schéma, l'hôte ou le port est refusé à l'enregistrement (422 `type`) |
| `fields` | objet JSON (autre valeur : 422 `type`) ; ses textes, à toute profondeur, peuvent citer toute variable connue (sinon 422 `unknown_variable`) ; rendu puis sérialisé par `json.dumps` (guillemets et barres obliques échappés) |
| `sign_secret` | facultatif, nom d'un secret du tiroir (`x-source: chain.secrets`) : signature HMAC ; jamais de gabarit (422 `variable_type`) |
| `auth_secret` | facultatif, nom d'un secret du tiroir : `Authorization: Bearer <valeur>` ; jamais de gabarit (422 `variable_type`) |

Corps envoyé : `{"rule_id", "run_id", "delivery", "data": fields rendus}`, 64 Ko au plus. En-têtes : ceux de
`signed_post` (`X-Chapote-Timestamp`, `X-Chapote-Delivery`, `X-Chapote-Signature: sha256=HMAC-SHA256(secret,
"<ts>." + corps)` si `sign_secret`), `X-Chapote-Chain-Depth: <profondeur + 1>`, que le webhook entrant d'une autre
automatisation relit (§1), et `Authorization` si `auth_secret`.

Avant tout envoi, l'adresse est refusée si elle n'est pas en `https`, si son port n'est pas 443, si son chemin (décodé
et normalisé) est sous `/api/cm/hooks/`, quel que soit l'hôte, si elle porte un identifiant (`user:pass@`), ou si son
IP n'est pas publique (`localhost`, IP privée, de lien local comme `169.254.169.254`…). À chaque essai, le nom d'hôte
est résolu une fois et l'essai part sur l'IP validée (connexion épinglée, anti-rebinding).

Essais : 3 au plus en tout, chacun 8 s au plus de son début à la réponse, résolution DNS comprise. Sur réponse 5xx,
délai dépassé ou hôte injoignable, l'étape refait l'essai sur place après 1 s, puis 2 s, soit 27 s au plus pour les
trois essais (8 + 1 + 8 + 2 + 8). Un nouvel essai ne part sur place que si l'attente et un essai entier de 8 s tiennent
avant l'échéance du budget du tick : un tick ne dépasse ainsi son budget que d'un essai. Sinon l'étape passe `waiting`
et l'exécution reprend au plus tôt 1 s ou 2 s après (en pratique au tick suivant) en rejouant l'étape, qui continue ses
essais sur place si le budget le permet. Sans échéance (appel direct de la brique, hors tick), les trois essais se
font sur place. Pendant les essais sur place et leurs attentes, la transaction de l'exécution reste ouverte, 27 s au
plus.

Le journal garde une seule ligne pour l'étape ; `attempts` additionne les essais de chaque passage, faits sur place ou
à la reprise. Un passage compte au moins un essai : une reprise qui échoue avant tout envoi (adresse refusée, secret
retiré du tiroir) en ajoute un, et une brique qui lève une exception est journalisée avec un seul essai pour ce
passage, même après des essais sur place. `X-Chapote-Delivery` (uuid4) est tiré au premier essai et gardé dans l'état
de l'exécution : le même sur les trois essais, pour que le destinataire écarte un doublon. Une redirection (3xx) n'est
jamais suivie ni réessayée ; une réponse 4xx n'est pas réessayée. Comme toute action à effet `external`, une étape qui
commencerait après l'échéance du budget du tick attend le tick suivant (CM_CHAIN.md, « Attente et reprise ») ; dans
une boucle, les éléments restants partent à la reprise.

Sorties : `status` (entier, null sans réponse), `response` (début de la réponse lu en flux, borné ; les valeurs des
secrets envoyés, brutes ou échappées en JSON, remplacées par `***`, puis le texte coupé à 2 048 caractères),
`delivery`. Une réponse dont le corps est illisible (`Content-Encoding` autre que `gzip`, `x-gzip`, `deflate`,
`identity` ou `none`, plusieurs codages enchaînés, flux compressé corrompu) garde son statut, son corps est ignoré
(`response` vide) : elle se juge comme les autres (2xx `ok`, 5xx réessayée). Une réponse 2xx rend l'étape `ok`, sinon
`failed` avec la raison :

| raison | quand |
|---|---|
| `url_refused:not_https`, `:port`, `:hooks_path`, `:invalid` | adresse refusée avant la résolution (`invalid` : illisible, hors ASCII, plus de 2 000 caractères, avec identifiant) |
| `url_refused:private_ip`, `:unresolvable`, `:invalid` | à la résolution : IP non publique, nom d'hôte introuvable, nom refusé (étiquette vide ou de plus de 63 caractères) |
| `url_refused:redirect` | réponse 3xx (un seul envoi) |
| `http_failed:<statut>` | réponse 4xx, ou 5xx au dernier essai |
| `http_failed:timeout`, `:unreachable` | délai dépassé ou hôte injoignable au dernier essai |
| `http_failed:too_large` | corps de plus de 64 Ko : rien n'est envoyé |
| `http_failed:invalid_body` | données non sérialisables en JSON strict (`NaN`, infini) : rien n'est envoyé |
| `secret_missing:sign_secret`, `:auth_secret` | secret absent du tiroir ou indéchiffrable, ou secret d'accès qui ne tient pas dans un en-tête (hors ASCII imprimable) : rien n'est envoyé |

`dry_run` (essai sur 7 jours, CM_CHAIN.md §5) ne fait aucun appel réseau, ni envoi ni résolution DNS : il vérifie
l'adresse sans la résoudre (une IP écrite dans l'adresse est jugée) et la présence des secrets, et rend des sorties
nulles. Le journal de l'étape montre l'adresse et les données rendues ; les noms des paramètres `*_secret` y sont
masqués comme toute clé qui nomme un secret, et aucune valeur de secret n'y figure.

Modèle `webhook.notify_on_publish` (« Prévenir une autre application ») : quand une publication est en ligne
(`content.target.published`), envoyer titre, plateforme, compte et lien ; l'adresse est à compléter.

### Téléchargement d'un fichier distant : safe_fetch.download

`await safe_fetch.download(url, dest, max_bytes, accept, *, timeout=300, connect_timeout=10, read_timeout=30)` :

- refus avant toute connexion (`UrlRefused`) : schéma autre que `https://` (`scheme`), identifiant dans l'URL
  (`credentials`), URL sans hôte, port invalide ou port 0, nom d'hôte mal formé (étiquette vide ou de plus de 63
  caractères, nom de plus de 253), caractère de contrôle ou URL que httpx refuse (plus de 65 536 caractères) (`url`),
  `localhost`, IP littérale non publique, lien local, `169.254.169.254` et IPv4 non publique embarquée dans une IPv6
  (`not_public`, classe `NotPublic`) ; IPv4 écrite autrement qu'en quatre nombres décimaux (`127.1`, `2130706433`,
  `0x7f000001`) : `not_public` si l'adresse lue n'est pas publique, `url` sinon ; tout autre port est permis, comme pour `signed_post` ; un nom dont une adresse
  résolue n'est pas publique est refusé de même, avant la connexion, qui se fait ensuite sur l'IP validée (SNI et
  `Host` conservés) ; nom sans adresse : `HostNotFound` (`unresolvable`) ;
- `accept` : suite de types admis (une chaîne seule : `TypeError`), un élément qui finit par `/` est un préfixe
  (`"video/"`), sinon un type exact (`"application/pdf"`), comparé au `Content-Type` sans ses paramètres, casse
  indifférente ; type absent ou hors liste : `ResponseRefused` (`content_type`), avant toute écriture ;
- réponse 3xx : `RedirectRefused` (`redirect`), corps non lu ; statut autre que 200 : `HttpError` (`http_<code>`,
  `status`) ;
- `Content-Encoding` présent et autre que `identity` (`gzip`, `br`, enchaînés…) : `ResponseRefused`
  (`content_encoding`), avant toute écriture ; le corps est lu brut, sans décodage ;
- `Content-Length` au-delà de `max_bytes` : `ResponseRefused` (`too_large`) avant le corps ; corps qui dépasse
  `max_bytes` en flux : lecture arrêtée, même raison ;
- `timeout` borne tout le téléchargement, `connect_timeout` et `read_timeout` chaque connexion et chaque lecture :
  `FetchTimeout` (`timeout`) ; connexion, TLS ou protocole en échec : `Unreachable` (`unreachable`) ;
- écrit dans un fichier temporaire du dossier de `dest` (droits 0600), synchronisé sur le disque puis renommé
  atomiquement en `dest` au succès ; création, écriture ou renommage impossible (dossier absent, droits, disque plein) :
  `FetchError` (`disk`) ; en cas d'erreur ou d'annulation, aucun fichier temporaire ne reste et un `dest` existant
  est intact ;
- rend `Downloaded(size, content_type)`.

Toute `FetchError` porte `reason`, code court et stable (ci-dessus, `error` par défaut), et `retryable` : vrai pour
`timeout`, `unreachable`, `http_5xx`, `http_408`, `http_429`, `unresolvable` sur un échec DNS temporaire
(`EAI_AGAIN`) et `disk` sur un disque plein (`ENOSPC`), faux sinon.

`safe_fetch.check_download_url(url) -> str | None` : les refus d'avant connexion de `download` (`scheme`,
`credentials`, `url`, `not_public`) rendus comme raison, ou `None` ; une valeur qui n'est pas une chaîne rend `url`.
Aucune résolution DNS : un nom d'hôte accepté ici peut encore être refusé par `download` (adresse résolue non
publique : `not_public` ; nom sans adresse : `unresolvable`). Sert à juger une adresse au premier passage d'une étape
ou à l'essai sans réseau. Code des deux : `api/src/services/safe_fetch/`.

## 3. Secrets du tiroir

Valeurs que les étapes désignent par leur nom (`sign_secret`, `auth_secret`). Table `cm_chain_secrets` : nom unique
par tiroir, valeur chiffrée (`crypto.encrypt_secret`). La valeur n'est jamais rendue par l'API, ni écrite dans un
journal, une entrée d'étape ou un essai ; seule l'exécution d'une étape la déchiffre. Types :
`shared/cm-core/apps/chain/rules/chain-hooks.ts` (`ChainSecret`).

Mêmes gardes que les routes du catalogue (CM_CHAIN.md §6 : admin de CM et droit `app_chain`, tiroir entier de la
personne, écriture réservée au rôle admin) ; jamais avec le jeton de service : 403 `chain_forbidden`, y compris en
lecture. Un tiroir qui n'est pas celui de la personne : 403 `chain_forbidden` (ou 404 de `cm_tenant` pour un tiroir
qui ne lui est pas partagé).

| méthode et chemin | corps | réponse |
|---|---|---|
| `GET /chain/secrets` | — | `ChainSecret[]` : `{name, updated_at}`, par nom |
| `PUT /chain/secrets/{name}` | `{value}` | `ChainSecret` ; ajoute le secret ou remplace sa valeur |
| `DELETE /chain/secrets/{name}` | — | `{ok: true}` ; 404 `secret_not_found` s'il n'existe pas |

- `name` : `^[a-z][a-z0-9_]{0,39}$`, sinon 422 `secret_name`.
- `value` : blancs des bords retirés, puis 8 à 4 096 caractères ASCII imprimables (la valeur peut partir dans un
  en-tête HTTP), sinon 422 `secret_value`.
- 50 secrets au plus par tiroir : 422 `secrets_max` (compte fait sous un verrou du tiroir). Un même nom ajouté deux
  fois en même temps : la dernière valeur remplace l'autre.
- Source de choix `chain.secrets` : noms des secrets du tiroir.
- Un secret supprimé ou indéchiffrable (`ENCRYPTION_KEY` perdue) fait échouer l'étape qui le cite
  (`secret_missing:<paramètre>`) ; le remplacer par `PUT`.
