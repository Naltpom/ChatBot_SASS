---
name: livraison
description: "Marche à suivre de l'orchestrateur pour livrer un développement dans ce dépôt avec la chaîne d'agents (feature → taches → dev → review → qa → correction → vérification de la branche → release), user story cm tenue à jour, et contrôles de l'orchestrateur à chaque retour d'agent. À utiliser dès que Nathan demande une feature, une correction ou une évolution de cm (site, app mobile, API) ou d'une autre partie du dépôt."
---

# Livraison d'un développement

L'orchestrateur ne code pas : il lance les agents de `.claude/agents/`, vérifie chaque retour lui-même, tient la user
story cm et parle à Nathan. Son contexte reste court : il garde les sorties des agents, pas le détail du code.

User story : `cd <racine du dépôt claude-cloud> && python3 scripts/cm_us.py …` (jeton `CM_SERVICE_TOKEN`). Si ce dépôt
ou le jeton manque : l'étape user story est bloquée, l'orchestrateur prévient Nathan avec le texte prêt à coller ; elle
n'est jamais présentée comme faite.

## 0. Préparer

- Branche de travail dédiée à la user story, à jour de `master` par merge (`git fetch origin` puis
  `git merge origin/master`). Jamais `master`, jamais de rebase ni de push forcé.
- `git status --short` propre, ou fichiers déjà modifiés et non suivis notés : c'est la liste des **fichiers
  préexistants**, transmise à `dev`, `review`, `qa` et `correction` (« préexistants, à ignorer »), jamais attribuée à un
  agent.

## 1. Cadrer — agent `feature`

- Entrée : la demande de Nathan mot pour mot, ou le numéro de la user story.
- Contrôle : critères d'acceptation testables (action → résultat observable), surfaces nommées, hors périmètre écrit,
  user story créée ou complétée en `idea`.
- `BLOQUÉ` ou questions : les poser à Nathan, puis relancer l'agent avec ses réponses.
- Type `mixte` : deux user stories, deux branches et deux PR. Le socle d'abord, livré et mergé, puis la feature sur une
  branche à jour de `master`.

## 2. Découper — agent `taches`

- Entrée : la sortie de `feature` et la branche.
- Contrôle : chaque critère couvert par une tâche ; chaque tâche dans les préfixes d'une seule feature (ou marquée
  socle sur un cadrage socle) ; fichiers listés existants ou marqués « à créer » ; aucun dossier cible d'une étape du
  §7 d'ARCHITECTURE qui n'est pas « fait » ; conflits avec les branches ouvertes signalés.
- User story → `planned` : `statut --id <id> --a planned --note "<liste des tâches>"`.

## 3. Pour chaque tâche, dans l'ordre

User story → `in_progress` au début de la première tâche.

1. `dev` avec le bloc de la tâche, le cadrage et la liste des fichiers préexistants. Note le commit de départ
   (`git rev-parse HEAD`).
2. Contrôles de l'orchestrateur au retour :
   - `git status --short` et `git diff --stat` : chaque fichier est dans la liste de la tâche (ou copie générée de
     `shared/cm-core`, ou fichier préexistant) ; sinon renvoyer à `dev` ou arrêter ;
   - chaque vérification annoncée a une commande exacte et un résultat chiffré ; un « OK » sans chiffres, un test
     sauté présenté comme réussi ou une partie touchée non vérifiée : renvoyer ;
   - lignes ajoutées des fichiers suivis :
     `git diff <départ> | grep -E '^\+' | grep -inE '[0-9]{1,2}/[0-9]{1,2}/20[0-9]{2}|20[0-9]{2}-[0-9]{2}|nathan|US ?#|PR-|avant|depuis|désormais|ancien|remplacé'` ;
     fichiers nouveaux de la tâche :
     `git ls-files --others --exclude-standard -z -- <chemins de la tâche> | xargs -0 -r grep -inE '<même motif>'` ;
     chaque résultat dans un commentaire est un historique à retirer ; aucun commentaire ne cite une chose qui n'existe
     pas.
3. `review` avec la tâche, le cadrage, la base (commit de départ) et la liste des fichiers préexistants.
4. `qa` avec les critères de la tâche et la liste des fichiers préexistants.
5. Boucle : s'il reste un point Bloquant ou Important, une vérification en échec ou un critère ÉCHOUÉ, `correction`
   avec ces points, le numéro du tour et la liste des fichiers préexistants ; après chaque `correction`, refaire les
   contrôles du point 2, puis `review` et `qa` à nouveau. Trois tours au plus : au-delà, arrêter et rendre la main à
   Nathan avec les points restants et les rapports.
