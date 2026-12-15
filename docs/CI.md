# Intégration continue (CI)

`.github/workflows/ci.yml` — déclenché sur **push** et **pull request** vers
`master`. Objectif de PR-15 : **supprimer le faux-vert**. Avant, seul
`deploy.yml` existait (déploiement manuel) ; aucun job ne lançait pytest ni les
e2e, donc les ~320 tests pytest et les e2e billing ne protégeaient **rien**
automatiquement.

## Matrice des jobs

| Job | Runner | Sert à | Skip toléré ? |
|-----|--------|--------|---------------|
| `pytest` | ubuntu-latest + service Postgres `pgvector/pgvector:pg16` | Suite backend complète, **dont les real_db** (harness PR-10) exécutés pour de vrai, en 4 morceaux parallèles (matrice `shard`, fichiers `test_*.py` de `tests/` et de ses sous-dossiers répartis un sur quatre, chacun avec son Postgres) | Non — `REQUIRE_REAL_DB=1` transforme « DB absente » en échec dur |
| `e2e-billing` | ubuntu-latest + stack `docker compose` | Specs `billing-*.spec.ts` avec le billing **armé** ; un garde casse le build si une spec skippe | Non — garde anti-skip explicite |

## Jobs selon les fichiers modifiés

Chaque PR et chaque push sur master ne lancent que les jobs des parties touchées. Le job `changes`
compare avec la branche cible (PR) ou le commit d'avant (push) et l'écrit dans le résumé du run.

| Partie modifiée | Jobs lancés |
|---|---|
| `api/` | `pytest`, `e2e-full`, `e2e-billing` |
| `app/`, `widget/`, `demo/`, `e2e/`, `docker-compose.yml` (chapote.fr) | `e2e-full`, `e2e-billing` |
| `cm/` (cm.chapote.fr), `shared/`, `docs/BONNES-PRATIQUES.md` | `cm-web` : lint, cliquet, tests, traductions, typage + build |
| `mobile/` (app Chapote CM), `shared/` | `mobile` : lint, cliquet, typage, tests, traductions |
| `music/` (music.chapote.fr) | `music-front` : tests, typage + build |
| `emails/` (emails.chapote.fr) | `emails-front` |
| `integrations/wordpress/` | `wp-plugin` |
| `docs/` (sauf `docs/BONNES-PRATIQUES.md`), autres fichiers | rien (seul `ci-ok` passe) |

- **API modifiée : pas besoin de tout relancer.** cm, music, emails et l'app mobile n'importent rien de
  l'API : leur typage et leur build ne bougent pas quand elle change. Ce qui vérifie l'API, ce sont
  `pytest` et les e2e de chapote.fr, qui l'appellent pour de vrai.
- **Tout tourne** quand `.github/workflows/ci.yml` change, quand la base de comparaison est inconnue
  (premier push, historique réécrit), au lancement à la main (Actions → CI → Run workflow) et chaque
  lundi (filet de sécurité).
- **`ci-ok`** : vert si chaque job a réussi ou n'avait pas à tourner, rouge si un job a échoué ou a été
  annulé. C'est le seul check à exiger dans la protection de branche de master : un job sauté compte
  comme réussi, et la liste des jobs peut évoluer sans toucher à la protection.
- **Bonnes pratiques (`cm-web` et `mobile`)** : `npm run lint` et le cliquet
  (`node shared/bonnes-pratiques.mjs cliquet`, cm et mobile, contre la branche cible d'une PR, le commit d'avant
  d'un push sur master, sinon le dernier commit de master : lancé à la main sur une autre branche, il compare à
  master, à merger d'abord dans la branche) bloquent ; « Suppressions à jour » (`npm run lint:prune` puis
  `git diff`) et le score de `docs/BONNES-PRATIQUES.md` vont dans le résumé du run sans le faire échouer. `cm-web`
  lance aussi les tests du script
  (`node --test shared/bonnes-pratiques.test.mjs shared/bonnes-pratiques-grilles.test.mjs`), et tourne aussi quand
  `docs/BONNES-PRATIQUES.md` change : le test des grilles le lit.

## Job `pytest`

