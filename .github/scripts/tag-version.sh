#!/usr/bin/env bash
# Tag de version posé à chaque déploiement de master (workflow Deploy, docs/CI.md « Versions »).
# - Le commit déployé a déjà un tag v* (redéploiement, tag mis à la main) : rien à faire.
# - Sinon : tag suivant du dernier vMAJEUR.MINEUR.CORRECTIF (v1.1.0 -> v1.1.1), poussé sur origin.
#   Le mineur et le majeur ne bougent qu'à la main (git tag v1.2.0 ; git push origin v1.2.0).
# - Aucun tag vX.Y.Z encore : on n'invente pas de numéro, simple avertissement.
# Sûr si deux déploiements se croisent : le workflow n'en lance qu'un à la fois (concurrency), et un tag déjà
# poussé par ailleurs n'est jamais écrasé (push sans --force : refusé, on relit les tags et on recommence).
# Usage : tag-version.sh [commit]   (HEAD par défaut). Écrit « version=… » dans $GITHUB_OUTPUT s'il existe.
set -euo pipefail

commit="$(git rev-parse "${1:-HEAD}^{commit}")"
remote="${TAG_REMOTE:-origin}"
out() { echo "version=$1" >> "${GITHUB_OUTPUT:-/dev/null}"; }

for attempt in 1 2 3; do
  git fetch --tags --force --quiet "$remote"
  existing="$(git tag --points-at "$commit" --list 'v*' --sort=-v:refname | sed -n 1p)"
  if [ -n "$existing" ]; then
    echo "Le commit ${commit:0:7} a déjà le tag ${existing} : rien à faire."
    out "$existing"; exit 0
  fi
  last="$(git tag --list 'v*' --sort=-v:refname | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sed -n 1p || true)"
  if [ -z "$last" ]; then
    echo "::warning::Aucun tag vX.Y.Z dans le dépôt : créez v1.1.0 à la main (docs/CI.md, « Versions »). Pas de tag posé."
    exit 0
  fi
  IFS=. read -r major minor patch <<< "${last#v}"
  next="v${major}.${minor}.$((patch + 1))"
  git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    tag -a "$next" -m "Déploiement ${next}" "$commit"
  if git push --quiet "$remote" "refs/tags/${next}"; then
    echo "Tag ${next} posé sur ${commit:0:7} (précédent : ${last})."
    out "$next"; exit 0
  fi
  # Push refusé (le plus souvent : ce tag vient d'être poussé par ailleurs) : on retire le nôtre et on relit.
  echo "Push du tag ${next} refusé (essai ${attempt}) : on relit les tags et on recommence."
  git tag -d "$next" >/dev/null
done
echo "::error::Impossible de poser le tag de version après 3 essais."
exit 1
