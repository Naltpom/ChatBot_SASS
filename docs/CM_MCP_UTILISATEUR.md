# MCP utilisateur de cm (« Chapote CM »)

Serveur MCP distant qui donne à un assistant IA (Claude, Claude Code…) l'accès à Chapote CM **au nom de la personne
qui s'y connecte**, avec ses droits de l'app. Distinct de l'Assistant Chapote CM (`/api/cm/mcp`,
[CM_MCP.md](CM_MCP.md)), qui n'est pas touché.

**Statut : socle codé, éteint par défaut** (`CM_USER_MCP_ENABLED=false`). Drapeau éteint : `/mcp`, `/oauth/*`,
`/.well-known/oauth-*` de cm.chapote.fr et `/api/cm/ai-connections*` répondent 404.

## Code

| Partie | Fichier |
|---|---|
| Serveur MCP (`/api/cm/user-mcp`), contrôles par appel, déclaration des outils, `my_access`, journal | `api/src/services/cm_user_mcp.py` |
| Serveur d'autorisation de l'app « cm », contrôles de la personne, connexions, journal | `api/src/services/cm_ai_connections.py` |
| Pages de consentement, demande signée | `api/src/services/cm_user_mcp_consent.py` |
| Routes OAuth (découverte, inscription, autorisation, consentement, jetons, révocation) | `api/src/routers/cm_user_mcp_oauth.py` |
| Routes « Connexions IA » | `api/src/routers/cm_ai_connections.py` |
| Pont vers les routes de l'app | `api/src/services/cm_user_mcp_bridge.py` |
| Socle OAuth commun avec emails.chapote.fr | `api/src/services/mcp_oauth.py` ([EMAILS_MCP.md](EMAILS_MCP.md)) |
| Canal mcp des fonctionnalités, « MCP disponible » | `api/src/services/cm_features.py` |
| Textes anglais | `api/src/i18n/en_mcp.py` |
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

## Flux OAuth 2.1

1. `POST /mcp` sans jeton → 401 + `WWW-Authenticate: Bearer resource_metadata="https://cm.chapote.fr/.well-known/oauth-protected-resource"`.
2. Découverte : ressource `https://cm.chapote.fr/mcp`, serveur d'autorisation `https://cm.chapote.fr`, scopes
   `content:read content:write community:read community:write`, PKCE `S256` seulement.
3. Inscription dynamique (RFC 7591) : `redirect_uris` en https sur un hôte de `CM_USER_MCP_REDIRECT_HOSTS` (et ses
   sous-domaines), ou boucle locale `http://localhost|127.0.0.1|[::1]` sur n'importe quel port, en production aussi ;
   tout autre hôte → 400 `invalid_redirect_uri`. 10 inscriptions par heure et par IP. Un client sans jeton émis au
   bout de 24 h est supprimé à l'inscription suivante.
4. `/oauth/authorize` : client et adresse de retour validés avant toute redirection ; en boucle locale, un port
   différent de celui inscrit est accepté (RFC 8252 §7.3). Puis la page de consentement (ci-dessous).
5. `/oauth/token` : code (5 min, usage unique) + `code_verifier` → jeton d'accès (1 h, `ccm_at_…`) + jeton de
   rafraîchissement (30 j, `ccm_rt_…`, rotation à chaque usage). Code ou rafraîchissement rejoué : famille révoquée.
   Le `scope` rendu est celui choisi au consentement.
6. `/oauth/revoke` (RFC 7009), et révocation depuis « Connexions IA ».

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
  boucle locale), personne connectée, apps proposées = apps demandées par le client et ouvertes à la personne au canal
  mcp (`app_content`, `app_community`), niveau « Lecture seule » ou « Lecture et actions » (proposé si le client a
  demandé l'écriture). Aucune app ouverte : refus.
- Le formulaire repart vers `/oauth/consent` avec la demande signée (10 min, liée à la personne) ; l'en-tête `Origin`
  doit être celui de cm. « Refuser » → retour avec `error=access_denied`. « Autoriser » → code, scope = apps cochées
  en lecture, plus l'écriture si choisie et demandée.
- Le retour vers le client est une page 200 (`meta refresh` + lien) : le nginx de cm pose `form-action 'self'`, que
  Chrome applique aussi à une redirection qui suit un formulaire.

## Contrôles à chaque appel

À chaque requête sur `/mcp` : jeton de l'app cm valide, limite de 120 requêtes par minute par connexion (Redis,
partagée entre workers ; 60 par minute par IP sans jeton valide), puis l'état de la personne est relu :

1. compte actif, âge minimum (`cm_identity`), accès à cm (`cm_launch.access_for` : liste d'attente, maintenance hors
   staff), « MCP disponible » allumé ;
2. scope de la connexion : un outil de l'app `a` au niveau `n` exige `a:n` ;
3. `app_<a>` ouverte au canal mcp.

