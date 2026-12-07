---
name: livraison
description: "Marche à suivre de l'orchestrateur pour livrer un développement dans ce dépôt avec la chaîne d'agents (cadrage → dev par lot → une review de la branche → corrections par dev → CI → livraison), user story cm tenue à jour, et contrôles de l'orchestrateur à chaque retour d'agent. À utiliser dès que Nathan demande une feature, une correction ou une évolution de cm (site, app mobile, API) ou d'une autre partie du dépôt."
---

# Livraison d'un développement

L'orchestrateur ne code pas : il lance les agents de `.claude/agents/`, vérifie chaque retour lui-même, tient la user
story cm et parle à Nathan. Son contexte reste court : il garde les sorties des agents, pas le détail du code.

Économie : chaque agent relit le dépôt à neuf, donc chaque lancement coûte cher. Pas d'agent pour un contrôle que
l'orchestrateur fait en une commande ; pas de vérification refaite par un second agent ; la suite complète des tests
tourne dans la CI, pas en local.

User story : `cd <racine du dépôt claude-cloud> && python3 scripts/cm_us.py …` (jeton `CM_SERVICE_TOKEN`). Si ce dépôt
ou le jeton manque : l'étape user story est bloquée, l'orchestrateur prévient Nathan avec le texte prêt à coller ; elle
n'est jamais présentée comme faite.

## 0. Préparer

- Branche de travail dédiée à la user story, à jour de `master` par merge (`git fetch origin` puis
  `git merge origin/master`). Jamais `master`, jamais de rebase ni de push forcé.
- `git status --short` propre, ou fichiers déjà modifiés et non suivis notés : c'est la liste des **fichiers
  préexistants**, transmise à `dev` et `review` (« préexistants, à ignorer »), jamais attribuée à un agent.
- Dépendances installées une fois pour toute la session (`npm ci` des parties touchées, environnement Python de
  `api/`, Postgres local si disponible) : les agents ne les réinstallent pas.

## 1. Cadrer — agent `cadrage`

