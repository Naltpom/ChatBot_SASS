---
name: us
description: "Crée ou met à jour la user story cm d'un développement (cm.chapote.fr/admin/user-stories) : à partir du plan validé, une story en in_progress ; ou un statut, un commentaire. À utiliser après la validation du plan d'une feature M ou L, ou quand Nathan dit /us."
---

# User story cm

Outil : `python3 scripts/cm_us.py …` lancé depuis la racine du dépôt claude-cloud (jeton `CM_SERVICE_TOKEN`). Si ce
dépôt ou le jeton manque : rendre à Nathan le texte prêt à coller, ne jamais dire la story créée.

## Créer (plan validé)

1. Écrire le plan validé dans un fichier temporaire (critères d'acceptation, fichiers, hors périmètre, risques).
2. `python3 scripts/cm_us.py cree --titre "<titre court>" --recit "En tant que…, je veux…, afin de…"
   --details-fichier <fichier> --domaine <domaine> --statut in_progress`
3. Garder l'id : il va dans les commits (`User story cm <id>`) et la PR, jamais dans le code.

## Le reste

- Statut : `python3 scripts/cm_us.py statut --id <id> --a <idea|planned|in_progress|done|dropped> [--note "…"]`.
  `done` est posé par l'Action `user-story-done` au merge de la PR qui cite `User story cm <id>`.
- Commentaire utile (décision, contrôle manuel à faire par Nathan) : `commente --id <id> --texte "…"`. Pas de
  commentaire de suivi par commit.
- Idée hors périmètre : `cree … --statut idea`.
- Sortie `"ecriture_incertaine": true` : relire avec `voir --id <id>` avant de relancer.