Un refus du point 1 rend un message clair à l'appel d'outil (résultat `isError`), sans révoquer la connexion : elle
refonctionne dès que la cause disparaît, sans nouveau consentement. Le rafraîchissement est refusé
(`access_denied`) pendant ce temps, la famille de jetons gardée. `tools/list` ne montre que les outils couverts par le
consentement et dont l'app est ouverte au canal mcp ; les fonctionnalités fines (natures, réseaux, `flags`) sont
vérifiées par les routes de l'app à l'appel.

Serveur sans état (`stateless`, réponses JSON) : aucune session MCP, aucun `Mcp-Session-Id` ; n'importe quel worker
sert n'importe quelle requête.

Langue des messages : langue du profil cm (`fr`, `en`), sinon la première de `Accept-Language` de la requête MCP,
sinon français ; transmise aux routes pontées par `X-Chapote-Lang`.

## Canal mcp et pont

Les outils appellent les routes existantes de l'API en mémoire (`cm_user_mcp_bridge`), au nom de la personne, comme
sa session : mêmes contrôles, mêmes erreurs. Pendant l'appel, `cm_features.has` lit le canal **mcp** : une
fonctionnalité n'y est jamais plus ouverte que dans l'app (`decide_mcp`). Les contrôles faits sur le **propriétaire**
d'un compte partagé (`cm_platform_access.owner_allowed`, `owner_refusal`) restent au canal app : un appel du MCP suit
la personne qui appelle, jamais les réglages MCP du propriétaire. Les tâches de fond lancées pendant l'appel voient le
canal app et aucune personne pontée.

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

### `my_access`

Commun, toujours listé. Rend `user {name}`, `apps {content|community: read|write}` (consentement),
`apps_open` (apps confiées ouvertes au canal mcp) et `closed_features [{key, label, closed_in: app|mcp}]`
(fonctionnalités des apps confiées fermées pour le MCP, et où elles le sont).

### Outils en lecture

À compléter.

### Outils Content

À compléter.

### Outils Community

À compléter.

## Connexions IA (API de la personne)

Session cm seulement (ni jeton de service, ni appel ponté : 403) ; 404 si le drapeau est éteint.

- `GET /api/cm/ai-connections` → `{mcp_enabled, connections: [{id, client_name, redirect_host, apps {app: read|write},
  created_at, last_used_at, expires_at}]}` : connexions vivantes de la personne, plus récentes d'abord. `id` ne change
  pas au rafraîchissement.
- `DELETE /api/cm/ai-connections/{id}` → `{ok: true}` : jetons d'accès et de rafraîchissement révoqués ; l'appel MCP
  suivant répond 401. Inconnue ou d'une autre personne : 404.
- `DELETE /api/cm/ai-connections` → `{revoked: n}` : toutes les connexions de la personne.
- `GET /api/cm/ai-connections/journal?cursor=&limit=` (50 par défaut, 100 au plus) → `[{id, at, client, tool, status,
  error_code, duration_ms, items, object}]`, plus récentes d'abord ; page suivante : en-tête `X-Next-Cursor`, à
  repasser en `cursor`.

## API d'administration (canal mcp)

Routes de `api/src/routers/cm_admin.py`, admins de cm seulement :

- `PUT /api/cm/admin/users/{id}/mcp {enabled}` : interrupteur « MCP disponible » de la personne (éteint sans
  réglage) ; rend le profil.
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
| `CM_USER_MCP_ENABLED` | `false` | Ouvre le serveur, l'OAuth et les « Connexions IA ». En production, `CM_URL` doit être en https. |
| `CM_USER_MCP_REDIRECT_HOSTS` | `claude.ai,claude.com` | Hôtes https permis pour les retours OAuth (sous-domaines compris). |
| `CM_URL` | | Émetteur OAuth ; ressource `{CM_URL}/mcp`. |
| `CM_PROXY_KEY` | | Signature de l'IP du visiteur par le nginx de cm. |
| `REDIS_URL` | | Limites partagées entre workers (sinon un seul worker). |

## Mise en service

1. Déployer l'API (migrations jouées) et reconstruire le conteneur `cm` (nouvelles locations du nginx).
2. Vérifier : `curl -si https://cm.chapote.fr/.well-known/oauth-protected-resource` (404 tant que le drapeau est
   éteint), `curl -si https://cm.chapote.fr/.well-known/assetlinks.json` (toujours servi).
3. `CM_USER_MCP_ENABLED=true`, redémarrer l'API ; `curl -si -X POST https://cm.chapote.fr/mcp` → 401 avec
   `WWW-Authenticate`.
4. Allumer « MCP disponible » pour une personne (`PUT /api/cm/admin/users/{id}/mcp {"enabled": true}`), ajouter le
   connecteur dans Claude, passer le consentement (Chrome : vérifier le retour après « Autoriser »), appeler
   `my_access`.

## Révocation

- La personne : « Connexions IA » (une connexion ou toutes), ou depuis son client (`/oauth/revoke`).
- Un admin : éteindre « MCP disponible » (appels et rafraîchissements refusés, connexions gardées), ou fermer une app
  ou une fonctionnalité au canal mcp.
- Tout couper : `CM_USER_MCP_ENABLED=false` (404 partout, jetons gardés en base).
