## Quoi et pourquoi

User story cm <id> (feature M ou L ; une petite correction S peut s'en passer)

## Type

- [ ] Feature : ne touche que les préfixes de son app (docs/ARCHITECTURE.md §6)
- [ ] Socle : titre `socle/<partie> : …`

Préfixes touchés :

## Vérifications

- [ ] `node shared/sync.mjs --check`
- [ ] `node shared/tools/check-arch.mjs` ; baseline `shared/tools/arch-baseline.json` mise à jour (lignes retirées seulement)
- [ ] `api/tests/architecture_baseline.json` mise à jour (lignes retirées seulement)
- [ ] Snapshot des routes `api/tests/routes_snapshot.txt` inchangé, ou régénéré pour une route ajoutée ou retirée voulue
- [ ] Déplacement : commit de déplacement pur (`git diff -M --stat` ≥ 90 %), puis commit de nettoyage
