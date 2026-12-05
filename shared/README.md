# Module partagé du site (cm/) et de l'app (mobile/)

`shared/cm-core/` est la **seule source** des règles communes à cm.chapote.fr et à l'app Chapote CM :

- `types.ts` : plateformes, couleurs de groupe, états d'un compte et du Drive ;
- `accounts.ts` : liste des comptes (états affichés, tri, filtres, sections, sélection en lot, groupes) ;
- `spaces.ts` : espace affiché par défaut, espace de mes comptes, Drive à montrer et à signaler ;
- `forecast.ts` : KPI prédictifs du planning (types, tableau mesures × horizons, verdict, fourchette, bouton retenu) ;
- `api-paths.ts` : adresses de l'API partagées (chaque projet garde son client HTTP : cookies / jeton).

Chaque projet se construit seul (l'image Docker du site ne voit que `cm/`) : on modifie `shared/cm-core/`, puis
`node shared/sync.mjs` recopie les fichiers dans `cm/src/core/` et `mobile/src/core/` (copies marquées « ne pas
modifier »). La CI (`cm-web`, `mobile`) lance `node shared/sync.mjs --check` et refuse une copie pas à jour ; les
tests `*.test.ts` du module tournent dans les deux projets.

`bonnes-pratiques.mjs cliquet --base <ref>` refuse toute suppression ESLint nouvelle ou en hausse dans `cm/` et `mobile/eslint-suppressions.json` par rapport à `<ref>` (renommage à total constant accepté ; tests : `node --test shared/bonnes-pratiques.test.mjs`, règles : `docs/BONNES-PRATIQUES.md`).