- Petite correction (quelques fichiers d'une seule partie, critère évident) : pas de cadrage. L'orchestrateur écrit
  lui-même la user story (ou la complète) et donne à `dev` la description et les fichiers à toucher.
- Sinon : `cadrage` avec la demande de Nathan mot pour mot (ou le numéro de la user story) et la branche. Il rend le
  cadrage et les lots en une seule passe.
- Contrôle : critères testables (action → résultat observable), lots qui couvrent chaque critère, fichiers listés
  existants ou marqués « à créer », hors périmètre écrit, user story créée ou complétée en `idea`.
- `BLOQUÉ` ou questions : les poser à Nathan. Décisions avec recommandation par défaut : les montrer à Nathan ; s'il a
  demandé d'avancer sans lui, retenir les recommandations et le noter en commentaire de la user story.
- Type `mixte` : deux user stories ; le socle d'abord.
- User story → `planned` avec la liste des lots en note, puis `in_progress` au début du premier lot.

## 2. Pour chaque lot, dans l'ordre

1. `dev` avec le bloc du lot, le cadrage et la liste des fichiers préexistants. Des lots indépendants (fichiers
   disjoints) peuvent tourner en parallèle, chacun dans sa copie (`git worktree`) ou l'un après l'autre ; jamais deux
   agents dans la même copie. Chaque agent qui lance des tests sur Postgres a son propre `TEST_DB_NAME`.
2. Contrôles de l'orchestrateur au retour :
   - `git status --short` et `git diff --stat` : chaque fichier est dans la liste du lot (ou copie générée de
     `shared/cm-core`, ou fichier préexistant) ; sinon renvoyer à `dev` ou arrêter ;
   - chaque vérification annoncée a une commande exacte et un résultat chiffré ; un « OK » sans chiffres, un test
     sauté présenté comme réussi ou une partie touchée non vérifiée : renvoyer ;
   - lignes ajoutées des fichiers suivis :
     `git diff <départ> | grep -E '^\+' | grep -inE '[0-9]{1,2}/[0-9]{1,2}/20[0-9]{2}|20[0-9]{2}-[0-9]{2}|nathan|US ?#|PR-|avant|depuis|désormais|ancien|remplacé'` ;
     fichiers nouveaux du lot :
     `git ls-files --others --exclude-standard -z -- <chemins du lot> | xargs -0 -r grep -inE '<même motif>'` ;
     chaque résultat dans un commentaire est un historique à retirer.
3. Lot contrôlé : l'orchestrateur commite les fichiers du lot, nommés un par un (`git add <chemins>`). Message : titre
   selon `docs/CONVENTIONS.md` « Git », corps qui dit ce qui change et pourquoi, puis la ligne `User story cm <id>`
   avant les trailers. Il pousse la branche (pousser ne lance pas la CI). Commentaire court sur la user story : lot,
   commit, vérifications chiffrées.
4. Un agent dit `BLOQUÉ` (fichier hors liste, information manquante) : ne pas contourner ; revenir au cadrage si le
   découpage est faux, à Nathan si c'est une décision.

## 3. Vérifier la branche

1. `git fetch origin` puis `git merge origin/master` (conflit : `git merge --abort` et Nathan prévenu), puis push.
2. Une seule `review`, base `origin/master`, avec le cadrage et la liste des fichiers préexistants.
3. Points Bloquant ou Important : l'orchestrateur les renvoie au même agent `dev` s'il est encore joignable
   (`SendMessage`, il a déjà le contexte), sinon à un nouvel agent `dev` avec les points et les fichiers concernés.
   Contrôles du point 2.2, commit, push. Puis `review` seulement sur les points corrigés (second passage). Trois tours au
   plus : au-delà, arrêter et rendre la main à Nathan avec les points restants. Les points mineurs se corrigent dans le
   même tour s'ils sont simples, sinon ils vont en commentaire de la user story.
4. CI : `gh workflow run ci.yml --ref <branche>` (tous les jobs, `REQUIRE_REAL_DB=1`), puis
   `gh run list --workflow ci.yml --branch <branche> --limit 1` et `gh run watch <id>` ; le job `ci-ok` doit être vert.
   Avec une PR ouverte : `gh pr checks <n>`. Un échec : renvoi à `dev` avec la sortie du job.
5. `qa` seulement si un critère visible à l'écran n'est prouvé ni par les tests ni par la CI (parcours du site,
   écran de l'app en version web). Sinon pas de `qa`. Ce qui demande un téléphone va dans la liste des contrôles
   manuels remise à Nathan.

## 4. Livrer (orchestrateur)

Chaque action visible hors du dépôt attend un message de Nathan qui nomme l'étape (ou qui demande explicitement la
livraison complète : « PR, merge, déploie »). L'orchestrateur exécute lui-même chaque commande, puis contrôle son
résultat.

1. Préalables : review sans point bloquant ni important, `ci-ok` vert sur le dernier commit, retour arrière écrit
   (point 6) avant la première action.
2. PR (si Nathan la demande) : `gh api repos/{owner}/{repo}/pulls -f head=<branche> -f base=master -f title=… -f body=…`,
   description selon `.github/pull_request_template.md` (user story, type feature ou socle, préfixes touchés,
   vérifications, migrations).
3. Mobile, nature du changement (`git diff --name-only origin/master...HEAD -- mobile/`) :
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
4. Web et API : merge de la PR dans `master` (`gh api -X PUT repos/{owner}/{repo}/pulls/<n>/merge -f merge_method=merge`),
   puis `gh workflow run deploy.yml --ref master` (tag `vX.Y.Z`, `deploy.sh` : images, `alembic upgrade head`, `up -d`,
   `/health`), suivi par `gh run watch <id>` et `curl -sf https://<hôte>/health`. Signaler toute migration et dire si
   son `downgrade` est réel.
5. Notes de version hors du code : courte pour le store (500 caractères au plus, ce que voit l'utilisateur), complète en
   commentaire de la user story.
6. Retour arrière, écrit avant toute action :
   - web et API : `git revert` du merge sur une branche, PR, redéploiement de `master` ; `alembic downgrade <rev>`
     seulement si son `downgrade` existe et avec l'accord de Nathan ;
   - OTA : `eas update:list --branch <branche>` puis `eas update:republish --group <id>` du groupe précédent ;
   - store : arrêt du déploiement progressif dans la Play Console, puis un `versionCode` supérieur.
7. User story → `done` quand la livraison convenue est faite (`statut --id <id> --a done --note "<notes>"`). Abandon
   décidé par Nathan : `dropped`.

## Ce que l'orchestrateur ne fait jamais

- Écrire du code à la place d'un agent pour gagner du temps (une modification de documentation ou de processus
  demandée par Nathan n'est pas du code).
- Accepter un retour sans avoir relu le diff et les preuves.
- Lancer un agent pour refaire une vérification déjà faite et chiffrée.
- Élargir un lot en cours ; une idée nouvelle devient une user story `idea`.
- Merger, pousser sur `master`, publier sur un store ou déployer sans un message de Nathan qui nomme l'étape.
- Réécrire l'historique git.
