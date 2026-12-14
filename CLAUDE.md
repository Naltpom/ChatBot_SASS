# ChatBot_SASS

Monorepo de chapote.fr et de cm (cm.chapote.fr, app mobile « Chapote CM »). Langue du projet : français pour les
textes et la documentation, anglais pour les identifiants.

cm est une famille d'apps : Content Manager (planning, publication), Community Manager (commentaires), Clip Maker
(superadmins), Chain Maker (automatisations), réunies par un lanceur ; Content et Community forment une même maison.

## Parties

| dossier | rôle |
|---|---|
| `api/` | API FastAPI (Python 3.11, Postgres, alembic) |
| `cm/` | site React + Vite de cm.chapote.fr |
| `mobile/` | app Expo Android et iOS (`fr.chapote.cm`) |
| `shared/cm-core/` | logique, types d'API et textes communs au site et à l'app, recopiés par `shared/sync.mjs` |
| `app/`, `widget/`, `demo/` | site chapote.fr et widget |
| `music/`, `emails/` | music.chapote.fr, emails.chapote.fr |
| `e2e/` | tests Playwright de chapote.fr |
| `integrations/wordpress/` | extension WordPress |

Structure, sens des imports et plan de migration : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Un dossier cible de ce
document n'existe qu'une fois son étape du §7 au statut « fait » ; avant, on code à l'emplacement actuel.
Règles de code, nommage, tests, i18n, git, commentaires : [docs/CONVENTIONS.md](docs/CONVENTIONS.md).
Grilles de bonnes pratiques du site et de l'app, lint et violations gelées :
[docs/BONNES-PRATIQUES.md](docs/BONNES-PRATIQUES.md). Cible des navigateurs, en anglais car lue telle quelle par le
plugin Modern Web Guidance :

This project's Baseline target is Widely available.

## Vérifications

Celles de la CI, plus `app/` (hors CI). Pour chaque partie touchée ; `npm ci` seulement si `node_modules` manque.

| partie | commandes |
|---|---|
| shared | `node shared/sync.mjs` après toute modification de `shared/cm-core/`, puis `node shared/sync.mjs --check` ; `node shared/tools/check-arch.mjs` (aussi dès que `cm/` ou `mobile/` change) ; `node --test shared/bonnes-pratiques.test.mjs shared/bonnes-pratiques-grilles.test.mjs` ; `node shared/bonnes-pratiques.mjs cliquet --base origin/master` (aussi dès que `cm/` ou `mobile/` change) |
| cm | `cd cm && npm ci --no-audit --no-fund && npm test && npm run i18n:check && npm run build && npm run lint` |
| mobile | `cd mobile && npm ci --no-audit --no-fund && npm run typecheck && npm test && npm run i18n:check && npm run lint` ; si `app.config.js`, `app.json` ou `eas.json` change : `npx expo config --type public` et `APP_VARIANT=preview npx expo config --type public` (sans la variable, la config de production ne change pas) |
| app | `cd app && npm test` ; si le build ou les dépendances changent : `bun install && bun run build` (tsc, vite, pré-rendu) |
| api | `cd api && ruff check src tests && python -m pytest -q` (tests `real_db` sautés sans Postgres ; `REQUIRE_REAL_DB=1` en CI) |
| music | `cd music && npm test && npm run build` |
| emails | `cd emails && npm run build` |
| e2e | `.env` écrit comme le job `e2e-full` de `.github/workflows/ci.yml` (sans écraser un `.env` existant), `docker compose up -d --build --wait`, attendre `curl -sf http://localhost:3001`, puis `cd e2e && npm install && npx playwright install chromium && npx playwright test` |
| wordpress | `cd integrations/wordpress && composer install && ./vendor/bin/phpunit` |

`cm/src/core/` et `mobile/src/core/` sont des copies générées : ne jamais les éditer.

## Commentaires

Pas de commentaire, sauf le « pourquoi » non évident du code tel qu'il est. Jamais de date, de nom, de numéro d'US ou
de PR, d'historique (« avant », « depuis », « désormais », « ancien », « remplacé »), ni de mention d'une fonction, d'un
fichier ou d'un comportement qui n'existe pas ou plus. Ce qui a changé va dans le commit, le pourquoi produit dans la
user story, le contrat dans `docs/`.

## Git

- Travail sur une branche dédiée, jamais directement sur `master` ; `master` s'intègre par merge.
- PR ouverte seulement quand Nathan la demande ; merge, déploiement et publication sur un store avec son accord.
- Jamais de réécriture d'historique : pas de `rebase`, `push --force`, `commit --amend` d'un commit poussé, squash,
  `filter-branch`, ni `reset` d'un commit poussé.
- Messages en français (`<couche>/<app>/<feature> : résumé`, ou `socle/<partie> : résumé` ; couches et corps :
  `docs/CONVENTIONS.md` « Git »), trailers en fin.

## User story

Une feature (M ou L, skill `livraison`) a sa user story dans cm : skill `us` une fois le plan validé, `in_progress`,
puis `done` posé au merge par l'Action `user-story-done` (ligne `User story cm <id>` dans la PR). Une petite correction
(S) n'en a pas besoin. Son numéro va dans la PR et les commits, jamais dans le code. Si le dépôt claude-cloud ou le
jeton `CM_SERVICE_TOKEN` manque : texte prêt à coller rendu à Nathan, jamais présenté comme fait.

## Process

Skill `livraison` : taille S/M/L → plan validé (M, L) → code et tests dans la session → `/simplify` et `/code-review`
(avec `docs/REVIEW.md`) → PR → CI `ci-ok` verte → livraison avec l'accord de Nathan. La session code elle-même ; un
sous-agent seulement pour chercher large ou relire avec un œil neuf. Le hook `.claude/hooks/apres-edition.mjs` lint
chaque fichier édité de `cm/` et `mobile/` et refuse les commentaires interdits et l'édition des copies générées.
