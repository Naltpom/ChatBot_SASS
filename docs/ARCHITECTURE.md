# Architecture de cm

cm est une famille d'apps servie par une même API, un même site (cm.chapote.fr) et une même app mobile (« Chapote CM ») :

| id | nom | rôle | accès |
|---|---|---|---|
| `content` | Content Manager | planning, rédaction, publication, brouillons, bibliothèque, statistiques | membres |
| `community` | Community Manager | commentaires, messages, mots-clés, étiquettes, références | membres |
| `clip` | Clip Maker | découpe de vidéos longues en clips | sur invitation, admins de CM par défaut (feature `app_clip`) |
| `chain` | Chain Maker | automatisations « Quand / Et si / Alors » | admins de CM par défaut (feature `app_chain`) |

Content et Community forment une seule **maison** : même espace de comptes, même puce « Afficher », mais chacune sa
barre (app) et son menu (site). Les quatre apps ont chacune leur entrée dans le **lanceur**, qui apparaît dès que la
personne a au moins deux apps : Content et Community comptent pour deux. Les features `app_content` et `app_community`
(tout le monde) ne règlent que l'interface ; `app_clip` ouvre Clip à la personne qui l'a, `clip_relay` y ajoute la
recherche et les liens YouTube.

Le site (`cm/`) et l'app (`mobile/`) sont deux interfaces distinctes. La logique pure, les types de l'API, les chemins
d'API et les textes communs vivent dans `shared/cm-core/`, recopié dans chaque projet par `shared/sync.mjs`.

Objectif de la structure : **une feature tient dans un préfixe par couche**. Une PR de feature se relit en regardant les
chemins de son app ; le socle commun est l'exception, annoncée comme telle.

## 1. Vocabulaire

| terme | sens |
|---|---|
| app | une des quatre entrées du lanceur (`content`, `community`, `clip`, `chain`) |
| zone | partie de l'interface qui n'est pas une app : `espace` (comptes, partage, réglages, notifications), `admin` (administration de la plateforme), `accueil` (pages hors connexion) |
| feature | sous-dossier d'une app ou d'une zone (`community/inbox`, `content/planning`) ; même nom dans toutes les couches |
| socle | ce que toutes les apps utilisent : `core/` (copie de shared), `lib/`, `ui/`, `shell/` côté front ; `src/cm/core/`, `src/cm/platforms/` côté API (dossiers cibles ; avant leur étape, voir §6 pour classer un fichier actuel) |
| registre | la liste des manifestes d'un runtime : `cm/src/apps/index.ts`, `mobile/src/apps/index.ts`, `api/src/cm/apps/registry.py` (créés aux étapes 4, 6 et 7) |
| superadmin | admin de cm : `memberships.require_admin("cm")` |

Noms de feature (anglais, kebab-case, identiques partout) :

- `content/` : `planning`, `composer`, `drafts`, `library`, `storage`, `setup`, `insights` (statistiques et vidéos)
- `community/` : `inbox`, `keywords`, `flags`, `references`, `messages`
- `clip/` : `jobs`, `editor`
- `chain/` : `rules`
- `espace/` : `accounts`, `sharing`, `settings`, `notifications`, `news`, `assistant`
- `admin/` : `users`, `beta`, `legal`, `news`, `stories`, `analytics`, `journeys`
- `accueil/` : `landing`, `promo`, `legal`, `auth`, `waitlist`, `parcours`

## 2. Arborescence cible