- **Service Postgres : `pgvector/pgvector:pg16`** (et NON `postgres:16` nu).
  `api/tests/real_db.py` pose `CREATE EXTENSION vector` (colonne
  `kb_chunks.embedding`) et `unaccent` (colonne générée `kb_chunks.tsv`) ; sans
  l'extension `vector`, le bootstrap du schéma échouerait (rouge légitime).
- **Base de maintenance `chatbot_saas`** : `real_db._create_database_if_absent()`
  s'y connecte pour `CREATE DATABASE chatbot_saas_test`. L'utilisateur
  `POSTGRES_USER` de l'image pgvector est superuser ⇒ droit `CREATE DATABASE`.
- **Env clés :**
  - `DATABASE_URL=postgresql+asyncpg://chatbot:chatbot_secret@localhost:5432/chatbot_saas`
  - `REQUIRE_REAL_DB=1` → indisponibilité DB = `pytest.fail` (les 161 real_db
    **s'exécutent**, sinon rouge — fin du skip gracieux silencieux).
  - `MOCK_AI=true`, `MOCK_BILLING=true` → aucun appel sortant.
  - `JWT_SECRET_KEY` (≥ 32 car.) et `ENCRYPTION_KEY` (clé Fernet valide) factices.
  - **`UPLOAD_DIR=/tmp/ci-uploads`** + **`FASTEMBED_CACHE_PATH=/tmp/ci-fastembed`**
    → voir l'encadré « PermissionError /app » ci-dessous.
- **Commande :** `python -m pytest` lancé depuis `api/` (le `-m` ajoute `api/` à
  `sys.path` pour `import src.main`).

### Correctif du `PermissionError: '/app'` (1er run rouge, exit 4)

Le 1er run réel a échoué au **chargement du conftest** : `ImportError` →
`PermissionError: [Errno 13] Permission denied: '/app/uploads'`. **Cause exacte :**
la suite est conçue pour tourner **dans l'image API** (`WORKDIR /app`) ; sur le
runner GitHub **nu**, le code vit en `/home/runner/work/...` et, au niveau module,
`src/main.py` exécute `Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)`
avec le défaut `UPLOAD_DIR=/app/uploads`. `/app` n'existe pas / n'est pas
inscriptible → `os.mkdir('/app/uploads')` lève `PermissionError` **à l'import**
(donc avant tout test). C'est le **seul** chemin `/app` écrit à l'import :
`WIDGET_JS = Path('/app/widget/widget.js')` ne fait qu'un constructeur (accès FS
au runtime d'une requête `/widget.js`, pas en CI) et `fastembed` est **paresseux**
(`_model = None`, instancié seulement au 1er embedding, jamais au startup ni par
aucun test pytest — vérifié).

**Correctif (option « runner nu + env », validée localement) :** rediriger
`UPLOAD_DIR` vers un dossier **inscriptible** (`/tmp/ci-uploads`, créé par l'app
elle-même via `mkdir parents=True`) ; `FASTEMBED_CACHE_PATH` est redirigé par
prudence. Aucune modification de `src/main.py`. C'est plus léger que « pytest dans
l'image » (pas de build d'image pour ce job → pip cache, démarrage rapide), et le
job `pytest` est le livrable critique.
- **Parité incluse :** `api/tests/test_billing_catalog_parity.py` (volet backend
  interne) tourne dans ce job. Le volet cross-surface front/PHP est couvert côté
  e2e (`billing-catalog-parity.spec.ts`, voir job suivant).

### Les 2 rouges billing déselectionnés

Deux tests sont retirés via `--deselect` :

- `tests/test_billing_grouping.py::test_subscription_update_prorata_via_items`
- `tests/test_billing_grouping.py::test_subscription_update_downgrade_supprime_item`

