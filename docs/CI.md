# Intégration continue (CI)

`.github/workflows/ci.yml` tourne sur chaque push et chaque pull request vers `master`, à la main (Actions → CI →
Run workflow) et chaque lundi à 4 h 17 UTC. `deploy.yml` déploie à part (voir « Versions »).

## Jobs selon les fichiers modifiés

Le job `changes` compare avec la branche cible (PR) ou le commit d'avant (push), écrit les parties touchées dans le
résumé du run, et seuls les jobs de ces parties tournent.

| Partie modifiée | Jobs lancés |
|---|---|
| `api/`, `shared/cm-core/apps/accueil/landing/mcp-tools.ts`, `shared/cm-core/apps/content/composer/post-kinds.ts` | `pytest`, `e2e-billing`, `e2e-full` |
| `app/`, `widget/`, `demo/`, `e2e/`, `docker-compose.yml` (chapote.fr) | `e2e-billing`, `e2e-full` |
| `cm/`, `shared/`, `docs/BONNES-PRATIQUES.md` | `cm-web` |
| `mobile/`, `shared/` | `mobile` |
| `music/` | `music-front` |
| `emails/` | `emails-front` |
| `integrations/wordpress/` | `wp-plugin` |
| autre chose (dont `docs/`) | aucun |

Tout tourne quand `ci.yml` change, quand la base de comparaison est inconnue, au lancement à la main et le lundi.
cm, music, emails et l'app mobile n'importent rien de l'API : une PR qui ne touche que l'API ne les relance pas.

**`ci-ok`** est vert si chaque job a réussi ou n'avait pas à tourner, rouge si un job a échoué ou a été annulé. C'est
le seul check exigé par la protection de `master` : un job sauté compte comme réussi.

## `pytest` (API)

- Quatre morceaux en parallèle (matrice `shard` 0 à 3) : `find tests -name 'test_*.py'` trié, un fichier sur quatre,
  chacun avec son service Postgres `pgvector/pgvector:pg16` (extensions `vector` et `unaccent` du schéma).
- `REQUIRE_REAL_DB=1` : une base injoignable fait échouer les tests `real_db` au lieu de les sauter.
- `MOCK_AI` et `MOCK_BILLING` : aucun appel sortant. `JWT_SECRET_KEY` et `ENCRYPTION_KEY` factices.
- `UPLOAD_DIR=/tmp/ci-uploads` et `FASTEMBED_CACHE_PATH=/tmp/ci-fastembed` : `import src.main` crée le dossier
  d'envoi, et le défaut `/app/uploads` n'existe pas sur le runner.
- `PG_BIN_DIR` : binaires Postgres 16 pour la copie et la restauration réelles (`test_db_backup_restore.py`) ; l'image
  `api/Dockerfile.db-backup` est construite et passe son `selftest`.
- Morceau 0 seulement : `pip-audit` des dépendances, `ruff check src tests` (règles `api/ruff.toml`) et
  `shared/tools/check-arch.mjs` (commentaires datés ou d'historique, `api/src` compris).

## `e2e-billing` et `e2e-full` (chapote.fr)

Stack `docker compose up -d --build --wait` (db, redis, api, app), puis Playwright (Chromium).

- `e2e-billing` arme la facturation : clés Stripe factices (`billing_enabled()` vrai), `MOCK_BILLING=true` (aucun
  appel Stripe), `BILLING_ENFORCE=True` (le 402 est réel). Le catalogue est posé par
  `python -m scripts.seed_billing_catalog`, en base seulement sous `MOCK_BILLING`. Seules les specs `billing-*`
  tournent ; un garde lit le rapport JSON et échoue si une spec a été sautée ou si aucune n'a tourné.
- `e2e-full` lance toute la suite, facturation éteinte : les specs d'enforcement se sautent d'elles-mêmes (couvertes
  par `e2e-billing`). Un garde échoue si la suite n'a pas tourné en entier ou a un échec.

## `cm-web` et `mobile`

- `node shared/sync.mjs --check` : copies `src/core/` à jour.
- `npm run lint` et le cliquet `node shared/bonnes-pratiques.mjs cliquet --base <base>` (base : branche cible d'une
  PR, commit d'avant d'un push sur master, sinon master) bloquent.
- `node shared/tools/check-arch.mjs --base <base>` : sens des imports (baseline `shared/tools/arch-baseline.json`) et
  commentaires ; bloque.
- « Suppressions à jour » (`npm run lint:prune` puis `git diff`) et le score de `docs/BONNES-PRATIQUES.md` vont dans
  le résumé sans faire échouer.
- `cm-web` : tests du script des bonnes pratiques, `npm test`, `npm run i18n:check`, `npm run build` (typage, Vite,
  pré-rendu).
- `mobile` : `npm audit --omit=dev --audit-level=high`, `npm run typecheck`, `npm test`, `npm run i18n:check`. Pas de
  build natif (EAS, à la main).

## Autres jobs

- `music-front` : tests, typage et build de music.chapote.fr.
- `emails-front` : typage et build, puis image Docker et `nginx -t` sur la configuration réelle.
- `wp-plugin` : PHP 8.3, `composer install`, PHPUnit (chiffrement des jetons, garde du proxy REST, PKCE).

## Versions (tags `vMAJEUR.MINEUR.CORRECTIF`)

- **Tag automatique** : `deploy.yml` (étape « Tag de version », `master` seulement) lance
  `.github/scripts/tag-version.sh` avant le déploiement. Un commit déjà tagué `v*` garde son tag ; sinon le correctif
  suivant du dernier tag est posé et poussé (sans `--force`, 3 essais). Un seul déploiement à la fois
  (`concurrency`). Sans aucun tag, le premier déploiement pose `v1.1.0` (`FIRST_VERSION` pour un autre départ).
- **Monter le mineur ou le majeur** : `git tag -a v1.2.0 -m "v1.2.0" <commit>` puis `git push origin v1.2.0`, avant
  de déployer.
- **Sur le VPS** : `deploy.sh` calcule `APP_VERSION` avec `git describe --tags --match 'v[0-9]*' --always` (repli :
  sha court) ; `docker-compose.prod.yml` la passe à l'API (`APP_VERSION`) et aux sites (`VITE_APP_VERSION`). Hors
  `master`, elle ressemble à `v1.1.2-3-gabc1234` ; en local : `dev`.
- **Où la voir** : `GET /api/version` ; cm : bas de la barre latérale et Réglages → Aide et avis ; chapote.fr et
  music.chapote.fr : pied de page ; app : Réglages → Aide et avis → À propos. Chaque avis enregistre aussi la version
  (table `cm_feedback`).
