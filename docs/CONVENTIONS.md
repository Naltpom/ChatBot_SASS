# Conventions de code

Règles pour `cm/`, `mobile/`, `shared/` et `api/`. L'organisation des dossiers et le sens des imports sont dans
[ARCHITECTURE.md](ARCHITECTURE.md).

## État de la migration

Les dossiers cibles d'ARCHITECTURE (`apps/`, `lib/`, `ui/`, `shell/`, `api/src/cm/`, `api/tests/cm/`,
`shared/cm-core/socle/`…) n'existent qu'une fois mergée l'étape du §7 qui les crée (statut « fait »). Une règle qui cite
un dossier cible s'applique seulement quand ce dossier existe ; sinon on suit l'emplacement actuel. Seule une tâche de
migration crée un dossier cible.

| sujet | emplacement actuel |
|---|---|
| écrans et composants | `cm/src/apps/<app>/<feature>/` (apps et zones) ; coque : `cm/src/shell/` ; `mobile/src/apps/<app>/<feature>/` (routes minces dans `mobile/src/app/`) ; composants sans métier : `cm/src/ui/`, `mobile/src/ui/` |
| socle technique du site | `cm/src/lib/` (http, session, hooks, format, analytics…) |
| appels HTTP | `cm/src/lib/http.ts` (fetch, erreurs), `cm/src/apps/<app>/api.ts` (appels d'une app), `cm/src/lib/api.ts` (appels communs à plusieurs apps), `mobile/src/lib/api.ts`, `mobile/src/lib/http.ts` |
| textes anglais | `i18n.en.ts` d'une feature de `cm/src/apps/`, `cm/src/lib/i18n/en/<thème>.ts`, `mobile/src/lib/i18n/en/<thème>.ts`, `i18n.en.ts` d'une feature de `shared/cm-core/` (+ import dans `mobile/src/lib/i18n/index.ts`) |
| logique commune | `shared/cm-core/socle/` (lu par plusieurs apps), `shared/cm-core/apps/<app>/<feature>/` (une seule app) |
| API | `api/src/routers/cm_*.py`, `api/src/services/cm_*.py` ; registre des apps : `api/src/cm/apps/` ; fonctionnalités : `api/src/cm/core/features.py` |
| tests API | `api/tests/cm/apps/<app>/<feature>/`, sinon `api/tests/test_<module>.py`, fixtures dans `api/tests/conftest.py` et `api/tests/real_db.py`, aides partagées dans `api/tests/helpers/` |

`shared/tools/check-arch.mjs`, `api/tests/test_architecture.py`, `api/tests/routes_snapshot.txt`, les baselines et
`.github/pull_request_template.md` sont créés à l'étape 0 ; les règles qui les citent s'appliquent à partir de là.

## Principes

- Le code dit ce qu'il fait ; le nom dit à quoi il sert ; un commentaire ne dit que le « pourquoi » qui ne se voit pas.
- Une modification touche le moins de fichiers possible. Ce qui change ensemble vit ensemble, dans le dossier de sa feature.
- Une règle utilisée par le site et l'app s'écrit une fois, dans `shared/cm-core/`.
- Pas de code mort, pas de paramètre inutilisé, pas de fichier de compatibilité hors de ceux listés dans les baselines
  (à partir de l'étape 0).

## Nommage

| élément | règle | exemple |
|---|---|---|
| dossier d'app ou de feature | anglais, kebab-case, même nom dans toutes les couches | `community/inbox`, `content/composer` |
| composant React | PascalCase, un composant exporté par fichier | `CommentCard.tsx` |
| écran | `<Nom>Page.tsx` (site), `<Nom>Screen.tsx` (app) | `PlanningPage.tsx` |
| logique pure | `<sujet>-logic.ts` ou `<sujet>.ts`, avec son `.test.ts` à côté | `planning-menu.ts`, `planning-menu.test.ts` |
| appels HTTP | `api.ts` de l'app (cible) | `apps/community/api.ts` |
| textes anglais | `i18n.en.ts` de la feature | `apps/community/inbox/i18n.en.ts` |
| API | `router.py`, `service.py`, `schemas.py`, `jobs.py`, `models.py` (cible) | `apps/community/inbox/service.py` |
| fonctions, variables | anglais ; TS en camelCase, Python en snake_case | `canPublish`, `can_publish` |
| constantes | MAJUSCULES | `GROUP_NAME_MAX` |
| tables | `cm_<app>_<sujet>` pour une nouvelle app | `cm_chain_rules` |

Les textes visibles et la documentation sont en français ; les identifiants en anglais.

## Taille

- Fichier : 300 lignes visées, 500 au plus. Au-delà, découper par responsabilité (un composant, une section, un groupe
  de routes).
- Fonction ou composant : 50 lignes visées. Un composant qui dépasse sort ses morceaux en sous-composants et sa logique
  dans un `*-logic.ts`.
- Routeur API : un groupe de routes cohérent par `router.py` ; la logique va dans `service.py`.
- Les fichiers existants plus longs se découpent quand on les déplace, pas à part. Exceptions
  ([BONNES-PRATIQUES §8.5 bis](BONNES-PRATIQUES.md#85-bis-code-extrait-vers-un-autre-fichier)) : déplacement que le
  cliquet ne reconnaîtrait plus, découpage dans la PR suivante ; violations gelées du code extrait trop nombreuses à
  corriger, découpage dans le lot qui corrige la règle ou dans la PR qui suit ce lot, sauf extraction exigée par une
  étape d'[ARCHITECTURE §7](ARCHITECTURE.md#7-plan-de-migration).

## TypeScript et React (site et app)

- `strict` partout ; pas de `any` (sauf type externe réellement inconnu, réduit aussitôt par un garde de type).
- Types de l'API dans `shared/cm-core` ; jamais redéclarés dans `cm/` ou `mobile/`.
- Imports relatifs, sans alias. Un fichier testé par `node --test` importe avec l'extension `.ts`.
- Un composant affiche ; la décision (filtrer, trier, choisir un libellé, calculer un droit) est une fonction pure
  testée.
- `ui/` ne connaît ni la session ni le métier : il reçoit ses données en props.
- Pas de `fetch` direct dans un composant : on passe par le module d'appels HTTP (`api.ts` de l'app une fois migrée,
  sinon les emplacements actuels ci-dessus). État serveur par les hooks de `lib/` une fois l'étape 5 faite.
- Pas de valeur magique : constante nommée, ou valeur venue de `/api/cm/config`.

## Bonnes pratiques

Grilles du site et de l'app, règles ESLint, stock gelé et procédures : [BONNES-PRATIQUES.md](BONNES-PRATIQUES.md).

- `npm run lint` passe dans chaque partie touchée (`cm/`, `mobile/`) avant de rendre une tâche ; le cliquet
  (`node shared/bonnes-pratiques.mjs cliquet --base origin/master`) aussi, depuis la racine.
- Une branche ne corrige que **ses** violations, jamais celles des autres fichiers. Celles du code qu'elle extrait vers
  un autre fichier sont les siennes
  ([§8.5 bis](BONNES-PRATIQUES.md#85-bis-code-extrait-vers-un-autre-fichier)).
- Une violation nouvelle se corrige, elle ne se gèle pas : `--suppress-all` n'est permis que sur le chemin d'un fichier
  déplacé ([§8.5](BONNES-PRATIQUES.md#85-fichier-déplacé)), jamais sur tout l'arbre. Un fichier de suppressions ne
  s'édite jamais à la main.
- `eslint-disable` en dernier recours, sur une ligne, avec sa règle et sa description :
  `// eslint-disable-next-line <règle> -- <pourquoi>` ([§8.6](BONNES-PRATIQUES.md#86-eslint-disable)).

## Python et FastAPI

Tant qu'un module n'est pas migré, `api/src/routers/cm_<x>.py` tient le rôle de `router.py` et
`api/src/services/cm_<x>.py` celui de `service.py`.

- `router.py` : déclaration des routes, dépendances, conversion des erreurs métier en réponses HTTP. Rien d'autre.
- `service.py` : règles et accès à la base. Ne connaît pas FastAPI (sauf `HTTPException` déjà utilisée dans la feature).
- `schemas.py` : modèles Pydantic d'entrée et de sortie.
- Imports en tête de module. Un import dans une fonction n'est permis que pour un cycle existant (listé dans la baseline
  à partir de l'étape 0).
- Annotations de type sur les fonctions publiques.
- Toute route d'une app vérifie elle-même l'accès : `Depends(cm_launch_gate)` (`src.services.cm_launch.gate`) ou
  `memberships.require_admin("cm")`, plus le contrôle de feature propre au module (ex. `cm_flags.require_feature`).
  `require_feature('app_<id>')` et `launch_gate` seulement une fois l'étape 4 ou 12 faite (ARCHITECTURE §7).
- Tâches de fond par `services/background.py`, jamais `asyncio.create_task` nu.

## Gestion d'erreurs

- API : toute erreur suit le contrat `{detail, code, message}` de `api/src/core/errors.py`. `code` est stable et
  lisible par les clients ; `message` est en français pour l'utilisateur.
- Une erreur d'une plateforme externe devient une erreur métier nommée (409 à reconnecter, 502 plateforme injoignable),
  jamais une 500.
- On n'avale pas d'exception : on la traite, on la journalise avec son contexte, ou on la laisse remonter.
- Front : `ApiError` (`cm/src/lib/http.ts`, `mobile/src/lib/http.ts`) porte `status`, `message` et `data` ; l'écran affiche
  `message` et décide selon `status` et `data?.code`, jamais selon le texte.
- Une valeur inconnue venue de l'API a un repli explicite et neutre (logo générique, adaptateur par défaut).

## Tests

- Toute logique pure a son test à côté (`*.test.ts`) ; `npm test` les trouve par `src/**/*.test.ts`.
- API : `api/tests/cm/apps/<app>/<feature>/test_*.py` pour une feature rangée, sinon `api/tests/test_<module>.py` ;
  fixtures dans `api/tests/conftest.py` et `api/tests/real_db.py`. Aucun import entre fichiers de test : une aide
  partagée va dans `api/tests/helpers/`, un chemin du dépôt vient de `helpers/paths.py`.
- Un monkeypatch vise le module qui utilise le symbole.
- Les tests tournent sur Postgres réel en CI (`REQUIRE_REAL_DB=1`).
- À partir de l'étape 0 : une route ajoutée ou réordonnée met à jour `api/tests/routes_snapshot.txt` dans la même PR.
- Un bug corrigé arrive avec le test qui l'aurait attrapé.

## i18n

- La clé est le texte français ; la valeur, le texte anglais.
- Textes d'un thème du site ou de l'app : `cm/src/lib/i18n/en/<thème>.ts`, `mobile/src/lib/i18n/en/<thème>.ts` ; texte
  utilisé par plusieurs thèmes : `common.ts`. Côté mobile, un nouveau fichier s'ajoute aux imports de
  `mobile/src/lib/i18n/index.ts` (Metro n'a pas de glob ; `i18n-dictionaries.test.ts` le vérifie).
- Textes vus à l'identique sur le site et l'app : `i18n.en.ts` à côté de la logique dans `shared/cm-core/`.
- Les chargeurs et `i18n-check.mjs` lisent `lib/i18n/en/*.ts` et tous les `i18n.en.ts` de `src/`.
- `npm run i18n:check` (cm et mobile) échoue sur une clé absente.
- Pas de texte assemblé par concaténation : une phrase entière avec ses variables.

## shared/sync.mjs

- On modifie `shared/cm-core/` uniquement, puis `node shared/sync.mjs`, et on commite les copies dans la même PR.
- Tant que l'étape 2 d'ARCHITECTURE n'est pas livrée, `sync.mjs` ne copie que les fichiers à la racine de
  `shared/cm-core/` : pas de sous-dossier (`socle/`, `apps/`) avant cette étape ; `--check` ne les verrait pas.
- `cm/src/core/` et `mobile/src/core/` ne s'éditent jamais ; la CI vérifie par `node shared/sync.mjs --check`.
- `shared/cm-core/` reste pur : ni React, ni `fetch`, ni `window`, ni API native.
- Deux fichiers de `cm/` et `mobile/` qui devraient rester alignés signalent une logique à faire remonter dans `shared/`.

## Git

- Une branche par sujet (par user story pour une feature) ; PR ouverte quand Nathan la demande.
- **Jamais de réécriture d'historique** : pas de `rebase`, `push --force`, `commit --amend` d'un commit poussé, squash
  local, `filter-branch`, `reset` d'un commit poussé. On intègre `master` par merge.
- Conflit sur `cm/eslint-suppressions.json` ou `mobile/eslint-suppressions.json` au merge de `master` : garder la
  version de `master`, lancer `npm run lint`, corriger les violations nouvelles de la branche sans les geler, puis
  `npm run lint:prune` ; fichiers déplacés par la branche : refaire §8.5 pour eux
  ([BONNES-PRATIQUES §8.4](BONNES-PRATIQUES.md#84-conflit-sur-eslint-suppressionsjson-au-merge-de-master)).
- Message : `<couche>/<app>/<feature> : résumé` en français, puis un corps qui dit ce qui change et pourquoi, puis la
  ligne `User story cm <id>` (`web/community/inbox : tri par vidéo`, `api/content/posts : refus d'une date passée`).
  PR de socle : `socle/<partie> : résumé`.
- `<couche>` : `shared` (shared/), `web` (cm/), `mobile` (mobile/), `api` (api/) ; `multi` pour une tâche qui touche
  plusieurs couches (copies générées de `shared/cm-core` non comptées).
- Les trailers `Co-Authored-By` et `Claude-Session` restent en fin de message.
- Une PR de déplacement : un commit de déplacement pur : les `git mv` et la mise à jour des `eslint-suppressions.json`
  de [BONNES-PRATIQUES §8.5](BONNES-PRATIQUES.md#85-fichier-déplacé), sans autre modification (`git diff -M --stat` :
  renommages ≥ 90 %), puis un commit de nettoyage (découpage et correction du code extrait :
  [BONNES-PRATIQUES §8.5 bis](BONNES-PRATIQUES.md#85-bis-code-extrait-vers-un-autre-fichier)).
- Chaque feature (M ou L) a sa user story dans cm (`/admin/user-stories`, skill `us`) ; la PR et ses commits la citent
  dans leur description, pas dans le code. Une petite correction (S) peut s'en passer.

## Commentaires

### Règle

Pas de commentaire, sauf le **« pourquoi » non évident** du code tel qu'il est : contrainte externe (limite d'une
plateforme, comportement d'une bibliothèque), invariant, ordre obligatoire, cas limite qui surprendrait.

Autorisé aussi : la **docstring de contrat** courte (route, format, valeurs possibles, unités) ; une compatibilité
seulement si son code de repli existe, avec sa condition de retrait.

Interdit dans le code :

- dates, noms de décideurs, « X a dit » ;
- numéros d'US, de PR, d'audit, de finding ;
- « avant », « depuis », « désormais », « ancien », « remplacé », « plus de… », « code repris tel quel », « fusion du… » ;
- toute mention d'une fonction, d'un fichier, d'une route, d'un écran ou d'un comportement qui n'existe pas ou plus ;
- la paraphrase du code et les séparateurs décoratifs (`# ----`).

Où va l'information : ce qui a changé → message de commit ; pourquoi la décision produit → user story cm ; comportement
qui fait contrat → `docs/`.

`shared/tools/check-arch.mjs` fait échouer la CI sur tout commentaire du code (`shared/cm-core`, `cm/src`,
`mobile/src`, `api/src`) qui contient une date (`JJ/MM/AAAA`, `AAAA-MM-JJ`), `Nathan`, un numéro d'US ou de PR, ou
« désormais », « anciennement », « remplacé par », « depuis le <date> » ; un format de date s'écrit `AAAA-MM-JJ`, un
exemple de nom prend un prénom quelconque. Dans les lignes ajoutées, « avant », « depuis le », « ancien » et
« remplacé » ne font qu'avertir : ces mots ont aussi un sens ordinaire. Le hook `.claude/hooks/apres-edition.mjs`
signale les mêmes motifs à l'édition.

### Exemples tirés du code

**Historique et numéro d'US** — `cm/src/ui/PlatformLogo.tsx`

```tsx
// avant
// Valeur inconnue venue de l'API : globe neutre (avant : le logo TikTok, trompeur ; US #4).
// après
// Plateforme inconnue : globe neutre, pour ne jamais afficher le logo d'une autre plateforme.
```

**Forme du code d'avant au lieu de la règle** — `api/src/services/cm_service.py`

```python
# avant
    # Plateforme inconnue : ancienne branche « sinon » (forme Instagram).
    return _adapter(platform, "instagram").account_name(acc)
# après
    return _adapter(platform, "instagram").account_name(acc)
```

Le repli est déjà lisible dans `_adapter(platform, "instagram")` ; si besoin, une seule docstring sur `_adapter` dit
que l'adaptateur par défaut sert aux plateformes inconnues.

**Fonction qui n'existe plus** — `api/src/cm/platforms/threads.py`

```python
# avant
    async def dispatch(self, db, t, post) -> None:
        """Ancien cm_jobs._dispatch_threads : conteneur TEXT / IMAGE / VIDEO avec le lien signé (publié par le
        suivi quand il est prêt) ; carrousel : conteneurs des éléments d'abord (CAROUSEL créé par le suivi)."""
# après
    async def dispatch(self, db, t, post) -> None:
        """Crée le conteneur TEXT, IMAGE ou VIDEO avec le lien signé ; le suivi le publie quand il est prêt.
        Carrousel : conteneurs des éléments d'abord, le CAROUSEL est créé par le suivi."""
```

**Date, décideur, changement de cap** — `cm/src/ui/ConsentBanner.tsx`

```tsx
// avant
// Au bon moment seulement (Nathan, 04/12/2026) : juste après un moment positif (askConsent, analytics.ts), ou, pour un
// visiteur de la page d'accueil (`landing`), après 20 s.
// après
// Affiché après un moment positif (askConsent) ou, sur la page d'accueil, après 20 s : demandé à froid, il est refusé.
```

**Journal de versions dans une docstring** — `api/src/cm/apps/community/keywords/service.py`

```python
# avant
Depuis le 02/12/2026 :
- `match` : « word » (défaut, ci-dessus) ou « exact » : … ; depuis le
  03/12/2026, politesse dans les langues courantes et mots d'une demande ignorés aussi …
# après
`match` : « word » (défaut) ou « exact ». En « exact », le commentaire sans @mentions, émojis, ponctuation,
formules de politesse ni mots de demande doit être exactement l'un des mots de la règle.
```

**Audit et rétrocompatibilité racontée** — `api/src/core/errors.py`

```python
# avant
"""Contrat d'erreur API unifié (PR-09, audit §3.6).

TOUTE réponse d'erreur de l'API expose désormais un corps `{detail, code, message}` :
# après
"""Contrat d'erreur de l'API : toute réponse d'erreur a le corps `{detail, code, message}`.
```

**Historique recopié trois fois** — `shared/cm-core/socle/groups.ts` (et ses copies)

```ts
// avant
// Depuis la fusion du 01/12/2026 (docs/CM_FUSION_SPEC.md) : partager = ajouter quelqu'un à un groupe ; un groupe
// appartient à une personne et ne contient que des comptes de cette personne (même tiroir, `org_id`).
// après
// Un groupe appartient à une personne et ne contient que ses comptes ; partager = ajouter quelqu'un au groupe
// (docs/CM_FUSION_SPEC.md).
```

**Paraphrase** — `api/src/models/cm.py`, `api/src/cm/platforms/youtube.py`

```python
# avant
    caption = Column(Text, nullable=True)                # légende par défaut
            for r in replies:                                                  # réponses du fil
# après
    caption = Column(Text, nullable=True)
            for r in replies:
```

**À garder, reformulé** — le « pourquoi » non évident, sans le mot « avant » :

```python
# api/src/cm/platforms/instagram.py
# avant
            # Limite de 100 publications par 24 h : vérifiée avant (sinon Meta télécharge la vidéo pour rien).
# après
            # Limite de 100 publications par 24 h : vérifiée en premier, sinon Meta télécharge la vidéo pour rien.

# api/src/main.py
# avant
# Avant cm_inbox : POST /api/cm/comments/{id}/{action} y capturerait des chemins d'étiquettes (docs/CM_FLAGS.md).
# après
# Monté en premier : POST /api/cm/comments/{id}/{action} de cm_inbox capturerait des chemins d'étiquettes (docs/CM_FLAGS.md).
```

Les deux disent « avant » au sens d'un ordre, pas d'historique : on les reformule, car la règle automatique signale le
mot quel que soit son sens.

**Compatibilité légitime** — `mobile/src/lib/api.ts` : un champ optionnel parce qu'un serveur plus ancien ne l'envoie pas
reste documenté tant que le repli existe, en disant quand le retirer :

```ts
/** `*_gained` : absent si l'API ne le calcule pas ; à rendre obligatoire quand la version minimale de l'API l'envoie. */
```

### Nettoyage du stock

Les fichiers existants se nettoient quand une étape de migration les déplace, ou dans une PR dédiée par dossier, en
commençant par les fichiers qu'aucune branche ouverte ne touche. Les commentaires de `shared/cm-core/` se corrigent à la
source, puis `node shared/sync.mjs`.
