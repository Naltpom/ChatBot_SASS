# MCP utilisateur de cm (« Chapote CM »)

Serveur MCP distant qui donne à un assistant IA (Claude, Claude Code…) l'accès à Chapote CM **au nom de la personne
qui s'y connecte**, avec ses droits de l'app. Distinct de l'Assistant Chapote CM (`/api/cm/mcp`,
[CM_MCP.md](CM_MCP.md)), qui n'est pas touché.

**Statut : socle codé, coupé par défaut** : interrupteur global en base (`cm_mcp_settings`, sans ligne : coupé),
réglé par un admin de cm (voir « Interrupteur global »).

## Code

| Partie | Fichier |
|---|---|
| Serveur MCP (`/api/cm/user-mcp`), contrôles par appel, déclaration des outils, `my_access`, journal | `api/src/services/cm_user_mcp.py` |
| Outils d'écriture Content, Community | `api/src/services/cm_user_mcp_content.py`, `cm_user_mcp_community.py` |
| Outils d'envoi (fichier de l'assistant ou d'une adresse, couverture, validation) | `api/src/services/cm_user_mcp_media.py` |
| Serveur d'autorisation de l'app « cm », interrupteur global, contrôles de la personne, connexions, journal | `api/src/services/cm_ai_connections.py` |
| Pages de consentement, demande signée | `api/src/services/cm_user_mcp_consent.py` |
| Routes OAuth (découverte, inscription, autorisation, consentement, jetons, révocation) | `api/src/routers/cm_user_mcp_oauth.py` |
| Routes des connexions IA (Réglages → IA & MCP, onglet MCP) | `api/src/routers/cm_ai_connections.py` |
| Pont vers les routes de l'app | `api/src/services/cm_user_mcp_bridge.py` |
| Personne pontée et canal de la requête (`PRINCIPAL`, `CHANNEL`), sans dépendance | `api/src/core/request_context.py` |
| Personne pontée lue avant la session | `get_cm_user` de `api/src/services/cm_deps.py` |
| Tâches de fond hors du contexte ponté (`spawn_background`) | `api/src/services/background.py` |
| Outils en lecture, aides communes des outils | `api/src/services/cm_user_mcp_read_content.py`, `cm_user_mcp_read_community.py`, `cm_user_mcp_read.py` |
| Socle OAuth commun avec emails.chapote.fr | `api/src/services/mcp_oauth.py` ([EMAILS_MCP.md](EMAILS_MCP.md)) |
| Canal mcp des fonctionnalités, « MCP disponible » | `api/src/cm/core/features.py` |
| Contrôles du propriétaire d'un compte partagé au canal app | `api/src/services/cm_platform_access.py`, `cm_flags.py` |
| Textes anglais | `api/src/i18n/en_mcp.py` |
| Liste des outils de la page publique `/connecteur-mcp` (instantané du registre) | `shared/cm-core/apps/accueil/landing/mcp-tools.ts`, traductions `cm/src/lib/i18n/en/mcp-connector.ts` |
| « Publier depuis un agent » (réglages du site et de l'app, page publique) : textes, étapes, exemple à copier | `shared/cm-core/socle/mcp-access.ts` (`AGENT_PUBLISH`, `AGENT_PUBLISH_STEPS`, `agentPublishScript`), traductions `cm/src/lib/i18n/en/ai-connections.ts`, `mobile/src/lib/i18n/en/ai-connections.ts` |
| Relais | `cm/nginx.conf` |

## Adresses

| Public (cm.chapote.fr) | API |
|---|---|
| `POST|GET|DELETE /mcp` (`/mcp/` → 308 vers `/mcp`) | `/api/cm/user-mcp` |
| `/oauth/register`, `/oauth/authorize`, `/oauth/consent`, `/oauth/token`, `/oauth/revoke` | `/api/cm/user-mcp/oauth/…` |
| `/.well-known/oauth-protected-resource[/mcp]`, `/.well-known/oauth-authorization-server[/mcp]` | `/api/cm/user-mcp/.well-known/…` |

Le nginx de cm relaie ces chemins avec `X-Cm-Client-IP` signé par `X-Cm-Proxy-Key`, sans mise en mémoire tampon.
Les autres fichiers de `/.well-known/` (`assetlinks.json` de l'app Android) restent servis par le site.

Ajouter le connecteur : adresse `https://cm.chapote.fr/mcp` (claude.ai : connecteur personnalisé ; Claude Code :
`claude mcp add --transport http cm https://cm.chapote.fr/mcp`).

### Clients pris en charge

Adresses de retour acceptées avec les réglages par défaut (inscription dynamique : toutes les adresses envoyées par
un client doivent passer, une seule refusée bloque l'inscription) :

| client | adresses de retour |
|---|---|
| Claude (claude.ai, appli) | `https://claude.ai/…`, `https://claude.com/…` |
| Claude Code | boucle locale |
| ChatGPT | `https://chatgpt.com/connector_platform_oauth_redirect`, `https://chatgpt.com/connector/oauth/{id}` |
| Perplexity | `https://www.perplexity.ai/rest/connections/oauth_callback`, `https://enterprise.perplexity.ai/rest/connections/oauth_callback` |
| Mistral (Le Chat, Vibe) | `https://callback.mistral.ai/v1/integrations_auth/oauth2_callback` |
| VS Code | `https://vscode.dev/redirect`, `https://insiders.vscode.dev/redirect`, boucle locale (`http://127.0.0.1/`, `http://127.0.0.1:33418/`) |
| Cursor | `https://www.cursor.com/agents/mcp/oauth/callback`, `cursor://anysphere.cursor-mcp/oauth/callback`, boucle locale (`http://localhost:8787/callback`) |

Un autre client s'ajoute par `CM_USER_MCP_REDIRECT_HOSTS` (hôte https) ou `CM_USER_MCP_REDIRECT_URIS` (schéma privé).

## Flux OAuth 2.1

1. `POST /mcp` sans jeton (interrupteur global allumé) → 401 + `WWW-Authenticate: Bearer resource_metadata="https://cm.chapote.fr/.well-known/oauth-protected-resource"`.
2. Découverte : ressource `https://cm.chapote.fr/mcp`, serveur d'autorisation `https://cm.chapote.fr`, scopes
   `content:read content:write community:read community:write`, PKCE `S256` seulement.
3. Inscription dynamique (RFC 7591) : 1 à 10 `redirect_uris`, chacune en https sur un hôte de
   `CM_USER_MCP_REDIRECT_HOSTS` (hôte exact, sans sous-domaine), en schéma privé égale à une URI de
   `CM_USER_MCP_REDIRECT_URIS` (URI entière, RFC 8252 §7.1), ou en boucle locale `http://localhost|127.0.0.1|[::1]` sur
   n'importe quel port, en production aussi ; toute autre adresse → 400 `invalid_redirect_uri`. 10 inscriptions par
   heure et par IP. Un client sans jeton émis au
   bout de 24 h est supprimé à l'inscription suivante et au ménage horaire (`cm_jobs.housekeeping`).
4. `/oauth/authorize` : client et adresse de retour validés avant toute redirection ; en boucle locale, un port
   différent de celui inscrit est accepté (RFC 8252 §7.3). Puis la page de consentement (ci-dessous). Chaque retour
   vers le client (code ou erreur) porte `iss` = `https://cm.chapote.fr` (RFC 9207), annoncé par
   `authorization_response_iss_parameter_supported` dans les métadonnées.
5. `/oauth/token` : code (5 min, usage unique) + `code_verifier` → jeton d'accès (1 h, `ccm_at_…`) + jeton de
   rafraîchissement (30 j, `ccm_rt_…`, rotation à chaque usage). Code ou rafraîchissement rejoué : famille révoquée.
   Le `scope` rendu est celui choisi au consentement.
6. `/oauth/revoke` (RFC 7009), et révocation depuis Réglages → IA & MCP, onglet MCP.

20 connexions vivantes au plus par personne. Un jeton cm n'est accepté que par ce serveur ; un jeton d'emails ou de
l'Assistant y est refusé (401), et un jeton cm n'est pas le jeton de service des routes `/api/cm/*`.

## Consentement

Page HTML rendue par l'API, en français ou en anglais selon `Accept-Language` (`?lang=en|fr` l'emporte), sans script.

- **Sans session** : « Se connecter à Chapote CM » ouvre `/connexion?suite=/oauth/authorize?…` ; après la connexion,
  le site revient seul sur l'autorisation (navigation complète, `suite` limité aux chemins `/oauth/…`). « Continuer »
  recharge l'autorisation (connexion faite dans un autre onglet). Aucun code n'est émis.
- **Personne refusée** (compte désactivé, âge minimum, liste d'attente, maintenance hors staff, « MCP disponible »
  éteint) : page de refus explicite, 403, aucun code.
- **Sinon** : nom déclaré du client (« non vérifié »), hôte de retour (« une application de cet ordinateur » pour la
  boucle locale et un schéma privé), personne connectée, apps proposées = apps demandées par le client et ouvertes à la personne au canal
  mcp (`app_content`, `app_community`), niveau « Lecture seule » ou « Lecture et actions » (proposé si le client a
  demandé l'écriture). Aucune app ouverte : refus.
- Le formulaire repart vers `/oauth/consent` avec la demande signée (10 min, liée à la personne) ; l'en-tête `Origin`
  doit être celui de cm. La page pose `Referrer-Policy: same-origin` : avec `no-referrer`, le navigateur enverrait
  `Origin: null`, refusé. « Refuser » → retour avec `error=access_denied`. « Autoriser » → code, scope = apps cochées
  en lecture, plus l'écriture si choisie et demandée.
- Le retour vers le client est une page 200 (`meta refresh` + lien) : le nginx de cm pose `form-action 'self'`, que
  Chrome applique aussi à une redirection qui suit un formulaire.

## Interrupteur global

Table `cm_mcp_settings` (une ligne ; sans ligne : coupé), réglée par `PUT /api/cm/admin/mcp` (voir « API
d'administration »). Chaque worker la relit au plus toutes les 5 s (`GLOBAL_CACHE_SECONDS`) ; le worker qui traite le
`PUT` vide son cache aussitôt : l'effet gagne tous les workers en 5 s au plus.

Coupé (message « Le MCP de Chapote CM est temporairement coupé. », en anglais selon la langue de la requête) :

| Adresse | Réponse |
|---|---|
| `/mcp` avec un jeton valide | traité comme un refus du point 1 des contrôles : `initialize` et `tools/list` répondent, chaque appel d'outil rend le message (`isError`, code de journal `mcp_global_off`) |
| `/mcp` sans jeton ou jeton invalide | 503 + `Retry-After: 60`, corps JSON-RPC `{"jsonrpc": "2.0", "id": null, "error": {"code": -32000, "message": …}}` (pas de 401 : il lancerait l'OAuth) |
| `/oauth/register`, `/oauth/token` (code et rafraîchissement) | 503 `{"error": "temporarily_unavailable", "error_description": …}` + `Retry-After: 60` ; rien n'est révoqué |
| `/oauth/authorize`, `/oauth/consent` | page de refus 503, aucun code |
| `/oauth/revoke`, `/.well-known/oauth-*`, `/api/cm/ai-connections*` | servis comme d'habitude |

Jetons et connexions sont gardés : rallumé, tout refonctionne sans nouveau consentement (un jeton d'accès expiré
pendant la coupure se rafraîchit avec le jeton de rafraîchissement d'origine).

## Contrôles à chaque appel

À chaque requête sur `/mcp` : jeton de l'app cm valide, limite de 120 requêtes par minute par connexion (Redis,
partagée entre workers ; 60 par minute par IP sans jeton valide), puis l'état de la personne est relu :

1. interrupteur global allumé, compte actif, âge minimum (`cm_identity`), accès à cm (`cm_launch.access_for` : liste
   d'attente, maintenance hors staff), « MCP disponible » allumé ;
2. scope de la connexion : un outil de l'app `a` au niveau `n` exige `a:n` ;
3. `app_<a>` ouverte au canal mcp.

Un refus du point 1 rend un message clair à l'appel d'outil (résultat `isError`), sans révoquer la connexion : elle
refonctionne dès que la cause disparaît, sans nouveau consentement. Le rafraîchissement est refusé
(`access_denied`, ou 503 `temporarily_unavailable` pour l'interrupteur global) pendant ce temps, la famille de jetons
gardée. `tools/list` ne montre que les outils couverts par le
consentement et dont l'app est ouverte au canal mcp ; les fonctionnalités fines (natures, réseaux, `flags`) sont
vérifiées par les routes de l'app à l'appel.

Serveur sans état (`stateless`, réponses JSON) : aucune session MCP, aucun `Mcp-Session-Id` ; n'importe quel worker
sert n'importe quelle requête.

Langue des messages : langue du profil cm (`fr`, `en`), sinon la première de `Accept-Language` de la requête MCP,
sinon français ; transmise aux routes pontées par `X-Chapote-Lang`.

## Canal mcp et pont

Les outils appellent les routes existantes de l'API en mémoire (`cm_user_mcp_bridge`), au nom de la personne, comme
sa session : mêmes contrôles, mêmes erreurs. Corps JSON, ou brut avec son type (`content`, `content_type` : une image
pour `PUT /posts/{id}/cover`). Pendant l'appel, `cm_features.has` lit le canal **mcp** : une
fonctionnalité n'y est jamais plus ouverte que dans l'app (`decide_mcp`). Les contrôles faits sur le **propriétaire**
d'un compte partagé (`cm_platform_access.owner_allowed`, `owner_refusal`) restent au canal app : un appel du MCP suit
la personne qui appelle, jamais les réglages MCP du propriétaire.

Deux sortes de tâches lancées par une route pontée :

- `spawn_background` (`services/background.py`) : la tâche tourne hors de l'appel, au canal app et sans personne
  pontée ;
- tâches de réponse de Starlette (`BackgroundTasks`) : elles tournent dans l'appel ponté, donc attendues par l'outil,
  au nom de la personne et au canal mcp. Une route appelable par le pont n'y met rien qui doive tourner pour le
  serveur : la miniature d'une publication (`_preview_later` de `cm/apps/content/posts/access.py`) passe par `spawn_background` quand
  une personne pontée est posée.

## Journal

Chaque appel d'outil écrit une ligne dans `mcp_audit_log` (`app = "cm"`) : client, personne, outil, statut (`ok`,
`error`, `denied`), code d'erreur (`mcp_off`, `waitlist`, `scope`, `app_off`, code de la route…), durée, nombre
d'éléments, objet écrit (`object_ref`, `post:123`). Jamais d'argument, de texte ni de contenu. Le consentement
(`oauth.consent`) et les révocations (`oauth.revoke`, `oauth.revoke_connection`, `oauth.revoke_all`) y sont aussi.

## Outils

### Déclarer un outil

Un module par groupe (`api/src/services/cm_user_mcp_<groupe>.py`), ajouté à `TOOL_MODULES` de
`api/src/services/cm_user_mcp.py` :

```python
from typing import Annotated

from pydantic import Field

from src.services.cm_user_mcp import bridge, note, tool


@tool(app="content", level="write", destructive=True, description="Annule une publication programmée sur un réseau.")
async def content_cancel_target(target_id: Annotated[int, Field(ge=1, description="Cible (planning).")]) -> dict:
    r = await bridge("POST", f"/api/cm/targets/{target_id}/cancel", allow=[("POST", "/api/cm/targets/{id}/cancel")])
    note(f"target:{target_id}")
    return r.data
```

- `app` : `content`, `community`, ou `None` (outil commun) ; `level` : `read` (annotation `readOnlyHint`) ou
  `write` ; `destructive` (annuler, retirer, supprimer), `idempotent` (par défaut vrai en lecture), `open_world`.
- Le schéma vient de la signature : jamais de champ `user_id`, `org_id`, `owner`, `space` ; le tiroir se déduit de
  l'objet visé par la route.
- `bridge(method, path, allow=…)` : la route doit figurer dans la liste blanche de l'outil ; erreur de la route →
  message de l'outil. `caller()` : personne, consentement (`grants()`), langue. `note("<type>:<id>")` : objet écrit.
- Nom de l'outil : 40 caractères au plus, préfixé `content_` ou `community_`.
- Page publique : chaque outil a sa ligne dans l'instantané `shared/cm-core/apps/accueil/landing/mcp-tools.ts` (nom, app, niveau, libellé
  court en français), puis `node shared/sync.mjs`, et la traduction du libellé dans
  `cm/src/lib/i18n/en/mcp-connector.ts`. `api/tests/test_cm_user_mcp_tools_list.py` compare l'instantané au registre et
  échoue sur un outil absent, disparu ou d'une autre app ou d'un autre niveau (la CI lance pytest aussi quand seul
  l'instantané change).

### `my_access`

Commun, toujours listé. Rend `user {name}`, `apps {content|community: read|write}` (consentement),
`apps_open` (apps confiées ouvertes au canal mcp) et `closed_features [{key, label, closed_in: app|mcp}]`
(fonctionnalités des apps confiées fermées pour le MCP, et où elles le sont).

### Outils en lecture

Code : `api/src/services/cm_user_mcp_read_content.py`, `api/src/services/cm_user_mcp_read_community.py`, aides
communes dans `api/src/services/cm_user_mcp_read.py`. Annotations `readOnlyHint=true`, `idempotentHint=true`.

Chaque outil appelle la route de l'app par le pont et rend les mêmes éléments que l'app pour la même personne et les
mêmes filtres, réduits aux champs utiles. Un compte se désigne par `account` = « plateforme:id » (`instagram:12`),
tel que rendu par `content_list_accounts`. Aucun outil ne prend d'identifiant d'espace :

- routes à vue combinée : `scope` de l'app posé par l'outil, `all` (tous mes tiroirs), `group:<group_id>`,
  `acc:<account>` ;
- routes rangées par tiroir (bibliothèque, étiquettes, mots-clés) : l'outil parcourt mes tiroirs (`GET /spaces`, le
  mien d'abord) et marque chaque élément de `owner` (nom du propriétaire du tiroir) et `mine` ;
- objet sans tiroir connu (vidéo de la bibliothèque, commentaire) : premier tiroir où la route le trouve ;
- compte à messages privés : son tiroir est lu dans `GET /accounts?scope=acc:<account>`.

Listes : textes longs (légendes) coupés à 500 caractères (le détail d'un objet les rend en entier). Pages :
`next_cursor` à repasser en `cursor` ; pour une route rangée par tiroir, le curseur porte le rang du tiroir et celui
de la route.

| Outil | Paramètres | Rend | Route |
|---|---|---|---|
| `content_list_accounts` | `q`, `account`, `group_id`, `days` (1-90, 7), `include_disconnected` | `accounts [{account, platform, id, name, slug, status, role (viewer\|editor\|admin), owner, mine, can_publish, can_post, blocked_reason, groups, stats}]` | `GET /accounts?scope=` |
| `content_list_groups` | | `groups [{id, name, description, owner, mine, my_role, accounts, disconnected_accounts}]` | `GET /groups?scope=all` |
| `content_calendar` | `start`, `end`, `q`, `account`, `group_id`, `limit` (1-500, 200) | `items` (vidéos relevées `kind=video`, cibles programmées `kind=target`), `truncated`, `days` | `GET /calendar?scope=` |
| `content_list_posts` | `start`, `end`, `q`, `status` (upcoming\|published\|failed\|inbox\|action), `ref`, `order`, `account`, `group_id`, `limit` (1-100, 50), `cursor` | `posts [{id, ref, title, caption, kind, status, targets […]}]`, `next_cursor` | `GET /posts?scope=` |
| `content_get_post` | `post_id` | publication entière, options de chaque cible, `hidden_targets`, `video_size`, `received_bytes` (envoi en cours), `download {state, reason_code}` (fichier pris à une adresse, sinon `null`) | `GET /posts/{id}` |
| `content_list_drafts` | `account`, `group_id`, `limit` (1-100, 50) | `drafts […]` | `GET /drafts?scope=` |
| `content_list_assets` | `q`, `state` (all\|new\|used), `sort`, `order`, `source_id`, `folder`, `limit` (1-100, 40), `cursor` | `assets [{id, source_id, source_name, name, title, caption, folder, duration_sec, scheduled, published, owner, mine…}]`, `next_cursor` | `GET /assets?org_id=` par tiroir |
| `content_get_asset` | `asset_id` | vidéo de la bibliothèque entière | `GET /assets/{id}?org_id=` (premier tiroir trouvé) |
| `content_stats` | `days` (7-365, 30), `q`, `sort`, `order`, `account`, `group_id` | `totals`, `platforms`, `accounts`, `groups` | `GET /stats?scope=` |
| `content_overview` | `days` (7-365, 30), `account`, `group_id` | `totals`, `series`, `accounts`, `top_videos` | `GET /overview?scope=` |
| `content_list_videos` | `platform`, `sort`, `order`, `q`, `days`, `account`, `group_id`, `limit` (1-100, 50), `cursor` | `videos [{id, account, title, url, published_at, views, likes…, ref}]`, `next_cursor` | `GET /videos?scope=` |
| `content_video_sheet` | `video_id` | même vidéo sur chaque plateforme, `totals`, `caption`, `asset` | `GET /videos/{id}/sheet?scope=all` |
| `content_post_kinds` | | `kinds {nature: [réseaux]}`, `platforms {réseau: ouvert}`, `manual_platforms`, `limits` | `GET /config`, filtré au canal mcp |
| `community_list_accounts` | `group_id` | `accounts [{account, name, new, read, reply, hide, private_reply, notice…}]` | `GET /inbox/accounts?scope=` |
| `community_list_comments` | `status` (todo\|new\|replied\|hidden\|ignored\|contacted\|all), `q`, `sort`, `order`, `account`, `group_id`, `video_id`, `flags`, `no_flags`, `unclassified`, `unconfirmed`, `limit` (1-100, 30), `cursor` | `comments [{id, account, author, text, status, reply_text, flags, reply_mode, agent, keyword, video_refs…}]`, `next_cursor` | `GET /inbox/comments?scope=` |
| `community_comment_thread` | `comment_id` | `comments` (départ puis réponses) | `GET /inbox/comments/{id}/thread?org_id=` (premier tiroir trouvé) |
| `community_list_conversations` | `account` (`instagram:id` ou `facebook:id`) | `conversations [{id, with, with_id, updated_at, last, last_from_me}]` | `GET /inbox/conversations` |
| `community_get_conversation` | `account`, `conversation_id` | `messages`, `can_write`, `seen_at` | `GET /inbox/conversations/{id}` |
| `community_list_flags` | `account`, `status` (active\|proposed\|archived\|all) | `flags [{key, label, kind, reply_mode, accounts, groups, status, system, owner, mine…}]` (étiquettes système une fois) | `GET /flags?org_id=` par tiroir |
| `community_list_keyword_rules` | | `rules […, triggers, owner, mine]`, `targets [{accounts, groups, platforms {plateforme: {triggers, replies}}, owner, mine}]` (comptes et groupes qu'une règle peut viser, déclencheurs et canaux de chaque plateforme) | `GET /inbox/keyword-rules?org_id=` et `GET /inbox/keyword-targets?org_id=` par tiroir |

Toutes les routes sont sous `/api/cm/`. `content_post_kinds` retire les natures (`kind_*`) et les réseaux
(`platform_*`) fermés à la personne au canal mcp, et une nature qui n'a plus de réseau : `GET /config` les calcule au
canal app. Un tiroir qui refuse une route rangée par tiroir (étiquettes fermées pour son propriétaire) est passé ; si
tous refusent, l'erreur de l'app.

### Outils Content

Code : `api/src/services/cm_user_mcp_content.py`. Outils d'écriture (`content:write`), sauf
`content_list_proposals` (lecture). Chaque outil appelle la route du bouton de l'app par le pont : mêmes contrôles et
mêmes messages que l'app pour la même personne (rôle sur le compte, nature et réseau ouverts au canal mcp, quotas,
heure, droits). Annotations : `readOnlyHint=false` ; `destructiveHint=true` pour annuler, retirer, supprimer et écarter
un brouillon proposé ; `openWorldHint=true` quand l'action peut faire partir une publication. Le journal note l'objet
écrit (`post:<id>`, `target:<id>`, `proposal:<id>`, `asset:<id>`).

Aucun outil ne prend d'identifiant d'espace. Le tiroir vient des comptes visés (`GET /accounts?scope=all` : tous dans le
même tiroir, sinon refus « même propriétaire »), de la publication ou de la cible (déduit par la route), du brouillon
proposé (`GET /proposals/{id}`) ou de la vidéo de la bibliothèque (premier tiroir qui l'a). Un invité « Peut publier »
programme sur les comptes partagés avec lui, même si leur propriétaire n'a pas le MCP ; « Lecture seule » reçoit le
refus de l'app. `content_create_post` crée un texte ou une vidéo de la bibliothèque (`asset_id`) ; une publication
avec un fichier (vidéo, image, story, carrousel) passe par les outils d'envoi ci-dessous ; le son (podcast) reste à
l'app.

| Outil | Paramètres | Rend | Route |
|---|---|---|---|
| `content_create_post` | `title`, `targets [{account, scheduled_at, options}]` (1-20), `caption`, `asset_id`, `kind` (video\|text\|poll\|long_text\|thread ; absent : vidéo avec `asset_id`, sinon texte), `poll_choices`, `long_text`, `thread` (Threads), `draft`, `rights`, `rights_note`, `references` | `post_id`, `post` | `POST /posts` (publication prête : ni envoi ni `submit`, comme le site pour un texte ou une vidéo de la bibliothèque) |
| `content_update_target` | `target_id`, `scheduled_at`, `text`, `options` | cible | `PATCH /targets/{id}` ; `text` part sous la clé du réseau (`editKey` du site : `caption` Instagram, `text` Threads, `description` Facebook, `title` TikTok, YouTube et podcast), lue par un `PATCH` vide préalable |
| `content_publish_now` | `target_id` | cible | `POST /targets/{id}/publish-now` |
| `content_cancel_target` | `target_id` | cible | `POST /targets/{id}/cancel` (définitif pour les routines, comme une personne) |
| `content_retry_target` | `target_id`, `scheduled_at` | cible | `POST /targets/{id}/retry` |
| `content_remove_published` | `target_id` | `platform` | `DELETE /targets/{id}/published` (reste en ligne sur le réseau) |
| `content_hold_post` | `post_id`, `only_targets` | publication | `POST /posts/{id}/hold` |
| `content_schedule_post` | `post_id`, `scheduled_at`, `now` | publication | `POST /posts/{id}/schedule` |
| `content_add_targets` | `post_id`, `targets [{account, scheduled_at, options}]` | `added`, `skipped`, `post` | `POST /posts/{id}/targets` |
| `content_update_post` | `post_id`, `rights`, `rights_note`, `references` | publication | `PATCH /posts/{id}` |
| `content_delete_post` | `post_id`, `only_targets` | `ok`, `deleted` | `DELETE /posts/{id}` |
| `content_list_proposals` | `limit` (1-100, 30), `cursor` | `proposals [{id, title, caption, scheduled_at, accounts, asset, options, owner, mine…}]`, `next_cursor` | `GET /proposals?org_id=` par tiroir |
| `content_launch_proposal` | `proposal_id`, `scheduled_at`, `options {account: {…}}` | `post_id`, `post` | `GET /proposals/{id}` puis `POST /posts` avec la vidéo, le texte, les comptes, l'heure et les réglages du brouillon |
| `content_dismiss_proposal` | `proposal_id` | `ok` | `GET /proposals/{id}` puis `POST /proposals/{id}/dismiss?org_id=` |
| `content_update_asset` | `asset_id`, `title`, `caption` | vidéo de la bibliothèque | `PATCH /assets/{id}?org_id=` (premier tiroir qui l'a) |

`content_launch_proposal` fait ce que fait « Valider » dans l'app (composeur pré-rempli puis `POST /posts`) : le
brouillon passe « utilisé » au passage suivant de la bibliothèque. `POST /proposals/{id}/launch` n'est pas appelé : il
exige la signature du lien donné par l'Assistant Chapote CM. Une tâche de fond lancée par l'action (envoi d'une cible
due) voit le canal app et aucune personne pontée.

### Outils d'envoi

Code : `api/src/services/cm_user_mcp_media.py`. Outils d'écriture Content (`content:write`) : absents de `tools/list`
avec un consentement en lecture seule. Comme les autres outils Content, ils appellent les routes de l'app par le pont
(nature `kind_*` et réseau `platform_*` fermés au canal mcp refusés par la route) ; tiroir déduit des comptes visés.
Deux façons d'apporter le fichier :

- **Fichier envoyé par l'assistant** (agent avec un shell) : `content_create_media_post` avec `file {name, size}`
  (vidéo, image, story) ou `items [{name, size}]` (carrousel, 2 à 20 éléments dans l'ordre ; Instagram 10 au plus)
  crée la publication en réception (`POST /posts`, `video_size` ou `items`) puis rend ses liens d'envoi signés
  (`POST /posts/{id}/upload-links`, [STOCKAGE_MEDIAS.md](STOCKAGE_MEDIAS.md)) : `parts_url` (carrousel : un par
  élément dans `items`), `part_size` (8 Mio), `part_count`, `cover_url`, `expires_at` (2 h). Le client pose chaque
  morceau dans l'ordre par `PUT` du corps brut sur `parts_url`, où il remplace seulement `{index}` (0, 1, 2…) :
  adresse opaque, personne, expiration et signature en paramètres. Couverture facultative : `PUT` d'un JPEG ou PNG
  (8 Mo) sur `cover_url`. Puis `content_submit_post` : vérification du fichier pour chaque réseau, rangement dans le
  magasin, programmation ; rien n'est programmé avant. Liens expirés : `content_upload_links`.
- **Fichier pris à une adresse** (IA de chat sans shell) : `content_create_media_post` avec `media_url` (https public,
  vidéo, image ou story ; ni carrousel ni son). L'adresse est jugée par la route avant toute connexion (`url_refused:
  <raison>` : `scheme`, `credentials`, `url`, `not_public`) ; cm télécharge ensuite le fichier (sans redirection,
  types et taille bornés) puis programme seul, ou annule la publication avec la raison sur ses cibles
  ([STOCKAGE_MEDIAS.md](STOCKAGE_MEDIAS.md)). Rendu : `post_id`, `download {state, reason_code}`, `cover_url` et
  `expires_at` (pas de `parts_url` : une publication qui reçoit son fichier d'une adresse n'accepte aucun morceau).
  Suivi par `content_get_post` ; `content_submit_post` est refusé.

Garde-fous :

- une seule source : `file`, `items` ou `media_url` ; `items` seulement pour un carrousel ;
- `ref` (votre référence, passée telle quelle) déjà portée par une publication active : `{duplicate: true, post_id,
  post}` de la première, rien n'est créé ni envoyé ;
- stockage plein : `confirm_rotation` part toujours, à `false` par défaut (sans ce champ, la route ferait la rotation
  seule). Une rotation nécessaire rend, sans erreur, `{post_id: null, rotation_required: true, message, needed_bytes,
  free_bytes, freed_bytes, candidates, candidates_count, candidate_ids, next_step}` ; rien n'est retiré tant que
  l'assistant ne refait pas l'appel avec `confirm_rotation` = les `candidate_ids` acceptés par la personne. Les autres
  refus avant transfert sont ceux de la route : taille au-delà de `CM_MAX_UPLOAD_MB` (413), `storage_full`, quatrième
  envoi simultané (429) ;
- fichier refusé à la validation (type, durée d'un réseau) : la publication est annulée, ses cibles passent en échec
  avec le message de l'app, et l'outil rend ce message suivi de « La publication est annulée : créez-en une nouvelle
  avec un fichier accepté. » ;
- journal : objet `post:<id>`, code d'erreur de la route (`url_refused:scheme`…) ; jamais l'adresse, la signature ni
  un texte. Les liens signés ne figurent ni au journal MCP ni dans les journaux d'accès (paramètres non écrits).

| Outil | Paramètres | Rend | Route | Annotations |
|---|---|---|---|---|
| `content_create_media_post` | `title`, `targets [{account, scheduled_at, options}]` (1-20), `kind` (video\|image\|story\|carousel, `video`), `caption`, `file {name, size}` \| `items [{name, size}]` (2-20) \| `media_url`, `ref`, `draft`, `rights`, `rights_note`, `references`, `confirm_rotation` (`candidate_ids`) | liens d'envoi (`post_id`, `part_size`, `part_count`, `parts_url`, `items`, `cover_url`, `expires_at`) ; avec `media_url` : `post_id`, `download`, `cover_url`, `expires_at` ; ou `duplicate`, ou `rotation_required` | `GET /accounts?scope=all`, `POST /posts`, `POST /posts/{id}/upload-links` (`GET /posts/{id}` pour un doublon) | destructif (rotation acceptée), monde ouvert |
| `content_upload_links` | `post_id` | liens d'envoi : `parts_url` ou `items` tant que le fichier est attendu, `cover_url` tant que la publication n'est pas annulée | `POST /posts/{id}/upload-links` | idempotent |
| `content_set_cover` | `post_id`, `cover_url` (https public) | `post_id`, `has_cover`, `size` | image téléchargée par `safe_fetch` (https, IP publiques, sans redirection, JPEG ou PNG, 8 Mo, 60 s), puis `PUT /posts/{id}/cover` en corps brut | idempotent, monde ouvert |
| `content_submit_post` | `post_id` | la publication (cibles programmées à leur heure, brouillon gardé) | `POST /posts/{id}/submit` (`GET /posts/{id}` après un refus) | monde ouvert |

Textes par réseau dans `targets[].options`, comme `POST /posts` ([CM_ROUTINES.md](CM_ROUTINES.md) §2) : Instagram
`caption`, `hashtags`, `collaborators` ; TikTok `title` (légende), `mode`, `privacy_level`, `allow_comment`,
`allow_duet`, `allow_stitch` ; YouTube `title`, `description`, `tags`, `privacy_status`, `made_for_kids` ; Threads
`text` ; Facebook `description`. Sans heure, une cible part dès la validation du fichier.

`content_set_cover` refuse une adresse en `http://`, avec identifiants ou vers une IP non publique sans connexion
(`url_refused:<raison>`), une redirection (`url_refused:redirect`), un autre type que JPEG ou PNG
(`url_refused:content_type`) et une image trop grosse (`download_failed:too_large`) ; la route refuse ensuite ce qui
n'est pas une image JPEG ou PNG de 8 Mo au plus. Un agent qui a l'image sur son disque la pose par `PUT` sur
`cover_url`.

### Outils Community

Écritures Community (`community:write`). Code : `api/src/services/cm_user_mcp_community.py`.

Chaque outil appelle la route de l'app par le pont, au nom de la personne et comme sa session : mêmes contrôles, mêmes
erreurs, même effet que le bouton de l'app. L'appel ponté ne porte ni cookie ni jeton de service, donc :

- les étiquettes posées, retirées ou confirmées le sont comme par une personne (source `human`, pose confirmée ; un
  retrait laisse une pierre tombale qu'une routine ne repose pas) ;
- « Lu », « Contacté » et « Remettre à traiter » changent le statut du commentaire, comme dans l'app.

Répondre, répondre en privé et masquer suivent en plus, au canal mcp seulement, les gardes des automatisations
(`cm_inbox_actions.auto_guard`, chemin de Chain Maker) : aucun paramètre ne les lève, l'exception se fait dans l'app,
où la personne en session n'y est pas soumise ; le jeton de service garde ses règles. Refus avant tout appel à la
plateforme, HTTP 409 `{code, message}` (message traduit en anglais si la personne l'a choisi) :

| `code` | cas |
|---|---|
| `own_comment` | commentaire écrit par l'un des comptes du tiroir (les trois actions) |
| `already_replied` | répondre : réponse notée, action en file pour la routine, « Traité MCP » fort, ou réponse de l'un de mes comptes dans le fil ; réponse privée : déjà envoyée, notée ou en file ; envoi réservé ailleurs et en cours |
| `already_present` | masquer : déjà masqué, masquage en cours ailleurs, ou réaffiché par une personne (« Remettre à traiter ») |
| `reply_blocked_by_flag` | répondre ou répondre en privé : une étiquette au mode « never », tiroir ouvert aux étiquettes |
| `keyword_rule` | répondre ou répondre en privé : une règle de mot-clé envoie elle-même à ce commentaire (`will_send`, `queued`, `sent`, `missing_reference`) |
| `send_uncertain` | envoi précédent à l'issue incertaine : jamais refait, ni par un assistant ni par une automatisation |

Une seule tentative vers la plateforme. L'envoi est réservé avant l'appel (« Traité MCP » au nom de `mcp:<personne>`,
qui reste une fois l'action faite, le statut changeant comme dans l'app) ; compte dont l'action revient à la routine :
action mise en file, au même nom (une réponse en file est annulée si le commentaire passe en « never » avant d'être
livrée, [CM_FLAGS.md](CM_FLAGS.md)). Plateforme en 5xx, coupure ou délai : HTTP 502 `send_uncertain`, la réservation
reste et tout nouvel appel rend 409 `send_uncertain`. Refus de la plateforme (4xx) : HTTP 502 `platform_refused` avec
son message, la réservation est rendue et un nouvel appel est possible ; permission en attente : 403
`permission_pending` ; compte à reconnecter : 409.

Étiquettes : la porte du tiroir reste celle de son **propriétaire, au canal app** (`cm_flags.user_open`) ; les quatre
outils d'étiquettes ne regardent, pour la **personne qui appelle**, que ses réglages mcp de `flags` (son exception
mcp, sinon le réglage global mcp, sinon ouvert, sans son état app), et refusent s'ils la ferment : `feature_off`
(« Les étiquettes ne sont pas ouvertes aux assistants IA pour votre compte. »). Un propriétaire qui ferme les étiquettes
à ses propres assistants ne les ferme pas à ses invités.

Tiroir déduit de l'objet : commentaire et règle existante, premier tiroir où la route les trouve (un 404 précède toute
écriture) ; compte (`account`), son tiroir dans `GET /accounts` ; nouvelle règle, le tiroir de son premier compte, sinon
de son premier groupe (`GET /groups` de chaque tiroir), sinon le mien ; des comptes ou groupes d'un autre tiroir sont
refusés par la route, comme dans l'app.

| Outil | Paramètres | Rend | Route | Annotations |
|---|---|---|---|---|
| `community_reply` | `comment_id`, `text` (≤ 2200) | le commentaire | `POST /comments/{id}/reply?org_id=` | monde ouvert |
| `community_private_reply` | `comment_id`, `text` | le commentaire | `POST /comments/{id}/private-reply?org_id=` | monde ouvert |
| `community_hide` | `comment_id` | le commentaire | `POST /comments/{id}/hide?org_id=` | destructif, monde ouvert |
| `community_reopen` | `comment_id` | le commentaire | `POST /comments/{id}/reopen?org_id=` (« Remettre à traiter » ; masqué : démasqué sur la plateforme) | monde ouvert |
| `community_ignore` | `comment_id` | le commentaire | `POST /comments/{id}/ignore?org_id=` (« Lu ») | idempotent |
| `community_mark_contacted` | `comment_id` | le commentaire | `POST /comments/{id}/contacted?org_id=` | idempotent |
| `community_mark_read` | `comment_ids` (1-500) | `count` | `POST /inbox/comments/read?scope=all {ids}` | idempotent |
| `community_sync` | `account` | `comments`, `notices`, `errors` (tous les tiroirs sans `account`) | `POST /inbox/sync?org_id=` par tiroir | monde ouvert |
| `community_set_flags` | `comment_id`, `flags [{key, value}]`, `none`, `replace` | le commentaire | `POST /inbox/comments/{id}/flags` | idempotent |
| `community_remove_flag` | `comment_id`, `key` | le commentaire | `DELETE /inbox/comments/{id}/flags/{key}` | idempotent |
| `community_confirm_flag` | `comment_id`, `key` | le commentaire | `POST /inbox/comments/{id}/flags/{key}/confirm` | idempotent |
| `community_flags_batch` | `items [{comment_id, flags, none}]` (1-200) | `results [{comment_id, ok, error, flags}]` | `POST /inbox/comments/flags/batch` | idempotent |
| `community_create_keyword_rule` | `words`, `flags`, `match` (word\|exact), `per_post`, `triggers` (comment\|dm, défaut comment), `messages`, `public_replies`, `public_replies_new`, `accounts` (« plateforme:id » de `targets[].accounts`), `groups`, `auto` | la règle, `owner`, `mine` | `POST /inbox/keyword-rules?org_id=` (refus `unknown_trigger`, `unsupported_trigger`, `public_missing`, `dm_missing`, `dm_needs_auto`, `dm_plain_missing`) | |
| `community_update_keyword_rule` | `rule_id` et les champs à changer | la règle, `owner`, `mine` | `PATCH /inbox/keyword-rules/{id}?org_id=` | idempotent |
| `community_delete_keyword_rule` | `rule_id` | `ok` | `DELETE /inbox/keyword-rules/{id}?org_id=` | destructif |
| `community_send_message` | `account` (`instagram:id` ou `facebook:id`), `conversation_id`, `recipient_id` (`with_id`), `text` (≤ 1000) | `ok`, `message_id` | `POST /inbox/conversations/{id}/send` | monde ouvert |
| `community_send_dm` | `account` (`instagram:id`), `recipient_id` (`author_id`), `text` | `message_id` | `POST /inbox/dm/send` (fenêtre de 24 h) | monde ouvert |
| `community_comment_media` | `account` (`instagram:id`), `media_id`, `text`, `pin` | `id`, `pinned` | `POST /inbox/media/comment` | monde ouvert |
| `community_messages_seen` | `account` | `ok` | `POST /inbox/messages/seen?account_id=` | idempotent |

Toutes les routes sont sous `/api/cm/`. Messages privés : texte seulement (pas de pièce jointe). Objet du journal :
`comment:<id>`, `keyword_rule:<id>`, `account:<plateforme:id>`.

## Publier depuis un agent

Un assistant branché au connecteur avec Content en « Lecture et actions » publie un fichier par les outils d'envoi.
La carte « Publier depuis un agent » de Réglages → IA & MCP, onglet MCP (site et app, MCP utilisable) en montre les
étapes, l'exemple ci-dessous à copier (adresse du connecteur de l'instance) et une demande type pour une IA de chat ;
la page publique `/connecteur-mcp` en reprend les étapes et la demande, et renvoie aux réglages pour l'exemple.

### Agent avec un shell (Claude Code…)

L'agent appelle les outils du connecteur et lance les commandes `split` et `curl` dans son shell (bash ou zsh) :

```sh
# Brancher le connecteur, une fois :
claude mcp add --transport http cm https://cm.chapote.fr/mcp
# content_list_accounts : identifiant du compte visé (account).
# content_create_media_post avec le nom et la taille exacte du fichier (wc -c < clip.mp4) :
#   {"title": "clip", "kind": "video", "file": {"name": "clip.mp4", "size": 52428800},
#    "targets": [{"account": "instagram:…", "scheduled_at": "…T18:00:00+01:00", "options": {"caption": "…"}}]}
# Réponse : post_id, parts_url et cover_url, valables 2 h.
PARTS_URL='<parts_url>'
COVER_URL='<cover_url>'
# Morceaux de 8 Mio, dans l’ordre ; leur numéro, à partir de 0, remplace index dans parts_url.
split -b 8388608 -d -a 4 clip.mp4 part_
i=0
for f in part_*; do
  curl -sf -X PUT -H 'Content-Type: application/octet-stream' --data-binary "@$f" "${PARTS_URL/\{index\}/$i}" || break
  i=$((i + 1))
done
# Couverture facultative : JPEG ou PNG, 8 Mo au plus.
curl -sf -X PUT -H 'Content-Type: application/octet-stream' --data-binary @cover.jpg "$COVER_URL"
# content_submit_post : vérifie le fichier et programme la publication ; rien ne part avant.
#   {"post_id": …}
# content_get_post : état de la publication sur chaque réseau.
```

- `split -d -a 4` numérote `part_0000`, `part_0001`… : l'ordre alphabétique est celui des morceaux. Seul `{index}`
  change dans `parts_url` ; le reste de l'adresse (personne, expiration, signature) est passé tel quel.
- Un morceau refusé arrête la boucle. Liens expirés (2 h) : `content_upload_links` en rend de nouveaux ; un morceau
  déjà reçu est ignoré, l'envoi reprend au premier manquant (`received_bytes` / `part_size` de `content_get_post`).
- Carrousel : `items [{name, size}]` à la place de `file`, puis la même boucle pour chaque élément de `items`, avec
  son propre `parts_url`.
- Image de couverture déjà en ligne : `content_set_cover` avec son adresse https plutôt que le `PUT`.
- Sans `scheduled_at`, la cible part dès la validation du fichier ; `draft: true` garde un brouillon.

### IA de chat sans shell (claude.ai…)

La personne donne l'adresse https publique du fichier (vidéo, image ou story ; ni carrousel ni son) ; l'assistant
appelle `content_create_media_post` avec `media_url`, cm télécharge le fichier et programme seul en 15 min au plus,
puis l'assistant suit avec `content_get_post` (`download`, cibles). Pas de `content_submit_post`. Demande type :

> Programme la vidéo https://exemple.fr/clip.mp4 sur mon compte Instagram demain à 18 h, avec la légende « Les
> coulisses du tournage ». Montre-moi le résumé avant de l'envoyer.

### Options par réseau

Dans `targets[].options`, comme `POST /posts` ([CM_ROUTINES.md](CM_ROUTINES.md) §2) :

| Réseau | Clés |
|---|---|
| Instagram | `caption`, `hashtags`, `collaborators` |
| TikTok | `title` (légende), `mode` (`direct` ou `draft`), `privacy_level`, `allow_comment`, `allow_duet`, `allow_stitch` |
| YouTube | `title`, `description`, `tags`, `privacy_status`, `made_for_kids` |
| Threads | `text` |
| Facebook | `description` |

Une clé absente prend le texte commun `caption`. Natures et réseaux ouverts à la personne : `content_post_kinds`.

### Hors MCP

Restent aux routines et à l'app, sans outil du connecteur :

- Instagram « géré par la routine » (`prend`, `fait`, `echec`, `/routine/actions`, `/routine/comments`) ;
- file « Traité MCP » du jeton de service (`agent=todo`, `agent-done` en lot) ;
- prévisions (`POST /predictions`, jeton de service seul) ;
- rotation du stockage sans accord : elle ne se fait qu'avec `confirm_rotation` = les `candidate_ids` acceptés ;
- bloc `archive` des contes et renvoi des couvertures ;
- Reels d'essai liés (`variant_of`) ;
- user stories et bilan d'audience (superadmins) ;
- relais de Proto Cut ;
- carrousel par adresse et son (podcast) : le carrousel passe par `items`, le son par l'app.

## Connexions IA (API de la personne, onglet MCP de Réglages → IA & MCP)

Session cm seulement (ni jeton de service, ni appel ponté : 403) ; servie même quand l'interrupteur global est coupé.

- `GET /api/cm/ai-connections` → `{mcp_enabled, mcp_global_enabled, connections: [{id, client_name, redirect_host,
  apps {app: read|write}, created_at, last_used_at, expires_at}]}` : `mcp_enabled` = « MCP disponible » de la
  personne, `mcp_global_enabled` = interrupteur global ; connexions vivantes de la personne, plus récentes d'abord.
  `id` ne change pas au rafraîchissement.
- `DELETE /api/cm/ai-connections/{id}` → `{ok: true}` : jetons d'accès et de rafraîchissement révoqués ; l'appel MCP
  suivant répond 401. Inconnue ou d'une autre personne : 404.
- `DELETE /api/cm/ai-connections` → `{revoked: n}` : toutes les connexions de la personne.
- `GET /api/cm/ai-connections/journal?cursor=&limit=` (50 par défaut, 100 au plus) → `[{id, at, client, tool, status,
  error_code, duration_ms, items, object}]`, plus récentes d'abord ; page suivante : en-tête `X-Next-Cursor`, à
  repasser en `cursor`.

## API d'administration (canal mcp)

Routes de `api/src/cm/apps/admin/admin/router.py`, admins de cm seulement (sinon 403) :

- `GET /api/cm/admin/mcp` → `{"enabled": bool, "note": str | null, "set_by_id": int | null, "updated_at": ISO | null}`
  : interrupteur global (jamais réglé : `{"enabled": false, "note": null, "set_by_id": null, "updated_at": null}`).
- `PUT /api/cm/admin/mcp {"enabled": bool, "note"?: str}` (note de 300 caractères au plus ; absente ou vide :
  effacée) → même forme. Allumer en production avec un `CM_URL` qui n'est pas en https : 409, rien n'est écrit.
- `PUT /api/cm/admin/users/{id}/mcp {enabled}` : interrupteur « MCP disponible » de la personne ; rend le profil.
  Éteint sans réglage ; l'activation du compte cm (adhésion qui passe à « active » : accès donné depuis /admin/beta,
  adhésion réglée dans l'administration, parcours, première connexion d'une personne invitée ou quand cm est ouvert à
  tous) l'allume s'il n'a jamais été réglé, avec l'admin qui active comme auteur (aucun auteur sans admin). Un
  interrupteur éteint par un admin le reste après une réactivation.
- `?channel=mcp` sur `PUT /api/cm/admin/features/{key} {default}` (réglage global mcp ; rend la fonctionnalité vue du
  canal mcp : `default`, `users_on`, `users_off`) et sur `PUT /api/cm/admin/users/{id}/features/{key} {enabled, note}`
  (exception mcp ; rend la ligne). Sans `channel` ou `channel=app` : canal de l'app, seul à mettre en pause les
  publications touchées.
- `GET /api/cm/admin/features` ajoute `mcp_default {<clé>: vrai|faux|null}` (briques comprises) ; chaque ligne de
  `GET /api/cm/admin/users` ajoute `mcp_enabled` ; le profil `GET /api/cm/admin/users/{id}` ajoute
  `mcp {enabled, set_by_id, updated_at}` et, par fonctionnalité de `apps`, `mcp {on, source (app|user|default),
  override, note, default}` ; `GET /api/cm/admin/users/{id}/platforms` ajoute `mcp` (réseau) et
  `mcp_kinds {<nature>: mcp | null}`.

Décision canal mcp : fermée dans l'app → fermée (source `app`) ; sinon exception mcp de la personne (`user`) ; sinon
réglage global mcp (`default`) ; sinon ouverte comme dans l'app (`app`).

## Variables

| Variable | Défaut | Rôle |
|---|---|---|
| `CM_USER_MCP_REDIRECT_HOSTS` | `claude.ai,claude.com,chatgpt.com,www.perplexity.ai,enterprise.perplexity.ai,callback.mistral.ai,vscode.dev,insiders.vscode.dev,www.cursor.com` | Hôtes https permis pour les retours OAuth, hôte exact (sans sous-domaine). |
| `CM_USER_MCP_REDIRECT_URIS` | `cursor://anysphere.cursor-mcp/oauth/callback` | Retours OAuth en schéma privé, URI exactes (jamais `http`, `javascript`, `data`, `file`…). |
| `CM_URL` | | Émetteur OAuth ; ressource `{CM_URL}/mcp`. En production, en https pour allumer l'interrupteur global. |
| `CM_PROXY_KEY` | | Signature de l'IP du visiteur par le nginx de cm. |
| `REDIS_URL` | | Limites partagées entre workers (sinon un seul worker). |

## Mise en service

1. Déployer l'API (migrations jouées) et reconstruire le conteneur `cm` (nouvelles locations du nginx).
2. Vérifier : `curl -si https://cm.chapote.fr/.well-known/oauth-protected-resource` (200, servi même coupé),
   `curl -si https://cm.chapote.fr/.well-known/assetlinks.json` (toujours servi), `curl -si -X POST
   https://cm.chapote.fr/mcp` → 503 tant que l'interrupteur global est coupé.
3. Allumer l'interrupteur global (`PUT /api/cm/admin/mcp {"enabled": true}`), sans redémarrage ; 5 s plus tard,
   `curl -si -X POST https://cm.chapote.fr/mcp` → 401 avec `WWW-Authenticate`.
4. Vérifier que « MCP disponible » est allumé pour la personne (allumé à l'activation de son compte ; sinon
   `PUT /api/cm/admin/users/{id}/mcp {"enabled": true}`), ajouter le connecteur dans Claude, passer le consentement
   (Chrome : vérifier le retour après « Autoriser »), appeler `my_access`.

## Révocation

- La personne : Réglages → IA & MCP, onglet MCP (une connexion ou toutes), ou depuis son client (`/oauth/revoke`).
- Un admin : éteindre « MCP disponible » (appels et rafraîchissements refusés, connexions gardées), ou fermer une app
  ou une fonctionnalité au canal mcp.
- Tout couper (urgence) : `PUT /api/cm/admin/mcp {"enabled": false, "note": "<raison>"}` ; effet en 5 s au plus sur
  tous les workers, jetons et connexions gardés (voir « Interrupteur global »).