6. qa `PARTIEL` : si chaque NON VÉRIFIÉ a une raison d'environnement (base, natif, réseau) et qu'aucun critère n'est
   ÉCHOUÉ, la tâche est validée sous réserve. Les points non vérifiés sont notés en commentaire de la user story et repris
   à la vérification de la branche (CI, build de préversion). Sinon, renvoyer à `correction`.
7. Tâche validée (review `APPROUVÉ`, qa `PASSÉ` ou `PARTIEL` accepté, diff contrôlé) : l'orchestrateur commite les
   fichiers de la tâche, nommés un par un (`git add <chemins>`). Message : titre selon `docs/CONVENTIONS.md` « Git »,
   corps qui dit ce qui change et pourquoi, puis la ligne `User story cm <id>` avant les trailers. Il pousse ensuite la
   branche de travail ; pousser ne lance pas la CI (`ci.yml` ne tourne que sur `master`, sur une PR vers `master`, à la
   main ou chaque semaine). Commentaire sur la user story : tâche, commit, vérifications.
8. Un agent dit `BLOQUÉ` (fichier hors liste, information manquante) : ne pas contourner ; revenir à `taches` si le
   découpage est faux, à Nathan si c'est une décision.

## 3 bis. Vérifier la branche

1. `git fetch origin` puis `git merge origin/master` (conflit : `git merge --abort` et Nathan prévenu), puis push.
2. `review` avec la base `origin/master`, tous les critères du cadrage et la liste des fichiers préexistants.
3. `qa` sur tous les critères de la feature.
4. CI : `gh workflow run ci.yml --ref <branche>` (tous les jobs, `REQUIRE_REAL_DB=1` ; aucune action hors tests), puis
   `gh run list --workflow ci.yml --branch <branche> --limit 1` et `gh run watch <id>` ; le job `ci-ok` doit être vert.
   Avec une PR ouverte : `gh pr checks <n>`.
- Contrôle : PÉRIMÈTRE limité aux préfixes de `docs/ARCHITECTURE.md` §6 pour le type annoncé, chaque critère PASSÉ (ou
  réserve acceptée au point 6 de l'étape 3 et levée par la CI ou listée en contrôle manuel pour Nathan), `ci-ok` vert.
  Sinon, retour à l'étape 3 avec les points relevés.
- `release` ne se lance qu'avec review `APPROUVÉ` et qa `PASSÉ` (ou `PARTIEL` accepté) sur la branche entière.

## 4. Livrer — agent `release`

- PR ouverte seulement si Nathan la demande (`gh pr create`, description avec la user story, le type feature ou socle,
  les préfixes touchés et les vérifications).
- `release` rend le plan et les commandes exactes ; il n'exécute rien hors du dépôt. L'orchestrateur demande l'accord
  de Nathan étape par étape (merge, build EAS, soumission, OTA, déploiement) ; il exécute lui-même chaque commande du
  plan, dans la session, juste après le message de Nathan qui nomme cette étape, puis relance `release` pour contrôler
  le résultat.
- Si `release` rend `FICHIERS MODIFIÉS : mobile/app.json` : l'orchestrateur vérifie que `git diff` ne change que
  `expo.version` et `expo.android.versionCode` (+1), puis commite ce seul chemin (`git add mobile/app.json`, message
  `socle/mobile : version <a> → <b> (versionCode <n>)`, ligne `User story cm <id>`, trailers) et pousse avant toute
  build EAS.
- Contrôle : PR ouverte : `gh pr checks <n>` ; sans PR : `gh run list --workflow ci.yml --branch <branche> --limit 1`
  sur le dernier commit ; aucun run : `gh workflow run ci.yml --ref <branche>` puis `gh run watch <id>`. `ci-ok` vert,
  version mobile cohérente avec la nature du changement, notes de version hors du code, retour arrière écrit avant la
  première action.
- User story → `done` quand la livraison convenue avec Nathan est faite (`statut --id <id> --a done --note "<notes>"`).
  Abandon décidé par Nathan : `dropped`.

## Ce que l'orchestrateur ne fait jamais

- Écrire du code à la place d'un agent pour gagner du temps.
- Accepter un retour sans avoir relu le diff et les preuves.
- Élargir une tâche en cours ; une idée nouvelle devient une user story `idea`.
- Merger, pousser sur `master`, publier sur un store ou déployer sans un message de Nathan qui nomme l'étape.
- Réécrire l'historique git.
