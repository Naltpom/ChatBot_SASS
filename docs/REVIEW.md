# Relecture : points propres à ce dépôt

À donner à `/code-review` en plus de `CLAUDE.md`. Seulement ce qu'une relecture générale ne sait pas.

- **Accès** : chaque route cm a `Depends(cm_launch_gate)` (`src/services/cm_launch.py: gate`) au niveau du routeur, ou
  `memberships.require_admin("cm")` pour l'admin, plus la porte propre au module quand il en a une
  (ex. `cm_flags.require_feature`). Le filtrage du front ne compte pas.
- **Contrat d'erreur** de l'API : `{detail, code, message}`.
- **Architecture** (`docs/ARCHITECTURE.md` §3) : pas d'import entre deux apps, pas de type d'API redéclaré hors
  `shared/cm-core/`, pas de `fetch` dans un composant, `cm/src/core/` et `mobile/src/core/` jamais édités à la main,
  `shared/cm-core/` pur (ni React, ni `fetch`, ni `window`), service qui n'importe pas un routeur, pas d'import Python
  dans une fonction. Un dossier cible d'ARCHITECTURE ne s'exige que si son étape du §7 est « fait ».
- **Régressions** : appelants des fonctions modifiées ; ordre des `include_router` de `api/src/main.py` ; adresses
  publiques ; app mobile déjà installée (une OTA tourne sur l'ancien natif).
- **Lint** (`docs/BONNES-PRATIQUES.md` §8) : une violation nouvelle ne se gèle pas (pas de hausse dans
  `eslint-suppressions.json` hors procédure « fichier déplacé » §8.5) ; `eslint-disable` avec sa règle et
  `-- <pourquoi>`.
- **i18n** : clé = texte français, traduction dans le dictionnaire anglais de la partie ; pas de phrase assemblée par
  concaténation.
- **Commentaires** (`docs/CONVENTIONS.md`) : seulement le pourquoi non évident ; pas de date, nom, numéro d'US/PR,
  historique, ni mention d'une chose qui n'existe pas (vérifier par Grep chaque fonction, fichier ou route cités).
- **Tests** : logique ajoutée testée ; bug corrigé avec le test qui l'aurait attrapé ; route ajoutée ou réordonnée
  avec `api/tests/routes_snapshot.txt` une fois l'étape 0 faite.