**Pourquoi.** Ces deux-là forcent volontairement `MOCK_BILLING=False` + une clé
`rk_test` (`monkeypatch`) pour exercer le **vrai** chemin Stripe
(`update_subscription_items` au prorata / suppression d'item). Ils émettent donc
de **vrais appels HTTP Stripe** qui ne peuvent pas aboutir en CN (pas de clé
réelle, réseau Stripe non sollicité). Ce sont des **rouges pré-existants liés à
Stripe-réel**, hors périmètre d'une CI hermétique.

**Choix : `--deselect` ciblé** (plutôt qu'« tolérer N échecs »). Ainsi la CI est
**verte** et **tout NOUVEL échec casse le build** — une tolérance globale
masquerait les régressions futures. Si un jour la CI dispose d'une clé Stripe de
test fonctionnelle, retirer les deux `--deselect` réintègre ces tests.

## Versions (tags `vMAJEUR.MINEUR.CORRECTIF`)

Chaque déploiement de `master` porte un numéro de version, visible partout :

- **Tag automatique** : le workflow `deploy.yml` (étape « Tag de version », `master` seulement) lance
  `.github/scripts/tag-version.sh` **avant** le déploiement. Si le commit déployé a déjà un tag `v*` (relance du
  même déploiement, tag posé à la main), rien ne change. Sinon il pose le correctif suivant du dernier tag
  `vX.Y.Z` (`v1.1.0` → `v1.1.1` → `v1.1.2`…) et le pousse. Le workflow ne lance qu'un déploiement à la fois
  (`concurrency`), et un tag déjà poussé n'est jamais écrasé (push sans `--force` ; refusé → on relit les tags
  et on recommence, 3 essais). Autre branche que `master` : pas de tag.
- **Monter le mineur ou le majeur** : à la main, sur le commit voulu, avant de déployer :
  `git tag -a v1.2.0 -m "v1.2.0" <commit>` puis `git push origin v1.2.0`. Les déploiements suivants donnent
  `v1.2.1`, `v1.2.2`…
- **Sur le VPS** : `deploy.sh` fait `git fetch --tags`, calcule `APP_VERSION` avec
  `git describe --tags --match 'v[0-9]*' --always` (repli : sha court) et l'exporte. `docker-compose.prod.yml`
  le passe au build : `APP_VERSION` pour l'API, `VITE_APP_VERSION` pour cm, chapote.fr et music. Sur une autre
  branche, la version ressemble à `v1.1.2-3-gabc1234` (3 commits après `v1.1.2`). En local : `dev`.
- **Où la voir** : `GET /api/version` → `{"version": "v1.1.2"}` (public, relayé aussi par le nginx de
  cm.chapote.fr) ; cm : bas de la barre latérale et Réglages → Aide et avis (avec celle du serveur) ;
  chapote.fr et music.chapote.fr : pied de page ; app Android : Réglages → Aide et avis → À propos (version,
  build, mise à jour EAS, serveur). Chaque avis envoyé (site et app) enregistre aussi la version, le build, la
  mise à jour, la plateforme, le système et la version de l'API (table `cm_feedback`, liste
  `GET /api/cm/mobile/feedback` réservée aux superadmins, ligne « Depuis : … » dans l'e-mail à l'équipe).

**Premier tag** : tant qu'aucun tag `vX.Y.Z` n'existe, le premier déploiement de `master` pose `v1.1.0` tout seul
(variable `FIRST_VERSION` pour un autre départ). Rien à faire à la main.

## Job `e2e-billing` (NON BLOQUANT — `continue-on-error: true`)

> Ce job est marqué `continue-on-error: true` : son éventuel rouge **ne casse pas
> le build**. Raison : son vert n'est **pas prouvable** hors GitHub Actions (build
> bun du front + build image api + `compose --wait` + Playwright/Chromium + 1er
> download fastembed = lourd et fragile à itérer). Il est structuré correctement
> et reste **visible** dans l'UI, mais le gate DUR de PR-15 est le job `pytest`.
> TODO : retirer `continue-on-error` une fois un run vert observé.

- **Stack complète via `docker compose up -d --build --wait`** : `db` (pgvector
  pg15, déjà fournie par le compose dev), `redis`, `api` (8001), `app` (3001).
  `--wait` attend les services *healthy* ; `app` n'ayant pas de healthcheck, une
  attente manuelle sonde `http://localhost:3001`.