Arborescence cible : seules les étapes « fait » du §7 existent. Avant, le code est aux emplacements actuels listés dans
[CONVENTIONS.md](CONVENTIONS.md#état-de-la-migration).

### shared/

```
shared/
  cm-core/                      source unique, pur TypeScript : ni React, ni fetch, ni window, ni API native
    socle/                      types*.ts api-paths.ts platforms.ts accounts.ts spaces.ts groups.ts stats.ts apps.ts…
                                (+ *.test.ts) : ce que plusieurs apps ou les types de l'API lisent
      i18n.en.ts                textes communs au site et à l'app
    apps/
      content/app.ts            identité de l'app (AppDef), lue par socle/apps.ts
      content/planning/         planning-nav.ts planning-card-scope.test.ts i18n.en.ts
      content/composer/         post-kinds*.ts post-preview… (+ tests)
      community/app.ts
      clip/app.ts clip/jobs/ clip/editor/
      chain/app.ts chain/rules/
      espace/ admin/ accueil/   logique propre à une zone (réglages, fiche d'une personne, pages publiques)
  sync.mjs                      copie récursive shared/cm-core/** → cm/src/core/** et mobile/src/core/** ; --check
  tools/
    check-arch.mjs              règles d'import, routes minces, préfixes de PR, commentaires des lignes ajoutées
    arch-baseline.json          écarts tolérés ; la liste ne peut que diminuer
```

### cm/src/ (site)

```
cm/src/
  main.tsx                      démarrage seul : hydrateRoot ou createRoot(<Shell/>)
  prerender.tsx
  core/                         COPIE GÉNÉRÉE de shared/cm-core (jamais éditée)
  lib/                          socle technique sans écran
    http.ts                     fetch, erreurs, jeton
    session.tsx hooks.ts format.ts analytics.ts version.ts features.ts
    webpush.ts webauthn.ts qr.ts palette.ts
    i18n/index.ts               t() ; fusionne lib/i18n/en/*.ts, core/**/i18n.en.ts et APPS[].i18n
    i18n/en/common.ts navigation.ts
  ui/                           composants sans métier : ui.tsx confirm.tsx list.tsx ActionMenu MoreMenu
                                PlatformLogo GroupAvatar DateParts Sheet Icon
  shell/                        Shell.tsx Layout.tsx routes.tsx nav.ts (+ test) Launcher.tsx ScopeBar.tsx
                                NotificationBell.tsx StorageGate.tsx LegalBanner.tsx
  apps/
    define.ts                   type AppManifest, defineApp()
    index.ts                    export const APPS = [content, community, clip, chain, espace, admin, accueil]
    content/
      manifest.ts
      api.ts                    appels de l'app (posts, brouillons, Drive, bibliothèque, statistiques)
      planning/                 index.ts PlanningPage.tsx PlanningParts.tsx PlanningMenu.tsx planning-menu.ts (+ test) i18n.en.ts
      composer/                 index.ts ComposerPage.tsx compose.ts compose-kinds.ts (+ test) manual.ts handoff.ts parts.tsx i18n.en.ts
      drafts/                   index.ts DraftsPage.tsx DraftLink.tsx RecipeSheet.tsx ReviewSheet.tsx
      library/                  index.ts LibraryPage.tsx FramePicker.tsx drive-return.ts (+ test) StoragePage.tsx
      insights/                 index.ts StatsPage.tsx VideosPage.tsx VideoSheet.tsx ViewsChart.tsx StatsTabs.tsx youtube-analytics.ts (+ test)
    community/
      manifest.ts
      api.ts                    inbox, messages, mots-clés, références, étiquettes
      inbox/                    index.ts CommentsPage.tsx CommentCard.tsx comment-merge.ts (+ test) InboxViews.tsx InboxSort.tsx i18n.en.ts
      keywords/                 index.ts KeywordRules.tsx keyword-text.ts
      flags/                    index.ts EtiquettesPage.tsx Flags.tsx i18n.en.ts
    clip/
      manifest.ts api.ts
      jobs/                     index.ts ClipMakerPage.tsx i18n.en.ts
      editor/                   index.ts Editor.tsx clip-logic.ts (+ test)
    chain/
      manifest.ts api.ts
      rules/                    index.ts RulesPage.tsx RulePage.tsx i18n.en.ts
    espace/                     zone : accounts/ sharing/ settings/ news/ notifications/
    admin/                      zone : users/ beta/ legal/ news/ stories/ analytics/ journeys/ admin.css
    accueil/                    zone : landing/ promo/ legal/ auth/ waitlist/ parcours/ maintenance/
```

### mobile/src/ (app Expo)

```
mobile/src/
  app/                          expo-router : routes MINCES uniquement
    _layout.tsx                 Stack racine ; Stack.Screen générés depuis APPS[].screens
    (tabs)/_layout.tsx index.tsx stats.tsx publish.tsx drafts.tsx clip.tsx chain.tsx inbox.tsx comments.tsx
           keyword.tsx messages.tsx assistant.tsx library.tsx
    (content)/new.tsx post/[id].tsx asset/[id].tsx storage.tsx setup/drive.tsx setup/first-video.tsx videos.tsx
              video/[id].tsx
    (espace)/accounts.tsx account-sheet/[key].tsx people.tsx settings/… activity.tsx whats-new.tsx
    (admin)/admin/…
    (clip)/clip/[id].tsx
    (chain)/chain/[id].tsx chain/edit.tsx
    login.tsx auth.tsx oauth-return.tsx +native-intent.tsx onboarding.tsx welcome.tsx join.tsx …
  core/                         COPIE GÉNÉRÉE de shared/cm-core
  lib/                          socle technique : http.ts session.tsx auth.ts route-logic.ts push.ts upload.ts
                                analytics.ts app-update.tsx store-update.tsx app-info.ts features.ts nav-logic.ts
                                i18n/index.ts i18n/en/*.ts
  ui/                           kit, thème, icônes, dialogues
  shell/                        Gate.tsx TabsLayout.tsx Launcher.tsx ScopeBar.tsx PortalScreen.tsx
  apps/
    define.ts index.ts          export const APPS = [content, community, clip, chain, espace, admin]
    parts.ts                    parties prêtées d'une app à une autre (lib/app-parts.ts)
    content/                    manifest.ts planning/ (compositeur, fiche, brouillons) library/ setup/ insights/
    community/                  manifest.ts inbox/ keywords/
    clip/                       manifest.ts api.ts jobs/
    chain/                      manifest.ts api.ts rules/
    espace/                     accounts/ sharing/ settings/ notifications/ news/ assistant/
    admin/                      api.ts home/ users/ legal/ news/ stories/
    accueil/                    zone sans manifeste (écrans déclarés par Gate) : auth/ waitlist/ maintenance/ onboarding/
```

Un fichier de route ne contient qu'un réexport et ses options de navigation :

```tsx
export { default } from '../../apps/content/composer/ComposerScreen'
```

Les onglets de toutes les apps sont dans le seul groupe `(tabs)` : un seul navigateur d'onglets, dont la barre montre
ceux de l'app ouverte, garde une seule conversation de l'Assistant et ne rouvre jamais l'app précédente au retour.
Les groupes `(content)`, `(clip)`… rangent les écrans posés par-dessus sans changer les adresses : `+native-intent.tsx`
et les `intentFilters` d'`app.json` restent valables. Les noms de `Stack.Screen` prennent le groupe (`(content)/new`).

### api/

```
api/src/
  main.py                       monte le socle, puis for r in registry.routers(): app.include_router(r)
  cm/
    core/                       deps.py (get_cm_user, get_cm_actor, get_routine_user, capture_account_scope, launch_gate)
                                tenant.py (Tenant, tenant, tenant_of) access.py features.py launch.py identity.py
                                push.py notif_catalog.py notif_prefs.py notif_email.py paging.py storage.py
                                temp_storage.py oauth.py account_data.py
    platforms/                  base.py instagram.py youtube.py tiktok.py threads.py facebook.py podcast.py registre
    apps/
      define.py                 @dataclass CmApp(id, kind, routers, feature, model_modules, jobs, notif_kinds)
      registry.py               APPS = (content.APP, community.APP, clip.APP, chain.APP, espace.APP, admin.APP)
      content/                  __init__.py (APP) posts/ calendar/ drafts/ stats/ archive/ library/ manual/ exports/ recipe/
      community/                __init__.py inbox/ flags/ keywords/ references/ meta/
      clip/                     __init__.py jobs/ … worker.py (python -m src.cm.apps.clip.worker)
      chain/                    __init__.py router.py service.py schemas.py models.py engine.py
      espace/                   team/ sharing/ invite_links/ account_requests/ mobile/ passkey/ biometric/ notifications/ assistant/
      admin/                    admin/ admin_public/ analytics/ user_stories/ changelog/ legal/ journeys/
  models/                       modèles existants (enregistrés par models/__init__.py)
api/alembic/versions/           une seule head ; nom <date>_<rev>_<app>_<sujet>.py, <date> = jour de création, jamais
                                dans le futur ni avant celle de la migration parente
api/tests/
  helpers/                      aides et fixtures partagées entre fichiers de test (importées, jamais un test_*.py)
  cm/conftest.py                fixtures communes (cmenv, service, client, user)
  cm/core/  cm/apps/<app>/<feature>/test_*.py
  test_architecture.py          règles d'import Python (ast) + architecture_baseline.json
  test_routes_snapshot.py       liste ordonnée (méthodes, chemin) de app.routes = routes_snapshot.txt
```

Chaque feature API contient `router.py` (FastAPI, minces), `service.py` (règles, accès base), `schemas.py` (Pydantic),
et au besoin `jobs.py`, `models.py`.

## 3. Règles de dépendance

### Front (site et app)

| depuis | peut importer |
|---|---|
| `core/` (copie de shared) | `core/` seulement |
| `lib/` | `core/`, bibliothèques |
| `ui/` | `core/`, bibliothèques ; jamais `lib/session`, `apps/`, `shell/` |
| `apps/<app>/<feature>/` | `core/`, `lib/`, `ui/`, son app, `apps/espace/<f>/index.ts` |
| `apps/espace/` | `core/`, `lib/`, `ui/` ; aucune app |
| `shell/` | `apps/index.ts`, `core/`, `lib/`, `ui/` |
| `mobile/src/app/**` | un seul réexport depuis `apps/` ou `shell/` |

- **Aucun import entre deux apps.** Un besoin commun descend dans `ui/` (composant sans métier), `lib/` (technique) ou
  `shared/cm-core/socle/` (règle pure).
- **Entre features d'une même app**, on importe seulement l'`index.ts` de la feature ; le reste du dossier est privé.
- Les zones `admin` et `accueil` ont les mêmes droits qu'une app.
- Imports relatifs, sans alias. Un fichier de logique testé par `node --test` importe avec l'extension `.ts`.

### API

- `router.py → service.py → models`. Un service n'importe jamais un routeur ; un routeur n'importe jamais un autre
  routeur.
- Les dépendances FastAPI communes viennent de `src/cm/core/deps.py`, le tenant de `src/cm/core/tenant.py`.
- `src/cm/apps/<A>` n'importe jamais `src/cm/apps/<B>`. Un besoin commun va dans `src/cm/core` ou `src/cm/platforms`.
- Pas de nouvel import à l'intérieur d'une fonction. Les cycles existants sont dans la baseline, qui ne peut que diminuer.
- Toute route d'une app garde ses propres contrôles. Noms du socle cible (étapes 4 et 12) : `Depends(launch_gate)`,
  `require_feature('app_<id>')`, `require_admin('cm')`. Aujourd'hui : `Depends(cm_launch_gate)`
  (`src/cm/core/launch.py: gate`) au niveau du routeur, `memberships.require_admin("cm")` pour l'admin, et la porte
  propre au module quand il en a une (ex. `cm_flags.require_feature`). L'API ne fait jamais confiance au filtrage du
  front.

### Vérification

À partir de l'étape 0, qui crée ces outils :

- `node shared/tools/check-arch.mjs` (jobs CI `cm-web` et `mobile`) : sens des imports web et mobile, routes minces,
  préfixes touchés par la PR, commentaires des lignes ajoutées.
- `api/tests/test_architecture.py` (pytest) : service → routeur, import dans une fonction, app → autre app.
- Les deux lisent une baseline. Un écart corrigé retire sa ligne ; une ligne ajoutée fait échouer la CI.

Jusque-là, ces règles se vérifient à la relecture (`docs/REVIEW.md`).

## 4. Registre des apps

Cible créée aux étapes 4 (API), 6 (site) et 7 (app). Chaque app (ou zone) déclare un manifeste dans son dossier. Un registre par runtime liste les manifestes ; la coque, la
navigation, les droits, les notifications et les traductions en sont tous dérivés. Aucun fichier du socle ne nomme une app.

### Identité commune

```ts
// shared/cm-core/apps/chain/app.ts
export const CHAIN = {
  id: 'chain', label: 'Chain Maker', kind: 'app', maison: null, feature: 'app_chain', access: 'cm_admins',
} as const
```

`kind: 'app'` pour les quatre apps du lanceur, `kind: 'zone'` pour `espace`, `admin`, `accueil`. Le lanceur, `config.apps`
et les droits ne lisent que les `kind: 'app'`.

### Site

```ts
// cm/src/apps/chain/manifest.ts
export default defineApp({
  ...CHAIN, icon: 'bolt',
  routes: [
    { path: '/chain', page: () => import('./rules/RulesPage.tsx'), title: 'Chaînes' },
    { path: '/chain/:id', page: () => import('./rules/RulePage.tsx'), title: 'Chaîne', back: '/chain' },
  ],
  nav: [{ to: '/chain', label: 'Chain Maker', icon: 'bolt', zone: 'launcher' }],
  notifKinds: { chain_failed: { icon: 'bolt', to: id => `/chain/${id}` } },
  i18n: [rulesEn],
})
```

Dérivés : `shell/routes.tsx` construit les `<Route>` ; `shell/nav.ts` construit `pageTitle()` et `backTo()` (une seule
table de titres) ; `Layout.tsx` et `Launcher.tsx` lisent `nav` par zone (`main`, `manage`, `me`, `launcher`) ;
`NotificationBell` lit `notifKinds` ; `lib/i18n` fusionne `i18n`. Une app est visible si `config.apps[id]` est vrai.

### App mobile

```ts
// mobile/src/apps/chain/manifest.ts
export default defineApp({
  ...CHAIN, icon: 'bolt', home: '/chain',
  screens: [{ name: '(chain)/chain/[id]', options: { title: 'Automatisation' } },
    { name: '(chain)/chain/edit', options: { title: 'Automatisation' } }],
  tabs: [{ name: 'chain', href: '/chain', label: 'Automatisations', icon: 'bolt' }],
  notifKinds: { chain_failed: { icon: 'bolt' } }, i18n: [rulesEn],
})
```

Metro n'a pas de glob : écrans et dictionnaires passent par des imports explicites dans le manifeste. Les `tabs` d'une
app sont des routes du groupe `(tabs)` et forment sa barre du bas (l'Assistant en dernier) ; ses `screens` s'ouvrent
par-dessus, sans barre, avec une flèche retour.

### API

```python
# api/src/cm/apps/chain/__init__.py
APP = CmApp(
    id="chain", kind="app", routers=[router.router],
    feature=Feature(key="app_chain", label="Chain Maker", description="Automatisations", auto_text="Admins de CM", auto=_cm_admin),
    model_modules=("src.cm.apps.chain.models",), jobs=(engine.tick,), notif_kinds=("chain_failed",),
)
```

Dérivés : `main.py` monte `registry.routers()` dans l'ordre déclaré (Community déclare `flags` avant `inbox`) ;
`cm/core/features.py` construit `REGISTRY` = features du socle + features des apps (réglables dans Administration →
Utilisateurs) ; `GET /api/cm/config` renvoie `apps: {id: bool}` ; le tick de `cm_jobs` appelle les `jobs` ;
`notif_catalog` accepte les `notif_kinds` ; `alembic/env.py` importe le registre après `src.models`, ce qui charge les
`model_modules` (contrôle : `alembic check` sans différence).

### Ajouter une app

Une PR de Chain Maker touche :

- `shared/cm-core/apps/chain/**` et ses copies générées ;
- `cm/src/apps/chain/**`, `mobile/src/apps/chain/**`, `mobile/src/app/(chain)/**` ;
- `api/src/cm/apps/chain/**`, `api/tests/cm/apps/chain/**`, une migration alembic ;
- une ligne dans chacun des trois registres.

`check-arch` (à partir de l'étape 0) vérifie ces préfixes : si la PR touche `shell/`, `main.py`, `nav.ts`, `features.py` ou `notif_catalog.py`,
le registre est incomplet et doit être corrigé dans une PR de socle séparée.

Cohérence des registres : `cm/src/apps/apps.test.ts` vérifie que chaque route a une page existante (`fs.existsSync`),
chaque entrée de nav une route, chaque route un titre, aucun chemin en double ; `api/tests/cm/core/test_registry.py`
vérifie que les id du registre Python sont ceux de `shared/cm-core/apps/*/app.ts` (lus par expression régulière).

## 5. Tests

| couche | emplacement | commande |
|---|---|---|
| shared | `*.test.ts` à côté du fichier, exécutés dans cm et mobile via la copie | `npm test` (cm, mobile) |
| site | `*.test.ts` à côté du fichier | `cd cm && npm test` |
| app | `*.test.ts` à côté du fichier | `cd mobile && npm test` |
| API | `api/tests/cm/apps/<app>/<feature>/test_*.py` ; socle et chapote.fr encore à plat dans `api/tests/test_*.py` ; fixtures dans `api/tests/conftest.py` et `api/tests/real_db.py`, aides partagées dans `api/tests/helpers/` | `cd api && python -m pytest -q` |

Aucun import entre fichiers de test (`test_architecture.py` le vérifie) ; une aide ou une fixture partagée va dans
`api/tests/helpers/`. Toute
logique testable sort du composant dans un `*-logic.ts`.

## 6. Une PR = une feature

- Une PR de feature touche seulement les préfixes de son app : `shared/cm-core/apps/<app>/`, `cm/src/apps/<app>/`,
  `mobile/src/apps/<app>/`, `mobile/src/app/(<app>)/`, `api/src/cm/apps/<app>/`, `api/tests/cm/apps/<app>/`, les copies
  générées et ses migrations.
- Toucher `core/`, `lib/`, `ui/`, `shell/`, `shared/cm-core/socle/`, un registre ou `main.py` fait une **PR de socle**,
  séparée et annoncée comme telle dans son titre, sauf la ligne d'enregistrement d'une nouvelle app
  (`cm/src/apps/index.ts`, `mobile/src/apps/index.ts`, `api/src/cm/apps/registry.py`), qui fait partie de la PR de
  l'app.
- Avant l'étape qui crée le dossier d'une app, un fichier actuel appartient à la feature que lui attribuent les étapes
  9, 10 ou 13 ; un fichier qu'elles ne citent pas est du socle.
- Une PR = une user story cm, passée `idea → planned → in_progress → done`. Branche dédiée, PR ouverte quand Nathan la
  demande, jamais de réécriture d'historique.
- Une PR de déplacement contient un commit de déplacement pur : les `git mv` et la mise à jour des
  `eslint-suppressions.json` de [BONNES-PRATIQUES §8.5](BONNES-PRATIQUES.md#85-fichier-déplacé), sans autre modification
  (`git diff -M --stat` : renommages ≥ 90 %), puis un commit qui nettoie les commentaires des fichiers déplacés. Le
  découpage d'un fichier et la correction des violations gelées du code extrait
  ([BONNES-PRATIQUES §8.5 bis](BONNES-PRATIQUES.md#85-bis-code-extrait-vers-un-autre-fichier)) vont dans ce commit de
  nettoyage, après le commit de déplacement pur, si le cliquet reconnaît encore le déplacement entre la base et l'arbre
  final (fichier semblable à 50 % au moins, ou paire de nom de base unique) ; sinon le découpage passe dans la PR
  suivante.
- Avant un déplacement, `git diff --name-only master...origin/<branche>` pour chaque branche ouverte : on déplace d'abord
  les fichiers qu'aucune branche ne touche.
- Checklist de `.github/pull_request_template.md` (créé à l'étape 0) : user story, type (feature ou socle), préfixes touchés,
  `node shared/sync.mjs --check`, snapshot des routes, baseline mise à jour.

## 7. Plan de migration

Chaque étape est une PR (ou une série de PR courtes), mergeable seule, CI verte. Sa ligne `Statut : à faire |
en cours (<branche>) | fait` est tenue à jour par la PR de l'étape. Chaque étape qui déplace un fichier
supprime aussi ses commentaires d'historique (voir [CONVENTIONS.md](CONVENTIONS.md#commentaires)) et retire de la
baseline les écarts qu'elle corrige.

Vérifications communes : `node shared/sync.mjs --check` ; cm : `npm test`, `npm run i18n:check`, `npm run build` ;
mobile : `npm run typecheck`, `npm test`, `npm run i18n:check` ; cm et mobile : `npm run lint` ;
`node shared/bonnes-pratiques.mjs cliquet --base origin/master` ; API : `python -m pytest -q` avec `REQUIRE_REAL_DB=1` ;
`node shared/tools/check-arch.mjs` à partir de l'étape 0.

### Compatibilité pendant la migration

- **API** : un module Python déplacé laisse à son ancien chemin un alias de module complet
  (`sys.modules[__name__] = nouveau_module`), pour que les monkeypatch et les branches ouvertes continuent de marcher.
  Chaque alias est listé dans `architecture_baseline.json` et retiré à l'étape 15.
- **Web** : un fichier déplacé que des branches ouvertes importent garde un réexport (`export * from`) à l'ancien
  chemin, listé dans `arch-baseline.json`, retiré à l'étape 15.
- Aucun autre fichier de compatibilité.

### Étape 0 — Garde-fous

- Statut : fait
- Fichiers : `docs/ARCHITECTURE.md`, `docs/CONVENTIONS.md`, `shared/tools/check-arch.mjs`, `shared/tools/arch-baseline.json`,
  `api/tests/test_architecture.py`, `api/tests/architecture_baseline.json`, `api/tests/test_routes_snapshot.py`,
  `api/tests/routes_snapshot.txt`, `.github/pull_request_template.md`, `.github/workflows/ci.yml` (étape check-arch dans
  `cm-web` et `mobile`), `CLAUDE.md` (check-arch dans le tableau « Vérifications »).
- Baseline API des imports service → routeur : `cm_access`, `cm_archive`, `cm_account_data`, `cm_oauth`, `cm_push`,
  `cm_jobs`, `cm_share`, `cm_provisional`, `platforms/tiktok`, `platforms/youtube`, `action_executor`, `bot_service`,
  `tiktok_jobs`.
- Le snapshot fige l'ordre `cm_flags` avant `cm_inbox`.
- La règle des commentaires ne lit que les lignes ajoutées ; elle avertit jusqu'à l'étape 15, puis bloque.
- Vérification : les deux checkers et pytest passent sur `master` avant d'ouvrir la PR.
- Fin : CI verte, baselines complètes, user story « Architecture cm » créée.

### Étape 1 — Variante mobile « preview »

- Statut : en cours
- Fichiers : `mobile/app.config.js`, `mobile/eas.json`, `mobile/README.md`, `mobile/src/lib/app-config.test.ts` ;
  retour de connexion vers le schéma de la build et préversion hors PostHog, d'après l'identifiant natif de la build :
  `mobile/src/lib/auth.ts`, `mobile/src/lib/session-logic.ts` (+ test), `mobile/src/lib/analytics.ts`,
  `mobile/src/app/auth.tsx`, `mobile/src/app/+native-intent.tsx`, `api/src/cm/apps/espace/mobile/router.py`,
  `api/tests/cm/apps/espace/mobile/test_cm_mobile.py`.
- `APP_VARIANT=preview` (`app.config.js`) : nom « Chapote CM Préversion », package Android et bundle iOS
  `fr.chapote.cm.preview`, schéma `chapotecmpreview`, icône adaptative distinguée par sa couleur de fond (fond uni
  `#5E4AE3` à la place de l'image), `google-services.json` propre (`GOOGLE_SERVICES_JSON_PREVIEW`, aucun sinon),
  `intentFilters` vides, pas de clé PostHog. Sans la variable, la config de production est inchangée.
- `eas.json` : profil de build `preview-store` (`APP_VARIANT=preview`, environnement `preview`, canal
  `preview-store`) et profil de soumission `preview-store` (piste interne, `releaseStatus: draft`). Le profil
  `preview` (APK interne, canal `preview-build`) construit `fr.chapote.cm` et ne s'installe pas à côté du store.
- Hors dépôt : liste « À faire hors du dépôt » de
  [mobile/README.md, « Préversion installable à côté »](../mobile/README.md#préversion-installable-à-côté).
- Vérification : `npx expo config --type public` avec et sans `APP_VARIANT=preview` ; sans la variable, la config de
  production est identique. Build `preview-store` installé à côté de la version du store.
- Fin : les deux apps coexistent sur un téléphone, notifications comprises.

### Étape 2 — shared/cm-core rangé, sync récursif

- Statut : fait
- Fichiers : `shared/sync.mjs`, `shared/cm-core/**` (`git mv` vers `socle/` et `apps/<app>/`), copies `cm/src/core/**`
  et `mobile/src/core/**`, imports qui lisent `core/`, `mobile/tsconfig.json` (alias `@/*` retiré).
- Identités `shared/cm-core/apps/*/app.ts` tirées du registre `shared/cm-core/socle/apps.ts`, règles du lanceur dans `socle/`.
- Vérification : `--check` signale aussi les sous-dossiers en trop ; tests cm et mobile au même nombre (+ nouveaux) ; tsc.
- Fin : aucun fichier `.ts` à la racine de `shared/cm-core/`.

### Étape 3 — i18n par dossier

- Statut : fait
- Fichiers : `cm/src/i18n/**` → `cm/src/lib/i18n/**`, `mobile/src/i18n/**` et `mobile/src/lib/i18n.ts` →
  `mobile/src/lib/i18n/**`, `cm/scripts/i18n-check.mjs`, `mobile/scripts/i18n-check.mjs`.
- Le chargeur fusionne `lib/i18n/en/*.ts`, `core/**/i18n.en.ts` et les dictionnaires des manifestes ; les deux
  `i18n-check` lisent tous les `i18n.en.ts`.
- Vérification : `npm run i18n:check` (« Toutes les traductions sont là. ») ; le pré-rendu charge les dictionnaires.

### Étape 4 — Registre API (socle)

- Statut : fait
- Fichiers : `api/src/cm/apps/{define,registry}.py`, `api/src/cm/apps/*/__init__.py` (référencent les routeurs actuels),
  `api/src/main.py`, `api/src/services/cm_features.py` → `api/src/cm/core/features.py`, `api/src/routers/cm.py`
  (`/config` seulement), `api/src/cm/core/notif_catalog.py`, `api/alembic/env.py`, `api/tests/cm/core/test_registry.py`.
- Features `app_content`, `app_community`, `app_clip` et `app_chain` reprises telles quelles de `services/cm_features.py`
  (étape 8) : aucun changement de droits visible.
- Vérification : mêmes routes dans `routes_snapshot.txt`, regroupées par app ; chaque chemin rejoué contre l'ancien
  et le nouvel ordre tombe sur la même route ; `alembic check` sans différence.

### Étape 5 — Socle web

- Statut : fait
- Fichiers : `cm/src/*.ts` du socle → `cm/src/lib/` (`http.ts` tiré de `api.ts`, session, hooks, format, analytics,
  webpush, webauthn, palette, appearance, features, version, qr) ; `cm/src/components/{ui,confirm,list,ActionMenu,
  PlatformLogo,GroupAvatar,DateParts}.tsx` → `cm/src/ui/` ; `MoreMenu` extrait de `CommentCard.tsx` vers `ui/` ;
  `StepUp` ne dépend plus de `pages/auth/TwoFactor`.
- Vérification : build complet (tsc, vite, ssr, prerender), aucun changement de rendu.

### Étape 6 — Coque et registre web

- Statut : fait
- Fichiers : `cm/src/main.tsx`, `cm/src/nav.ts` → `cm/src/shell/nav.ts` (+ test), `cm/src/components/Layout.tsx` →
  `cm/src/shell/Layout.tsx`, `cm/src/components/Launcher.tsx` → `cm/src/shell/Launcher.tsx`, `cm/src/shell/routes.tsx`,
  `NotificationBell`, `cm/src/apps/{define,index}.ts`, `cm/src/apps/*/manifest.ts` (pointent encore vers `pages/…`),
  `cm/src/apps/apps.test.ts`.
- Une seule table de titres.
- Vérification : test d'équivalence — chaque adresse actuelle (dont `/accounts`, `/a-valider`, `/admin/proto-cut`) a le
  même titre, le même retour et la même page ; tour manuel des menus ordinateur et téléphone.

### Étape 7 — Socle et registre mobile

- Statut : fait
- Fichiers : `mobile/src/ui/ScopeBar.tsx` et `mobile/src/features/apps/Launcher.tsx` → `mobile/src/shell/`, `Gate` →
  `mobile/src/shell/Gate.tsx`, `mobile/src/app/(tabs)/_layout.tsx` → `mobile/src/shell/TabsLayout.tsx` (la route
  réexporte), logique d'espaces lue dans `core/socle/spaces.ts`, `mobile/src/apps/{define,index}.ts` et
  `mobile/src/apps/*/manifest.ts` (écrans posés et onglets de chaque app), `mobile/src/apps/apps.test.ts`.
- `ui/` n'importe plus `lib/session` ni `features/`.
- Vérification : typecheck, tests (mêmes 40 écrans posés, mêmes onglets dans le même ordre) ; sur un build du profil
  `preview` (`fr.chapote.cm`, seul à avoir les liens vérifiés) : modales `new` et `post/[id]`, liens profonds,
  retour OAuth.

### Étape 8 — Lanceur (US cm 42)

- Statut : en cours (`claude/eloquent-tesla-573wkq`)
- Livrée avant les étapes 2 à 7, donc aux emplacements actuels ; les étapes 2, 4, 6 et 7 déplacent ces fichiers.
- Fichiers :
  - shared : `shared/cm-core/socle/apps.ts` (registre, préférences, règles du lanceur et du portail) + `apps.test.ts`,
    chemin `profileAppsPath()` dans `shared/cm-core/socle/api-paths.ts`, copies générées ;
  - API : `api/src/services/cm_features.py` (clés `app_*`), `api/src/routers/cm.py` (`/config` → `apps`),
    `api/src/cm/apps/espace/team/router.py` (`GET`/`PATCH /profile/apps`), `api/src/models/cm.py` (`CmProfile.apps_prefs`),
    migration `2026_12_07_c1a0de5e5541_espace_apps_prefs.py`, `api/tests/test_cm_apps.py` ;
  - site : `cm/src/api.ts`, `cm/src/components/Launcher.tsx`, `cm/src/components/Layout.tsx`, `cm/src/main.tsx`
    (accueil `/`, routes `/apps`, `/chain`, `/reglages/apps`), `cm/src/nav.ts`, `cm/src/pages/AppsPortalPage.tsx`,
    `cm/src/pages/ChainSoonPage.tsx`, `cm/src/pages/settings/AppsSettingsPage.tsx`, `cm/src/pages/settings/sections.ts`,
    `cm/src/pages/Settings.tsx`, `cm/src/pages/Comments.tsx` (`?vue=`), `cm/src/lib/i18n/en/apps.ts`, menus par app
    `cm/src/home-nav.ts` (+ test) ;
  - app : `mobile/src/lib/api.ts`, `mobile/src/features/apps/{Launcher.tsx,prefs.ts}`, `mobile/src/app/_layout.tsx`,
    `mobile/src/app/(tabs)/{_layout,index,drafts,clip,comments,inbox,messages,keyword}.tsx`,
    `mobile/src/features/apps/PortalScreen.tsx`, `mobile/src/app/chain.tsx`, `mobile/src/app/settings/{index,apps}.tsx`,
    `mobile/src/lib/nav-logic.ts` (+ test), `mobile/src/ui/AppTabBar.tsx`, `mobile/src/ui/ScopeBar.tsx`,
    `mobile/src/lib/unread.ts`, `mobile/src/lib/unread-store.ts` (+ test), `mobile/src/lib/i18n/en/apps.ts`,
    `mobile/src/lib/i18n/index.ts`. Le lanceur est dans `features/apps/` et non dans `ui/` : il lit la session.
- Chaque app disponible compte pour une, Content et Community en font deux : lanceur dès deux apps. Clip visible de
  qui a `app_clip` ; Chain visible quand `app_chain` est ouverte (admins de CM par défaut). Chain a sa liste
  d'automatisations, leur fiche et l'éditeur, sur l'API `/api/cm/chain/…` (moteur : étape 14).
- Même cadre pour toutes les apps : en-tête tuile ▾ du lanceur, titre, puce « Afficher » là où elle sert, cloche,
  avatar. Une barre du bas par app dans l'app (Chain : Automatisations · Assistant), un menu par app sur
  le site ; un seul groupe d'onglets `(tabs)` pour toutes les apps (groupes `(content)`, `(clip)`… des écrans posés :
  étapes 7 et 10).
- Une app de la maison retirée (`app_content` ou `app_community`) : ses écrans et sa ligne du lanceur disparaissent ;
  les deux retirées : la maison complète.
- Vérification : préproduction avec un membre (Content et Community : portail une fois, lanceur, une barre par app),
  un admin (quatre apps, ouverture sur la dernière app) et un compte à une seule app (ni lanceur ni portail) ; un lien
  profond n'est jamais détourné.

### Étape 9 — Web, une PR par feature

- Statut : fait
- Écart gardé dans `arch-baseline.json` : la planification des clips (`apps/clip/editor/Schedule.tsx`) et les parcours
  « planifier » et « discussion » (`apps/accueil/parcours/`) reprennent les formulaires de chaque réseau du compositeur
  de content (`apps/content/composer/platforms.ts`, `parts.tsx`, `ComposerPage.tsx`) ; ces formulaires descendront dans un socle commun aux deux apps quand son emplacement sera choisi (pas prévu au §2).
- Écart au §2 : `admin.css`, les pastilles et barres de progression (`cm/src/ui/pill.tsx`) sont dans `cm/src/ui/`, et
  l'accès superadmin avec re-vérification (`useAdmin`, `AdminGate`) dans `apps/espace/settings/`, car Clip Maker s'en
  sert aussi. Features d'admin en plus du §2 : `home` (tableau de bord), `site` (vision, fonctionnalités), `chain`
  (briques, plans, catalogue des automates).
- Écarts d'accueil : boutons Google et Apple dans `apps/espace/settings/` (connexion, et liaison Google de la
  bibliothèque) ; registre des parcours (`lib/journeys.ts`), liste d'attente (`lib/waitlist-logic.ts`), identité
  (`lib/identity.ts`) et `launch.css`, `journeys.css` dans `lib/` et `ui/`, lus par l'administration ; les pages
  publiques restent routées par `shell/Shell.tsx` (pré-rendu et hydratation), sans manifeste.
- Accueil : features `guides` (guides et pages « alternative ») en plus du §2 ; textes légaux (`*.md`) et leur
  registre restent dans `cm/src/legal/`, données lues aussi par l'administration, la coque, le pré-rendu et l'assistant
  (`api/scripts/cm_assistant/kb/`) ; pièces communes de la zone au niveau de l'app (`home.css`, `LegalFooter.tsx`,
  `LangSwitch.tsx`, `public-links.ts`) ; portail des apps et menus (`home-nav.ts`) dans `shell/`.
- Socle : appels communs à plusieurs apps dans `lib/api.ts` (comme `mobile/src/lib/api.ts`), notifications dans
  `lib/notifications-api.ts`, partie publique de l'administration (textes légaux, nouveautés, vision) dans
  `lib/admin-public-api.ts` ; sélecteurs de comptes, erreur de chargement et fenêtre d'accord des cookies dans `ui/` ;
  assistant et version dans `shell/` ; bandeau des textes légaux dans `apps/espace/settings/`, « aucun compte » dans
  `apps/espace/accounts/` ; `platform-parts.tsx` à côté du registre `platforms.ts`. Écart gardé :
  `ui/GroupAvatar.tsx` lit la session (groupes vus par la personne).
- Ordre : pour chaque app, la PR qui crée son dossier et son manifeste passe d'abord (étape 6) ; ensuite une PR par
  feature, ou par petit groupe de features nommé dans le titre et justifié dans la description. Features : content
  (`planning`, `composer`, `drafts`, `library`, `insights`), community (`inbox`, `keywords`, `flags`), clip (`jobs`,
  `editor` : `cm/src/clip/` → `cm/src/apps/clip/`, adresse `/clip-maker` gardée), espace, admin et accueil (une
  PR par sous-dossier de §2).
- La fiche vidéo de `insights` affiche les commentaires de la vidéo avec le composant de community `inbox` : la PR de
  `insights` règle ce besoin commun sans import entre les deux apps (§3).
- Fichiers : ceux de la feature dans `cm/src/pages/**`, `cm/src/components/**`, `cm/src/clip/**` ; ses appels tirés
  de `cm/src/api.ts` et `cm/src/api/*.ts` vers `cm/src/apps/<app>/api.ts` ; le manifeste de l'app pointe vers ses
  nouveaux fichiers dans la même PR.
- Ordre des apps choisi d'après les branches ouvertes ; clip seulement quand aucune branche ne touche `clip/`.
- Fin : `cm/src/pages/`, `cm/src/components/` et `cm/src/api.ts` n'existent plus.

### Étape 10 — Mobile, une PR par feature

- Statut : fait
- Comme sur le site : pastilles, interrupteur avec libellé et barres dans `mobile/src/ui/pill.tsx`, re-vérification
  de l'administration (`adminCall`, `StepUpHost`) dans `apps/espace/settings/` (Clip Maker s'en sert), partie publique
  des appels d'administration (nouveautés, textes légaux, re-vérification) dans `lib/admin-public-api.ts`.
- Clip Maker forme une seule feature `apps/clip/jobs/` (ses sous-dossiers `studio`, `project`, `parts`, `schedule`…
  s'importent en boucle), avec ses appels dans `apps/clip/api.ts`.
- Écrans hors connexion et d'inscription dans la zone `apps/accueil/` (comme sur le site) ; les étapes Drive, première
  vidéo et fin d'inscription vont à `apps/content/setup/`, « Quoi de neuf » à `apps/espace/news/`.
- Briques des listes communes à Community et Content : `ui/lists.tsx` (puces, tri, menu « … », vignette, en-tête de
  section) et `lib/list-hooks.ts` (pages, tri, liens) ; `ReferencesBox`, affiché par la fiche d'une publication,
  reste à content.
- Espace : podcasts dans `apps/espace/accounts/podcasts/` (comme sur le site), réglages IA & MCP avec l'Assistant dans
  `apps/espace/assistant/` (ils s'importent l'un l'autre), personnes et groupes dans `apps/espace/sharing/`. Communs à
  plusieurs apps : préférences d'ouverture des apps dans `lib/apps-prefs.ts`, comptes de la personne dans
  `lib/own-accounts.ts`, hauteur du bandeau légal dans `lib/legal-banner-inset.ts`, en-tête des étapes d'inscription
  dans `ui/steps.tsx`, portail des apps dans `shell/PortalScreen.tsx`.
- Content : `apps/content/planning/` garde ensemble le planning, le compositeur, la fiche d'une publication et les
  brouillons (ils s'importent en boucle) ; `library/`, `insights/` (Stats, Vidéos, fiche d'une vidéo) et `setup/` à
  part. Le stockage (Drive, espace Chapote) est dans `apps/espace/settings/`, comme sur le site. Contrôles de formulaire
  communs dans `ui/choices.tsx`, ouverture d'un lien dans `ui/open-link.ts`, nom des chiffres par plateforme dans
  `lib/views.ts`, tuile d'une app dans `ui/AppTile.tsx`.
- La fiche d'une vidéo affiche les commentaires par `lib/app-parts.ts` : Community les prête
  (`apps/community/inbox/comments-part.tsx`), `apps/parts.ts` les fournit au démarrage (importé par `shell/Gate.tsx`).
- Écarts : pas de groupes `(content)/`, `(espace)/`… dans `mobile/src/app/` (les noms des `Stack.Screen` changeraient
  avec eux) ; `lib/platforms-ui.tsx`, partagé par Content, Clip et Espace, importe encore le compositeur (baseline).
  Les liens de `+native-intent.tsx` n'ont pas été essayés sur un build `preview` : les adresses et les routes n'ont pas
  changé.
- Ordre : pour chaque app, la PR qui crée son dossier et son manifeste passe d'abord (étape 7) ; ensuite une PR par
  feature, ou par petit groupe de features nommé dans le titre et justifié dans la description. Features : content
  (`planning`, `library`, `storage`, `ExampleWeek`, `PlanningNudge`, `StartChecklist`, écran `new` découpé dans
  `composer/`, `post/[id]`, `drafts`, `asset/[id]`, `setup/*`, `insights` : onglet `stats`, `videos`, `video/[id]`),
  community (`inbox` et `keywords` : onglets `inbox`, `comments`, `keyword`, `messages` ; `ReferencesBox`), clip
  (onglet `clip`, `clip/[id]`, `features/clip/`), espace (comptes, partage, réglages, notifications, activité,
  nouveautés, assistant), admin.
- `mobile/src/features/insights/` sert aux deux apps : `CommentCard.tsx`, `keywords.tsx` et le regroupement des
  commentaires vont à community ; courbes, carte des créneaux et calculs des statistiques à `insights` de content.
  La fiche vidéo, qui affiche les commentaires, suit la règle du §3 (pas d'import entre deux apps).
- Chaque PR déplace les fichiers de sa feature depuis `mobile/src/features/` et `mobile/src/app/`, laisse des routes
  minces dans `mobile/src/app/(<app>)/` (écrans posés) ou `mobile/src/app/(tabs)/` (onglets) et met à jour le
  manifeste de l'app.
- Vérification : `nav-logic` testé sur les noms générés ; liens listés dans `+native-intent.tsx` essayés sur un build
  du profil `preview` (`fr.chapote.cm`, seul à avoir les liens vérifiés).
- Fin : `mobile/src/features/` n'existe plus ; `mobile/src/app/**` ne contient que des réexports.

### Étape 11 — Fixtures de test API

- Statut : fait. Plus aucun import entre fichiers de test : les aides et fixtures que d'autres tests importaient sont
  dans `api/tests/helpers/<module>.py`, les chemins du dépôt dans `api/tests/helpers/paths.py` (`TESTS_DIR`,
  `API_DIR`, `ROOT`) ; `test_architecture.py` refuse tout nouvel import d'un `test_*.py`.
- Les tests d'une feature déplacée à l'étape 13 ou 14 sont dans `api/tests/cm/apps/<app>/<feature>/` (Clip et Chain
  Maker au niveau de l'app, `chain/hooks/` à part). Restent dans `api/tests/` les tests du socle (accès, médias,
  plateformes, MCP, parcours…), rangés avec lui à l'étape 12, et ceux de chapote.fr.
- La CI répartit `find tests -name 'test_*.py'` sur ses 4 morceaux.

### Étape 12 — Socle API

- Statut : fait.
- `api/src/cm/core/` : `deps`, `tenant`, `access`, `launch`, `identity`, `push`, `notif_catalog`, `notif_prefs`,
  `notif_email`, `paging`, `storage`, `temp_storage`, `oauth`, `account_data` (anciens `services/cm_*.py`, alias
  `sys.modules` aux anciens chemins jusqu'à l'étape 15) ; le code de `api/src` importe les nouveaux chemins.
- `api/src/services/platforms/` → `api/src/cm/platforms/`, sans alias (un alias de paquet chargerait chaque module
  deux fois) : imports et cibles de monkeypatch réécrits partout.
- Plus aucun service n'importe un routeur (baseline vide) : aides du widget dans `services/widget_helpers.py`, passage
  à un conseiller dans `services/handoff.py`, URL signée et quota d'envoi TikTok dans `tiktok_service`, quota d'envoi
  YouTube dans `youtube_service`, mail de confirmation d'adresse dans `email_service.send_verify_email`, relances de
  la liste d'attente dans `cm/core/launch_reminders.py`.
- Restent dans `services/` et `routers/` (socle partagé, hors des cibles du §2) : `cm_jobs`, `cm_service`, médias,
  MCP, podcasts, parcours et discussions, briques, et les routeurs `cm*.py` encore montés par `main.py`.
- Liens entre apps encore listés dans la baseline : à casser au fil des features, sans nouvelle ligne.
- Vérification : snapshot des routes inchangé ; pytest complet sans écart.

### Étape 13 — API, une PR par feature

- Statut : fait pour community, content, clip, espace et admin. Le reste de `routers/cm*.py` et `services/cm_*.py`
  (socle : accès, tenant, notifications, stockage, OAuth… ; routeurs des comptes, MCP, parcours) part à l'étape 12,
  Chain Maker à l'étape 14.
- Chaque module est déplacé en entier ; son ancien chemin (`src/routers/cm_*.py`, `src/services/cm_*.py`) devient un
  alias (`sys.modules[__name__] = …`), si bien que les imports existants et les `monkeypatch` des tests visent le même
  module. Le code de `api/src` importe les nouveaux chemins (un alias importé au milieu d'un cycle donnerait un module
  vide) ; les tests gardent les anciens jusqu'à l'étape 11, qui les range par app. `test_architecture.py` ne lit pas
  les alias et reconnaît `from src.cm.apps.<app>.<feature> import router` comme un import du routeur.
- Écart rendu visible par le déplacement : les références des publications (`community/references`) et les
  publications (`content/posts`) s'importent l'une l'autre (4 lignes `app_imports_app` de la baseline), à casser à
  l'étape 12 par une fonction de `cm/core`.
- Restent dans `src/services/` : `cm_meta_testers.py` (Instagram de l'espace s'en sert aussi), `ig_live.py`
  (plateformes, étape 12). Cycles `cm_flags ↔ cm_keywords` et `cm_access ↔ cm_flags` : pas encore cassés.
- Content : `posts/` (publications, accès, création, réception, aperçu, retrait, essais), `post_uploads/`,
  `post_files/`, `targets/` (un routeur chacun), `calendar/` (routers/cm_stats), `stats/` (prévisions), `drafts/`,
  `archive/`, `library/`, `manual/`, `exports/`, `recipe/`. Restent dans `src/routers/` les routeurs des comptes
  (`cm_instagram`, `cm_podcast`, `cm_twitch`, `cm_linkedin`) et des routines, montés par content pour garder l'ordre des
  routes ; `services/cm_account_stats.py` reste commun aux comptes, statistiques et exports.
- Ordre : pour chaque app, la PR qui crée son dossier et son manifeste (`api/src/cm/apps/<app>/__init__.py`) passe
  d'abord (étape 4) ; ensuite une PR par feature, ou par petit groupe de features nommé dans le titre et justifié dans
  la description. Chaque PR déplace le routeur et le service de sa feature dans `api/src/cm/apps/<app>/<feature>/` et
  met à jour l'`__init__.py` de l'app.
- community : `community/inbox+flags` en une PR (`cm_inbox`, `cm_flags`), car `cm_flags` doit rester monté avant
  `cm_inbox` (ordre des routes) ; puis `keywords` (`cm_keywords`), `references` (`cm_references`), `meta` (`cm_meta`,
  `ig_live`) ; cycles `cm_flags ↔ cm_keywords` et `cm_access ↔ cm_flags` cassés par une fonction de `cm/core`.
- content : `posts` (`cm_posts`, `cm_post_uploads`, `cm_post_files`, `cm_targets`), `calendar` (`cm_stats`), `drafts`
  (`cm_drafts`) ; `library` (`cm_library`), `manual` (`cm_manual`), `exports` (`cm_exports`), `recipe`
  (`cm_recipe`) ; comptes et groupes vont vers espace.
- clip : le paquet `src/clip` entier devient `src/cm/apps/clip` (sans alias : un alias de paquet chargerait chaque
  sous-module deux fois) ; les processus lancés par `-m` (`worker`, `twitch_copies`) prennent le nouveau chemin et
  leur dossier de travail `parents[4]`. `clip/autoschedule.py` importe la création des publications de content
  (ligne `app_imports_app` de la baseline, comme sur le site).
- espace, admin : une PR par sous-dossier de §2.
- Espace : `accounts/`, `groups/` (routeur et photos des groupes), `team/`, `mobile/`, `notifications/`, `assistant/`
  (routeur, service, brouillons), `invite_links/`, `sharing/`, `account_requests/`, `passkey/`, `biometric/`. Écarts
  rendus visibles (baseline `app_imports_app`) : les brouillons de l'Assistant créent des publications et la
  bibliothèque de content les lit, l'Assistant lit les prévisions de content, les groupes effacent les étiquettes de
  community.
- Admin : `admin/` (routeur, niveaux, utilisateurs), `admin_public/`, `debug/`, `chain/` (réglages Chain Maker des
  admins), `storage/` (médias), `analytics/`, `vision/`, `user_stories/`, `changelog/` (nouveautés et diffusion),
  `legal/`. Restent dans `src/routers/` et `src/services/` les parcours (`cm_journeys`, `cm_journeys_discussion`,
  `cm_discussion`) et `services/cm_debug.py`, que content et community appellent aussi (vers `cm/core` à l'étape 12).
- Les tests suivent dans `api/tests/cm/apps/<app>/<feature>/`.
- Vérification : snapshot des routes, pytest complet à chaque PR.
- Fin : `api/src/routers/cm*.py` et `api/src/services/cm_*.py` ne contiennent plus que des alias.

### Étape 14 — Chain Maker

- Statut : fait (côté API ; site et app mobile rangés aux étapes 9 et 10)
- Fichiers : `api/src/cm/apps/chain/` (`router`, `hooks/`, `service`, `engine`, `journal`, `limits`, `runner`,
  `secrets`, `trial`, `vars`), alias `sys.modules` aux anciens chemins jusqu'à l'étape 15, une ligne par registre.
- Les tables `cm_chain_*` restent dans `api/src/models/` (§8 : modèles existants) : pas de migration. Les briques
  (`services/bricks`, `cm_bricks`) restent dans `services/`, car content et community les appellent aussi.
- Écarts rendus visibles (baseline `app_imports_app`) : les réglages Chain Maker d'admin lisent les limites de chain,
  le moteur de chain reçoit les publications de content.
- Les tests suivent à l'étape 11.
- Critère : snapshot des routes inchangé, pytest complet sans écart.

### Étape 15 — Nettoyage final

- Statut : fait.
- Les 100 alias `sys.modules` de l'API sont retirés : `api/src`, `api/tests` et `api/scripts` importent les chemins de
  `src/cm/`. Côté site et app, aucun réexport ne restait.
- Règle des commentaires bloquante (`shared/tools/check-arch.mjs`, aussi lancé par le job `pytest`) ; le stock est
  nettoyé (`CONVENTIONS.md` « Commentaires »), en-têtes de `ci.yml` et `deploy.sh` compris.
- `docs/CI.md` réécrit d'après `ci.yml` ; `ETAT_AVANCEMENT.md` (audit de chapote.fr, dépassé) supprimé.
- Écarts encore listés, qui ne peuvent que baisser : `shared/tools/arch-baseline.json` (24 imports, 2 routes de
  l'app) et `api/tests/architecture_baseline.json` (routeur → routeur, app → app, imports dans une fonction) ; ils se
  corrigent avec les features qui les touchent.

## 8. Ce qui ne change pas

- Les modèles SQLAlchemy existants restent dans `api/src/models/`. Seules les nouvelles apps gardent leurs tables dans
  leur dossier.
- Pas de workspaces npm : `shared/sync.mjs` reste le mécanisme de partage.
- ESLint pour la qualité du code de `cm/` et `mobile/` ([BONNES-PRATIQUES.md](BONNES-PRATIQUES.md)) ; les règles
  d'import restent celles du §3 (`check-arch` et `test_architecture.py` à partir de l'étape 0, relecture d'ici là),
  sans dependency-cruiser ni ruff.
- Les adresses publiques du site et de l'API ne changent pas, sauf une nouvelle adresse décidée dans sa PR, livrée avec
  la redirection de l'ancienne.

## 9. Deux versions de l'app sur un téléphone

Les pistes de la Play Console (interne, fermée, production) portent un même package : un téléphone n'en installe
qu'une. Pour comparer deux versions côte à côte, on installe la préversion `fr.chapote.cm.preview` (étape 1),
construite par le profil EAS `preview-store` et envoyée sur la piste interne de sa propre fiche Play, à côté de
`fr.chapote.cm`. Le profil `preview` (APK interne) construit `fr.chapote.cm` : il remplace la version du store au lieu
de s'installer à côté.

Les mises à jour OTA restent liées à la version native (`runtimeVersion` = `appVersion`) et séparées par canal :
`preview-store` pour la préversion, `preview-build` pour l'APK du profil `preview`, `production`. `eas update` ne lit pas
l'`env` d'un profil de build : une mise à jour de la préversion se publie avec `APP_VARIANT=preview` dans la commande,
sans quoi elle porterait l'identité de la production.
