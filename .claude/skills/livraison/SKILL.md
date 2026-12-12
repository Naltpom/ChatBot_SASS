---
name: livraison
description: "Marche à suivre pour développer et livrer dans ce dépôt (cm : site, app mobile, API ; chapote.fr et le reste) : taille S/M/L, plan validé, code et tests dans la session, revue par /code-review, PR, CI, puis livraison (merge, déploiement, OTA, store) avec l'accord de Nathan. À utiliser dès que Nathan demande une feature, une correction ou une évolution."
---

# Développer et livrer

La session code elle-même. Un sous-agent seulement pour chercher large (`Explore`) ou relire avec un œil neuf
(`/code-review`). Les contrôles mécaniques sont faits par le hook `.claude/hooks/apres-edition.mjs` (lint du fichier
édité, commentaires interdits) et par la CI, pas par des relectures.

## 1. Taille

| taille | exemple | déroulé |
|---|---|---|
| **S** | correction, une partie, quelques fichiers | code → tests ciblés → commit → `/code-review` → PR |
| **M** | feature d'une partie | plan mode → `/us` → code (tests d'abord si possible) → `/simplify` → `/code-review` → PR |
| **L** | plusieurs parties, migration, socle | plan mode, découpé en PR successives (socle d'abord) → chaque PR comme une M |

S : pas de user story obligatoire. M et L : une user story (skill `us`), une PR par user story.

## 2. Préparer

Branche dédiée depuis `origin/master` à jour (`git fetch origin` puis `git merge origin/master`), jamais `master`.
Dépendances installées une fois (`npm ci` des parties touchées si `node_modules` manque).

## 3. Plan (M et L)

Plan mode : lire seulement les sections utiles de `docs/ARCHITECTURE.md`, `docs/CONVENTIONS.md`, et pour `cm/` ou
`mobile/` la grille de `docs/BONNES-PRATIQUES.md` de la partie. Le plan dit : critères d'acceptation testables
(action → résultat observable), fichiers touchés, hors périmètre, risques (migration, route publique, app déjà
installée). Nathan valide ; le plan validé devient le texte de la user story.

## 4. Coder et vérifier

- Code et tests dans la session ; un bug corrigé arrive avec le test qui l'aurait attrapé.
- Vérifications du tableau de `CLAUDE.md` pour chaque partie touchée, tests ciblés seulement (la suite complète tourne
  en CI). Un test sauté (`real_db` sans Postgres) se dit, il ne compte pas comme réussi.
- Interface : voir le résultat pour de vrai (skill `run` ou Playwright) quand les tests ne le prouvent pas.
- Commits au fil de l'eau, fichiers nommés (`git add <chemins>`), message selon `docs/CONVENTIONS.md` « Git » ;
  ligne `User story cm <id>` s'il y en a une.

## 5. Revue et PR

1. `/simplify` (M et L), puis `/code-review` : il lit `CLAUDE.md` ; lui donner aussi `docs/REVIEW.md`. Corriger les
   points vrais, en trois tours au plus ; au-delà, rendre la main à Nathan avec les points restants.
2. `git merge origin/master` (conflit : `git merge --abort`, Nathan prévenu), push.
3. PR quand Nathan la demande : `gh api repos/{owner}/{repo}/pulls -f head=<branche> -f base=master -f title=… -f body=…`
   ; corps : ce qui change et pourquoi, vérifications faites, migrations, `User story cm <id>`. Au merge, l'Action
   `user-story-done` passe la user story en `done`.
4. CI : la PR lance `ci.yml` (seules les parties touchées tournent) ; le job `ci-ok` doit être vert. Un échec se
   corrige sur la branche.

## 6. Livrer (orchestrateur)

Chaque action visible hors du dépôt attend un message de Nathan qui nomme l'étape (ou demande la livraison complète :
« PR, merge, déploie »). Avant la première action : `ci-ok` vert sur le dernier commit et retour arrière écrit
(point 6).

1. Merge : `gh api -X PUT repos/{owner}/{repo}/pulls/<n>/merge -f merge_method=merge`.
2. Mobile, nature du changement (`git diff --name-only origin/master...HEAD -- mobile/`) :
   - JavaScript seul : mise à jour OTA, sans toucher `version` ni `versionCode` (`runtimeVersion` suit `appVersion` :
     une OTA ne va qu'aux builds de même `version`) ;
   - natif (module natif, plugin ou réglage d'`app.json`, `app.config.js`, SDK Expo) : nouvelle build. Si
     `mobile/eas.json` a `cli.appVersionSource` = `local` sans `autoIncrement`, monter `expo.android.versionCode` (+1)
     et `expo.version` dans `mobile/app.json`, commit seul `socle/mobile : version <a> → <b> (versionCode <n>)` ;
   - préversion d'abord : `cd mobile && APP_VARIANT=preview eas update --channel preview-store --environment preview
     --message "<résumé>" --non-interactive` (sans `APP_VARIANT=preview`, le canal recevrait l'identité de la
     production), contrôle `eas channel:view preview-store` ; build de préversion :
     `APP_VARIANT=preview eas build -p android --profile preview-store --auto-submit` ;
   - production : OTA `eas channel:view production` puis `eas update --branch <branche liée> --environment production
     --message "<résumé>" --non-interactive` ; build `eas build --profile production --platform android` puis
     `eas submit --profile production --platform android` (promotion par Nathan dans la Play Console). iOS seulement si
     `submit.<profil>.ios` existe et que Nathan le demande. Publication sur un store : toujours un accord nommé.
3. Web et API : après le merge, `gh workflow run deploy.yml --ref master` (tag `vX.Y.Z`, `deploy.sh` : images,
   `alembic upgrade head`, `up -d`, `/health`), suivi par `gh run watch <id>` et `curl -sf https://<hôte>/health`.
   Signaler toute migration et dire si son `downgrade` est réel.
4. Notes de version : courte pour le store (500 caractères au plus), complète en commentaire de la user story.
5. User story : `done` posé par l'Action au merge ; à la main sinon (skill `us`). Abandon décidé par Nathan : `dropped`.
6. Retour arrière, écrit avant toute action :
   - web et API : `git revert` du merge sur une branche, PR, redéploiement de `master` ; `alembic downgrade <rev>`
     seulement si son `downgrade` existe et avec l'accord de Nathan ;
   - OTA : `eas update:list --branch <branche>` puis `eas update:republish --group <id>` du groupe précédent ;
   - store : arrêt du déploiement progressif dans la Play Console, puis un `versionCode` supérieur.

## Jamais

- Merger, pousser sur `master`, publier sur un store ou déployer sans un message de Nathan qui nomme l'étape.
- Réécrire l'historique git.
- Élargir le périmètre en cours de route : une idée nouvelle devient une user story `idea`.