- **Billing ARMÉ** (c'est ce qui retire le faux-vert) via le `.env` généré :
  - `STRIPE_SECRET_KEY` + `STRIPE_WEBHOOK_SECRET` **factices** ⇒
    `billing_enabled()` = `bool(SECRET && WEBHOOK)` = **True** ⇒ les specs
    s'exécutent au lieu de `test.skip`.
  - `MOCK_BILLING=true` ⇒ **aucun appel Stripe sortant** (checkout / portail /
    abonnement mockés, entitlement projeté directement).
  - `BILLING_ENFORCE=True` ⇒ le gating renvoie vraiment `402`
    (`billing-degradation.spec.ts` exerce son invariant d'enforcement).
- **Seed catalogue** : `docker compose exec -T api python -m scripts.seed_billing_catalog`.
  **Correctif du 1er run rouge (exit 1) :** le seed gardait sur `billing_enabled()`
  (= clés présentes) et NON sur `MOCK_BILLING`. Avec les clés **factices** posées
  pour armer le billing, `_push_stripe` tapait `POST api.stripe.com/v1/products`
  → **401**. Fix dans `api/scripts/seed_billing_catalog.py` : `_push_stripe`
  court-circuite désormais si `settings.MOCK_BILLING` (return `False`) ⇒ seed
  **local uniquement** (colonnes `stripe_*` NULL), suffisant pour
  `/api/billing/catalog`, **zéro appel Stripe**. Le seed Stripe RÉEL (prod,
  `MOCK_BILLING=false`) est inchangé.
- **Playwright** : `npm install` + `npx playwright install --with-deps chromium`,
  puis `npx playwright test billing-` (filtre = tous les `billing-*.spec.ts`,
  catalog-parity compris).

### Suppression du faux-vert : le garde anti-skip

Les specs billing skippent quand `me.billing_enabled` est faux
(`test.skip(!(await billingEnabled(...)))`). C'était silencieux et la CI restait
verte sans rien prouver. **Aucune modification des specs n'est nécessaire** : le
skip lit l'état réel de l'API, donc avec le billing armé en CI il **ne skippe
pas** (et reste correct en dev local, où billing OFF = skip légitime). Le `.env`
de dev n'est pas touché ; `docker-compose.yml` garde ses défauts (billing OFF).

L'enforcement est dans la CI : la suite tourne avec `--reporter=json`, puis un
garde lit `stats.skipped` / `stats.expected` du rapport et **échoue le build si
au moins une spec billing a été skippée** (ou si zéro test n'a tourné). Un
armement raté (clés non vues) ne peut donc plus passer pour un vert.

## Honnêteté sur ce qui reste à prouver

- **`pytest`** : structure et env validés ; le **vert réel** dépend du 1er run
  GitHub (la suite n'a pas été exécutée localement contre un Postgres pgvector
  pendant l'implémentation). Risque résiduel : d'éventuels rouges pré-existants
  *autres* que les 2 déselectionnés (à traiter au 1er run le cas échéant).
- **`e2e-billing`** : le plus **lourd/fragile**, d'où `continue-on-error: true`.
  Build bun du front, build de l'image api, `docker compose --wait`, install
  Playwright, et le démarrage de la stack ne sont **prouvés qu'au 1er run GitHub
  Actions**. Points de fragilité connus : temps de build, premier téléchargement
  du modèle fastembed côté api (lazy), disponibilité de Chromium. Le job est
  structuré correctement (et le seed mock est, lui, prouvé localement) mais sa
  stabilisation au premier passage réel reste à faire avant de retirer
  `continue-on-error`.

## Validation locale effectuée

- Parse YAML OK (`yaml.safe_load`) ; `act -l` valide le schéma + le graphe (2 jobs
  CI au stage 0, indépendants).
- **Correctif `/app`** reproduit puis prouvé dans l'image API lancée en utilisateur
  non-root (mime un `/app` non inscriptible) : sans redirection →
  `PermissionError: '/app/uploads'` à l'import ; avec `UPLOAD_DIR` redirigé →
  `import src.main OK`.
- **Correctif seed** prouvé : `seed_billing_catalog` exécuté avec `MOCK_BILLING=true`
  + clés Stripe **factices** → « Catalogue seedé en base uniquement (12 lignes) »,
  aucun appel Stripe ; `billing_products` peuplé (12 lignes).
